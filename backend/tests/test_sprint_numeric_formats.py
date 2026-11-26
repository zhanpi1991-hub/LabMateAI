"""False alarms of the AI number check, tested against the REAL calculated results of the simulated demo data.

The check never rejects or edits text. It adds a warning. These tests pin which correct statements pass
without one, which wrong statements in the same formats still raise one, and which correct statements
are still wrongly flagged.
"""

from types import SimpleNamespace

import pandas as pd
import pytest

from app.services import integrity
from app.services.analysis_service import run_analysis
from app.services.demo_service import SAMPLE_FILE
from app.services.interpretation_service import build_context


@pytest.fixture(scope="module")
def context():
    frame = pd.read_csv(SAMPLE_FILE)
    columns = [{"name": c, "type": "numeric", "missing": 0, "unique": 21} for c in frame.columns]
    statistics, results = run_analysis(frame, columns)
    project = SimpleNamespace(research_question="q", hypothesis="h", field="Physics")
    dataset = SimpleNamespace(meta={"columns": [c | {"description": ""} for c in columns]}, is_sample=True)
    return build_context(project, dataset, statistics, results, "")


def unmatched(sentence, context):
    return [w for w in integrity.screen({"a": sentence}, context) if "do not match any calculated value" in w]


CORRECT = {
    "scientific notation": [
        "k was 1.075e-03 per s.", "k was 1.075E-3 per s.", "k was 1.075e-3 s^-1.", "k was 1.08 × 10^-3 per s.",
        "k was 1.075×10⁻³ per s.", "k was 1.075 x 10^{-3} per s.", "k was 0.001075 per s.",
    ],
    "negative values": [
        "The slope was -0.03477 °C/s.", "The slope was −0.0348 °C per s.", "The early rate was -0.0464°C/s.",
        "Cooling was 0.0464 °C/s early.", "AICc differed by -107.7.", "AICc differed by 107.7.",
        "The 95% CI for the early rate was -0.0497 to -0.0431.",
    ],
    "units": [
        "The maximum was 79.8°C.", "The maximum was 79.8 °C.", "Readings span 0–1200 s.", "Readings span 0-1200s.",
        "The half-life was 644.8 s.", "The mean temperature was 54.24 °C (SD 13.14 °C).",
    ],
    "percentages of R squared": [
        "The line explains 97.1% of the variation.", "The line explains 97.1 percent of the variation.",
        "R² was 0.971.",
    ],
    "repeated and rounded values": [
        "RMSE was 2.19 °C versus 0.156 °C.",
        "RMSE was 2.19 °C. Again, 2.19 °C is larger than 0.156 °C; 0.156 °C is smaller.",
        "The RMSE ratio was about 14.", "n = 21 rows; 11 early and 10 late.",
    ],
}


@pytest.mark.parametrize("kind, sentence", [(k, s) for k, items in CORRECT.items() for s in items])
def test_correct_statements_raise_no_number_warning(context, kind, sentence):
    assert unmatched(sentence, context) == []


@pytest.mark.parametrize(
    "sentence",
    [
        "k was 2.5 × 10^-3 per s.",
        "k was 1.075 × 10^-4 per s.",  # right digits, wrong exponent
        "k was 1.075×10⁻² per s.",
        "k was 9.9e-03 per s.",
        "The slope was -0.0512 °C/s.",
        "The maximum was 97.5°C.",
        "The line explains 63.4% of the variation.",
        "The slope changed by 3.5% each second.",  # only R² may be quoted as a percentage
        "The maximum was 97.1 degrees.",  # the R² percentage does not make 97.1 a valid temperature
        "RMSE was 4.50 °C, and again 4.50 °C.",
    ],
)
def test_wrong_values_in_the_same_formats_are_still_flagged(context, sentence):
    assert unmatched(sentence, context)


def test_a_repeated_wrong_value_is_listed_once(context):
    warning = unmatched("It was 4321 units. Yes, 4321 units. Truly 4321.", context)[0]
    assert warning.count("4321") == 1


@pytest.mark.parametrize(
    "sentence",
    [
        "The half-life was about 650 s.",  # rounded to two significant figures
        "The run lasted 0.33 hours.",  # correct unit conversion of 1200 s
        "The temperature fell by 42.6 °C.",  # correct subtraction the app did not calculate
    ],
)
def test_known_false_alarms_are_pinned_and_documented(context, sentence):
    """If one of these stops warning, update the documented limitations."""
    assert unmatched(sentence, context)


@pytest.mark.parametrize(
    "sentence",
    [
        "The run lasted 20 minutes.",  # passes only because 20 happens to occur somewhere in the results
        "The maximum was 21 degrees.",  # 21 is the row count, not a temperature
    ],
)
def test_coincidental_matches_are_a_documented_blind_spot(context, sentence):
    """A number is matched against every supplied value, not against the quantity it describes."""
    assert unmatched(sentence, context) == []
