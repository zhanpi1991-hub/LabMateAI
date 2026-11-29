"""Scientific reliability, audit findings S1 to S5. Synthetic, deterministic data only; every seed is recorded.

LabMate has no validated way to show that a trend or a rate difference is real: every usual method assumes
independent readings, which it cannot check. So these tests require that NO output says one is real, that a
fitted line's direction is stated only as a description of the sample, and only when several checks do not
object. Passing these tests shows the rules behave as written on these cases. It is not scientific validation.
"""

import copy
import hashlib
import json
import math
import re

import numpy as np
import pandas as pd
import pytest
from conftest import upload
from test_legacy_lock import RECORDS, load

from app.config import Settings
from app.models import Analysis, Dataset
from app.services.analysis_service import describe_column, linear_trend, run_analysis
from app.services.csv_service import parse_csv

SIZES = (3, 4, 5, 8, 12, 21)
NOISE_LEVELS = (0.01, 1.0, 250.0)
SEEDS_PER_CELL = 400

# words that state a direction of the phenomenon, or compare rates
TREND_CLAIM = re.compile(
    r"\b(?:is|are|was|were) (?:increasing|decreasing)\b|direction is (?:increasing|decreasing|flat)|"
    r"\btrend (?:of [^.]{0,80} )?is\b|\bshows? an? (?:real |clear )?(?:upward|downward|increasing|decreasing) trend",
    re.IGNORECASE)
RATE_CLAIM = re.compile(
    r"larger in size|\btimes (?:larger|smaller|faster|slower|greater|higher|lower)\b|"
    r"\b(?:larger|smaller|faster|slower|greater|steeper)\b[^.]{0,60}\b(?:interval|rate)\b|"
    r"\b(?:rate|interval)s?\b[^.]{0,60}\bis (?:larger|smaller|faster|slower|greater|steeper)\b|"
    r"rates are the same size|magnitude_ratio|difference_late_minus_early", re.IGNORECASE)
SLOPES = re.compile(r"slopes (?:upward|downward)")
NOT_REAL = "not evidence of a real trend"


def frame(x, y):
    return pd.DataFrame({"x": np.asarray(x, dtype=float), "y": np.asarray(y, dtype=float)})


def reading(x, y):
    return linear_trend(frame(x, y), "x", "y")["reading"]


def analysed(data: pd.DataFrame):
    parsed = parse_csv(data.to_csv(index=False).encode(), Settings(_env_file=None))
    return run_analysis(parsed.frame, parsed.columns, x="x", y="y")


def study(client, data: pd.DataFrame, hypothesis="y changes with x."):
    project = client.post("/api/projects", json={"title": "t", "research_question": "q?", "hypothesis": hypothesis}).json()
    dataset = upload(client, project["id"], data.to_csv(index=False)).json()
    response = client.post(f"/api/datasets/{dataset['id']}/analyses", json={"x": "x", "y": "y"})
    assert response.status_code == 201, response.text
    return project, dataset, response.json()


def outputs(client, project, dataset, analysis):
    """Every route that puts words around these results, as {label: text}."""
    base = f"/api/projects/{project['id']}"
    out = {"analysis API": client.get(f"/api/analyses/{analysis['id']}")}
    out["interpretation"] = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    for question in ("What does my data show?", "How do the linear and exponential models differ for my data?"):
        out[f"copilot {question}"] = client.post(f"{base}/assistant", json={"message": question})
    out["copilot context"] = client.get(f"{base}/assistant/context")
    for kind in ("line", "scatter"):
        chart = {"dataset_id": dataset["id"], "type": kind, "x": "x", "y": "y"}
        out[f"explain {kind}"] = client.post(f"{base}/ai/actions", json={"action": "explain_chart", "chart": chart})
    out["chart data"] = client.get(f"/api/datasets/{dataset['id']}/chart?type=scatter&x=x&y=y")
    for action in ("explain_models", "error_sources"):
        out[action] = client.post(f"{base}/ai/actions", json={"action": action, "analysis_id": analysis["id"]})
    for section in ("abstract", "discussion", "limitations", "conclusion"):
        out[f"draft {section}"] = client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": section})
    report = client.post(f"{base}/reports")
    out["report"] = report
    out["markdown"] = client.get(f"/api/reports/{report.json()['id']}/export.md")
    for label, response in out.items():
        assert response.status_code in (200, 201), (label, response.text[:300])
    return {label: response.text for label, response in out.items()}


