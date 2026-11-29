"""Exponential fit, residual diagnostics and early/late rates.

Expected values come from data with known parameters, from SciPy's general-purpose optimiser
used independently, or from hand calculation.
"""

import json
import math

import numpy as np
import pandas as pd
import pytest
from conftest import upload
from scipy.optimize import curve_fit

from app.services import integrity
from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService
from app.services.demo_service import SAMPLE_FILE
from app.services.model_service import (
    build_models, compare_rates, diagnose_residuals, fit_exponential, infer_unit, summary_for_ai,
)

UNITS = ("s", "°C")
DEMO = pd.read_csv(SAMPLE_FILE)


def demo_models(**kwargs):
    return build_models(DEMO, "time_seconds", "temperature_celsius", **kwargs)


def values(summary):
    return {p["name"]: p["value"] for p in summary["parameters"]}


def decay(x, c, a, k):
    return c + a * np.exp(-k * x)


# ------------------------------------------------------------------ exponential fit

def test_recovers_known_parameters_from_exact_data():
    x = np.linspace(0, 50, 26)
    fit, predicted = fit_exponential(x, decay(x, 20, 60, 0.08), "estimated", UNITS)
    assert values(fit) == pytest.approx({"C": 20, "A": 60, "k": 0.08}, rel=1e-6)
    assert fit["half_life"] == pytest.approx(math.log(2) / 0.08, rel=1e-6)
    assert fit["rmse"] < 1e-6 and fit["r_squared"] == pytest.approx(1)
    assert fit["aicc"] is None  # exact fit: no meaningful likelihood
    assert np.allclose(predicted, decay(x, 20, 60, 0.08))


def test_matches_independent_optimiser_on_the_demo_data():
    x, y = DEMO.time_seconds.to_numpy(float), DEMO.temperature_celsius.to_numpy(float)
    expected, covariance = curve_fit(decay, x, y, p0=(20, 60, 0.001))
    fit = demo_models()["exponential"]
    assert [values(fit)[n] for n in ("C", "A", "k")] == pytest.approx(list(expected), rel=1e-5)
    errors = [p["std_error"] for p in fit["parameters"]]
    assert errors == pytest.approx(list(np.sqrt(np.diag(covariance))), rel=1e-4)
    residuals = y - decay(x, *expected)
    assert fit["rmse"] == pytest.approx(np.sqrt(np.mean(residuals**2)), rel=1e-6)
    assert fit["residual_std_error"] == pytest.approx(np.sqrt(residuals @ residuals / 18), rel=1e-6)
    assert fit["r_squared"] == pytest.approx(1 - residuals @ residuals / np.sum((y - y.mean()) ** 2), rel=1e-9)


def test_confidence_interval_uses_student_t():
    parameter = demo_models()["exponential"]["parameters"][0]
    half_width = (parameter["ci95"][1] - parameter["ci95"][0]) / 2
    assert half_width == pytest.approx(2.100922 * parameter["std_error"], rel=1e-5)  # t(0.975, 18)


def test_large_x_offsets_do_not_overflow():
    x = np.arange(12) * 60.0
    fit, _ = fit_exponential(x + 1_795_000_000, decay(x, 5, 30, 0.004), "estimated", UNITS)
    assert values(fit) == pytest.approx({"C": 5, "A": 30, "k": 0.004}, rel=1e-5)
    assert fit["x0"] == 1_795_000_000 and "(x - 1795000000)" in fit["equation"]


def test_zero_asymptote_model_and_non_positive_values():
    x = np.arange(10.0)
    fit, _ = fit_exponential(x, decay(x, 0, 100, 0.3), "zero", UNITS)
    assert values(fit) == pytest.approx({"A": 100, "k": 0.3}, rel=1e-6)
    assert fit["parameter_count"] == 2

    y = decay(x, -5, 20, 0.3)  # goes below zero
    refused, predicted = fit_exponential(x, y, "zero", UNITS)
    assert predicted is None and "requires every y to be positive" in refused["reason"]
    assert "No values were removed or shifted" in refused["reason"]
    allowed, _ = fit_exponential(x, y, "estimated", UNITS)  # negative values are fine with an offset
    assert values(allowed) == pytest.approx({"C": -5, "A": 20, "k": 0.3}, rel=1e-5)
    with_zero, _ = fit_exponential(x, np.append(decay(x[:-1], 0, 100, 0.3), 0.0), "zero", UNITS)
    assert with_zero["available"] is False and "1 value(s)" in with_zero["reason"]


