"""Deterministic report assembly from stored project records. Nothing is invented:
anything LabMate does not know is marked as requiring user input."""

from ..models import utcnow
from .interpretation_service import is_stale
from .visualization_service import build_chart

MARK = "[Requires user input"
VERDICTS = {
    "supports": "the observations are consistent with (support) the hypothesis",
    "contradicts": "the observations contradict the hypothesis",
    "inconclusive": "the observations are inconclusive regarding the hypothesis",
}
MAX_TABLE_ROWS = 60


def need(what: str) -> str:
    return f"{MARK}: {what}]"


def _num(value) -> str:
    """Rounded for readability (calculated values)."""
    return "—" if value is None else f"{value:.6g}"


def _exact(value) -> str:
    """Observed values are never rounded."""
    return "—" if value is None else f"{value:.15g}"


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(map(_cell, header)) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(map(_cell, row)) + " |" for row in rows]
    return "\n".join(lines)


def bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def section(key: str, title: str, content: str, sources: list[str]) -> dict:
    return {
        "key": key,
        "title": title,
        "content": content.strip(),
        "sources": sources,
        "needs_input": MARK in content,
        "edited": False,
    }


def _results_text(dataset, analysis) -> str:
    stats, results = analysis.statistics, analysis.results
    parts = [f"Dataset **{_cell(dataset.filename)}**: {results['row_count']} rows."]
    if dataset.is_sample:
        parts.append("**These are SIMULATED sample data, not real experimental observations.**")
    parts.append("### Descriptive statistics (calculated)")
    parts.append(
        table(
            ["Variable", "n", "Mean", "Median", "SD", "Min", "Max"],
            [
                [name, s["count"], *(_num(s[k]) for k in ("mean", "median", "std", "min", "max"))]
                for name, s in stats.items()
            ],
        )
    )
    trend = results.get("trend")
    if trend and trend.get("available"):
        parts.append("### Linear trend (calculated)")
        parts.append(
            f"{trend['y']} = {_num(trend['slope'])} × {trend['x']} + {_num(trend['intercept'])} "
            f"(n = {trend['n']}, R² = {_num(trend['r_squared'])}, slope standard error {_num(trend['slope_stderr'])})."
        )
        parts.extend(trend.get("notes", []))
    parts.append("### Data quality")
    parts.append(bullets(results["quality"]["issues"]) if results["quality"]["issues"]
                 else "No missing values, duplicate rows or IQR-flagged values were detected.")
    parts.append("No hypothesis tests or p-values were computed.")
    return "\n\n".join(parts)


def _analysis_text(analysis) -> str:
    """Relationships, model comparison, residuals and rates. Empty when none was calculated."""
    results = analysis.results
    parts: list[str] = []
    pairs = [p for p in (results.get("correlation") or {}).get("pairs", []) if p["pearson"] is not None]
    if pairs:
        parts.append("### Correlation (calculated; not evidence of causation)")
        parts.append(
            table(
                ["Pair", "n", "Pearson r", "Spearman ρ"],
                [[f"{p['a']} / {p['b']}", p["n"], _num(p["pearson"]), _num(p["spearman"])] for p in pairs],
            )
        )
    parts.extend(_model_text(results.get("models")))
    return "\n\n".join(parts)


def _ci(interval) -> str:
    return "—" if not interval else f"{_num(interval[0])} to {_num(interval[1])}"


def _model_text(models: dict | None) -> list[str]:
    if not models or not models.get("available"):
        return []
    linear, exponential = models["linear"], models["exponential"]
    parts = ["### Model comparison (calculated)"]
    fitted = [("Linear", linear)]
    if exponential["available"]:
        fitted.append(("Exponential decay", exponential))
    else:
        parts.append(f"No exponential fit: {exponential['reason']}")
    parts.append(table(
        ["Model", "Equation", "n", "RMSE", "Residual std. error", "R²", "AICc"],
        [[name, m["equation"], m["n"], *(_num(m[k]) for k in ("rmse", "residual_std_error", "r_squared", "aicc"))]
         for name, m in fitted],
    ))
    parts.append(table(
        ["Model", "Parameter", "Estimate", "Std. error", "Approx. 95% CI", "Unit"],
        [[name, p["label"], _num(p["value"]), _num(p["std_error"]), _ci(p["ci95"]), p["unit"]]
         for name, m in fitted for p in m["parameters"]],
    ))
    parts.extend(models["comparison"]["statements"])
    notes = []
    for name, diagnostic in models["residuals"].items():
        if not diagnostic["screened"]:
            notes.append(f"{name.title()}: {diagnostic['reason']}")
        elif diagnostic["flags"]:
            notes.extend(f"{name.title()}: {flag['message']}" for flag in diagnostic["flags"])
        else:
            notes.append(f"{name.title()}: no pattern was flagged. This does not show the model is correct.")
    parts += ["### Residual screening (rules of thumb, not tests)", bullets(notes)]

    rates = models["rates"]
    parts.append("### Early and late rates (calculated)")
    if not rates["available"]:
        parts.append(f"Not calculated: {rates['reason']}")
    else:
        units = models["units"]
        parts.append(table(
            ["Interval", "Definition", "x observed", "n", f"Rate ({rates['unit']})", "Std. error", "95% CI"],
            [[r["label"], r["definition"], f"{_exact(r['x_start'])} to {_exact(r['x_end'])}", r["n"],
              _num(r["rate"]), _num(r["std_error"]), _ci(r["ci95"]) if r["ci95"] else r["ci_reason"]]
             for r in (rates["early"], rates["late"])],
        ))
        parts.append(
            f"Split at x = {_exact(rates['split'])} ({rates['split_source']}). Units: x {units['x']['label']} "
            f"({units['x']['source']}), y {units['y']['label']} ({units['y']['source']})."
        )
        parts.extend(rates["statements"])
    return parts