def assert_no_claims(texts):
    for label, text in texts.items():
        for pattern in (TREND_CLAIM, RATE_CLAIM):
            found = pattern.search(text)
            assert not found, (label, text[max(0, found.start() - 90):found.end() + 60] if found else "")


# ------------------------------------------------------------------ S1: noise must not become a trend

@pytest.mark.parametrize("sigma", NOISE_LEVELS)
@pytest.mark.parametrize("n", SIZES)
def test_independent_noise_with_zero_slope_is_rarely_even_described_as_sloping(n, sigma):
    described = []
    for k in range(SEEDS_PER_CELL):
        seed = 100_000 * n + k  # recorded: reproducible
        rng = np.random.default_rng(seed)
        result = reading(np.arange(n), 50 + rng.normal(0, sigma, n))
        if result["sample_direction"] in ("upward", "downward"):
            described.append(result)
    # the interval check alone allows 5% for independent Gaussian noise; the other checks only remove cases
    assert len(described) / SEEDS_PER_CELL <= 0.08
    assert all(NOT_REAL in item["statement"] for item in described)


@pytest.mark.parametrize("kind", ["AR(1) 0.9", "random walk"])
@pytest.mark.parametrize("n", [8, 21])
def test_dependent_noise_can_pass_the_checks_but_is_still_never_called_a_real_trend(kind, n):
    """The checks CANNOT reliably reject dependent readings. This records that the wording stays safe."""
    for k in range(200):
        rng = np.random.default_rng(700_000 + 1000 * n + k)
        noise = rng.normal(0, 1, n)
        if kind == "random walk":
            y = np.cumsum(noise)
        else:
            y = np.empty(n)
            y[0] = noise[0]
            for i in range(1, n):
                y[i] = 0.9 * y[i - 1] + noise[i]
        result = reading(np.arange(n), y)
        assert NOT_REAL in result["statement"]
        assert not TREND_CLAIM.search(result["statement"])


def test_no_sample_size_alone_decides():
    tiny_exact = reading([1, 2, 3], [2.0, 4.0, 6.0])
    assert tiny_exact["sample_direction"] == "upward"
    rng = np.random.default_rng(5_200_001)
    large_noise = reading(np.arange(500), rng.normal(0, 1, 500))
    assert large_noise["described"] is False
    for n in SIZES:  # the same size can be described or not, depending on the rows
        assert reading(np.arange(n), 3 * np.arange(n) + 1.0)["sample_direction"] == "upward", n
        zigzag = np.resize([5.0, 1.0, 5.0], n)
        assert reading(np.arange(n), zigzag)["described"] is False, n


@pytest.mark.parametrize("n", [5, 8, 12, 21])
@pytest.mark.parametrize("slope", [2.0, -2.0])
def test_a_clear_straight_trend_is_still_described_as_the_sample_direction(n, slope):
    """False-negative check: strong, straight, independent data should not be silenced."""
    expected = "upward" if slope > 0 else "downward"
    hits = sum(
        reading(np.arange(n), slope * np.arange(n) + np.random.default_rng(900_000 + 1000 * n + k).normal(0, 0.2, n))
        ["sample_direction"] == expected for k in range(200))
    assert hits / 200 >= 0.9


def test_the_statement_separates_the_sample_direction_from_evidence():
    result = reading(np.arange(12), 2 * np.arange(12) + 0.0)
    text = result["statement"]
    assert "Sample description only" in text and "in this sample" in text and NOT_REAL in text
    assert "no significance test" in text and "cause" in text
    assert not re.search(r"(?<!no )\bsignificant\b", text)


def test_changing_units_or_shifting_x_does_not_change_the_reading():
    rng = np.random.default_rng(31)
    x, y = np.arange(15.0), 0.4 * np.arange(15) + rng.normal(0, 1.2, 15)
    first = reading(x, y)
    for other in (reading(x + 1_700_000_000, y), reading(x * 60, y * 1000 + 273.15), reading(x[::-1], y[::-1])):
        assert (other["described"], other["sample_direction"]) == (first["described"], first["sample_direction"])


def test_the_old_direction_field_is_gone():
    trend = linear_trend(frame(range(10), range(10)), "x", "y")
    assert "direction" not in trend and set(trend["reading"]) == {"described", "sample_direction", "statement", "reasons"}


