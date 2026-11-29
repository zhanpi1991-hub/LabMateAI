"""Dataset storage. Files are saved under server-generated names, never user-supplied paths."""

import re
import uuid
from pathlib import Path

from ..config import Settings
from ..errors import AppError
from ..models import Dataset
from .csv_service import ParsedCSV, parse_csv
from .privacy import is_identifier

_STORAGE_NAME = re.compile(r"^[0-9a-f]{32}\.csv$")


def display_name(filename: str | None) -> str:
    name = re.split(r"[\\/]", filename or "")[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*]", "", name).strip(". ") or "dataset.csv"
    return name[-200:]


def storage_path(settings: Settings, storage_name: str) -> Path:
    if not _STORAGE_NAME.match(storage_name):
        raise AppError("Invalid stored dataset reference.", status=500, code="storage_error")
    return settings.upload_dir / storage_name


def create_dataset(
    settings: Settings, project_id: int, filename: str, raw: bytes, *, is_sample: bool = False
) -> Dataset:
    parsed = parse_csv(raw, settings)
    name = f"{uuid.uuid4().hex}.csv"
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    storage_path(settings, name).write_bytes(raw)
    return Dataset(
        project_id=project_id,
        filename=display_name(filename),
        storage_name=name,
        is_sample=is_sample,
        meta={
            "row_count": int(len(parsed.frame)),
            "column_count": len(parsed.columns),
            "size_bytes": len(raw),
            "columns": [
                c | {"description": "", "identifier": is_identifier(c["name"], parsed.frame[c["name"]]),
                     "share_with_ai": False}
                for c in parsed.columns
            ],
            "duplicate_rows": int(parsed.frame.duplicated().sum()),
            "warnings": parsed.warnings,
        },
    )


def load_dataset(settings: Settings, dataset: Dataset) -> ParsedCSV:
    path = storage_path(settings, dataset.storage_name)
    if not path.is_file():
        raise AppError("The stored file for this dataset is missing. Upload it again.", status=410, code="file_missing")
    return parse_csv(path.read_bytes(), settings)


def delete_file(settings: Settings, storage_name: str) -> None:
    storage_path(settings, storage_name).unlink(missing_ok=True)
