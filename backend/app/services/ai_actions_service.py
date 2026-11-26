"""Contextual AI actions ("explain this chart", "draft a discussion", ...).

Context is built on the server from stored records; the browser only names the action and the
record. Results are suggestions: they are never written to data, calculations or reports here.
"""

from . import integrity
from .ai_schemas import ActionResult, SectionDraft
from .ai_service import BASE_RULES, AIService, data_block
from .context_service import compact

DRAFTABLE = {
    "abstract": "Abstract",
    "discussion": "Discussion",
    "limitations": "Limitations",
    "conclusion": "Conclusion",
    "future_work": "Future Research Directions",
}
MISSING = "[Requires user input"

TASKS = {
    "explain_chart": "Explain the described chart to the researcher: what its axes show, what can and cannot be read "
    "from it, and what to check. You are given a description and statistics, not the plotted points, so do not "
    "claim to see shapes the supplied values do not establish.",
    "explain_models": "Explain the difference between the linear and exponential models fitted to these rows, what "
    "each diagnostic means and what the residual pattern flags might indicate. Never call a model correct, true, "
    "best or superior in general.",
    "error_sources": "Identify possible sources of experimental error and limitations, separating what the data "
    "quality checks found from possibilities that cannot be detected from the file.",
    "improve_experiment": "Suggest concrete improvements to this experiment plan: controls, replication, "
    "measurement, confounders and safety. These are suggestions to evaluate, not validation of the plan.",
    "draft_section": "Draft the requested report section from the supplied project information only. Keep values "
    "and units exactly as supplied. Write '[Requires user input: what is needed]' wherever the information is "
    "missing. Do not add citations, procedures or results that were not supplied.",
}

# Numbers in advice about a future design are proposals, so they are not checked against the data.
_GROUNDED_ACTIONS = {"explain_chart", "explain_models", "error_sources", "draft_section"}


def _points(items: list[str], fallback: str) -> list[str]:
    items = [i for i in items if i][:11]
    return items or [fallback]


def _offline_chart(context: dict) -> ActionResult:
    chart = context["chart"]
    stats = chart["statistics"]
    names = {
        "line": "A line chart joins rows in order of X to show how Y changes along X.",
        "scatter": "A scatter plot shows each row as one point, to show how two variables vary together.",
        "bar": "A bar chart compares one value per category; where categories repeat, bars show the mean.",
        "histogram": "A histogram shows how many values fall in each equal-width bin.",
    }
    points = [names[chart["type"]]] + chart["notes"]
    for name, s in stats.items():
        points.append(f"{name}: n = {s['count']}, range {s['min']:.6g} to {s['max']:.6g}, median {s['median']:.6g}.")
    trend = chart.get("linear_trend")
    if trend:
        points.append(
            f"Calculated straight-line fit: slope {trend['slope']:.6g}, R² "
            f"{'not defined' if trend['r_squared'] is None else format(trend['r_squared'], '.4g')}."
        )
        points += trend["notes"][:3]
    return ActionResult(
        summary=f"This {chart['type']} chart uses {chart['point_count']} plotted values from the uploaded file.",
        points=_points(points, "No further description is available."),
        caveats=["A chart shows association or distribution; it does not establish causation."],
        follow_up_questions=["What would a residual plot add?"],
    )


def _offline_models(context: dict) -> ActionResult:
    models = (context.get("analysis") or {}).get("model_results")
    if not models or not models.get("linear"):
        return ActionResult(
            summary="No model comparison is available for this analysis.",
            points=["Open the Models tab and compare the models first."],
        )
    exponential = models["exponential"]
    points = [
        f"Linear: {models['linear']['equation']}. It assumes y changes by a constant amount per unit of x.",
    ]
    if exponential["available"]:
        points.append(
            f"Exponential decay: {exponential['equation']}. It assumes the distance to a level shrinks by a constant "
            "proportion per unit of x."
        )
        points += models["model_comparison"]["statements"][:-1]
    else:
        points.append(f"No exponential fit: {exponential['reason']}")
    for name, flags in models["residual_pattern_flags"].items():
        if isinstance(flags, list):
            points.append(f"{name.title()} residuals: " + (" ".join(flags) if flags else "no pattern was flagged."))
    return ActionResult(
        summary="Two candidate descriptions of the same rows.",
        points=_points(points, "No diagnostics are available."),
        caveats=[models["model_comparison"]["statements"][-1], "A high R² does not make a model correct."],
        follow_up_questions=["Why do residuals matter?"],
    )


