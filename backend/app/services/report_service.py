"""Deterministic report assembly from stored project records. Nothing is invented:
anything LabMate does not know is marked as requiring user input."""

import re
from types import SimpleNamespace

from ..models import utcnow
from . import analysis_reading, claim_filter, experiment_service, report_integrity, safety
from .interpretation_service import is_stale, presented
from .units import format_group, format_number
from .visualization_service import build_chart

MARK = "[Requires user input"
# the only assessment a report can state
INCONCLUSIVE = "the observations are inconclusive regarding the hypothesis"
# headings are LabMate's own: no request can rename them
SECTION_TITLES = {
    "abstract": "Abstract", "introduction": "Introduction", "research_question": "Research Question",
    "hypothesis": "Hypothesis", "methodology": "Methodology", "materials": "Materials", "results": "Results",
    "analysis": "Analysis", "visualization": "Data Visualization", "discussion": "Discussion",
    "limitations": "Limitations", "conclusion": "Conclusion", "future_work": "Future Research Directions",
}
# the only subheadings that stay headings, and only in unedited calculated sections
SUBHEADINGS = (
    "### Descriptive statistics (calculated)", "### Linear trend (calculated)", "### Data quality",
    "### Correlation (calculated; not evidence of causation)", "### Model comparison (calculated)",
    "### Residual screening (rules of thumb, not tests)", "### Early and late rates (calculated)",
)
# 2 and earlier are read-only history (they can hold direction and rate claims); see _legacy_sections
REPORT_VERSION = 3

MAX_TABLE_ROWS = 60


def need(what: str) -> str:
    return f"{MARK}: {what}]"


def _num(value) -> str:
    """Rounded for readability (calculated values), never so far that a large value loses its integer digits."""
    return format_number(value)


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
    # one line each: a typed entry with line breaks must not continue as if it were LabMate's own text
    return "\n".join(f"- {report_integrity.one_line(item)}" for item in items)