def _figure(dataset, analysis, frame) -> dict | None:
    trend = analysis.results.get("trend")
    if not trend or not trend.get("available"):
        return None
    xs = frame[[trend["x"], trend["y"]]].dropna()[trend["x"]]
    kind = "line" if xs.is_monotonic_increasing and xs.is_unique else "scatter"
    chart = build_chart(frame, dataset.meta["columns"], kind, trend["x"], trend["y"])
    chart["title"] = f"{trend['y']} vs {trend['x']}"
    chart["is_sample"] = dataset.is_sample
    return chart


def build_report(project, experiment, dataset, analysis, frame) -> dict:
    plan = experiment.plan if experiment else None
    plan_origin = ""
    if experiment:
        origin = "live AI" if experiment.provenance.get("source") == "live_llm" else "an offline template"
        edited = ", then edited by the user" if experiment.provenance.get("edited") else ""
        review = (
            " The author marked the plan as reviewed; this is not scientific validation."
            if experiment.provenance.get("reviewed_at") else " The plan has not been marked as reviewed."
        )
        plan_origin = (
            f"*Planned method (proposal drafted by {origin}{edited}).{review} "
            "Confirm it describes what was actually done.*"
        )
    interpretation = analysis.interpretation if analysis else None
    outdated = bool(interpretation) and is_stale(analysis)
    if outdated:  # it was written about an earlier question, hypothesis or column notes
        interpretation = None
    figure = _figure(dataset, analysis, frame) if analysis else None

    abstract = []
    abstract.append(
        f"This report concerns the question: {project.research_question}" if project.research_question
        else need("state the research question")
    )
    if analysis:
        abstract.append(
            f"A dataset of {analysis.results['row_count']} rows"
            + (" of SIMULATED sample data" if dataset.is_sample else "")
            + " was analyzed using descriptive statistics"
            + (" and a linear trend fit." if figure else ".")
        )
    abstract.append(need("summarize the main finding and why it matters, without overstating it"))

    sections = [
        section("abstract", "Abstract", " ".join(abstract), ["project", "calculated"]),
        section(
            "introduction", "Introduction",
            (project.description + "\n\n" if project.description else "")
            + need("add background and cite sources you have actually read"),
            ["project"],
        ),
        section("research_question", "Research Question",
                project.research_question or need("state the research question"), ["project"]),
        section("hypothesis", "Hypothesis",
                project.hypothesis or need("state a testable hypothesis"), ["project"]),
    ]

    if plan:
        method = "\n\n".join(
            [
                plan_origin,
                "**Independent variables**\n" + bullets(plan["independent_variables"]),
                "**Dependent variables**\n" + bullets(plan["dependent_variables"]),
                "**Controlled variables**\n" + bullets(plan["controlled_variables"]),
                "**Procedure**\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(plan["methodology"], 1)),
                "**Data collection**\n" + bullets(plan["data_collection_plan"]),
                need("describe what was actually done, including any deviations"),
            ]
        )
        materials = plan_origin + "\n\n" + bullets(plan["materials_and_equipment"])
        method_sources = ["experiment plan"]
    else:
        method = need("describe the procedure that was actually followed")
        materials = need("list the materials and instruments used, with their resolution")
        method_sources = []
    if analysis:
        m = analysis.results["methods"]
        models = analysis.results.get("models")
        model_methods = list(models["methods"].values()) if models and models.get("available") else []
        method += "\n\n**Analysis methods**\n" + bullets(
            [m["descriptive"], m["outliers"], m["correlation"], m["trend"], *model_methods, m["significance"]]
        )

    sections += [
        section("methodology", "Methodology", method, method_sources),
        section("materials", "Materials", materials, method_sources),
        section("results", "Results",
                _results_text(dataset, analysis) if analysis else need("upload data and run an analysis"),
                ["calculated"] if analysis else []),
    ]
    analysis_text = _analysis_text(analysis) if analysis else ""
    sections.append(
        section("analysis", "Analysis",
                analysis_text or need("no model or relationship analysis is available; run an analysis with two numeric columns"),
                ["calculated"] if analysis_text else [])
    )

    if figure:
        points = figure["points"][:MAX_TABLE_ROWS]
        figure_text = (
            f"**Figure 1.** {figure['title']}, plotted from the uploaded file"
            + (" (SIMULATED sample data)." if dataset.is_sample else ".")
            + "\n\nPlotted values:\n\n"
            + table([figure["x_label"], figure["y_label"]], [[_exact(p["x"]), _exact(p["y"])] for p in points])
        )
        if len(figure["points"]) > MAX_TABLE_ROWS:
            figure_text += f"\n\nFirst {MAX_TABLE_ROWS} of {len(figure['points'])} plotted points shown."
    else:
        figure_text = need("add a figure; no two-variable analysis is available")
    sections.append(section("visualization", "Data Visualization", figure_text, ["calculated"] if figure else []))

    discussion = []
    if interpretation:
        content, provenance = interpretation["content"], interpretation["provenance"]
        label = (
            f"AI-generated interpretation ({provenance['model']})" if provenance["source"] == "live_llm"
            else "Offline rule-based summary (not written by a language model)"
        )
        verdict = VERDICTS[content["hypothesis_assessment"]["verdict"]]
        discussion += [
            f"*{label}. Review and rewrite in your own words.*",
            content["possible_interpretation"],
            f"**Hypothesis assessment:** {verdict}. {content['hypothesis_assessment']['reasoning']}",
            "**Alternative explanations**\n" + bullets(content["alternative_explanations"]),
            f"**Uncertainty:** {content['uncertainty']}",
        ]
        if provenance.get("warnings"):
            discussion.append("**Integrity check warnings**\n" + bullets(provenance["warnings"]))
    if outdated:
        discussion.append(need(
            "the saved interpretation was left out because the research question, hypothesis or column notes "
            "changed after it was written. Run the interpretation again, or write this yourself"
        ))
    discussion.append(need("explain what the results mean for your question, in your own reasoning"))

    limitations = []
    if analysis:
        limitations += analysis.results["quality"]["issues"]
        limitations.append("No statistical significance testing was performed.")
        if (analysis.results.get("models") or {}).get("available"):
            limitations.append(
                "A close model fit does not establish scientific validity, a mechanism, or behaviour outside the "
                "measured range. Parameter uncertainty reflects scatter within this dataset only, not variation "
                "between repeated experiments."
            )
    if interpretation:
        limitations += interpretation["content"]["limitations"]
    if plan:
        limitations += [f"(Design) {item}" for item in plan["limitations"]]
    limitations = list(dict.fromkeys(limitations))

    future = interpretation["content"]["follow_up_experiments"] if interpretation else []
    sections += [
        section("discussion", "Discussion", "\n\n".join(discussion),
                ["ai interpretation"] if interpretation else []),
        section("limitations", "Limitations",
                (bullets(limitations) + "\n\n" if limitations else "")
                + need("add limitations of your own setup and measurements"),
                ["calculated", "ai interpretation"] if limitations else []),
        section("conclusion", "Conclusion",
                need("state your conclusion, limited to what the results show"), []),
        section("future_work", "Future Research Directions",
                ("*Suggestions from the interpretation step:*\n\n" + bullets(future)) if future
                else need("propose next steps"),
                ["ai interpretation"] if future else []),
    ]

    return {
        "title": project.title,
        "sections": sections,
        "figure": figure,
        "uses_sample_data": bool(dataset and dataset.is_sample),
        "dataset_filename": dataset.filename if dataset else None,
        "analysis_id": analysis.id if analysis else None,
        "generated_at": utcnow().isoformat(timespec="seconds") + "Z",
    }


def to_markdown(content: dict) -> str:
    out = [f"# {content['title']}", ""]
    if content.get("uses_sample_data"):
        out += ["> **Notice:** this report uses SIMULATED sample data, not real experimental observations.", ""]
    for item in content["sections"]:
        out += [f"## {item['title']}", "", item["content"], ""]
    out += ["---", f"*Drafted with LabMate AI on {content['generated_at'][:10]}. The author is responsible for verifying all content.*", ""]
    return "\n".join(out)
