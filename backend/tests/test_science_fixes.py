"""Audit findings C5, C1, C3 and C4 (see SCIENTIFIC_AUDIT.md). Synthetic data with known answers."""

import json
import math
import re

import numpy as np
import pandas as pd
import pytest
from conftest import share_all, upload

from app.services import privacy
from app.services.ai_providers import LLMProvider, ProviderError
from app.services.ai_service import AIService
from app.services.model_service import build_models, infer_unit


def csv_text(header, rows):
    return ",".join(header) + "\n" + "".join(",".join(str(v) for v in row) + "\n" for row in rows)


def dataset_for(client, project, header, rows, name="data.csv"):
    response = upload(client, project["id"], csv_text(header, rows), name)
    assert response.status_code == 201, response.text
    return response.json()


def run(client, dataset, **body):
    return client.post(f"/api/datasets/{dataset['id']}/analyses", json=body)


# ================================================================ C5: suspected identifiers

@pytest.mark.parametrize("name", [
    "mobile_phase_flow_ml", "mobile_phase_ph", "phone_battery_percent", "id_mm", "tube_id_mm", "roll",
    "roll_angle_deg", "mail_mass_g", "address_bits", "registration", "registration_error_mm", "subject",
    "user", "person", "member_stress_mpa", "child_height_cm",
])
def test_c5_measurement_names_are_not_taken_for_identifiers(name):
    assert not privacy.identifier_name(name), name


@pytest.mark.parametrize("name", [
    "student_id", "subject_id", "subject_no", "subjectCode", "user_id", "username", "participant",
    "pupil", "phone", "phone_number", "mobile_number", "home_address", "address", "mail", "email", "e_mail",
    "roll_no", "registration_number", "member_id", "id", "tube_id",
])
def test_c5_identifier_names_are_still_recognised(name):
    assert privacy.identifier_name(name), name


POPULATION = [(day, 150_000 + day * 4211) for day in range(10)]


def test_c5_a_suspected_identifier_is_left_out_by_default_and_says_how_to_include_it(client, project):
    dataset = dataset_for(client, project, ["day", "population"], POPULATION)
    analysis = run(client, dataset).json()
    assert list(analysis["statistics"]) == ["day"]
    note = next(i for i in analysis["results"]["quality"]["issues"] if "population" in i)
    assert "not included" in note and "include it" in note
    assert analysis["results"]["identifier_overrides"] == []


def test_c5_the_user_can_include_it_and_gets_a_trend(client, project):
    dataset = dataset_for(client, project, ["day", "population"], POPULATION)
    for body in ({"include_identifiers": ["population"]},
                 {"columns": ["day", "population"], "include_identifiers": ["population"]},
                 {"x": "day", "y": "population", "include_identifiers": ["population"]}):
        response = run(client, dataset, **body)
        assert response.status_code == 201, (body, response.text)
        result = response.json()["results"]
        assert result["trend"]["available"] and result["trend"]["slope"] == pytest.approx(4211), body
        assert result["identifier_overrides"] == ["population"]
        assert any("you chose to include it" in i for i in result["quality"]["issues"])
        assert result["models"]["available"]


def test_c5_including_it_must_be_explicit(client, project):
    dataset = dataset_for(client, project, ["day", "population"], POPULATION)
    for body in ({"columns": ["day", "population"]}, {"x": "day", "y": "population"}):
        error = run(client, dataset, **body).json()["error"]
        assert error["code"] == "identifier_column" and "include" in error["message"], body
    assert run(client, dataset, include_identifiers=["nope"]).json()["error"]["code"] == "invalid_column"


def test_c5_models_can_be_updated_after_an_override(client, project):
    dataset = dataset_for(client, project, ["day", "population"], POPULATION)
    analysis = run(client, dataset, include_identifiers=["population"]).json()
    updated = client.put(f"/api/analyses/{analysis['id']}/models", json={"split": 3})
    assert updated.status_code == 200 and updated.json()["results"]["models"]["rates"]["split"] == 3


def test_c5_a_dataset_with_only_suspected_identifiers_explains_the_way_forward(client, project):
    dataset = dataset_for(client, project, ["population", "name"], [(150_000 + i * 11, f"a{i}") for i in range(6)])
    error = run(client, dataset).json()["error"]
    assert error["code"] == "no_numeric_columns" and "include" in error["message"]
    assert run(client, dataset, include_identifiers=["population"]).status_code == 201


class Capture(LLMProvider):
    name = model = "fake"

    def complete_json(self, system, messages, schema):
        raise ProviderError("captured")


