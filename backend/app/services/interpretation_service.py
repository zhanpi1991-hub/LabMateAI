"""Interpretation of already-calculated statistics.

The dataset's rows are not sent to the AI provider. The payload holds summary statistics, fit results,
column names/descriptions, project text, and the values of any IQR-flagged outliers.
"""

from . import analysis_reading, integrity, safety, verdict_gate
from .ai_schemas import HypothesisAssessment, Interpretation
from .ai_service import BASE_RULES, AIService, data_block
from .model_service import summary_for_ai
from .units import format_group

SYSTEM = BASE_RULES + """

Task: interpret the calculated statistics in relation to the research question and hypothesis.
- observations: only what the calculated values show, quoting them accurately.
- possible_interpretation: tentative reading, clearly worded as interpretation.
- hypothesis_assessment.verdict: always "inconclusive". LabMate gives no verdict, whatever the values look like.
  Do not judge the hypothesis in any other field either.
- Read linear_trend.reading and notes first and do not go beyond them. Never say that a trend or a rate
  difference is real. A high R-squared does not show the relationship is linear.
- If possible_placeholders is not empty, say so first and treat those values as unexplained.
- Consider alternative explanations, experimental errors, data quality issues and the stated trend notes.
- model_and_residual_notes: what the model fits and residual pattern flags might mean, in cautious words.
- follow_up_experiments: do not suggest experiments or changes. LabMate replaces this field with fixed text.
- model_results compares a straight line with an exponential decay on the same rows. Report which diagnostics
  favour which model for these rows; never call a model correct, true, best or superior in general, and mention
  residual_pattern_flags. A close fit does not establish a mechanism or make the experiment valid.
- model_results.early_late_rates may address a hypothesis about changing rate. State the interval definitions,
  row counts and units. It is descriptive: no test of the difference was run, so never call it significant, and
  note that a single run without replicates cannot show the pattern is reproducible.
- If is_simulated_sample_data is true, say the values are simulated and cannot be evidence about the real world."""


def build_context(project, dataset, statistics: dict, results: dict, chart_context: str) -> dict:
    results = analysis_reading.present_results(results)
    descriptions = {
        c["name"]: c.get("description", "") for c in dataset.meta["columns"]
    }
    return {
        "research_question": project.research_question,
        "hypothesis": project.hypothesis,
        "scientific_field": project.field,
        "is_simulated_sample_data": dataset.is_sample,
        "row_count": results["row_count"],
        "complete_pairs_for_trend": (results.get("trend") or {}).get("n"),
        "column_descriptions": descriptions,
        "calculated_statistics": statistics,
        "linear_trend": results["trend"],
        "model_results": summary_for_ai(results.get("models")),
        "correlation": results["correlation"],
        "iqr_outliers": {k: v for k, v in results["outliers"].items() if v.get("total")},
        "data_quality_issues": results["quality"]["issues"],
        "possible_placeholders": results.get("placeholder_flags", []),
        "selected_chart": chart_context,
        "methods": results["methods"],
    }


def is_stale(analysis) -> bool:
    saved = (analysis.interpretation or {}).get("basis")
    return saved != basis_of(analysis.dataset.project, analysis.dataset, analysis.results)


def _fmt(value) -> str:
    return "n/a" if value is None else f"{value:.4g}"


def _cap(items: list[str], limit: int = 24) -> list[str]:
    """Wide datasets can produce more notes than the response schema allows."""
    if len(items) <= limit:
        return items
    return [*items[: limit - 1], f"{len(items) - limit + 1} more item(s) are listed in the analysis results."]


def basis_of(project, dataset, results: dict) -> dict:
    """The user choices an interpretation depends on. If they change, the interpretation is stale."""
    units = {c["name"]: c["unit"] for c in dataset.meta["columns"] if c.get("unit")}
    expectation = dataset.meta.get("expectation")
    stated = {k: expectation[k] for k in ("x", "y", "direction")} if expectation else None
    return ({"column_units": units} if units else {}) | ({"expectation": stated} if stated else {}) | {
        "model_settings": (results.get("models") or {}).get("settings"),
        "research_question": project.research_question,
        "hypothesis": project.hypothesis,
        "column_descriptions": {c["name"]: c.get("description", "") for c in dataset.meta["columns"]},
    }