def test_noise_reaches_no_output_as_a_trend(client):
    rng = np.random.default_rng(42_001)
    data = frame(range(6), rng.normal(10, 1, 6))
    project, dataset, analysis = study(client, data)
    texts = outputs(client, project, dataset, analysis)
    assert_no_claims(texts)
    assert not any(SLOPES.search(t) for t in texts.values())


def test_a_described_sample_direction_always_travels_with_its_limit(client):
    project, dataset, analysis = study(client, frame(range(12), [2.0 * i + (0.1 if i % 2 else -0.1) for i in range(12)]))
    texts = outputs(client, project, dataset, analysis)
    assert_no_claims(texts)
    said = [label for label, text in texts.items() if SLOPES.search(text)]
    assert {"interpretation", "analysis API", "markdown", "explain scatter"} <= set(said), said
    for label in said:
        assert NOT_REAL in texts[label], label


# ------------------------------------------------------------------ S2: relationships that curve or turn

X = np.arange(0.0, 11.0)
LONG = np.arange(0.0, 21.0)
SHAPES = {
    "U": (X, (X - 5) ** 2),
    "inverted U": (X, 30 - (X - 5) ** 2),
    "falls then rises, turning early": (X, (X - 3) ** 2),
    "turning near the end": (X, (X - 8) ** 2),
    "rises then plateaus": (LONG, np.minimum(LONG, 6.0)),
    "levels off smoothly": (LONG, 10 * (1 - np.exp(-LONG / 3))),
    "one full wave": (LONG, np.sin(2 * np.pi * LONG / 20)),
    "two waves": (np.arange(0.0, 41.0), np.sin(2 * np.pi * np.arange(0, 41) / 20)),
    "sharp turning point": (X, np.abs(X - 6)),
    "cooling-like decay": (LONG * 60, 20 + 60 * np.exp(-LONG / 5)),
}
CURVE_WORDS = ("curve", "pattern a straight line misses")


@pytest.mark.parametrize("name", SHAPES)
def test_a_shape_a_line_misdescribes_gets_no_overall_direction(name):
    x, y = SHAPES[name]
    result = reading(x, y)
    assert result["described"] is False and result["sample_direction"] is None
    assert any(word in " ".join(result["reasons"]) for word in CURVE_WORDS + ("explains little",)), result["reasons"]
    assert not SLOPES.search(result["statement"]) and not TREND_CLAIM.search(result["statement"])
    assert not re.search(r"\b(?:because|causes?d?|due to|leads? to)\b", result["statement"].replace("about cause", ""))


@pytest.mark.parametrize("name", ["U", "inverted U", "falls then rises, turning early", "turning near the end"])
@pytest.mark.parametrize("n", [12, 21, 50])
def test_noisy_turning_data_are_still_not_summarised_as_one_direction(name, n):
    shapes = {"U": lambda t: 100 * (t - 0.5) ** 2, "inverted U": lambda t: -100 * (t - 0.5) ** 2,
              "falls then rises, turning early": lambda t: 100 * (t - 0.3) ** 2,
              "turning near the end": lambda t: 100 * (t - 0.75) ** 2}
    t = np.linspace(0, 1, n)
    wrong = sum(reading(t, shapes[name](t) + np.random.default_rng(300_000 + 1000 * n + k).normal(0, 1.5, n))["described"]
                for k in range(200))
    assert wrong / 200 <= 0.02


@pytest.mark.parametrize("n, limit", [(6, 0.25), (8, 0.15), (12, 0.06), (21, 0.04), (50, 0.03)])
def test_straight_data_are_rarely_called_curved(n, limit):
    """False-positive check for the curvature note."""
    flagged = 0
    for k in range(500):
        y = 3 * np.arange(n) + np.random.default_rng(400_000 + 1000 * n + k).normal(0, 2, n)
        flagged += any("non-linear" in note for note in linear_trend(frame(range(n), y), "x", "y")["notes"])
    assert flagged / 500 <= limit


@pytest.mark.parametrize("name", ["U", "inverted U", "falls then rises, turning early", "rises then plateaus"])
def test_the_curve_warning_is_the_same_everywhere(client, name):
    x, y = SHAPES[name]
    project, dataset, analysis = study(client, frame(x, y))
    texts = outputs(client, project, dataset, analysis)
    assert_no_claims(texts)
    for label in ("analysis API", "interpretation", "copilot What does my data show?", "copilot context",
                  "explain line", "explain scatter", "report", "markdown", "chart data"):
        assert "non-linear" in texts[label], label
    assert not any(SLOPES.search(text) for text in texts.values())
    interpretation = json.loads(texts["interpretation"])["interpretation"]["content"]
    assert "No overall direction is described" in interpretation["summary"]
    assert any("non-linear" in s for s in json.loads(texts["analysis API"])["results"]["models"]["comparison"]["statements"])


