from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import get_db
from ..models import Activity, Analysis, Dataset, Experiment, ResearchProject, ResearchReport
from ..schemas import ProjectCreate, ProjectOut, ProjectUpdate
from ..services import dataset_service, demo_service
from .common import get_project, get_settings, log_activity

router = APIRouter(prefix="/api", tags=["projects"])


def project_out(db: Session, project: ResearchProject) -> ProjectOut:
    def count(model):
        return db.scalar(select(func.count(model.id)).where(model.project_id == project.id))

    analyses = db.scalar(
        select(func.count(Analysis.id)).join(Dataset).where(Dataset.project_id == project.id)
    )
    out = ProjectOut.model_validate(project)
    out.dataset_count = count(Dataset)
    out.experiment_count = count(Experiment)
    out.report_count = count(ResearchReport)
    out.analysis_count = analyses
    out.interpretation_count = sum(
        1
        for a in db.scalars(select(Analysis).join(Dataset).where(Dataset.project_id == project.id))
        if a.interpretation
    )
    return out


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    projects = db.scalars(select(ResearchProject).order_by(ResearchProject.updated_at.desc())).all()
    return [project_out(db, p) for p in projects]


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, db: Session = Depends(get_db)):
    project = ResearchProject(**body.model_dump())
    db.add(project)
    db.flush()
    log_activity(db, project, "project", f"Created project “{project.title}”")
    db.commit()
    return project_out(db, project)


@router.get("/projects/{project_id}", response_model=ProjectOut)
def read_project(project_id: int, db: Session = Depends(get_db)):
    return project_out(db, get_project(db, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, body: ProjectUpdate, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if changes:
        for key, value in changes.items():
            setattr(project, key, value)
        log_activity(db, project, "project", f"Updated {', '.join(k.replace('_', ' ') for k in changes)}")
        db.commit()
    return project_out(db, project)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(
    project_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    project = get_project(db, project_id)
    files = [d.storage_name for d in project.datasets]
    db.delete(project)
    db.commit()
    for name in files:
        dataset_service.delete_file(settings, name)
    return Response(status_code=204)


@router.get("/demo/samples")
def demo_samples():
    return [
        {"key": key, "title": s["title"], "summary": s["summary"], "simulated": True}
        for key, s in demo_service.SAMPLES.items()
    ]


@router.post("/demo", response_model=ProjectOut, status_code=201)
def create_demo(
    sample: str = "cooling", db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    return project_out(db, demo_service.create_demo_project(db, settings, sample))


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    """All values are counts of records in the local database."""
    status_rows = db.execute(
        select(ResearchProject.status, func.count(ResearchProject.id)).group_by(ResearchProject.status)
    ).all()
    activity = db.execute(
        select(Activity, ResearchProject.title)
        .join(ResearchProject)
        .order_by(Activity.id.desc())
        .limit(10)
    ).all()
    recent = db.execute(
        select(Analysis, Dataset, ResearchProject)
        .join(Dataset, Analysis.dataset_id == Dataset.id)
        .join(ResearchProject, Dataset.project_id == ResearchProject.id)
        .order_by(Analysis.id.desc())
        .limit(5)
    ).all()
    datasets = db.execute(
        select(Dataset, ResearchProject.title)
        .join(ResearchProject)
        .order_by(Dataset.id.desc())
        .limit(5)
    ).all()
    return {
        "recent_datasets": [
            {
                "id": d.id,
                "project_id": d.project_id,
                "project_title": title,
                "filename": d.filename,
                "is_sample": d.is_sample,
                "row_count": d.meta["row_count"],
                "column_count": d.meta["column_count"],
                "created_at": d.created_at,
            }
            for d, title in datasets
        ],
        "totals": {
            "projects": db.scalar(select(func.count(ResearchProject.id))),
            "datasets": db.scalar(select(func.count(Dataset.id))),
            "analyses": db.scalar(select(func.count(Analysis.id))),
            "reports": db.scalar(select(func.count(ResearchReport.id))),
        },
        "by_status": {status: n for status, n in status_rows},
        "activity": [
            {
                "id": a.id,
                "project_id": a.project_id,
                "project_title": title,
                "kind": a.kind,
                "message": a.message,
                "created_at": a.created_at,
            }
            for a, title in activity
        ],
        "recent_analyses": [
            {
                "id": a.id,
                "project_id": p.id,
                "project_title": p.title,
                "filename": d.filename,
                "is_sample": d.is_sample,
                "row_count": a.results["row_count"],
                "issue_count": len(a.results["quality"]["issues"]),
                "created_at": a.created_at,
            }
            for a, d, p in recent
        ],
    }