@pytest.mark.parametrize(
    "x, y, fragment",
    [
        (np.arange(5.0), decay(np.arange(5.0), 1, 5, 0.5), "at least 6 complete"),
        (np.repeat([0.0, 1, 2], 3), np.arange(9.0)[::-1], "different x values"),
        (np.arange(10.0), np.full(10, 3.0), "constant"),
        (np.arange(10.0), 50 - 2 * np.arange(10.0), "cannot be identified"),  # exactly linear
        (np.arange(10.0), 5 + 2 * np.exp(0.3 * np.arange(10.0)), "cannot be identified"),  # accelerating growth
        (np.arange(20.0), 50 - 30 * np.exp(-0.3 * np.arange(20.0)), "do not follow exponential decay"),  # saturating rise
        (np.arange(10.0), np.array([100.0] + [1.0] * 9), "cannot be identified"),  # single step
    ],
)
def test_refuses_data_the_model_cannot_support(x, y, fragment):
    fit, predicted = fit_exponential(x, y, "estimated", UNITS)
    assert fit["available"] is False and predicted is None
    assert fragment in fit["reason"]


def test_missing_rows_are_excluded_from_both_models_equally():
    frame = DEMO.copy()
    frame.loc[3, "temperature_celsius"] = np.nan
    frame.loc[7, "time_seconds"] = np.nan
    result = build_models(frame, "time_seconds", "temperature_celsius")
    assert result["n"] == result["linear"]["n"] == result["exponential"]["n"] == 19
    assert {4, 8}.isdisjoint(p["row"] for p in result["points"])


def test_too_few_rows_gives_no_models_or_a_reason():
    tiny = pd.DataFrame({"x": [1.0, 2.0], "y": [3.0, 2.0]})
    assert build_models(tiny, "x", "y")["available"] is False
    five = pd.DataFrame({"x": np.arange(5.0), "y": [9.0, 7, 6, 5.5, 5.2]})
    result = build_models(five, "x", "y")
    assert result["linear"]["available"] and not result["exponential"]["available"]
    assert result["comparison"]["available"] is False


def test_huge_values_are_refused():
    frame = pd.DataFrame({"x": np.arange(8.0), "y": [1e308, -1e308, 1e308, 1, 2, 3, 4, 5]})
    result = build_models(frame, "x", "y")
    assert result["available"] is False and "Rescale" in result["reason"]
    json.dumps(result, allow_nan=False)


# ------------------------------------------------------------------ comparison

def test_demo_comparison_numbers_and_neutral_wording():
    result = demo_models()
    assert result["linear"]["rmse"] == pytest.approx(2.1896, abs=1e-4)
    assert result["exponential"]["rmse"] == pytest.approx(0.1565, abs=1e-4)
    assert result["comparison"]["delta_aicc"] == pytest.approx(-107.73, abs=0.01)
    text = " ".join(result["comparison"]["statements"]).lower()
    assert "does not show that either model is correct" in text
    assert "one more fitted parameter" in text
    for banned in ("best", "superior", "better model", "proves", "significant"):
        assert banned not in text


def test_aicc_matches_hand_formula():
    linear = demo_models()["linear"]
    n, k = 21, 3  # slope, intercept, error variance
    expected = n * math.log(linear["sse"] / n) + 2 * k + 2 * k * (k + 1) / (n - k - 1)
    assert linear["aicc"] == pytest.approx(expected)


def test_comparison_can_favour_the_line_or_be_undecided():
    """Never assumes the exponential wins: on near-straight noisy data it must not claim so."""
    outcomes = set()
    for seed in range(40):
        x = np.arange(15.0)
        y = 100 - 1.5 * x - 0.01 * x**2 + np.random.default_rng(seed).normal(0, 0.8, x.size)
        comparison = build_models(pd.DataFrame({"x": x, "y": y}), "x", "y")["comparison"]
        if comparison["available"]:
            text = " ".join(comparison["statements"])
            if "does not separate" in text:
                outcomes.add("undecided")
            elif "lower for the linear" in text:
                outcomes.add("linear")
    assert {"linear", "undecided"} <= outcomes


