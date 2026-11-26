"""Experiment designer, interpreter, assistant and report endpoints."""

import re

from fastapi import APIRouter, Depends, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import get_db
from ..errors import AppError, NotFound
from ..models import Experiment, ResearchReport, utcnow
from ..schemas import (
    ActionRequest, AnalysisOut, AssistantRequest, ExperimentOut, ExperimentRequest, ExperimentUpdate,
    InterpretRequest, ReportOut, ReportUpdate,
)
from ..services import (
    ai_actions_service, analysis_service, assistant_service, context_service, dataset_service,
    report_service,
)
from ..services.visualization_service import build_chart
from ..services.ai_schemas import ExperimentPlan
from ..services.ai_service import AIService
from ..services.experiment_service import design_experiment
from ..services.interpretation_service import basis_of, build_context, interpret, usable_pairs
from .common import (
    get_ai, get_analysis, get_dataset, get_experiment, get_project, get_report, get_settings,
    latest_analysis, log_activity,
)
from .datasets import analysis_out

router = APIRouter(prefix="/api")


def experiment_out(e: Experiment) -> ExperimentOut:
    return ExperimentOut(
        id=e.id, project_id=e.project_id, inputs=e.inputs, plan=e.plan, provenance=e.provenance,
        created_at=e.created_at, updated_at=e.updated_at,
    )


def report_out(r: ResearchReport) -> ReportOut:
    return ReportOut(
        id=r.id, project_id=r.project_id, content=r.content,
        created_at=r.created_at, updated_at=r.updated_at,
    )


# --- experiment designer ---------------------------------------------------

@router.get("/projects/{project_id}/experiments", response_model=list[ExperimentOut], tags=["experiments"])
def list_experiments(project_id: int, db: Session = Depends(get_db)):
    return [experiment_out(e) for e in reversed(get_project(db, project_id).experiments)]


@router.post(
    "/projects/{project_id}/experiments", response_model=ExperimentOut, status_code=201, tags=["experiments"]
)
def generate_experiment(
    project_id: int, body: ExperimentRequest, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)
):
    project = get_project(db, project_id)
    inputs = body.model_dump()
    plan, provenance = design_experiment(ai, inputs)
    experiment = Experiment(project_id=project.id, inputs=inputs, plan=plan, provenance=provenance)
    db.add(experiment)
    log_activity(db, project, "experiment", f"Drafted an experiment plan for “{body.topic}”")
    db.commit()
    return experiment_out(experiment)


@router.put("/experiments/{experiment_id}", response_model=ExperimentOut, tags=["experiments"])
def update_experiment(experiment_id: int, body: ExperimentUpdate, db: Session = Depends(get_db)):
    experiment = get_experiment(db, experiment_id)
    try:
        plan = ExperimentPlan.model_validate(body.plan)
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]).replace("_", " ") for e in exc.errors() if e["loc"]})
        raise AppError(
            f"Each section needs at least one entry. Check: {', '.join(fields)}.", status=422, code="invalid_plan"
        )
    experiment.plan = plan.model_dump()
    # a changed plan needs reviewing again
    experiment.provenance = experiment.provenance | {"edited": True, "reviewed_at": None}
    log_activity(db, experiment.project, "experiment", "Edited an experiment plan")
    db.commit()
    return experiment_out(experiment)


@router.post("/experiments/{experiment_id}/review", response_model=ExperimentOut, tags=["experiments"])
def review_experiment(experiment_id: int, db: Session = Depends(get_db)):
    """The author records that they have read the plan. This is not scientific validation."""
    experiment = get_experiment(db, experiment_id)
    experiment.provenance = experiment.provenance | {"reviewed_at": utcnow().isoformat(timespec="seconds") + "Z"}
    log_activity(db, experiment.project, "experiment", "Marked an experiment plan as reviewed")
    db.commit()
    return experiment_out(experiment)