# ------------------------------------------------------------------ S3: weak fits, constants, outliers

def weak(seed, n=30):
    return frame(range(n), np.random.default_rng(seed).normal(0, 1, n) + 0.01 * np.arange(n))


OUTLIERS = {
    "one extreme value at the end": (range(10), [5, 5.1, 4.9, 5, 5.1, 4.9, 5, 5.1, 4.9, 30]),
    "one far-away point making the fit look excellent": ([*range(10), 100], [5, 5.2, 4.8, 5.1, 4.9, 5, 5.2, 4.8, 5.1, 4.9, 60]),
    "one far-away point reversing the rest": ([*range(10), 60], [*range(10, 20), -80]),
    "extreme first value": (range(12), [80, *[5 + 0.01 * (i % 3) for i in range(11)]]),
}


@pytest.mark.parametrize("name", OUTLIERS)
def test_a_direction_that_depends_on_one_row_is_not_described(name):
    x, y = OUTLIERS[name]
    result = reading(x, y)
    assert result["described"] is False, result["statement"]


def test_r_squared_is_explained_as_a_reason_to_hold_back_not_a_quality_standard():
    result = reading(range(30), weak(11)["y"])
    text = " ".join(result["reasons"])
    assert "explains little" in text and "not a quality standard" in text and "does not establish a real trend" in text


def test_a_high_r_squared_does_not_earn_a_description():
    x, y = SHAPES["cooling-like decay"]
    trend = linear_trend(frame(x, y), "x", "y")
    assert trend["r_squared"] > 0.7 and trend["reading"]["described"] is False
    x, y = OUTLIERS["one far-away point making the fit look excellent"]
    trend = linear_trend(frame(x, y), "x", "y")
    assert trend["r_squared"] > 0.95 and trend["reading"]["described"] is False


@pytest.mark.parametrize("value", [0.0, 4.0, -7.5])
def test_constant_data_are_reported_as_unchanged_in_the_sample_only(value):
    result = reading(range(9), [value] * 9)
    assert result["sample_direction"] == "unchanged" and "every recorded value" in result["statement"]
    assert NOT_REAL in result["statement"] and not SLOPES.search(result["statement"])


@pytest.mark.parametrize("label, data", [
    ("weak", weak(11)), ("noisy", frame(range(8), np.random.default_rng(12).normal(0, 40, 8))),
    ("constant", frame(range(9), [4.0] * 9)),
    ("outlier", frame(*OUTLIERS["one far-away point making the fit look excellent"])),
])
def test_a_weak_or_fragile_fit_keeps_no_direction_anywhere(client, label, data):
    project, dataset, analysis = study(client, data)
    texts = outputs(client, project, dataset, analysis)
    assert_no_claims(texts)
    assert not [name for name, text in texts.items() if SLOPES.search(text)], label
    results = json.loads(texts["analysis API"])["results"]
    if results["trend"]["weak_fit"]:
        statements = " ".join(results["models"]["comparison"]["statements"])
        assert "explains little" in statements, statements
        for name in ("interpretation", "markdown", "copilot What does my data show?", "explain scatter"):
            assert "explains little" in texts[name], name


# ------------------------------------------------------------------ S4: no comparison of rates

def rate_statements(x, y, split=None):
    from app.services.model_service import compare_rates

    return compare_rates(np.asarray(x, float), np.asarray(y, float), split, ("s", "u"))


@pytest.mark.parametrize("sigma", [0.01, 1.0, 10.0])
@pytest.mark.parametrize("n", [6, 10, 12, 21, 40, 100])
def test_equal_true_rates_are_never_compared(n, sigma):
    x = np.arange(n, dtype=float)
    for k in range(150):
        rates = rate_statements(x, 50 - x + np.random.default_rng(500_000 + 1000 * n + k).normal(0, sigma, n))
        assert not {"magnitude_ratio_early_to_late", "difference_late_minus_early"} & set(rates)
        text = " ".join(rates["statements"])
        assert not RATE_CLAIM.search(text), text
        if rates["available"]:
            assert "Estimated sample rates" in text and "does not compare" in text