# ------------------------------------------------------------------ residuals

def test_residuals_are_actual_minus_predicted():
    result = demo_models()
    for point, actual in zip(result["points"], DEMO.temperature_celsius):
        assert point["actual"] == actual
    x = DEMO.time_seconds.to_numpy(float)
    slope = values(result["linear"])["slope"]
    intercept = values(result["linear"])["intercept"]
    assert [p["linear_predicted"] for p in result["points"]] == pytest.approx(list(intercept + slope * x))


def test_demo_residual_screen_flags_the_line_only():
    residuals = demo_models()["residuals"]
    assert {f["code"] for f in residuals["linear"]["flags"]} == {"long_runs", "neighbour_correlation"}
    assert residuals["linear"]["runs"] == 3 and residuals["linear"]["highlight_rows"]
    assert residuals["exponential"]["flags"] == []


def test_screen_detects_changing_spread_and_large_residual():
    x = np.arange(20.0)
    spread = np.where(x < 10, 0.1, 2.0) * np.tile([1, -1], 10)
    codes = {f["code"] for f in diagnose_residuals(x, spread, np.arange(1, 21), 1.0)["flags"]}
    assert "changing_spread" in codes
    outlier = np.tile([0.1, -0.1], 10)
    outlier[7] = 9.0
    result = diagnose_residuals(x, outlier, np.arange(1, 21), 1.0)
    assert "large_residual" in {f["code"] for f in result["flags"]} and 8 in result["highlight_rows"]


def test_screen_orders_by_x_not_by_file_order():
    order = np.random.default_rng(1).permutation(21)
    shuffled = DEMO.iloc[order].reset_index(drop=True)
    result = build_models(shuffled, "time_seconds", "temperature_celsius")
    assert result["residuals"]["linear"]["runs"] == 3


def test_screen_needs_enough_residuals_and_ignores_rounding_noise():
    few = diagnose_residuals(np.arange(7.0), np.ones(7), np.arange(7), 1.0)
    assert few["screened"] is False and "at least 8" in few["reason"]
    noise = diagnose_residuals(np.arange(9.0), np.full(9, 1e-14), np.arange(9), 1e-14, scale=50)
    assert noise["screened"] is False


# ------------------------------------------------------------------ rates

def test_rates_match_hand_calculation_with_units_and_counts():
    # early slope -4 exactly (x 0..4), late slope -1 exactly (x 5..9)
    x = np.arange(10.0)
    y = np.where(x <= 4, 100 - 4 * x, 80 - x)
    rates = compare_rates(x, y, 4, ("min", "mL"))
    assert (rates["early"]["rate"], rates["late"]["rate"]) == pytest.approx((-4, -1))
    assert (rates["early"]["n"], rates["late"]["n"]) == (5, 5)
    assert (rates["early"]["x_start"], rates["early"]["x_end"], rates["late"]["x_start"]) == (0, 4, 5)
    assert rates["unit"] == "mL per min"
    assert "magnitude_ratio_early_to_late" not in rates  # the estimates are listed, never ranked
    assert rates["early"]["ci95"] is None and "exactly on a line" in rates["early"]["ci_reason"]


def test_demo_rates_are_disjoint_with_t_intervals():
    rates = demo_models()["rates"]
    early, late = rates["early"], rates["late"]
    assert (rates["split"], rates["split_source"]) == (600, "midpoint of the x range")
    assert (early["n"], late["n"]) == (11, 10) and early["x_end"] == 600 and late["x_start"] == 660
    x, y = DEMO.time_seconds.to_numpy(float), DEMO.temperature_celsius.to_numpy(float)
    assert early["rate"] == pytest.approx(np.polyfit(x[x <= 600], y[x <= 600], 1)[0])
    assert late["rate"] == pytest.approx(np.polyfit(x[x > 600], y[x > 600], 1)[0])
    assert (early["ci95"][1] - early["ci95"][0]) / 2 == pytest.approx(2.262157 * early["std_error"], rel=1e-5)
    assert early["rate"] / late["rate"] == pytest.approx(1.969, abs=0.001)  # the calculation is unchanged
    assert "magnitude_ratio_early_to_late" not in rates and "difference_late_minus_early" not in rates


