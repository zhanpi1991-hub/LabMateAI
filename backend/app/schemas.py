"""API request/response models. AI output schemas live in services/ai_schemas.py."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Status = Literal["planning", "collecting", "analyzing", "reporting", "completed"]


class ProjectBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    research_question: str = Field(default="", max_length=2000)
    field: str = Field(default="", max_length=100)
    description: str = Field(default="", max_length=5000)
    hypothesis: str = Field(default="", max_length=2000)
    status: Status = "planning"


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=200)
    research_question: str | None = Field(default=None, max_length=2000)
    field: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    hypothesis: str | None = Field(default=None, max_length=2000)
    status: Status | None = None


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_sample: bool
    created_at: datetime
    updated_at: datetime
    dataset_count: int = 0
    analysis_count: int = 0
    experiment_count: int = 0
    report_count: int = 0
    interpretation_count: int = 0


class DatasetOut(BaseModel):
    id: int
    project_id: int
    filename: str
    is_sample: bool
    created_at: datetime
    meta: dict


class ColumnDescriptions(BaseModel):
    """Notes about columns. A column that is not mentioned keeps what it has."""

    descriptions: dict[str, str] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)  # "" clears a confirmed unit

    @field_validator("units")
    @classmethod
    def _unit_length(cls, value: dict[str, str]):
        if any(len(v.strip()) > 30 for v in value.values()):
            raise ValueError("Each unit must be 30 characters or fewer.")
        return value

    @field_validator("descriptions")
    @classmethod
    def _limit(cls, value: dict[str, str]):
        if any(len(v) > 500 for v in value.values()):
            raise ValueError("Each column description must be 500 characters or fewer.")
        return value


class AISharing(BaseModel):
    """The numeric columns the researcher allows a live AI provider to be told about."""

    model_config = ConfigDict(extra="forbid")

    columns: list[str] = Field(max_length=200)


class Expectation(BaseModel):
    """One testable prediction: measurement y increases or decreases as x increases."""

    model_config = ConfigDict(extra="forbid")

    x: str = Field(max_length=120)
    y: str = Field(max_length=120)
    direction: Literal["increase", "decrease"]


class AnalysisRequest(BaseModel):
    columns: list[str] | None = None  # numeric columns to include (default: all)
    x: str | None = None  # predictor for the trend fit
    y: str | None = None  # response for the trend fit
    # columns that look like identifiers but that the user says are measurements
    include_identifiers: list[str] = Field(default_factory=list, max_length=200)


class ModelSettings(BaseModel):
    """Options for the model, residual and rate comparison of one analysis."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    asymptote: Literal["estimated", "zero"] = "estimated"
    split: float | None = Field(default=None, allow_inf_nan=False)
    x_unit: str | None = Field(default=None, max_length=30)
    y_unit: str | None = Field(default=None, max_length=30)


class AnalysisOut(BaseModel):
    id: int
    dataset_id: int
    created_at: datetime
    statistics: dict
    results: dict
    interpretation: dict | None = None


class InterpretRequest(BaseModel):
    chart_context: str = Field(default="", max_length=500)


class ExperimentRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    topic: str = Field(min_length=3, max_length=300)
    research_question: str = Field(min_length=3, max_length=2000)
    field: str = Field(default="", max_length=100)
    expected_outcome: str = Field(default="", max_length=2000)


class ExperimentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # nothing else, such as an approval, can be sent along

    plan: dict


class ExperimentOut(BaseModel):
    id: int
    project_id: int
    inputs: dict
    plan: dict
    provenance: dict
    safety: dict
    created_at: datetime
    updated_at: datetime


class ReportSection(BaseModel):
    key: str = Field(max_length=60)
    title: str = Field(max_length=200)
    content: str = Field(max_length=40_000)
    sources: list[str] = []
    needs_input: bool = False
    edited: bool = False


class ReportUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    sections: list[ReportSection] = Field(max_length=30)


class ReportOut(BaseModel):
    id: int
    project_id: int
    content: dict
    created_at: datetime
    updated_at: datetime


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class ChartReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: int
    type: Literal["line", "scatter", "bar", "histogram"]
    x: str = Field(max_length=120)
    y: str | None = Field(default=None, max_length=120)


class ActionRequest(BaseModel):
    """The browser names an action and records; it cannot send prompt text or context."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["explain_chart", "explain_models", "error_sources", "improve_experiment", "draft_section"]
    analysis_id: int | None = None
    experiment_id: int | None = None
    section: Literal["abstract", "discussion", "limitations", "conclusion", "future_work"] | None = None
    chart: ChartReference | None = None


class AssistantRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