def test_c5_a_local_override_never_allows_sharing_with_live_ai(client, project):
    rows = [(i * 60, 80 - 2 * i, 98_765_000 + i) for i in range(12)]
    dataset = dataset_for(client, project, ["time_s", "temperature_c", "student_id"], rows)
    share_all(client, dataset)
    analysis = run(client, dataset, include_identifiers=["student_id"]).json()
    assert "student_id" in analysis["statistics"]  # local analysis, because the user asked
    refused = client.put(f"/api/datasets/{dataset['id']}/ai-sharing", json={"columns": ["student_id"]})
    assert refused.json()["error"]["code"] == "identifier_column"
    client.app.state.ai = AIService(Capture(), 100, allow_result_text=True)
    for url, body in ((f"/api/projects/{project['id']}/assistant", {"message": "q"}),
                      (f"/api/analyses/{analysis['id']}/interpret", {})):
        sent = json.dumps(client.post(url, json=body).json()["error"]["details"]["messages"])
        assert "temperature_c" in sent and "student_id" not in sent and "987650" not in sent, url


# ================================================================ C1: units

@pytest.mark.parametrize("name, unit", [
    # compound or ambiguous: no unit is better than a wrong one
    ("speed_m_s", None), ("velocity_m_per_s", None), ("rate_per_s", None), ("density_g_cm", None),
    ("concentration_mg_ml", None), ("flow_ml_min", None), ("energy_j_kg", None), ("area_m_2", None),
    ("elapsed_m", None), ("temp_min", None), ("reading_m", None),
    # unambiguous single units still work
    ("time_seconds", "s"), ("time_s", "s"), ("temperature_celsius", "°C"), ("mass_g", "g"), ("length_mm", "mm"),
    ("reaction_time_ms", "ms"), ("soil_ph", "pH"), ("time_min", "min"), ("elapsed_min", "min"),
    ("length_m", "m"), ("drop_height_m", "m"), ("sample_1_g", "g"), ("response", None), ("group_a", None), ("s", None),
])
def test_c1_units_are_inferred_only_when_unambiguous(name, unit):
    assert infer_unit(name) == unit


SPEED = [(i, round(20 - 1.5 * i + (i % 3) * 0.1, 2)) for i in range(12)]


def speed_dataset(client, project):
    return dataset_for(client, project, ["time_s", "speed_m_s"], SPEED, "trolley.csv")


def test_c1_a_compound_name_gets_no_invented_unit(client, project):
    models = run(client, speed_dataset(client, project)).json()["results"]["models"]
    assert models["rates"]["unit"] == "speed_m_s per s"
    assert models["linear"]["parameters"][0]["unit"] == "speed_m_s per s"
    assert models["titles"] == {"x": "Time (s)", "y": "speed_m_s"}


def set_units(client, dataset, units):
    response = client.patch(f"/api/datasets/{dataset['id']}/columns", json={"units": units})
    assert response.status_code == 200, response.text
    return {c["name"]: c for c in response.json()["meta"]["columns"]}


def test_c1_a_unit_confirmed_once_is_used_everywhere(client, project):
    dataset = speed_dataset(client, project)
    client.patch(f"/api/datasets/{dataset['id']}/columns", json={"descriptions": {"speed_m_s": "Trolley speed"}})
    before = run(client, dataset).json()
    client.put(f"/api/analyses/{before['id']}/models", json={"split": 4})
    columns = set_units(client, dataset, {"speed_m_s": "m/s"})
    assert columns["speed_m_s"]["unit"] == "m/s" and columns["speed_m_s"]["description"] == "Trolley speed"

    existing = client.get(f"/api/analyses/{before['id']}").json()["results"]["models"]
    assert existing["settings"]["split"] == 4  # the user's model settings survive
    for models in (existing, run(client, dataset).json()["results"]["models"]):
        assert models["rates"]["unit"] == "(m/s) per s"
        assert models["linear"]["parameters"][0]["unit"] == "(m/s) per s"
        assert models["linear"]["parameters"][1]["unit"] == "m/s"
        assert models["units"]["y"] == {"label": "m/s", "source": "set on the Data tab"}
        assert models["titles"]["y"] == "Speed (m/s)"
    chart = client.get(f"/api/datasets/{dataset['id']}/chart?type=scatter&x=time_s&y=speed_m_s").json()
    assert (chart["x_title"], chart["y_title"]) == ("Time (s)", "Speed (m/s)")
    histogram = client.get(f"/api/datasets/{dataset['id']}/chart?type=histogram&x=speed_m_s").json()
    assert (histogram["x_title"], histogram["y_title"]) == ("Speed (m/s)", "Count")
    context = json.dumps(client.get(f"/api/projects/{project['id']}/assistant/context").json()["context"])
    assert "(m/s) per s" in context
    report = client.post(f"/api/projects/{project['id']}/reports").json()["content"]
    assert "(m/s) per s" in json.dumps(report) and "s per s" not in json.dumps(report).replace("(m/s) per s", "")
    assert report["figure"]["y_title"] == "Speed (m/s)"


