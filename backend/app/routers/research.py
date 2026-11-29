"""Planning worksheet, interpreter, assistant and report endpoints."""

import json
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
    ai_actions_service, analysis_reading, analysis_service, assistant_service, context_service, dataset_service,
    experiment_service, privacy, report_integrity, report_service, safety, verdict_gate,
)
from ..services.visualization_service import build_chart
from ..services.ai_schemas import PlanningWorksheet
from ..services.ai_service import AIService
from ..services.interpretation_service import basis_of, build_context, interpret
from .common import (
    get_ai, get_analysis, get_dataset, get_experiment, get_project, get_report, get_settings,
    latest_analysis, log_activity,
)
from .datasets import analysis_out

router = APIRouter(prefix="/api")


def experiment_out(e: Experiment) -> ExperimentOut:
    """The only form in which a saved plan leaves the server."""
    return ExperimentOut(
        id=e.id, project_id=e.project_id, inputs=experiment_service.present_inputs(e.inputs),
        plan=experiment_service.present_experiment(e)[0],
        provenance=experiment_service.present_provenance(e.provenance),
        safety=experiment_service.safety_of(e), created_at=e.created_at, updated_at=e.updated_at,
    )


def _nothing_shared(what: str) -> AppError:
    return AppError(
        f"{what} Mark the measurement columns under Data, Live AI sharing. Nothing was sent.",
        status=422, code="nothing_shared",
    )


def report_out(r: ResearchReport) -> ReportOut:
    return ReportOut(
        id=r.id, project_id=r.project_id, content=report_service.present_report(r.content, r.project),
        created_at=r.created_at, updated_at=r.updated_at,
    )


# --- planning worksheet (formerly the experiment designer) ------------------

@router.get("/projects/{project_id}/experiments", response_model=list[ExperimentOut], tags=["experiments"])
def list_experiments(project_id: int, db: Session = Depends(get_db)):
    return [experiment_out(e) for e in reversed(get_project(db, project_id).experiments)]


@router.post(
    "/projects/{project_id}/experiments", response_model=ExperimentOut, status_code=201, tags=["experiments"]
)
def generate_experiment(project_id: int, body: ExperimentRequest, db: Session = Depends(get_db)):
    """A planning worksheet. This route has no AI service, so it cannot ask a model for a procedure."""
    project = get_project(db, project_id)
    inputs = body.model_dump()
    plan, provenance = experiment_service.design_experiment(inputs)
    experiment = Experiment(project_id=project.id, inputs=inputs, plan=plan, provenance=provenance)
    db.add(experiment)
    log_activity(db, project, "experiment", f"Started a planning worksheet for “{body.topic}”")
    db.commit()
    return experiment_out(experiment)


@router.put("/experiments/{experiment_id}", response_model=ExperimentOut, tags=["experiments"])
def update_experiment(experiment_id: int, body: ExperimentUpdate, db: Session = Depends(get_db)):
    experiment = get_experiment(db, experiment_id)
    try:
        worksheet = PlanningWorksheet.model_validate(body.plan)
    except ValidationError as exc:
        fields = sorted({str(e["loc"][0]).replace("_", " ") for e in exc.errors() if e["loc"]})
        raise AppError(
            "A planning worksheet has no other sections, and each of its sections needs an entry. "
            f"Check: {', '.join(fields)}.", status=422, code="invalid_plan"
        )
    experiment.plan = experiment_service.stored(worksheet.model_dump(), previous=experiment.plan)
    # a changed worksheet has not been read in its new form. An older stored value is kept, never served
    experiment.provenance = experiment.provenance | {"edited": True, "read_by_author_at": None}
    log_activity(db, experiment.project, "experiment", "Edited a planning worksheet")
    db.commit()
    return experiment_out(experiment)


@router.post("/experiments/{experiment_id}/mark-read", response_model=ExperimentOut, tags=["experiments"])
def mark_experiment_read(experiment_id: int, db: Session = Depends(get_db)):
    """The author records that they have read the worksheet. It is not a review, and nothing records one."""
    experiment = get_experiment(db, experiment_id)
    experiment.provenance = experiment.provenance | {"read_by_author_at": utcnow().isoformat(timespec="seconds") + "Z"}
    log_activity(db, experiment.project, "experiment", "The author marked a planning worksheet as read")
    db.commit()
    return experiment_out(experiment)


@router.delete("/experiments/{experiment_id}", status_code=204, tags=["experiments"])
def delete_experiment(experiment_id: int, db: Session = Depends(get_db)):
    db.delete(get_experiment(db, experiment_id))
    db.commit()
    return Response(status_code=204)


# --- interpreter -----------------------------------------------------------

def _keeping_earlier(old, new: dict) -> dict:
    """Records from earlier versions, and any model-written one, stay stored under "preserved". Never served.
    A current offline record is not kept: it can be rebuilt from the calculations."""
    if not old:
        return new
    old = old if isinstance(old, dict) else {"value": old}
    kept = list(old.get("preserved", []))
    provenance = old.get("provenance") if isinstance(old.get("provenance"), dict) else {}
    if old.get("record_version") != 2 or provenance.get("source") != "local_fallback":
        kept.append({k: v for k, v in old.items() if k != "preserved"})
    return new | ({"preserved": kept} if kept else {})