def test_rate_text_never_claims_significance_or_tests():
    rates = demo_models()["rates"]
    text = " ".join(rates["statements"])
    assert "No statistical test of the difference was performed" in text
    assert "cannot be called statistically significant" in text
    assert not {"p_value", "significant", "p"} & set(rates)


@pytest.mark.parametrize("split", [-5, 0, 1200, 5000])
def test_split_outside_the_data_is_refused(split):
    rates = demo_models(split=split)["rates"]
    assert rates["available"] is False and "between 0 and 1200" in rates["reason"]


def test_small_intervals():
    two = demo_models(split=60)["rates"]  # early has 2 rows
    assert two["available"] is False and "this one has 2 row(s)" in two["reason"]
    four = demo_models(split=180)["rates"]  # early has 4 rows: rate but no interval
    assert four["early"]["rate"] is not None and four["early"]["ci95"] is None
    assert "fewer than 5" in four["early"]["ci_reason"]
    assert four["late"]["ci95"] is not None


def test_opposite_signs_are_listed_without_comment():
    x = np.arange(12.0)
    rates = compare_rates(x, np.concatenate([x[:6] ** 1.0, 20 - x[6:]]), 5, UNITS)
    assert rates["early"]["rate"] > 0 > rates["late"]["rate"]
    text = " ".join(rates["statements"])
    assert "Estimated sample rates" in text and "does not compare" in text and "opposite signs" not in text

@pytest.mark.parametrize(
    "name, unit", [("time_seconds", "s"), ("temperature_celsius", "°C"), ("length_mm", "mm"),
                   ("reaction_time_ms", "ms"), ("response", None), ("group_a", None), ("s", None)],
)
def test_unit_inference_is_conservative(name, unit):
    assert infer_unit(name) == unit


def test_units_can_be_overridden_and_unknown_units_are_stated():
    result = demo_models(x_unit="sec", y_unit="deg C")
    assert result["rates"]["unit"] == "deg C per sec"
    assert result["units"]["x"]["source"] == "entered by user"
    unknown = build_models(DEMO.rename(columns={"time_seconds": "t", "temperature_celsius": "reading"}), "t", "reading")
    assert unknown["rates"]["unit"] == "reading per t"
    assert "no unit known" in unknown["units"]["y"]["source"]


# ------------------------------------------------------------------ API, AI context, report

def demo_analysis(client):
    project = client.post("/api/demo").json()
    dataset = client.get(f"/api/projects/{project['id']}/datasets").json()[0]
    return project, client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()


def test_analysis_includes_models_and_settings_can_be_changed(client):
    _, analysis = demo_analysis(client)
    assert analysis["results"]["models"]["exponential"]["available"]
    url = f"/api/analyses/{analysis['id']}/models"
    updated = client.put(url, json={"asymptote": "zero", "split": 300, "y_unit": "degC"}).json()
    models = updated["results"]["models"]
    assert models["exponential"]["asymptote"] == "zero" and models["rates"]["split"] == 300
    assert models["rates"]["unit"] == "degC per s"
    assert client.get(f"/api/analyses/{analysis['id']}").json()["results"]["models"] == models  # persisted
    # statistics from the original analysis are untouched
    assert updated["statistics"] == analysis["statistics"]


@pytest.mark.parametrize(
    "body", [{"asymptote": "other"}, {"split": "abc"}, {"x_unit": "u" * 31}, {"unknown": 1}]
)
def test_model_settings_are_validated(client, body):
    _, analysis = demo_analysis(client)
    assert client.put(f"/api/analyses/{analysis['id']}/models", json=body).status_code == 422