def test_c1_a_model_setting_still_overrides_and_clearing_restores_inference(client, project):
    dataset = speed_dataset(client, project)
    set_units(client, dataset, {"speed_m_s": "m/s"})
    analysis = run(client, dataset).json()
    changed = client.put(f"/api/analyses/{analysis['id']}/models", json={"y_unit": "km/h"}).json()
    assert changed["results"]["models"]["rates"]["unit"] == "(km/h) per s"
    set_units(client, dataset, {"speed_m_s": ""})
    assert run(client, dataset).json()["results"]["models"]["rates"]["unit"] == "speed_m_s per s"


def test_c1_changing_a_unit_marks_the_interpretation_out_of_date(client, project):
    dataset = speed_dataset(client, project)
    analysis = run(client, dataset).json()
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    assert client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]["stale"] is False
    set_units(client, dataset, {"speed_m_s": "m/s"})
    assert client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]["stale"] is True


def test_c1_unit_length_and_unknown_columns_are_checked(client, project):
    dataset = speed_dataset(client, project)
    url = f"/api/datasets/{dataset['id']}/columns"
    assert client.patch(url, json={"units": {"speed_m_s": "u" * 31}}).status_code == 422
    assert client.patch(url, json={"units": {"nope": "m"}}).status_code == 422


@pytest.mark.parametrize("column, unit, source, title", [
    ("temperature_celsius", "°C", "inferred from column name", "Temperature (°C)"),
    ("speed_m_s", None, None, "speed_m_s"),
    ("speed_m_s", "m/s", "set on the Data tab", "Speed (m/s)"),
    ("velocity_m_per_s", "m/s", "entered by user", "Velocity (m/s)"),
    ("outside_temp", "K", "set on the Data tab", "Outside temp (K)"),
])
def test_c1_axis_titles(column, unit, source, title):
    from app.services.units import axis_title

    assert axis_title(column, unit, source) == title


# ================================================================ C3: displayed equations

def evaluate(equation: str, x: float) -> float:
    """Evaluates exactly the text a reader sees."""
    expression = equation.split("=", 1)[1].replace("·", "*").replace("−", "-")
    return eval(expression, {"__builtins__": {}}, {"x": x, "exp": math.exp})  # noqa: S307 - our own text


OFFSETS = {
    "zero": np.arange(0, 600, 30.0), "calendar years": np.arange(2005, 2026.0),
    "offset 5000": 5000 + np.arange(0, 40, 2.0), "epoch seconds": 1_795_000_000 + np.arange(0, 600, 30.0),
    "epoch milliseconds": 1_795_000_000_000 + np.arange(0, 600_000, 30_000.0),
    "large negative": -5_000_000 + np.arange(0, 60, 3.0), "tiny x": np.arange(1, 21) * 1e-9,
}


@pytest.mark.parametrize("label", list(OFFSETS))
@pytest.mark.parametrize("shape", ["linear", "decay"])
def test_c3_every_displayed_equation_reproduces_its_own_predictions(label, shape):
    x = OFFSETS[label]
    u = (x - x.min()) / np.ptp(x)
    noise = np.random.default_rng(5).normal(0, 0.02, x.size)
    y = (20 + 6 * u if shape == "linear" else 3 + 9 * np.exp(-3 * u)) + noise
    models = build_models(pd.DataFrame({"x": x, "y": y}), "x", "y")
    fitted = [m for m in ("linear", "exponential") if models[m]["available"]]
    assert "linear" in fitted and (shape != "decay" or "exponential" in fitted)
    for name in fitted:
        worst = max(abs(evaluate(models[name]["equation"], p["x"]) - p[f"{name}_predicted"]) for p in models["points"])
        assert worst <= 1e-4 * np.ptp(y), (name, models[name]["equation"], worst)


def test_c3_the_intercept_is_reported_where_the_data_are():
    x = 1_795_000_000 + np.arange(0, 600, 30.0)
    y = 20 + 0.01 * (x - x[0]) + np.random.default_rng(6).normal(0, 0.05, x.size)
    linear = build_models(pd.DataFrame({"x": x, "y": y}), "x", "y")["linear"]
    intercept = linear["parameters"][1]
    assert intercept["label"] == "Intercept (at x = 1795000000)" and linear["x0"] == 1_795_000_000
    # reference: least squares on the shifted x, where the arithmetic is well conditioned
    u = x - x[0]
    slope, at_x0 = np.polyfit(u, y, 1)
    s2 = np.sum((y - (slope * u + at_x0)) ** 2) / (x.size - 2)
    se = math.sqrt(s2 * (1 / x.size + u.mean() ** 2 / np.sum((u - u.mean()) ** 2)))
    assert intercept["value"] == pytest.approx(at_x0, rel=1e-6)
    assert intercept["std_error"] == pytest.approx(se, rel=1e-6)
    assert intercept["ci95"][0] < at_x0 < intercept["ci95"][1]