@router.delete("/experiments/{experiment_id}", status_code=204, tags=["experiments"])
def delete_experiment(experiment_id: int, db: Session = Depends(get_db)):
    db.delete(get_experiment(db, experiment_id))
    db.commit()
    return Response(status_code=204)


# --- interpreter -----------------------------------------------------------

@router.post("/analyses/{analysis_id}/interpret", response_model=AnalysisOut, tags=["ai"])
def interpret_analysis(
    analysis_id: int, body: InterpretRequest, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)
):
    analysis = get_analysis(db, analysis_id)
    dataset = analysis.dataset
    context = build_context(
        dataset.project, dataset, analysis.statistics, analysis.results, body.chart_context
    )
    basis = basis_of(dataset.project, dataset, analysis.results)
    content, provenance = interpret(ai, context, usable_pairs(analysis.statistics, analysis.results))
    analysis.interpretation = {"content": content, "provenance": provenance, "basis": basis}
    log_activity(db, dataset.project, "interpretation", f"Interpreted results for {dataset.filename}")
    db.commit()
    return analysis_out(analysis)


# --- assistant and contextual actions ---------------------------------------

@router.get("/projects/{project_id}/assistant/context", tags=["ai"])
def assistant_context(project_id: int, db: Session = Depends(get_db)):
    """Shows exactly what the assistant would receive. No AI request is made."""
    project = get_project(db, project_id)
    context = context_service.project_context(project, latest_analysis(db, project.id))
    return {
        "context": context_service.compact(context),
        "suggested_questions": context_service.suggested_questions(context),
        "max_characters": context_service.MAX_CONTEXT_CHARS,
    }


@router.post("/projects/{project_id}/assistant", tags=["ai"])
def assistant(
    project_id: int, body: AssistantRequest, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)
):
    project = get_project(db, project_id)
    context = context_service.project_context(project, latest_analysis(db, project.id))
    content, provenance = assistant_service.ask(
        ai, context, body.message, [m.model_dump() for m in body.history]
    )
    return {
        "answer": content["answer"],
        "follow_up_questions": content["follow_up_questions"],
        "provenance": provenance,
    }


def _owned(record, owner_id: int, project_id: int, label: str):
    if owner_id != project_id:
        raise NotFound(label)
    return record


def _required(value, name: str):
    if value is None:
        raise AppError(f"This action needs '{name}'.", status=422, code="invalid_action")
    return value


@router.post("/projects/{project_id}/ai/actions", tags=["ai"])
def ai_action(
    project_id: int,
    body: ActionRequest,
    db: Session = Depends(get_db),
    ai: AIService = Depends(get_ai),
    settings: Settings = Depends(get_settings),
):
    """Runs one user-requested action. Nothing is saved or changed."""
    project = get_project(db, project_id)
    context: dict = {
        "project": {
            key: getattr(project, key)
            for key in ("title", "research_question", "field", "description", "hypothesis")
        }
    }

    analysis = None
    if body.analysis_id is not None:
        analysis = get_analysis(db, body.analysis_id)
        _owned(analysis, analysis.dataset.project_id, project.id, "Analysis")
    elif body.action in ("draft_section", "error_sources"):
        analysis = latest_analysis(db, project.id)
    if analysis:
        context["analysis"] = context_service.analysis_summary(analysis)

    experiment = None
    if body.experiment_id is not None:
        experiment = get_experiment(db, body.experiment_id)
        _owned(experiment, experiment.project_id, project.id, "Experiment")
    elif body.action in ("draft_section", "error_sources") and project.experiments:
        experiment = project.experiments[-1]
    if experiment:
        context["experiment_plan"] = experiment.plan

    if body.action == "explain_models":
        _required(analysis, "analysis_id")
    elif body.action == "improve_experiment":
        _required(experiment, "experiment_id")
    elif body.action == "draft_section":
        context["section"] = _required(body.section, "section")
    elif body.action == "explain_chart":
        chart = _required(body.chart, "chart")
        dataset = get_dataset(db, chart.dataset_id)
        _owned(dataset, dataset.project_id, project.id, "Dataset")
        parsed = dataset_service.load_dataset(settings, dataset)
        built = build_chart(parsed.frame, dataset.meta["columns"], chart.type, chart.x, chart.y)
        numeric = {c["name"] for c in dataset.meta["columns"] if c["type"] == "numeric"}
        used = [name for name in (built["x"], built["y"]) if name in numeric]
        context["chart"] = {
            "type": built["type"],
            "x_axis": built["x_label"],
            "y_axis": built["y_label"],
            "point_count": len(built["points"]),
            "notes": built["notes"],
            "is_simulated_sample_data": dataset.is_sample,
            "column_descriptions": {
                c["name"]: c.get("description", "") for c in dataset.meta["columns"] if c["name"] in used
            },
            "statistics": {name: analysis_service.describe_column(parsed.frame[name]) for name in used},
            "linear_trend": None,
        }
        if chart.type in ("line", "scatter"):
            trend = analysis_service.linear_trend(parsed.frame, built["x"], built["y"])
            context["chart"]["linear_trend"] = trend if trend.get("available") else None
        context.pop("analysis", None)

    content, provenance = ai_actions_service.run_action(ai, body.action, context)
    return {"action": body.action, "content": content, "provenance": provenance}


