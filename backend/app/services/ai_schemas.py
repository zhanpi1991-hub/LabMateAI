"""Structured output contracts. Every AI response must validate against these before display."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Text = Annotated[str, Field(min_length=1, max_length=6000)]
Items = Annotated[list[Text], Field(min_length=1, max_length=25)]
OptionalItems = Annotated[list[Text], Field(max_length=25)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PlanningWorksheet(_Strict):
    """The only plan LabMate stores or accepts. It has no place for method steps or equipment use, and unknown
    fields are refused. No model is ever asked to fill it in."""

    research_question: Text
    hypothesis: Text
    independent_variables: Items
    dependent_variables: Items
    data_to_collect: Items
    known_limitations: Items
    safety_concerns: Items
    review_questions: Items


class HypothesisAssessment(_Strict):
    verdict: Literal["supports", "contradicts", "inconclusive"]
    reasoning: Text


class Interpretation(_Strict):
    summary: Text
    observations: Items
    possible_interpretation: Text
    variable_relationships: Items
    hypothesis_assessment: HypothesisAssessment
    alternative_explanations: Items
    potential_experimental_errors: Items
    limitations: Items
    follow_up_experiments: Items
    uncertainty: Text
    # what the fitted models and residual patterns might mean (older saved results have none)
    model_and_residual_notes: OptionalItems = []


Questions = Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], Field(max_length=3)]


class AssistantReply(_Strict):
    answer: Text
    follow_up_questions: Questions = []


class ActionResult(_Strict):
    """A contextual explanation or set of suggestions."""

    summary: Text
    points: Annotated[list[Text], Field(min_length=1, max_length=12)]
    caveats: Annotated[list[Text], Field(max_length=8)] = []
    follow_up_questions: Questions = []


class SectionDraft(_Strict):
    text: Text
    caveats: Annotated[list[Text], Field(max_length=8)] = []