@router.post("/analyses/{analysis_id}/interpret", response_model=AnalysisOut, tags=["ai"])
def interpret_analysis(
    analysis_id: int, body: InterpretRequest, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)
):
    analysis = get_analysis(db, analysis_id)
    dataset = analysis.dataset
    used, chart_context = analysis, body.chart_context
    if ai.sends_results:  # build from shared columns only; the free-text chart note could name other columns
        used, chart_context = context_service.outbound_analysis(analysis), ""
        if not used.statistics:
            raise _nothing_shared("None of this analysis's columns is shared with live AI.")
    context = build_context(dataset.project, used.dataset, used.statistics, used.results, chart_context)
    basis = basis_of(dataset.project, dataset, analysis.results)
    screening = None
    if ai.sends_results:
        # no verdict is possible. The description uses only what the model was also given, and the recorded
        # expectation is not sent: the model has nothing to judge it with
        expectation = dataset.meta.get("expectation")
        if expectation and not {expectation["x"], expectation["y"]} <= set(used.statistics):
            expectation = None
        screening = verdict_gate.screen(
            expectation, dataset.project.hypothesis, analysis_reading.present_results(used.results).get("trend"))
    content, provenance = interpret(ai, context, screening)
    screened = provenance.pop("screening", None)
    record = {"content": content, "provenance": provenance, "basis": basis, "record_version": 2} \
        | ({"screening": screened} if screened else {})
    analysis.interpretation = _keeping_earlier(analysis.interpretation, record)
    log_activity(db, dataset.project, "interpretation", f"Interpreted results for {dataset.filename}")
    db.commit()
    return analysis_out(analysis)


# --- assistant and contextual actions ---------------------------------------

@router.get("/projects/{project_id}/assistant/context", tags=["ai"])
def assistant_context(project_id: int, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)):
    """Shows what the assistant would be given. No AI request is made."""
    project = get_project(db, project_id)
    context = context_service.project_context(project, latest_analysis(db, project.id), outbound=ai.sends_results)
    shown = context_service.compact(context)
    if ai.sends_results:
        shown = json.loads(privacy.scrub_text(json.dumps(shown, ensure_ascii=False, default=str), ai.filenames))
    return {
        "context": shown,
        "suggested_questions": context_service.suggested_questions(context),
        "max_characters": context_service.MAX_CONTEXT_CHARS,
    }


@router.post("/projects/{project_id}/assistant", tags=["ai"])
def assistant(
    project_id: int, body: AssistantRequest, db: Session = Depends(get_db), ai: AIService = Depends(get_ai)
):
    project = get_project(db, project_id)
    context = context_service.project_context(project, latest_analysis(db, project.id), outbound=ai.sends_results)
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
        used = context_service.outbound_analysis(analysis) if ai.sends_results else analysis
        if ai.sends_results and body.action == "explain_models" and not used.results["models"]:
            raise _nothing_shared("Both columns of the compared models must be shared with live AI.")
        context["analysis"] = context_service.analysis_summary(used)

    experiment = None
    if body.experiment_id is not None:
        experiment = get_experiment(db, body.experiment_id)
        _owned(experiment, experiment.project_id, project.id, "Experiment")
    elif body.action in ("draft_section", "error_sources") and project.experiments:
        experiment = project.experiments[-1]
    if experiment:
        context["experiment_plan"] = experiment_service.present_experiment(experiment)[0]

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
        if ai.sends_results:
            plotted = {name for name in (built["x"], built["y"]) if name}
            if not plotted <= set(privacy.shareable_columns(dataset)):
                raise _nothing_shared(
                    "Live AI can explain a chart only when every plotted column is shared with it. "
                    "Text and identifier columns cannot be shared."
                )
        context["chart"] = {
            "type": built["type"],
            "x_axis": built["x_title"],
            "y_axis": built["y_title"],
            "point_count": len(built["points"]),
            "notes": built["notes"],
            "is_simulated_sample_data": dataset.is_sample,
            "column_descriptions": {
                c["name"]: c.get("description", "") for c in dataset.meta["columns"] if c["name"] in used
            },
            "statistics": {name: analysis_service.describe_column(parsed.frame[name]) for name in used},
            "linear_trend": None,
            "possible_placeholders": analysis_reading.placeholder_flags(parsed.frame, used),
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
    if not report_service.is_current(report.content):
        raise AppError(safety.LEGACY_READ_ONLY, status=409, code="legacy_report_read_only")
    shown = report_service.present_report(report.content, report.project)  # what the author was editing
    previous = {s["key"]: s for s in shown["sections"]}
    stored = {s["key"]: s for s in report.content["sections"]}
    sections = []
    for item in body.sections:
        old = previous.get(item.key)
        if old is None:
            raise AppError(f"Unknown report section '{item.key}'.", status=422, code="invalid_report")
        if item.title != old["title"]:
            raise AppError("Section headings are set by LabMate and cannot be changed.",
                           status=422, code="invalid_report")
        kept = stored[item.key]
        if item.content.strip() != old["content"].strip():
            kept = kept | {"content": item.content.strip(), "edited": True,
                           "needs_input": report_service.MARK in item.content}
        sections.append(kept)
    if sorted(s["key"] for s in sections) != sorted(previous):
        raise AppError("Each report section must be included exactly once.", status=422, code="invalid_report")
    title = report.content["title"]
    if body.title != shown["title"]:
        if report_integrity.imitates_approval(body.title):
            raise AppError(safety.HEADING_REFUSED, status=422, code="reserved_heading")
        title = body.title
    report.content = report.content | {"title": title, "sections": sections}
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
    shown = report_service.present_report(report.content, report.project)
    slug = re.sub(r"[^a-z0-9]+", "-", shown["title"].lower()).strip("-")[:60] or "report"
    if shown["title"] == safety.TITLE_WITHHELD:
        slug = "report"
    return Response(
        report_service.to_markdown(shown),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{slug}.md"'},
    )