def test_c3_data_near_zero_keep_the_familiar_form():
    x = np.arange(0, 600, 30.0)
    linear = build_models(pd.DataFrame({"x": x, "y": 80 - 0.03 * x + np.sin(x)}), "x", "y")["linear"]
    assert linear["parameters"][1]["label"] == "Intercept (at x = 0)" and "(x" not in linear["equation"].split("·")[1]


def epoch_project(client, project):
    x = [1_795_000_000 + 30 * i for i in range(20)]
    y = [round(20 + 0.01 * 30 * i + (0.05 if i % 2 else -0.04), 3) for i in range(20)]
    dataset = dataset_for(client, project, ["time_s", "temperature_c"], list(zip(x, y)), "logger.csv")
    return dataset, run(client, dataset).json(), x, y


def test_c3_the_trend_equation_report_and_offline_summary_agree(client, project):
    _, analysis, x, y = epoch_project(client, project)
    trend = analysis["results"]["trend"]
    centre = sum(x) / len(x)
    fitted = [sum(y) / len(y) + trend["slope"] * (value - centre) for value in x]
    assert max(abs(evaluate(trend["equation"], v) - f) for v, f in zip(x, fitted)) <= 1e-4 * np.ptp(y)
    sections = {s["key"]: s["content"] for s in
                client.post(f"/api/projects/{project['id']}/reports").json()["content"]["sections"]}
    assert trend["equation"].split("=", 1)[1].strip() in sections["results"]
    assert "-1.79" not in sections["results"]
    interpretation = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    relationships = " ".join(interpretation["content"]["variable_relationships"])
    assert trend["equation"] in relationships and "-1.79" not in relationships


def test_c3_an_older_saved_trend_without_an_equation_is_still_printed_exactly(client, project):
    from app.models import Analysis

    _, analysis, x, _ = epoch_project(client, project)
    with client.app.state.session_factory() as db:
        saved = db.get(Analysis, analysis["id"])
        trend = {k: v for k, v in saved.results["trend"].items() if k != "equation"}
        saved.results = saved.results | {"trend": trend}
        db.commit()
    text = json.dumps(client.post(f"/api/projects/{project['id']}/reports").json())
    assert f"{trend['intercept']:.15g}" in text


# ================================================================ C4: report numbers

def parse(text: str) -> float:
    return float(text)


@pytest.mark.parametrize("values", [
    [1_795_000_000, 1_795_000_570, 1_795_000_285.0, 1_795_000_285.5],
    [1e12, 1e12 + 1, 1e12 + 2], [3.0e-7, 3.0000001e-7], [100000.25, 100000.75], [-5_000_001, -5_000_002],
])
def test_c4_distinct_values_print_distinctly(values):
    from app.services.units import format_group

    shown = format_group(values)
    assert len(set(shown)) == len(set(values)), shown
    for text, value in zip(shown, values):
        assert parse(text) == pytest.approx(value, rel=1e-6, abs=0)


def test_c4_ordinary_values_and_rounding_noise_stay_short():
    from app.services.units import format_group, format_number

    assert [format_number(v) for v in (22.123456, 0.000123456789, 1234.5678, None)] \
        == ["22.1235", "0.000123457", "1234.57", "—"]
    assert format_number(1_795_000_000) == "1795000000"
    assert format_group([11.85, 11.850000000000001, None]) == ["11.85", "11.85", "—"]


def test_c4_report_tables_keep_timestamp_values_apart_and_exact(client, project):
    _, analysis, _, _ = epoch_project(client, project)
    sections = {s["key"]: s["content"] for s in
                client.post(f"/api/projects/{project['id']}/reports").json()["content"]["sections"]}
    row = next(line for line in sections["results"].splitlines() if line.startswith("| time_s"))
    cells = [c.strip() for c in row.strip("|").split("|")]
    stored = analysis["statistics"]["time_s"]
    for cell, key in zip(cells[2:], ("mean", "median", "std", "min", "max")):
        # positions and extremes must keep every digit; the standard deviation is rounded to six figures
        assert parse(cell) == pytest.approx(stored[key], rel=1e-5 if key == "std" else 1e-9), (key, cell)
    assert cells[5] != cells[6]
    numbers = [float(n) for n in re.findall(r"\| (\d{10}(?:\.\d+)?) \|", sections["visualization"])]
    assert len(set(numbers)) == 20
