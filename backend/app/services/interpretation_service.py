"""Interpretation of already-calculated statistics.

The dataset's rows are not sent to the AI provider. The payload holds summary statistics, fit results,
column names/descriptions, project text, and the values of any IQR-flagged outliers.
"""

from . import integrity
from .ai_schemas import HypothesisAssessment, Interpretation
from .ai_service import BASE_RULES, AIService, data_block
from .model_service import summary_for_ai

MIN_PAIRS_FOR_VERDICT = 5

SYSTEM = BASE_RULES + """

Task: interpret the calculated statistics in relation to the research question and hypothesis.
- observations: only what the calculated values show, quoting them accurately.
- possible_interpretation: tentative reading, clearly worded as interpretation.
- hypothesis_assessment.verdict: "inconclusive" unless the calculated values clearly bear on the hypothesis.
  If the hypothesis has several claims and the supplied values cannot test every one of them (for example
  a change in rate, when only one straight-line slope is given), use "inconclusive" and say which claim is untested.
- Read linear_trend.notes first. A weak fit, a curvature warning, very few pairs or automatically chosen
  axes limit what the slope and direction can support. A high R-squared does not show the relationship is linear.
- Consider alternative explanations, experimental errors, data quality issues and the stated trend notes.
- model_and_residual_notes: what the model fits and residual pattern flags might mean, in cautious words.
- follow_up_experiments: include additional measurements that would improve confidence.
- model_results compares a straight line with an exponential decay on the same rows. Report which diagnostics
  favour which model for these rows; never call a model correct, true, best or superior in general, and mention
  residual_pattern_flags. A close fit does not establish a mechanism or make the experiment valid.
- model_results.early_late_rates may address a hypothesis about changing rate. State the interval definitions,
  row counts and units. It is descriptive: no test of the difference was run, so never call it significant, and
  note that a single run without replicates cannot show the pattern is reproducible.
- If is_simulated_sample_data is true, say the values are simulated and cannot be evidence about the real world."""


def build_context(project, dataset, statistics: dict, results: dict, chart_context: str) -> dict:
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


def usable_pairs(statistics: dict, results: dict) -> tuple[int, str]:
    """How much evidence there really is: distinct complete (x, y) pairs, not the number of rows."""
    trend = results.get("trend")
    if trend and "n" in trend:
        return trend.get("distinct_pairs", trend["n"]), f"distinct complete pairs of {trend['x']} and {trend['y']}"
    counts = [s["count"] for s in statistics.values() if s["min"] != s["max"]]
    return max(counts, default=0), "usable, varying values"


def basis_of(project, dataset, results: dict) -> dict:
    """The user choices an interpretation depends on. If they change, the interpretation is stale."""
    return {
        "model_settings": (results.get("models") or {}).get("settings"),
        "research_question": project.research_question,
        "hypothesis": project.hypothesis,
        "column_descriptions": {c["name"]: c.get("description", "") for c in dataset.meta["columns"]},
    }


def offline_interpretation(context: dict) -> Interpretation:
    trend = context.get("linear_trend")
    observations = [
        f"{name}: n = {s['count']}, mean {_fmt(s['mean'])}, median {_fmt(s['median'])}, "
        f"SD {_fmt(s['std'])}, range {_fmt(s['min'])} to {_fmt(s['max'])}."
        for name, s in list(context["calculated_statistics"].items())[:20]
    ]
    relationships = []
    if trend and trend.get("available"):
        relationships.append(
            f"Straight-line fit of {trend['y']} against {trend['x']} (n = {trend['n']}): slope {_fmt(trend['slope'])}, "
            f"intercept {_fmt(trend['intercept'])}, R² {_fmt(trend['r_squared'])}; the fitted direction is "
            f"{trend['direction']}."
        )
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
            relationships.append(
                f"{pair['a']} vs {pair['b']}: Pearson r = {_fmt(pair['pearson'])}, "
                f"Spearman ρ = {_fmt(pair['spearman'])} (n = {pair['n']}). This is association, not causation."
            )

    summary = f"{context['row_count']} rows were analyzed."
    if trend and trend.get("available"):
        if trend.get("weak_fit"):
            summary += f" A straight line describes {trend['y']} against {trend['x']} poorly, so no reliable trend is reported."
        else:
            summary += f" The fitted trend of {trend['y']} against {trend['x']} is {trend['direction']}."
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
        + ["Check instrument calibration, resolution and timing consistency; these cannot be detected from the file."],
        limitations=limitations + [
            "No significance tests or uncertainty propagation were performed.",
            "A single dataset without documented replicates cannot show reproducibility.",
            "A fitted line only describes the measured range; do not extrapolate beyond it.",
        ],
        follow_up_experiments=[
            "Repeat the experiment independently at least three times and compare the fitted values.",
            "Vary the independent variable over a wider or finer range.",
            "Add a control condition that isolates the factor you think is responsible.",
        ],
        uncertainty="High. This summary restates computed values and generic checks without scientific judgement.",
    )


def _compact(context: dict) -> dict:
    from .context_service import compact  # imported here: context_service depends on this module

    return compact(context)


def interpret(ai: AIService, context: dict, evidence: tuple[int, str]) -> tuple[dict, dict]:
    content, provenance = ai.generate(
        schema=Interpretation,
        system=SYSTEM,
        messages=[{"role": "user", "content": "Interpret these analysis results.\n" + data_block(_compact(context))}],
        fallback=lambda: offline_interpretation(context),
    )
    if provenance["source"] == "live_llm":
        provenance["warnings"] = integrity.screen(content, context)

    # Deterministic guard rail: some verdicts are not allowed regardless of what a model says.
    reason = None
    if not context["hypothesis"].strip():
        reason = "No hypothesis is recorded for this project."
    elif evidence[0] < MIN_PAIRS_FOR_VERDICT:
        reason = (
            f"Only {evidence[0]} {evidence[1]}; at least {MIN_PAIRS_FOR_VERDICT} are required "
            "before a hypothesis can be assessed."
        )
    assessment = content["hypothesis_assessment"]
    if reason and assessment["verdict"] != "inconclusive":
        provenance["warnings"].append(f"Verdict changed from “{assessment['verdict']}” to “inconclusive”. {reason}")
        assessment.update(verdict="inconclusive", reasoning=reason)
    return content, provenance
