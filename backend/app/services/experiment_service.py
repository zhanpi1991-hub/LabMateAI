"""Experiment designer: live AI proposal, or an offline template built only from user input."""

import re

from . import integrity
from .ai_schemas import ExperimentPlan
from .ai_service import BASE_RULES, AIService, data_block

NEEDS = "[Requires user input]"  # same marker the report checks for

SYSTEM = BASE_RULES + """

Task: propose an experiment design from the user's brief.
- This is a PROPOSAL, not a validated protocol. Where a step follows a widely established method, say so;
  otherwise describe it as a suggested approach.
- Use the listed equipment and respect the constraints. Flag anything extra that would be needed.
- methodology: ordered, concrete steps.
- safety_considerations: specific hazards; recommend supervision and institutional rules where appropriate.
- Refuse unsafe procedures by explaining the hazard in safety_considerations and proposing a safe alternative."""


def _split(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,;\n]+", text) if p.strip()][:20]


def offline_plan(inputs: dict) -> ExperimentPlan:
    question = inputs["research_question"]
    expected = inputs.get("expected_outcome", "")
    constraints = inputs.get("constraints", "")
    equipment = _split(inputs.get("equipment", ""))
    return ExperimentPlan(
        research_objective=f"Investigate the topic “{inputs['topic']}” by collecting data that addresses the research question.",
        research_question=question,
        hypothesis=f"Draft from your expected outcome: {expected}. Rewrite as: “If [change], then [measurable effect], because [reason].”"
        if expected
        else f"{NEEDS}: state a testable prediction (If … then … because …).",
        independent_variables=[f"{NEEDS}: the one factor you will deliberately change or track (with units)."],
        dependent_variables=[f"{NEEDS}: the quantity you will measure in response (with units and instrument)."],
        controlled_variables=[f"{NEEDS}: conditions to keep the same across trials (e.g. setup, quantities, environment)."],
        materials_and_equipment=equipment or [f"{NEEDS}: list the instruments and materials."],
        methodology=[
            "Define each variable with units and the instrument used to measure it.",
            "Check or calibrate instruments and record their resolution.",
            "Run a short pilot trial to find a sensible range and sampling interval.",
            "Randomise or counterbalance the order of conditions where this applies.",
            "Repeat each condition at least three times, keeping controlled variables constant.",
            "Record raw readings immediately, including anything unusual.",
        ]
        + ([f"Check every step against your constraints: {constraints}"] if constraints else []),
        data_collection_plan=[
            "Record a CSV with one row per measurement and one named column per variable, including units (e.g. time_seconds).",
            "Include a trial or replicate column so repeated runs can be compared.",
            "Leave missing readings blank; never fill them with guessed values.",
        ],
        potential_error_sources=[
            "Instrument resolution and calibration offset (systematic error).",
            "Reaction time and reading variation (random error).",
            "Uncontrolled environmental changes during the run.",
        ],
        safety_considerations=[
            f"{NEEDS}: identify hazards specific to your materials (heat, chemicals, electricity, biological material, sharp objects).",
            "Follow your institution's safety rules and get qualified supervision where required before starting.",
        ],
        limitations=[
            "This is a generic offline template, not a topic-specific or scientifically validated protocol.",
            "It has not been checked against published methods.",
        ],
    )


def design_experiment(ai: AIService, inputs: dict) -> tuple[dict, dict]:
    content, provenance = ai.generate(
        schema=ExperimentPlan,
        system=SYSTEM,
        messages=[{"role": "user", "content": "Design an experiment for this brief.\n" + data_block(inputs)}],
        fallback=lambda: offline_plan(inputs),
    )
    if provenance["source"] == "live_llm":
        # numbers in a design (durations, quantities) are proposals, so no numeric grounding check
        provenance["warnings"] = integrity.screen(content)
    return content, provenance