# --- reports ---------------------------------------------------------------

@router.get("/projects/{project_id}/reports", response_model=list[ReportOut], tags=["reports"])
def list_reports(project_id: int, db: Session = Depends(get_db)):
    return [report_out(r) for r in reversed(get_project(db, project_id).reports)]


@router.post("/projects/{project_id}/reports", response_model=ReportOut, status_code=201, tags=["reports"])
def generate_report(
    project_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    project = get_project(db, project_id)
    experiment = project.experiments[-1] if project.experiments else None
    analysis = latest_analysis(db, project.id)
    dataset = analysis.dataset if analysis else None
    frame = dataset_service.load_dataset(settings, dataset).frame if dataset else None
    content = report_service.build_report(project, experiment, dataset, analysis, frame)
    report = ResearchReport(project_id=project.id, content=content)
    db.add(report)
    if analysis and project.status == "analyzing":
        project.status = "reporting"
    log_activity(db, project, "report", "Generated a research report draft")
    db.commit()
    return report_out(report)


@router.put("/reports/{report_id}", response_model=ReportOut, tags=["reports"])
def update_report(report_id: int, body: ReportUpdate, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    previous = {s["key"]: s for s in report.content["sections"]}
    sections = []
    for item in body.sections:
        data = item.model_dump()
        old = previous.get(item.key)
        if old is None:
            raise AppError(f"Unknown report section '{item.key}'.", status=422, code="invalid_report")
        data["needs_input"] = report_service.MARK in item.content
        data["edited"] = old["edited"] or old["content"] != item.content.strip()
        data["content"] = item.content.strip()
        data["sources"] = old["sources"]
        sections.append(data)
    if sorted(s["key"] for s in sections) != sorted(previous):
        raise AppError("Each report section must be included exactly once.", status=422, code="invalid_report")
    report.content = report.content | {"title": body.title, "sections": sections}
    log_activity(db, report.project, "report", "Edited a research report")
    db.commit()
    return report_out(report)


@router.delete("/reports/{report_id}", status_code=204, tags=["reports"])
def delete_report(report_id: int, db: Session = Depends(get_db)):
    db.delete(get_report(db, report_id))
    db.commit()
    return Response(status_code=204)


@router.get("/reports/{report_id}/export.md", tags=["reports"])
def export_markdown(report_id: int, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    slug = re.sub(r"[^a-z0-9]+", "-", report.content["title"].lower()).strip("-")[:60] or "report"
    return Response(
        report_service.to_markdown(report.content),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.md"'},
    )