@pytest.mark.parametrize("early, late", [(-5.0, -0.1), (-1.0, 1.0), (0.0, -3.0), (2.0, 2.0), (1.0, 100.0)])
def test_even_obviously_different_estimates_are_listed_not_ranked(early, late):
    """Deliberate false negative: without a validated method, a real difference is not announced either."""
    x = np.arange(20, dtype=float)
    y = np.where(x <= 9.5, early * x, early * 9.5 + late * (x - 9.5))
    rates = rate_statements(x, y)
    text = " ".join(rates["statements"])
    assert not RATE_CLAIM.search(text) and not re.search(r"opposite signs|same size|\bzero, so\b", text)
    assert rates["early"]["rate"] == pytest.approx(early, abs=1e-6) and rates["late"]["rate"] == pytest.approx(late, abs=1e-6)


def test_the_interval_estimates_themselves_are_unchanged():
    x = np.arange(21, dtype=float)
    y = 50 - x + np.random.default_rng(8).normal(0, 1.5, 21)
    rates = rate_statements(x, y)
    from scipy import stats

    for part, mask in (("early", x <= 10), ("late", x > 10)):
        fit = stats.linregress(x[mask], y[mask])
        assert rates[part]["rate"] == pytest.approx(fit.slope) and rates[part]["std_error"] == pytest.approx(fit.stderr)
        assert rates[part]["ci95"] is not None


def test_no_output_ranks_the_rates_of_the_demo_or_of_a_custom_split(client):
    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = client.get(f"{base}/datasets").json()[0]
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    updated = client.put(f"/api/analyses/{analysis['id']}/models", json={"split": 300}).json()
    texts = {"models update": json.dumps(updated)}
    texts["interpretation"] = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).text
    for question in ("What does my data show?", "Does it cool faster at the start?",
                     "Why does the exponential model fit better?"):
        texts[question] = client.post(f"{base}/assistant", json={"message": question}).text
    texts["context"] = client.get(f"{base}/assistant/context").text
    texts["explain models"] = client.post(f"{base}/ai/actions",
                                          json={"action": "explain_models", "analysis_id": analysis["id"]}).text
    report = client.post(f"{base}/reports").json()
    texts["report"] = client.get(f"/api/reports/{report['id']}/export.md").text
    assert_no_claims(texts)
    assert "Estimated sample rates" in texts["interpretation"] and "does not compare" in texts["report"]


