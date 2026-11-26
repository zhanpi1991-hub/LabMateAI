"""The frontend tests render this fixture, so it must be what the backend really returns.

Regenerate after an intended change:  python tests/test_models_contract.py
"""

import json
import math
import sys
from pathlib import Path

import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.services.demo_service import SAMPLE_FILE  # noqa: E402
from app.services.model_service import build_models  # noqa: E402

FIXTURE = BACKEND.parent / "frontend" / "src" / "test" / "models.fixture.json"


def current() -> dict:
    return build_models(pd.read_csv(SAMPLE_FILE), "time_seconds", "temperature_celsius")


def assert_same(actual, expected, path="models"):
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys(), path
        for key in expected:
            assert_same(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        for index, (a, b) in enumerate(zip(actual, expected)):
            assert_same(a, b, f"{path}[{index}]")
    elif isinstance(expected, float):
        assert math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-9), (path, actual, expected)
    else:
        assert actual == expected, (path, actual, expected)


def test_frontend_fixture_matches_backend_output():
    assert_same(current(), json.loads(FIXTURE.read_text(encoding="utf-8")))


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(current(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {FIXTURE}")