def _offline_errors(context: dict) -> ActionResult:
    analysis = context.get("analysis")
    plan = context.get("experiment_plan")
    found = (analysis or {}).get("data_quality_issues", [])
    points = [f"Found in the file: {issue}" for issue in found[:5]]
    points += [f"From your plan: {item}" for item in (plan or {}).get("potential_error_sources", [])[:4]]
    points += [
        "Cannot be detected from the file: calibration offset and instrument resolution.",
        "Cannot be detected from the file: reaction or timing delay when readings are taken.",
        "Cannot be detected from the file: conditions that changed during the run.",
    ]
    return ActionResult(
        summary="Possible sources of error to check. Offline mode cannot judge which apply to your setup.",
        points=_points(points, "Review your instruments and procedure."),
        caveats=["A clean file does not show that measurements were accurate."],
        follow_up_questions=["What is the difference between systematic and random error?"],
    )


def _offline_improve(context: dict) -> ActionResult:
    plan = context.get("experiment_plan") or {}
    points = []
    for key, label in (
        ("independent_variables", "independent variable"), ("dependent_variables", "dependent variable"),
        ("controlled_variables", "controlled variables"), ("materials_and_equipment", "materials"),
        ("safety_considerations", "safety considerations"),
    ):
        if any(MISSING in item for item in plan.get(key, [])):
            points.append(f"Complete the {label}: the plan still has a placeholder.")
    points += [
        "Plan at least three independent repeats and record each run separately.",
        "Add a control or comparison condition that isolates the factor you are studying.",
        "Write down, before collecting data, what result would count against your hypothesis.",
        "Record instrument resolution and calibration checks.",
    ]
    return ActionResult(
        summary="General design checks. Offline mode does not understand your topic.",
        points=_points(points, "Review variables and replication."),
        caveats=["Following these checks does not make an experiment scientifically validated."],
        follow_up_questions=["How many repeats should I plan?"],
    )


def _offline_draft(context: dict) -> SectionDraft:
    key = context["section"]
    project, analysis = context["project"], context.get("analysis")
    need = lambda what: f"{MISSING}: {what}]"  # noqa: E731
    question = project["research_question"] or need("state the research question")
    facts = ""
    if analysis:
        trend = analysis.get("linear_trend")
        facts = f"{analysis['row_count']} rows from {analysis['dataset']} were analyzed"
        if analysis["is_simulated_sample_data"]:
            facts += " (SIMULATED sample data)"
        facts += "."
        if trend and trend.get("available"):
            facts += f" The fitted straight-line slope of {trend['y']} against {trend['x']} was {trend['slope']:.6g}."
    else:
        facts = need("upload data and run an analysis")

    drafts = {
        "abstract": f"This work addresses the question: {question} {facts} {need('summarize the main finding')}",
        "discussion": f"The research question was: {question} {facts} "
        f"{need('explain what these results mean and compare them with your hypothesis')} "
        "These calculations describe this dataset only and do not by themselves establish a cause.",
        "limitations": "No statistical significance tests were performed. "
        + " ".join((analysis or {}).get("data_quality_issues", [])[:6])
        + f" {need('describe the limitations of your setup, measurements and repeats')}",
        "conclusion": f"{facts} {need('state your own conclusion, limited to what the results show')}",
        "future_work": "Independent repeats would show how much the results vary between runs. "
        f"{need('propose the next experiment that would test your explanation')}",
    }
    return SectionDraft(
        text=drafts[key],
        caveats=["Offline template built from recorded values. It makes no interpretation."],
    )


_OFFLINE = {
    "explain_chart": _offline_chart,
    "explain_models": _offline_models,
    "error_sources": _offline_errors,
    "improve_experiment": _offline_improve,
    "draft_section": _offline_draft,
}


def run_action(ai: AIService, action: str, context: dict) -> tuple[dict, dict]:
    schema = SectionDraft if action == "draft_section" else ActionResult
    payload = compact(context)
    system = f"{BASE_RULES}\n\nTask: {TASKS[action]}\nBe concise and specific to the supplied project."
    content, provenance = ai.generate(
        schema=schema,
        system=system,
        messages=[{"role": "user", "content": "Perform the task on this project information.\n" + data_block(payload)}],
        fallback=lambda: _OFFLINE[action](context),
    )
    if provenance["source"] == "live_llm":
        provenance["warnings"] = integrity.screen(content, context if action in _GROUNDED_ACTIONS else None)
    return content, provenance
