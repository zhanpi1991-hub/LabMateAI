from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import get_db
from ..errors import NotFound
from ..models import Activity, Analysis, Dataset, Experiment, ResearchProject, ResearchReport, utcnow
from ..security import from_another_computer
from ..services.ai_service import REMOTE_CLIENT, AIService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def local_only(request: Request, ai: AIService) -> AIService:
    peer = request.client.host if request.client else None
    return ai.without_provider(REMOTE_CLIENT) if from_another_computer(peer, request.headers) else ai


def get_ai(
    request: Request, db: Session = Depends(get_db), x_ai_consent: str | None = Header(default=None),
) -> AIService:
    """The AI service bound to this request: the confirmed payload token and the filenames to redact."""
    filenames = [name for (name,) in db.query(Dataset.filename).all()]
    return local_only(request, request.app.state.ai).bound(x_ai_consent, filenames)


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