def section(key: str, content: str, sources: list[str]) -> dict:
    return {
        "key": key,
        "title": SECTION_TITLES[key],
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
    warning = analysis_reading.placeholder_summary(results.get("placeholder_flags", []))
    if warning:
        parts.append(f"**{warning}**")
    parts.append(
        table(
            ["Variable", "n", "Mean", "Median", "SD", "Min", "Max"],
            [
                [name, s["count"], *format_group([s[k] for k in ("mean", "median", "std", "min", "max")])]
                for name, s in stats.items()
            ],
        )
    )
    trend = results.get("trend")
    if trend and trend.get("available"):
        parts.append("### Linear trend (calculated)")
        # analyses saved before equations were stored are printed in full, never rounded
        equation = trend.get("equation") or f"y = {_exact(trend['intercept'])} + ({_exact(trend['slope'])})·x"
        parts.append(
            f"Fitted line for y = {trend['y']} against x = {trend['x']}: {equation} "
            f"(n = {trend['n']}, R² = {_num(trend['r_squared'])}, slope standard error {_num(trend['slope_stderr'])})."
        )
        parts.append(trend["reading"]["statement"])
        parts.extend(trend.get("notes", []))
    parts.append("### Data quality")
    parts.append(bullets(results["quality"]["issues"]) if results["quality"]["issues"]
                 else "No missing values, duplicate rows or IQR-flagged values were found. This does not show that the "
                      "data are free of errors or placeholder codes.")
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
    return "—" if not interval else " to ".join(format_group(interval))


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


def _model_label(provenance: dict) -> str:
    """Names the model the provider reported, never merely the configured one."""
    served, requested = provenance.get("model"), provenance.get("requested_model")
    if "requested_model" not in provenance:  # saved before the reported model was recorded
        return "model not verified"
    if not served:
        return f"model not reported; requested {requested}"
    return served if served == requested else f"{served}; requested {requested}"


def build_report(project, experiment, dataset, analysis, frame) -> dict:
    plan = experiment_service.present_experiment(experiment)[0] if experiment else None
    plan_origin = ""
    if experiment:
        edited = " and edited by the author" if experiment.provenance.get("edited") else ""
        provenance = experiment_service.present_provenance(experiment.provenance)
        read = f" {safety.READ_ONLY}" if provenance.get("read_by_author_at") else ""
        plan_origin = (
            f"*From a planning worksheet{edited}. It is not a procedure and has not been safety reviewed. "
            f"{safety.NO_REVIEW}{read}*"
        )
    interpretation = presented(analysis) if analysis else None
    outdated = bool(interpretation) and is_stale(analysis)
    if outdated:  # it was written about an earlier question, hypothesis or column notes
        interpretation = None
    if analysis:  # what an earlier version saved is read through the current wording rules
        analysis = SimpleNamespace(statistics=analysis.statistics, id=analysis.id,
                                   results=analysis_reading.present_results(analysis.results))
    figure = _figure(dataset, analysis, frame) if analysis else None

    abstract = []
    abstract.append(
        f"This report concerns the question: {report_integrity.one_line(project.research_question)}"
        if project.research_question
        else need("state the research question")
    )
    if analysis:
        abstract.append(
            f"A dataset of {analysis.results['row_count']} rows"
            + (" of SIMULATED sample data" if dataset.is_sample else "")
            + " was analyzed using descriptive statistics"
            + (" and a linear trend fit." if figure else ".")
        )
    warning = analysis_reading.placeholder_summary(analysis.results.get("placeholder_flags", [])) if analysis else None
    if warning:
        abstract.append(warning)
    abstract.append(need("summarize the main finding and why it matters, without overstating it"))

    sections = [
        section("abstract", " ".join(abstract), ["project", "calculated"]),
        section(
            "introduction",
            (project.description + "\n\n" if project.description else "")
            + need("add background and cite sources you have actually read"),
            ["project"],
        ),
        section("research_question",
                project.research_question or need("state the research question"), ["project"]),
        section("hypothesis",
                project.hypothesis or need("state a testable hypothesis"), ["project"]),
    ]

    if plan:
        method = "\n\n".join(
            [
                plan_origin,
                "**Independent variables**\n" + bullets(plan["independent_variables"]),
                "**Dependent variables**\n" + bullets(plan["dependent_variables"]),
                "**Data to collect**\n" + bullets(plan["data_to_collect"]),
                "**Questions for the reviewing adult**\n" + bullets(plan["review_questions"]),
                need("describe what was actually done under qualified adult supervision, if any practical work "
                     "took place"),
            ]
        )
        materials = need("list what was actually used, if any practical work took place")
        method_sources = ["experiment plan"]
    else:
        method = need("describe what was actually done under qualified adult supervision, if any practical work "
                      "took place")
        materials = need("list what was actually used, if any practical work took place")
        method_sources = []
    if analysis:
        m = analysis.results["methods"]
        models = analysis.results.get("models")
        model_methods = list(models["methods"].values()) if models and models.get("available") else []
        method += "\n\n**Analysis methods**\n" + bullets(
            [m["descriptive"], m["outliers"], m["correlation"], m["trend"], *model_methods, m["significance"]]
        )

    sections += [
        section("methodology", method, method_sources),
        section("materials", materials, []),
        section("results",
                _results_text(dataset, analysis) if analysis else need("upload data and run an analysis"),
                ["calculated"] if analysis else []),
    ]
    analysis_text = _analysis_text(analysis) if analysis else ""
    sections.append(
        section("analysis",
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
        said = [analysis.results["trend"]["reading"]["statement"], *figure["notes"]]
        figure_text += "\n\n" + bullets(said)
        if len(figure["points"]) > MAX_TABLE_ROWS:
            figure_text += f"\n\nFirst {MAX_TABLE_ROWS} of {len(figure['points'])} plotted points shown."
    else:
        figure_text = need("add a figure; no two-variable analysis is available")
    sections.append(section("visualization", figure_text, ["calculated"] if figure else []))

    discussion = []
    if interpretation:
        content, provenance = interpretation["content"], interpretation["provenance"]
        assessment = content["hypothesis_assessment"]
        if provenance["withheld"]:
            label = (
                f"AI-generated interpretation ({_model_label(provenance)})" if provenance["source"] == "live_llm"
                else "Saved interpretation of unknown origin"
            )
            description = (interpretation.get("screening") or {}).get("description")
            discussion += [
                f"*{label}.*",
                f"**Verdict: none (inconclusive).** {assessment['reasoning']}"
                + (f"\n\n{description}" if description else ""),
                safety.SAVED_AI_WITHHELD,
            ]
        else:
            discussion += [
                "*Offline fallback (rule-based summary, not written by a language model). Review and rewrite in "
                "your own words.*",
                content["possible_interpretation"],
                f"**Hypothesis assessment:** {INCONCLUSIVE}. {assessment['reasoning']}",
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
        limitations += [f"(Planning) {item}" for item in plan["known_limitations"]]
    limitations = list(dict.fromkeys(limitations))

    future = interpretation["content"]["follow_up_experiments"] if interpretation else []
    sections += [
        section("discussion", "\n\n".join(discussion),
                ["ai interpretation"] if interpretation else []),
        section("limitations",
                (bullets(limitations) + "\n\n" if limitations else "")
                + need("add limitations of your own setup and measurements"),
                ["calculated", "ai interpretation"] if limitations else []),
        section("conclusion",
                need("state your conclusion, limited to what the results show"), []),
        section("future_work",
                ("*LabMate does not suggest new experiments.*\n\n" + bullets(future) + "\n\n" if future else "")
                + need("describe what is still unanswered"),
                ["ai interpretation"] if future else []),
    ]

    return {
        "safety_version": REPORT_VERSION,
        # kept with the report, so that deleting or editing a worksheet later cannot drop what it said
        "safety_snapshot": _worksheet_safety(project),
        "title": project.title,
        "sections": sections,
        "figure": figure,
        "uses_sample_data": bool(dataset and dataset.is_sample),
        "dataset_filename": dataset.filename if dataset else None,
        "analysis_id": analysis.id if analysis else None,
        "generated_at": utcnow().isoformat(timespec="seconds") + "Z",
    }


def is_current(content: dict) -> bool:
    version = content.get("safety_version")
    return type(version) is int and version == REPORT_VERSION


def _worksheet_safety(project) -> list[dict]:
    """The safety information in every planning worksheet of a project, not only the latest."""
    entries = []
    for experiment in project.experiments:
        worksheet, preserved = experiment_service.present_experiment(experiment)
        entries.append({
            "topic": experiment.inputs.get("topic", ""),
            "safety_concerns": worksheet["safety_concerns"],
            "known_limitations": worksheet["known_limitations"],
            "read_by_author": bool(experiment_service.present_provenance(experiment.provenance)["read_by_author_at"]),
            **preserved,
        })
    return entries


_NOTE_LISTS = ("safety_concerns", "known_limitations", "saved_safety_notes", "saved_error_sources",
               "withheld_sections")


def _note(entry: dict) -> dict:
    """A stored safety entry, field by field."""
    return {"topic": str(entry.get("topic", "")), "read_by_author": entry.get("read_by_author") is True} | {
        key: [str(item) for item in entry.get(key) or []] for key in _NOTE_LISTS
    }


# ---------------------------------------------------------------- reports saved by earlier versions

# the only sections ever shown from an old report. All others could hold a verdict, a procedure, advice, a
# direction or rate claim, or summaries of values that were never checked for placeholders
_OLD_SHOWABLE = ("abstract", "introduction", "research_question", "hypothesis", "visualization")
_OLD_TYPED = ("abstract", "introduction", "research_question", "hypothesis")
_OLD_GENERATED = {"experiment plan", "ai interpretation"}


def _legacy_sections(sections) -> list[dict]:
    """Old saved text is shown only where an unedited section was built from project fields or plotted values.

    Whether a section is shown depends only on its stored key, edit flag and source labels, and it is shown or
    withheld as a whole: nothing is cut out of it and no marker in the text is ever used to keep part of it."""
    stored: dict[str, dict] = {}
    for item in sections if isinstance(sections, list) else []:
        if isinstance(item, dict) and item.get("key") in SECTION_TITLES:
            stored.setdefault(item["key"], item)
    shown = []
    for key, title in SECTION_TITLES.items():
        if key not in stored:
            continue
        item = stored[key]
        sources = item.get("sources")
        showable = (
            key in _OLD_SHOWABLE and item.get("edited") is False and isinstance(item.get("content"), str)
            and isinstance(sources, list) and not _OLD_GENERATED & {str(s) for s in sources}
        )
        content = safety.WITHHELD_SECTION
        if showable:
            content = item["content"]
            if key in _OLD_TYPED:
                content = claim_filter.withhold_verdicts(content)
            content = report_integrity.escape_markup(content)
        origin = "withheld" if not showable else "author" if key in _OLD_TYPED else "assembled"
        shown.append({"key": key, "title": title, "content": content, "sources": [], "needs_input": False,
                      "edited": False, "origin": origin, "withheld": not showable})
    return shown


def _current_sections(sections: list[dict]) -> list[dict]:
    shown = []
    for item in sections:
        key, content = item["key"], item["content"]
        typed = key in ("introduction", "research_question", "hypothesis") and not content.startswith(MARK)
        author = item["edited"] or typed
        allowed = SUBHEADINGS if not author and key in ("results", "analysis") else ()
        shown.append({
            "key": key, "title": SECTION_TITLES[key],
            "content": report_integrity.escape_markup(content, allowed), "sources": item["sources"],
            "needs_input": item["needs_input"], "edited": item["edited"],
            "origin": "author" if author else "assembled", "withheld": False,
        })
    return shown


def present_report(content: dict, project) -> dict:
    """THE presentation policy: the only form in which a report is read, exported, printed or quoted.

    Built field by field, so nothing else stored comes through. The stored report is not changed. The safety
    block is worked out here every time, so no edit to a report or worksheet can remove it.
    """
    current = is_current(content)
    snapshot = content.get("safety_snapshot")
    entries = [_note(e) for e in snapshot if isinstance(e, dict)] if isinstance(snapshot, list) else []
    if not current:
        entries = claim_filter.withhold_verdicts(entries)
    entries += [entry for entry in _worksheet_safety(project) if entry not in entries]
    title = content.get("title")
    if not current:  # the stored title, figure and filename of an old report could say anything
        title = safety.LEGACY_TITLE
    elif report_integrity.imitates_approval(title):
        title = safety.TITLE_WITHHELD
    generated = str(content.get("generated_at", ""))
    return {
        "title": report_integrity.no_html(report_integrity.one_line(title)),
        "sections": _current_sections(content["sections"]) if current else _legacy_sections(content.get("sections")),
        "figure": content.get("figure") if current else None,
        "uses_sample_data": content.get("uses_sample_data") is True,
        "dataset_filename": content.get("dataset_filename") if current else None,
        "analysis_id": content.get("analysis_id") if current else None,
        "generated_at": generated if re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z?", generated) else "",
        "legacy": not current,
        "safety": {
            "notices": list(safety.NOTICES),
            "emergency": safety.EMERGENCY,
            "qualified_adult_review": False,
            "review_status": safety.NO_REVIEW,
            "required_review_questions": list(safety.REVIEW_QUESTIONS),
            "worksheets": entries,
            "warning": None if current else safety.OLD_REPORT,
            "concerns_caveat": safety.CONCERNS_CAVEAT if entries else safety.NOTHING_RECORDED,
        },
    }


# ---------------------------------------------------------------- Markdown

def _typed(value) -> str:
    return report_integrity.no_html(report_integrity.one_line(value))


def _safety_markdown(block: dict) -> list[str]:
    """Two parts that are never mixed: LabMate's fixed statements, then what the author typed."""
    out = [f"## {safety.SAFETY_HEADING}", ""]
    if block["warning"]:
        out += [f"**{block['warning']}**", ""]
    out += [*(f"- **{line}**" for line in block["notices"]), f"- **{block['emergency']}**", "",
            f"**{block['review_status']}**", "", "Questions that a qualified adult must consider:", "",
            bullets(block["required_review_questions"]), "", block["concerns_caveat"], "",
            f"## {safety.AUTHOR_NOTES_HEADING}", "", f"*{safety.AUTHOR_LABEL}*", ""]
    if not block["worksheets"]:
        out += ["No worksheet notes are recorded.", ""]

    def listed(label: str, items: list[str]) -> list[str]:
        return [f"> - {label}:", *(f">   - Entry: {_typed(item)}" for item in items)] if items else []

    for entry in block["worksheets"]:
        out += [f"> Worksheet: {_typed(entry['topic'])}", ">"]
        out += listed("Safety concerns recorded", entry["safety_concerns"])
        out += listed("Known limitations recorded", entry["known_limitations"])
        out += listed("Safety notes saved with an earlier plan", entry["saved_safety_notes"])
        out += listed("Error sources saved with an earlier plan", entry["saved_error_sources"])
        if entry["withheld_sections"]:
            out += [f"> - Withheld from an earlier plan: {_typed(', '.join(entry['withheld_sections']))}."]
        if entry["read_by_author"]:
            out += [f"> - {safety.READ_ONLY}"]
        out += [""]
    return out


def to_markdown(content: dict) -> str:
    """`content` must come from present_report, which applies the presentation policy."""
    out = [f"# {content['title']}", ""]
    if not content["legacy"] and content["title"] != safety.TITLE_WITHHELD:
        out += [f"*{safety.TITLE_LABEL}*", ""]
    out += _safety_markdown(content["safety"])
    if content.get("uses_sample_data"):
        out += ["> **Notice:** this report uses SIMULATED sample data, not real experimental observations.", ""]
    for item in content["sections"]:
        out += [f"## {item['title']}", ""]
        if item["origin"] == "author":
            out += [f"*{safety.AUTHOR_LABEL}*", "", *report_integrity.quoted(item["content"]), ""]
        elif item["origin"] == "assembled":
            out += [f"*{safety.ASSEMBLED_LABEL}*", "", item["content"], ""]
        else:
            out += [item["content"], ""]
    out += ["---", f"*Assembled with LabMate on {content['generated_at'][:10]}. {safety.FOOTER}*", ""]
    return "\n".join(out)
