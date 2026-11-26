from fastapi import Request
from sqlalchemy.orm import Session

from ..config import Settings
from ..errors import NotFound
from ..models import Activity, Analysis, Dataset, Experiment, ResearchProject, ResearchReport, utcnow
from ..services.ai_service import AIService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_ai(request: Request) -> AIService:
    return request.app.state.ai


def _get(db: Session, model, item_id: int, label: str):
    item = db.get(model, item_id) if 0 < item_id < 2**63 else None  # larger ids overflow SQLite
    if item is None:
        raise NotFound(label)
    return item


def get_project(db: Session, project_id: int) -> ResearchProject:
    return _get(db, ResearchProject, project_id, "Project")


def get_dataset(db: Session, dataset_id: int) -> Dataset:
    return _get(db, Dataset, dataset_id, "Dataset")


def get_analysis(db: Session, analysis_id: int) -> Analysis:
    return _get(db, Analysis, analysis_id, "Analysis")


def get_experiment(db: Session, experiment_id: int) -> Experiment:
    return _get(db, Experiment, experiment_id, "Experiment")


def get_report(db: Session, report_id: int) -> ResearchReport:
    return _get(db, ResearchReport, report_id, "Report")


def log_activity(db: Session, project: ResearchProject, kind: str, message: str) -> None:
    project.updated_at = utcnow()
    db.add(Activity(project_id=project.id, kind=kind, message=message[:400]))


def latest_analysis(db: Session, project_id: int) -> Analysis | None:
    return (
        db.query(Analysis)
        .join(Dataset)
        .filter(Dataset.project_id == project_id)
        .order_by(Analysis.id.desc())
        .first()
    )