def test_non_finite_split_is_rejected(client):
    _, analysis = demo_analysis(client)
    response = client.put(
        f"/api/analyses/{analysis['id']}/models", content='{"split": Infinity}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


def test_single_column_analysis_has_no_models(client, project):
    dataset = upload(client, project["id"], "v\n1\n2\n3\n").json()
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    assert analysis["results"]["models"] is None
    response = client.put(f"/api/analyses/{analysis['id']}/models", json={})
    assert response.status_code == 422 and response.json()["error"]["code"] == "no_trend"
    assert client.put("/api/analyses/999/models", json={}).status_code == 404


def test_analysis_saved_before_this_feature_can_be_upgraded(client):
    from app.models import Analysis

    _, analysis = demo_analysis(client)
    with client.app.state.session_factory() as db:
        stored = db.get(Analysis, analysis["id"])
        stored.results = {k: v for k, v in stored.results.items() if k != "models"}
        db.commit()
    assert "models" not in client.get(f"/api/analyses/{analysis['id']}").json()["results"]
    upgraded = client.put(f"/api/analyses/{analysis['id']}/models", json={}).json()
    assert upgraded["results"]["models"]["available"]


def test_changing_model_settings_makes_the_interpretation_stale(client):
    _, analysis = demo_analysis(client)
    interpreted = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()
    assert interpreted["interpretation"]["stale"] is False
    url = f"/api/analyses/{analysis['id']}/models"
    assert client.put(url, json={}).json()["interpretation"]["stale"] is False  # same settings
    assert client.put(url, json={"split": 300}).json()["interpretation"]["stale"] is True


class Capture(LLMProvider):
    name = model = "fake"

    def __init__(self):
        self.prompts = []

    def complete_json(self, system, messages, schema):
        self.prompts.append(system + messages[-1]["content"])
        raise RuntimeError("stop after capturing the prompt")


def test_ai_receives_model_summaries_but_no_rows(client):
    project, analysis = demo_analysis(client)
    provider = Capture()
    client.app.state.ai = AIService(provider, 100, require_consent=False, allow_result_text=True)
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    client.post(f"/api/projects/{project['id']}/assistant", json={"message": "What does my data show?"})
    assert len(provider.prompts) == 2
    for prompt in provider.prompts:
        assert "early_late_rates" in prompt and "residual_pattern_flags" in prompt
        for leaked in ('"points"', '"actual"', "linear_predicted", "highlight_rows", "76.3"):
            assert leaked not in prompt, leaked
    assert "never call a model correct" in provider.prompts[0]
    assert "points" not in summary_for_ai(demo_models())


def test_offline_interpretation_reports_fit_and_rates_but_stays_inconclusive(client):
    _, analysis = demo_analysis(client)
    content = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]["content"]
    text = json.dumps(content)
    assert "Exponential decay fit" in text and "No statistical test of the difference was performed" in text
    assert content["hypothesis_assessment"]["verdict"] == "inconclusive"


def test_report_contains_models_rates_and_caveats(client):
    project, _ = demo_analysis(client)
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = {s["key"]: s["content"] for s in report["content"]["sections"]}
    for fragment in ("### Model comparison", "Exponential decay", "0.156483", "### Residual screening",
                     "### Early and late rates", "°C per s", "| 11 |", "| 10 |", "No statistical test"):
        assert fragment in sections["analysis"], fragment
    assert "### Descriptive statistics" in sections["results"] and "### Model comparison" not in sections["results"]
    assert "AICc is computed" in sections["methodology"]
    assert "does not establish scientific validity" in sections["limitations"]
    assert "SIMULATED" in sections["results"]


@pytest.mark.parametrize(
    "sentence, flagged",
    [
        ("The exponential model is the best model for cooling.", True),
        ("This is clearly the correct model.", True),
        ("The exponential fit is superior.", True),
        ("This does not show it is the correct model.", False),
        ("The exponential has a lower RMSE on these rows.", False),
    ],
)
def test_integrity_screen_flags_model_superiority_claims(sentence, flagged):
    assert any("best or correct" in w for w in integrity.screen({"summary": sentence})) is flagged


@pytest.mark.parametrize(
    "question, expected",
    [("What is a residual plot?", "A residual is"), ("How does exponential decay work?", "LabMate's decay model"),
     ("What does RMSE mean?", "RMSE is the typical"), ("What is a confidence interval?", "A 95% confidence")],
)
def test_offline_assistant_explains_new_concepts(question, expected):
    from app.services.assistant_service import offline_answer

    assert offline_answer(question, {"project": {}}).answer.startswith(expected)
