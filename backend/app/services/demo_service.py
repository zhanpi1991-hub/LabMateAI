"""Sample projects. Every dataset here is SIMULATED and is labelled as such throughout the app."""

from pathlib import Path

from ..config import Settings
from ..errors import AppError
from ..models import Activity, ResearchProject
from .dataset_service import create_dataset

DATA_DIR = Path(__file__).resolve().parent.parent / "sample_data"
SAMPLE_FILE = DATA_DIR / "temperature_change_simulated.csv"

SAMPLES = {
    "cooling": {
        "file": SAMPLE_FILE,
        "title": "Temperature Change Over Time (Simulated Demo)",
        "summary": "Hot water cooling for 20 minutes. Shows curved data, residuals and early versus late rates.",
        "research_question": "How does the temperature of a cup of hot water change over 20 minutes in a room?",
        "field": "Physics",
        "description": "Educational demonstration using SIMULATED measurements of water cooling at room "
        "temperature. No physical experiment was performed.",
        "hypothesis": "The water temperature will decrease over time, and it will fall faster at the start "
        "than near the end.",
        "columns": {
            "time_seconds": "Time since the start, in seconds (simulated).",
            "temperature_celsius": "Water temperature in degrees Celsius (simulated).",
        },
    },
    "spring": {
        "file": DATA_DIR / "spring_extension_simulated.csv",
        "title": "Spring Extension Under Load (Simulated Demo)",
        "summary": "A near-straight relationship with repeats. Shows that the app does not force a decay model.",
        "research_question": "How does the extension of a spring change with the mass hung from it?",
        "field": "Physics",
        "description": "Educational demonstration using SIMULATED measurements of a loaded spring, two readings "
        "at each mass. No physical experiment was performed.",
        "hypothesis": "The extension will increase in proportion to the hanging mass.",
        "columns": {
            "mass_grams": "Hanging mass in grams (simulated).",
            "extension_cm": "Extension beyond the unloaded length in centimetres (simulated).",
        },
    },
}


def create_demo_project(db, settings: Settings, key: str = "cooling") -> ResearchProject:
    sample = SAMPLES.get(key)
    if sample is None:
        raise AppError(f"Unknown sample. Choose one of: {', '.join(SAMPLES)}.", status=422, code="unknown_sample")
    project = ResearchProject(
        **{k: sample[k] for k in ("title", "research_question", "field", "description", "hypothesis")},
        status="collecting",
        is_sample=True,
    )
    db.add(project)
    db.flush()
    path = sample["file"]
    dataset = create_dataset(settings, project.id, path.name, path.read_bytes(), is_sample=True)
    dataset.meta = dataset.meta | {
        "columns": [c | {"description": sample["columns"].get(c["name"], "")} for c in dataset.meta["columns"]]
    }
    db.add(dataset)
    db.add(Activity(project_id=project.id, kind="demo", message="Created demo project with simulated sample data"))
    db.commit()
    return project
