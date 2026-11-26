from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from ..config import Settings
from ..database import get_db
from ..errors import AppError
from ..models import Analysis, Dataset
from ..schemas import AnalysisOut, AnalysisRequest, ColumnDescriptions, DatasetOut, ModelSettings
from ..services import analysis_service, csv_service, dataset_service
from ..services.interpretation_service import is_stale
from ..services.model_service import build_models
from ..services.visualization_service import build_chart
from .common import get_analysis, get_dataset, get_project, get_settings, log_activity

router = APIRouter(prefix="/api", tags=["data"])

ALLOWED_CONTENT_TYPES = {
    "text/csv", "application/csv", "text/plain", "application/vnd.ms-excel",
    "application/octet-stream", "text/x-csv", "",
}


def dataset_out(d: Dataset) -> DatasetOut:
    return DatasetOut(
        id=d.id, project_id=d.project_id, filename=d.filename, is_sample=d.is_sample,
        created_at=d.created_at, meta=d.meta,
    )


def analysis_out(a: Analysis) -> AnalysisOut:
    interpretation = a.interpretation
    if interpretation:
        interpretation = interpretation | {"stale": is_stale(a)}
    return AnalysisOut(
        id=a.id, dataset_id=a.dataset_id, created_at=a.created_at, statistics=a.statistics,
        results=a.results, interpretation=interpretation,
    )


@router.get("/projects/{project_id}/datasets", response_model=list[DatasetOut])
def list_datasets(project_id: int, db: Session = Depends(get_db)):
    return [dataset_out(d) for d in get_project(db, project_id).datasets]


@router.post("/projects/{project_id}/datasets", response_model=DatasetOut, status_code=201)
def upload_dataset(
    project_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    project = get_project(db, project_id)
    name = dataset_service.display_name(file.filename)
    if not name.lower().endswith(".csv"):
        raise AppError("Only .csv files are supported.", status=415, code="unsupported_type")
    if (file.content_type or "").lower() not in ALLOWED_CONTENT_TYPES:
        raise AppError("The file does not appear to be a CSV.", status=415, code="unsupported_type")
    raw = file.file.read(settings.max_upload_bytes + 1)
    if len(raw) > settings.max_upload_bytes:
        raise AppError(
            f"File is too large. The limit is {settings.max_upload_mb:g} MB.", status=413, code="file_too_large"
        )
    dataset = dataset_service.create_dataset(settings, project.id, name, raw)
    db.add(dataset)
    if project.status == "planning":
        project.status = "collecting"
    log_activity(db, project, "dataset", f"Uploaded {dataset.filename} ({dataset.meta['row_count']} rows)")
    db.commit()
    return dataset_out(dataset)


@router.get("/datasets/{dataset_id}/preview")
def preview(
    dataset_id: int,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    parsed = dataset_service.load_dataset(settings, get_dataset(db, dataset_id))
    return {
        "columns": [c["name"] for c in parsed.columns],
        "rows": csv_service.to_records(parsed.frame.iloc[offset : offset + limit]),
        "offset": offset,
        "total": len(parsed.frame),
    }


@router.patch("/datasets/{dataset_id}/columns", response_model=DatasetOut)
def describe_columns(dataset_id: int, body: ColumnDescriptions, db: Session = Depends(get_db)):
    dataset = get_dataset(db, dataset_id)
    names = {c["name"] for c in dataset.meta["columns"]}
    unknown = set(body.descriptions) - names
    if unknown:
        raise AppError(f"Unknown column(s): {', '.join(sorted(unknown))}.", status=422, code="invalid_column")
    dataset.meta = dataset.meta | {
        "columns": [
            c | {"description": body.descriptions.get(c["name"], c.get("description", "")).strip()}
            for c in dataset.meta["columns"]
        ]
    }
    db.commit()
    return dataset_out(dataset)


@router.delete("/datasets/{dataset_id}", status_code=204)
def delete_dataset(
    dataset_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    dataset = get_dataset(db, dataset_id)
    storage_name = dataset.storage_name
    log_activity(db, dataset.project, "dataset", f"Deleted dataset {dataset.filename}")
    db.delete(dataset)
    db.commit()
    dataset_service.delete_file(settings, storage_name)
    return Response(status_code=204)


@router.get("/datasets/{dataset_id}/chart")
def chart(
    dataset_id: int,
    type: str,
    x: str | None = None,
    y: str | None = None,
    bins: int | None = Query(None, ge=2, le=100),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    dataset = get_dataset(db, dataset_id)
    parsed = dataset_service.load_dataset(settings, dataset)
    result = build_chart(parsed.frame, dataset.meta["columns"], type, x, y, bins)
    return result | {"is_sample": dataset.is_sample}


@router.get("/datasets/{dataset_id}/analyses", response_model=list[AnalysisOut])
def list_analyses(dataset_id: int, db: Session = Depends(get_db)):
    return [analysis_out(a) for a in reversed(get_dataset(db, dataset_id).analyses)]


@router.post("/datasets/{dataset_id}/analyses", response_model=AnalysisOut, status_code=201)
def analyze(
    dataset_id: int,
    body: AnalysisRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    dataset = get_dataset(db, dataset_id)
    parsed = dataset_service.load_dataset(settings, dataset)
    statistics, results = analysis_service.run_analysis(
        parsed.frame, dataset.meta["columns"], columns=body.columns, x=body.x, y=body.y
    )
    analysis = Analysis(dataset_id=dataset.id, statistics=statistics, results=results)
    db.add(analysis)
    project = dataset.project
    if project.status in ("planning", "collecting"):
        project.status = "analyzing"
    log_activity(db, project, "analysis", f"Analyzed {dataset.filename}")
    db.commit()
    return analysis_out(analysis)


@router.put("/analyses/{analysis_id}/models", response_model=AnalysisOut)
def update_models(
    analysis_id: int,
    body: ModelSettings,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Recomputes the model, residual and rate comparison for the analysis's trend axes."""
    analysis = get_analysis(db, analysis_id)
    trend = analysis.results.get("trend")
    if not trend or not trend.get("available"):
        raise AppError(
            "This analysis has no two-variable trend, so models cannot be compared.",
            status=422, code="no_trend",
        )
    parsed = dataset_service.load_dataset(settings, analysis.dataset)
    models = build_models(parsed.frame, trend["x"], trend["y"], **body.model_dump())
    # the stored settings feed reports and the interpreter, so there is one source of truth
    analysis.results = analysis.results | {
        "models": models,
        "methods": analysis.results["methods"] | {"significance": analysis_service.METHODS["significance"]},
    }
    log_activity(db, analysis.dataset.project, "analysis", f"Compared models for {analysis.dataset.filename}")
    db.commit()
    return analysis_out(analysis)


@router.get("/analyses/{analysis_id}", response_model=AnalysisOut)
def read_analysis(analysis_id: int, db: Session = Depends(get_db)):
    return analysis_out(get_analysis(db, analysis_id))
