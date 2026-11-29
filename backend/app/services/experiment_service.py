"""Planning worksheet. LabMate generates no practical procedure (C6 Stage 0).

No function here takes an AI service, so nothing a provider does (an answer, a refusal, an error or a
timeout) can turn the designer into a source of instructions. Every saved plan is read through
`present`, so a plan stored by an earlier version cannot show its procedure again.
"""

from . import claim_filter, safety
from .ai_schemas import PlanningWorksheet
from .ai_service import AIService

NEEDS = "[Requires user input]"  # same marker the report checks for
FORMAT = 1
# the only parts of a brief that are kept. Equipment and constraints are not asked for: they only served procedures
BRIEF_KEYS = ("topic", "research_question", "field", "expected_outcome")
# sections of an earlier plan that are never shown again
_WITHHELD = {
    "research_objective": "Research objective",
    "controlled_variables": "Controlled variables",
    "materials_and_equipment": "Materials and equipment",
    "methodology": "Experimental methodology",
    "data_collection_plan": "Data collection plan",
}


def build_worksheet(inputs: dict) -> dict:
    expected = inputs.get("expected_outcome", "")
    return PlanningWorksheet(
        research_question=inputs["research_question"],
        hypothesis=f"Draft from your expected outcome: {expected}" if expected
        else f"{NEEDS}: state a testable prediction.",
        independent_variables=[f"{NEEDS}: name the factor your question is about, with its unit."],
        dependent_variables=[f"{NEEDS}: name the quantity your question asks about, with its unit."],
        data_to_collect=[f"{NEEDS}: list the quantities and units you intend to record, to be agreed with a "
                         "qualified adult."],
        known_limitations=[f"{NEEDS}: what will this study be unable to show?"],
        safety_concerns=[f"{NEEDS}: write down every concern you want a qualified adult to consider. LabMate does "
                         "not identify hazards."],
        review_questions=[f"{NEEDS}: add your own questions for your teacher or another qualified adult."],
    ).model_dump()


def design_experiment(inputs: dict) -> tuple[dict, dict]:
    """Returns (stored plan, provenance). Nothing is sent anywhere."""
    brief = {key: inputs.get(key, "") for key in BRIEF_KEYS}
    return stored(build_worksheet(brief)), AIService.offline_provenance(safety.WORKSHEET_NOTICE)


def stored(worksheet: dict, previous: dict | None = None) -> dict:
    """What is saved. An earlier version's plan is kept untouched beside the worksheet, never served."""
    kept = {"format": FORMAT, **worksheet}
    if previous is not None:
        original = previous.get("legacy_plan") if previous.get("format") == FORMAT else previous
        if original:
            kept["legacy_plan"] = original
    return kept


def _lines(value) -> list[str]:
    items = value if isinstance(value, list) else [value]
    return [str(item) for item in items if item]


def present(plan: dict) -> tuple[dict, dict]:
    """(worksheet to show, what was preserved from an earlier plan). Only listed fields ever come through."""
    current = plan.get("format") == FORMAT
    original = plan.get("legacy_plan") if current else plan
    original = original or {}
    preserved = {
        "saved_safety_notes": _lines(original.get("safety_considerations")),
        "saved_error_sources": _lines(original.get("potential_error_sources")),
        "withheld_sections": [label for key, label in _WITHHELD.items() if original.get(key)],
    }
    if current:
        return {key: plan[key] for key in PlanningWorksheet.model_fields}, preserved
    missing = [f"{NEEDS}."]
    worksheet = {
        "research_question": str(plan.get("research_question") or missing[0]),
        "hypothesis": str(plan.get("hypothesis") or missing[0]),
        "independent_variables": _lines(plan.get("independent_variables")) or missing,
        "dependent_variables": _lines(plan.get("dependent_variables")) or missing,
        "data_to_collect": [f"{NEEDS}: list the quantities and units you intend to record."],
        "known_limitations": _lines(plan.get("limitations")) or missing,
        "safety_concerns": _lines(plan.get("safety_considerations")) or missing,
        "review_questions": [f"{NEEDS}: add your own questions for your teacher or another qualified adult."],
    }
    return worksheet, preserved


def present_experiment(experiment) -> tuple[dict, dict]:
    """present() for a stored record. Unless the record says the offline rules wrote it, a model may have, so
    sentences that declare a verdict are withheld from every field. That filter is a word list and can miss."""
    worksheet, preserved = present(experiment.plan)
    if (experiment.provenance or {}).get("source") != "local_fallback":
        worksheet = claim_filter.withhold_verdicts(worksheet)
        preserved = claim_filter.withhold_verdicts(preserved)
    return worksheet, preserved


def present_provenance(provenance: dict) -> dict:
    """An earlier "reviewed" mark was the author's own click, so it is shown only as a read mark. Saved warnings
    are dropped: they could quote sentences of a plan that is now withheld."""
    shown = {k: v for k, v in provenance.items() if k != "reviewed_at"} | {"warnings": []}
    shown.setdefault("read_by_author_at", provenance.get("reviewed_at"))
    return shown


def present_inputs(inputs: dict) -> dict:
    return {key: inputs.get(key, "") for key in BRIEF_KEYS}


def safety_of(experiment) -> dict:
    """The safety information that accompanies a worksheet. There is no way to record an approval."""
    _, preserved = present_experiment(experiment)
    return {
        "notices": list(safety.NOTICES),
        "emergency": safety.EMERGENCY,
        "qualified_adult_review": False,
        "review_status": safety.NO_REVIEW,
        "required_review_questions": list(safety.REVIEW_QUESTIONS),
        **preserved,
    }