def offline_interpretation(context: dict) -> Interpretation:
    trend = context.get("linear_trend")
    observations = []
    for name, s in list(context["calculated_statistics"].items())[:20]:
        mean, median, sd, low, high = format_group([s[k] for k in ("mean", "median", "std", "min", "max")], 4)
        flagged = any(f["column"] == name for f in context.get("possible_placeholders", []))
        observations.append(
            f"{name}: n = {s['count']}, mean {mean}, median {median}, SD {sd}, range {low} to {high}."
            + (" This column includes possible placeholder values, which are part of these numbers." if flagged else "")
        )
    relationships = []
    if trend and trend.get("available"):
        equation = f", {trend['equation']}" if trend.get("equation") else ""
        relationships.append(
            f"Straight-line fit of y = {trend['y']} against x = {trend['x']} (n = {trend['n']}){equation}: "
            f"slope {_fmt(trend['slope'])}, R² {_fmt(trend['r_squared'])}."
        )
        relationships.append(trend["reading"]["statement"])
        relationships.extend(trend.get("notes", []))
    models = context.get("model_results")
    limitations = []
    if models and models.get("linear"):
        exponential = models["exponential"]
        if exponential["available"]:
            relationships.append(f"Exponential decay fit: {exponential['equation']} (n = {exponential['n']}).")
            relationships.extend(models["model_comparison"]["statements"][:-1])
        else:
            relationships.append(f"No exponential fit: {exponential['reason']}")
        for name, flags in models["residual_pattern_flags"].items():
            if isinstance(flags, list):
                relationships.append(
                    f"Residual screening ({name}): " + (" ".join(flags) if flags else
                    "no pattern was flagged, which does not show the model is correct.")
                )
        rates = models["early_late_rates"]
        if rates["available"]:
            early, late = rates["early"], rates["late"]
            relationships.append(
                f"Rates: early ({early['definition']}, n = {early['n']}) and late ({late['definition']}, "
                f"n = {late['n']}). " + " ".join(rates["statements"][:2])
            )
            limitations.append(rates["statements"][-2])
        limitations.append("A close model fit does not show that the experiment was valid or identify a mechanism.")
    for pair in ((context.get("correlation") or {}).get("pairs") or [])[:10]:
        if pair["pearson"] is not None:
            columns = {f["column"] for f in context.get("possible_placeholders", [])}
            relationships.append(
                f"{pair['a']} vs {pair['b']}: Pearson r = {_fmt(pair['pearson'])}, "
                f"Spearman ρ = {_fmt(pair['spearman'])} (n = {pair['n']}). This is association, not causation."
                + (" It includes possible placeholder values." if columns & {pair["a"], pair["b"]} else "")
            )

    summary = f"{context['row_count']} rows were analyzed."
    warning = analysis_reading.placeholder_summary(context.get("possible_placeholders", []))
    if warning:
        summary += f" {warning}"
    if trend and trend.get("available"):
        summary += f" {trend['reading']['statement']}"
    if context["is_simulated_sample_data"]:
        summary += " The values are SIMULATED sample data, not real observations."

    model_notes = []
    if models and models.get("linear"):
        for name, flags in models["residual_pattern_flags"].items():
            if isinstance(flags, list):
                model_notes.append(
                    f"{name.title()} model: "
                    + ("residual patterns were flagged, which can mean the model misses structure in these rows."
                       if flags else "no residual pattern was flagged, which does not show the model is correct.")
                )

    return Interpretation(
        model_and_residual_notes=model_notes,
        summary=summary,
        observations=_cap(observations) or ["No numeric statistics are available."],
        possible_interpretation="The offline mode reports calculated values only. It cannot judge what they mean "
        "for your research question. Compare the values and charts with what your hypothesis predicts.",
        variable_relationships=_cap(relationships) or ["No relationship between two numeric variables could be computed."],
        hypothesis_assessment=HypothesisAssessment(
            verdict="inconclusive",
            reasoning="Offline mode cannot read the meaning of a hypothesis, so it does not judge support or "
            "contradiction." if context["hypothesis"] else "No hypothesis is recorded for this project.",
        ),
        alternative_explanations=[
            "A third variable that changed during the experiment could produce the same pattern.",
            "Measurement drift or the order of measurements could contribute to a trend.",
        ],
        potential_experimental_errors=_cap(context["data_quality_issues"], 23)
        + ["Instrument calibration, resolution and timing consistency cannot be detected from the file."],
        limitations=limitations + [
            "No significance tests or uncertainty propagation were performed.",
            "A single dataset without documented replicates cannot show reproducibility.",
            "A fitted line only describes the measured range; do not extrapolate beyond it.",
        ],
        follow_up_experiments=list(safety.NEXT_STEPS),
        uncertainty="High. This summary restates computed values and generic checks without scientific judgement.",
    )


def presented(analysis) -> dict | None:
    """The saved interpretation of this analysis as it may be shown. See verdict_gate.presented."""
    project, dataset = analysis.dataset.project, analysis.dataset

    def rebuild() -> dict:
        context = build_context(project, dataset, analysis.statistics, analysis.results, "")
        content = offline_interpretation(context).model_dump()
        if not context["hypothesis"].strip():
            content["hypothesis_assessment"]["reasoning"] = "No hypothesis is recorded for this project."
        return content

    def rescreen() -> dict:
        trend = analysis_reading.present_results(analysis.results).get("trend")
        return verdict_gate.screen(dataset.meta.get("expectation"), project.hypothesis, trend)

    return verdict_gate.presented(analysis.interpretation, rebuild=rebuild, rescreen=rescreen)


def _compact(context: dict) -> dict:
    from .context_service import compact  # imported here: context_service depends on this module

    return compact(context)


def interpret(ai: AIService, context: dict, screening: dict | None) -> tuple[dict, dict]:
    """`screening` is verdict_gate.screen() for the same rows. Without one, a live verdict is never shown.

    For a live result, provenance["screening"] holds the screening as applied.
    """
    content, provenance = ai.generate(
        schema=Interpretation,
        system=SYSTEM,
        messages=[{"role": "user", "content": "Interpret these analysis results.\n" + data_block(_compact(context))}],
        fallback=lambda: offline_interpretation(context),
    )
    if provenance["source"] == "live_llm":
        warning = verdict_gate.apply(content, screening)
        # the model's own assessment text has been replaced, so it is neither screened nor quoted
        written_by_model = {k: v for k, v in content.items() if k != "hypothesis_assessment"}
        provenance["warnings"] += integrity.screen(written_by_model, context)
        if warning:
            provenance["warnings"].append(warning)
        provenance["screening"] = screening
    elif not context["hypothesis"].strip():
        content["hypothesis_assessment"] = {
            "verdict": "inconclusive", "reasoning": "No hypothesis is recorded for this project."}
    # whoever wrote the rest, advice about further practical work is never theirs
    content["follow_up_experiments"] = list(safety.NEXT_STEPS)
    return content, provenance