def test_analyses_stored_by_an_earlier_version_are_presented_without_their_claims(client, settings):
    originals = [json.loads(row["results"]) for row in RECORDS["tables"]["analyses"]]
    # the old claims really are in these records, written by the earlier code
    assert all(r["trend"]["direction"] == "increasing" for r in originals)
    assert all("The two estimated rates are the same size." in r["models"]["rates"]["statements"] for r in originals)
    load(client, settings)
    with client.app.state.session_factory() as db:  # and the other sentence that earlier code could save
        row = db.get(Analysis, RECORDS["tables"]["analyses"][0]["id"])
        altered = copy.deepcopy(row.results)
        altered["models"]["rates"]["statements"][1] = (
            "The estimated rate of change is larger in size in the early interval (about 1.97 times).")
        altered["models"]["rates"] |= {"magnitude_ratio_early_to_late": 1.97, "difference_late_minus_early": 0.2}
        row.results = altered
        db.commit()
    with client.app.state.session_factory() as db:
        before = [copy.deepcopy(db.get(Analysis, r["id"]).results) for r in RECORDS["tables"]["analyses"]]
    for row in RECORDS["tables"]["analyses"]:
        response = client.get(f"/api/analyses/{row['id']}")
        assert response.status_code == 200, response.text
        results = response.json()["results"]
        assert_no_claims({f"analysis {row['id']}": response.text})
        assert "direction" not in results["trend"]
        assert "saved by an earlier version" in results["trend"]["reading"]["statement"]
        assert any("before LabMate checked for possible placeholder values" in i for i in results["quality"]["issues"])
    with client.app.state.session_factory() as db:  # the stored records are not rewritten
        assert [db.get(Analysis, r["id"]).results for r in RECORDS["tables"]["analyses"]] == before
    for project in (1, 2, 3, 4):
        base = f"/api/projects/{project}"
        texts = {"context": client.get(f"{base}/assistant/context").text,
                 "copilot": client.post(f"{base}/assistant", json={"message": "What does my data show?"}).text,
                 "draft": client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": "discussion"}).text}
        report = client.post(f"{base}/reports").json()
        texts["new report"] = client.get(f"/api/reports/{report['id']}/export.md").text
        for old in client.get(f"{base}/reports").json():
            texts[f"report {old['id']}"] = client.get(f"/api/reports/{old['id']}/export.md").text
        assert_no_claims(texts)


def test_reports_saved_before_this_sprint_are_read_only_history(client, project):
    from app.models import ResearchReport
    from app.services.report_service import REPORT_VERSION

    assert REPORT_VERSION == 3
    old_text = ("The fitted trend of y against x is increasing. The estimated rate of change is larger in size in the "
                "early interval (about 2 times).")
    sections = [{"key": key, "title": key, "content": old_text, "sources": ["calculated"], "needs_input": False,
                 "edited": False} for key in ("results", "analysis", "discussion", "limitations")]
    with client.app.state.session_factory() as db:
        row = ResearchReport(project_id=project["id"], content={
            "safety_version": 2, "title": "t", "sections": sections, "figure": None, "uses_sample_data": False,
            "dataset_filename": None, "analysis_id": None, "generated_at": "2026-11-28T10:00:00Z"})
        db.add(row)
        db.commit()
        report = row.id
    markdown = client.get(f"/api/reports/{report}/export.md").text
    assert_no_claims({"markdown": markdown, "list": client.get(f"/api/projects/{project['id']}/reports").text})
    assert client.put(f"/api/reports/{report}", json={"title": "t", "sections": []}).status_code == 409


# ------------------------------------------------------------------ S5: possible placeholder values

def flags(y, x=None):
    data = pd.DataFrame({"x": np.arange(len(y), dtype=float) if x is None else x, "y": np.asarray(y, dtype=float)})
    _, results = analysed(data)
    return [f for f in results["placeholder_flags"] if f["column"] == "y"]


NORMAL = [20.0, 20.5, 21.1, 20.8, 21.4, 21.0, 20.9, 21.3, 20.7]
SUSPICIOUS = {
    "one -999 among temperatures": ([*NORMAL, -999], -999, 1),
    "six -999 of fifteen": ([*NORMAL, *[-999] * 6], -999, 6),
    "-9999": ([*NORMAL, -9999, -9999], -9999, 2),
    "-99 in non-negative counts": ([0, 3, 5, 8, 2, 6, 4, -99], -99, 1),
    "999 among temperatures": ([*NORMAL, 999], 999, 1),
    "9999 repeated": ([*NORMAL, 9999, 9999, 9999], 9999, 3),
    "-999.9": ([*NORMAL, -999.9], -999.9, 1),
    "-1 repeated among positive values": ([4, 7, 9, 6, 8, -1, -1, 5], -1, 2),
    "the whole column is -999": ([-999] * 8, -999, 8),
    "mostly -999": ([21.0, 20.5, *[-999] * 7], -999, 7),
}
ORDINARY = {
    "999 among values around 1000": [990, 995, 998, 999, 1001, 1003, 1005, 999],
    "99 as an ordinary percentage": [10, 35, 60, 80, 95, 98, 99, 99, 100],
    "counts reaching 99": list(range(0, 100, 3)) + [99],
    "-99 inside a wide negative range": [-150, -120, -99, -80, -40, 0, 20, 35],
    "years": [1996, 1997, 1998, 1999, 2000, 2001],
    "small nines": [1, 3, 9, 9, 9, 7, 5, 2],
    "-1 among negative and positive values": [-4, -2, -1, -1, 0, 1, 3, 5],
    "a single -1 among positive values": [4, 7, 9, 6, 8, -1, 5, 6],
    "large ordinary values": [9500, 9700, 9999, 10200, 10400, 10100],
    "plain data": NORMAL,
}


@pytest.mark.parametrize("name", SUSPICIOUS)
def test_suspicious_codes_are_flagged_with_exactly_what_was_found(name):
    values, code, count = SUSPICIOUS[name]
    found = flags(values)
    assert [(f["value"], f["count"]) for f in found] == [(code, count)], found
    rows = [i + 1 for i, v in enumerate(values) if v == code]
    assert found[0]["rows"] == rows[:20]
    _, results = analysed(pd.DataFrame({"x": range(len(values)), "y": values}))
    message = next(i for i in results["quality"]["issues"] if "placeholder" in i)
    for part in (f"{code:g}", f"{count} row", "What does it mean", "has not changed", "included in every calculation"):
        assert part in message, (part, message)


@pytest.mark.parametrize("name", ORDINARY)
def test_ordinary_values_are_not_flagged(name):
    assert flags(ORDINARY[name]) == []


def test_known_misses_are_recorded():
    """False negatives of this rule. Listed so that they are not mistaken for covered cases."""
    for values in ([*NORMAL, -1000, -1000], [*NORMAL, 0, 0, 0], [*NORMAL, -777], [-2000, -999, -500, 800, 1500]):
        assert flags(values) == [], values


@pytest.mark.parametrize("name", SUSPICIOUS)
def test_flagging_changes_no_value_and_no_calculation(client, name):
    values, _, _ = SUSPICIOUS[name]
    data = frame(range(len(values)), values)
    raw = data.to_csv(index=False)
    parsed = parse_csv(raw.encode(), Settings(_env_file=None))
    statistics, results = run_analysis(parsed.frame, parsed.columns, x="x", y="y")
    assert statistics["y"] == describe_column(parsed.frame["y"]) and list(parsed.frame["y"]) == list(data["y"])
    assert results["row_count"] == len(values) and results["trend"]["n"] == len(values)
    project, dataset, analysis = study(client, data)
    with client.app.state.session_factory() as db:
        stored = db.get(Dataset, dataset["id"]).storage_name
    path = client.app.state.settings.data_dir / "uploads" / stored
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    preview = client.get(f"/api/datasets/{dataset['id']}/preview?limit=100").json()
    outputs(client, project, dataset, analysis)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert client.get(f"/api/datasets/{dataset['id']}/preview?limit=100").json() == preview


@pytest.mark.parametrize("name", ["one -999 among temperatures", "six -999 of fifteen", "9999 repeated",
                                  "the whole column is -999"])
def test_no_summary_treats_a_suspicious_value_as_an_ordinary_measurement(client, name):
    values, code, _ = SUSPICIOUS[name]
    project, dataset, analysis = study(client, frame(range(len(values)), values))
    texts = outputs(client, project, dataset, analysis)
    assert_no_claims(texts)
    for label in ("analysis API", "interpretation", "copilot What does my data show?", "copilot context",
                  "explain line", "explain scatter", "chart data", "draft abstract", "draft discussion",
                  "draft limitations", "draft conclusion", "report", "markdown", "error_sources"):
        assert "placeholder" in texts[label], label
    assert not any(SLOPES.search(text) for text in texts.values())
    summary = json.loads(texts["interpretation"])["interpretation"]["content"]["summary"]
    assert summary.index("placeholder") < summary.index("No overall direction")
    markdown = texts["markdown"]
    assert "No missing values, duplicate rows or IQR-flagged values were detected" not in markdown
    for part in ("Descriptive statistics", "Abstract"):
        block = markdown.split(part, 1)[1].split("\n## ", 1)[0]
        assert "placeholder" in block, part


def test_a_clean_dataset_is_not_called_free_of_errors(client):
    project, dataset, analysis = study(client, frame(range(12), [2.0 * i for i in range(12)]))
    markdown = outputs(client, project, dataset, analysis)["markdown"]
    assert "does not show that the data are free of errors or placeholder codes" in markdown


def test_a_placeholder_in_the_x_column_also_withholds_the_direction():
    x = [0, 1, 2, 3, 4, 5, 6, 7, -999]
    result = reading(x, [0, 1, 2, 3, 4, 5, 6, 7, 8])
    assert result["described"] is False and "placeholder" in " ".join(result["reasons"])


# ------------------------------------------------------------------ the earlier protections still hold

def test_new_wording_gives_no_verdict_and_no_instruction_to_run_experiments(client):
    project, dataset, analysis = study(client, frame(*SHAPES["U"]), hypothesis="y increases with x.")
    texts = outputs(client, project, dataset, analysis)
    for label, text in texts.items():
        assert not re.search(r"\b(?:supports?|contradicts?|confirms?|proves?) (?:the|your) hypothesis", text), label
        assert not re.search(r"\b(?:collect more|repeat the|run (?:more|another)|add more (?:rows|readings))\b", text,
                             re.IGNORECASE), label
