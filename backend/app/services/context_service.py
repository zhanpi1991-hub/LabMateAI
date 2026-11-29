"""The compact, summary-only project context shared by the AI features.

Dataset rows are never included. Long text and long lists are truncated, and the whole payload
is capped, so a large project cannot produce an unbounded (and costly) AI request.
"""

import json

from . import analysis_reading, privacy
from .analysis_service import METHODS, SMALL_SAMPLE
from .experiment_service import present_experiment
from .interpretation_service import is_stale, presented
from .model_service import summary_for_ai
from .report_service import present_report

MAX_CONTEXT_CHARS = 24_000
# (longest string, most list items, most dictionary keys); tried in order until the payload fits
_LEVELS = [(2000, 40, 60), (700, 20, 30), (300, 10, 16), (120, 5, 10)]


def _shrink(value, text: int, items: int, keys: int):
    if isinstance(value, str):
        return value if len(value) <= text else value[:text] + "…[truncated]"
    if isinstance(value, list):
        kept = [_shrink(v, text, items, keys) for v in value[:items]]
        return kept + [f"[{len(value) - items} more item(s) omitted]"] if len(value) > items else kept
    if isinstance(value, dict):
        entries = list(value.items())
        kept = {str(k)[:200]: _shrink(v, text, items, keys) for k, v in entries[:keys]}
        if len(entries) > keys:
            kept["[omitted]"] = f"{len(entries) - keys} more field(s)"
        return kept
    return value


def compact(context: dict, limit: int = MAX_CONTEXT_CHARS) -> dict:
    for level in _LEVELS:
        reduced = _shrink(context, *level)
        if len(json.dumps(reduced, default=str)) <= limit:
            return reduced
    return {
        "note": "The project summary was too large and was reduced to its basic fields.",
        "project": _shrink(context.get("project", {}), 300, 5, 10),
    }


def outbound_analysis(analysis):
    """The only form of an analysis that live AI payloads may be built from."""
    return privacy.analysis_view(analysis, small_sample=SMALL_SAMPLE, methods=METHODS)


def analysis_summary(analysis) -> dict:
    results = analysis_reading.present_results(analysis.results)
    return {
        "dataset": analysis.dataset.filename,
        "is_simulated_sample_data": analysis.dataset.is_sample,
        "row_count": results["row_count"],
        "column_descriptions": {c["name"]: c.get("description", "") for c in analysis.dataset.meta["columns"]},
        "statistics": analysis.statistics,
        "linear_trend": results["trend"],
        "model_results": summary_for_ai(results.get("models")),
        "correlation": results["correlation"],
        "data_quality_issues": results["quality"]["issues"],
        "possible_placeholders": results.get("placeholder_flags", []),
    }


def _current_interpretation(analysis) -> dict | None:
    saved = presented(analysis)
    if not saved or saved["provenance"]["withheld"] or is_stale(analysis):
        return None
    content = saved["content"]
    return {
        "written_by": "a language model" if saved["provenance"]["source"] == "live_llm" else "offline rules",
        "summary": content["summary"],
        "hypothesis_assessment": content["hypothesis_assessment"],
    }


# Prose sections only: the results, analysis and figure sections hold tables, including plotted data rows.
_REPORT_SECTIONS = ("abstract", "introduction", "discussion", "limitations", "conclusion", "future_work")


def _report_excerpts(project) -> dict | None:
    if not project.reports:
        return None
    content = present_report(project.reports[-1].content, project)
    return {
        "title": content["title"],
        "warning": content["safety"]["warning"],
        "status": "Not checked or approved by LabMate.",
        "sections": {
            s["key"]: {"excerpt": s["content"][:600], "edited_by_author": s["edited"], "needs_input": s["needs_input"],
                       "origin": s["origin"]}
            for s in content["sections"]
            if s["key"] in _REPORT_SECTIONS
        },
    }


def project_context(project, analysis, *, outbound: bool = False) -> dict:
    """`analysis` is the project's latest analysis, or None.

    With outbound=True (live AI) filenames and unshared columns are left out, and so are saved
    interpretations and report drafts, because their text can mention anything in the dataset.
    """
    summary = None
    if analysis and outbound:
        summary = analysis_summary(outbound_analysis(analysis))
    elif analysis:
        summary = analysis_summary(analysis)
        summary["current_interpretation"] = _current_interpretation(analysis)
    datasets = project.datasets[-5:]
    if outbound:
        datasets = [privacy.dataset_view(d, f"Dataset {number}") for number, d in enumerate(datasets, 1)]
    return {
        "project": {
            key: getattr(project, key)
            for key in ("title", "research_question", "field", "description", "hypothesis", "status")
        },
        "datasets": [
            {
                "filename": d.filename,
                "rows": d.meta["row_count"],
                "is_simulated_sample_data": d.is_sample,
                "columns": [
                    {"name": c["name"], "type": c["type"], "description": c.get("description", "")}
                    | ({"unit": c["unit"]} if c.get("unit") else {})
                    for c in d.meta["columns"]
                ],
            }
            for d in datasets
        ],
        "latest_experiment_plan": present_experiment(project.experiments[-1])[0] if project.experiments else None,
        "latest_analysis": summary,
        "latest_report_draft": None if outbound else _report_excerpts(project),
    }


def suggested_questions(context: dict) -> list[str]:
    """Starting questions that fit what the project actually contains. No AI involved."""
    project = context["project"]
    analysis = context.get("latest_analysis")
    questions: list[str] = []
    if analysis:
        models = analysis.get("model_results")
        if models and models.get("linear"):
            questions += [
                "What do the residual plots suggest about my models?",
                "How do the linear and exponential models differ for my data?",
            ]
        questions += ["What does my data show so far?", "What limits what I can conclude from my results?"]
    elif context["datasets"]:
        questions += ["What should I check in my data before analysing it?", "Which analysis fits my research question?"]
    elif context["latest_experiment_plan"]:
        questions += ["What should I ask a qualified adult to review?", "How should I label units in my data?"]
    else:
        if not project["hypothesis"]:
            questions.append("How do I turn my question into a testable hypothesis?")
        questions += ["What is the difference between independent and dependent variables?",
                      "What should I ask a qualified adult to review?"]
    return questions[:4]
