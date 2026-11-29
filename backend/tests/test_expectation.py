"""The recorded expectation: a prediction kept alongside results. It never produces a verdict.

All data are synthetic and every model is fake.
"""

import json

import numpy as np
import pytest
from conftest import share_all, upload

from app.services.ai_providers import LLMProvider, ProviderError
from app.services.ai_service import AIService

LISTS = ("observations", "variable_relationships", "alternative_explanations", "potential_experimental_errors",
         "limitations", "follow_up_experiments")
MODEL_REASONING = "ZZ the data prove evaporation causes it"


class Says(LLMProvider):
    name = model = "fake"

    def __init__(self, verdict):
        self.verdict, self.sent = verdict, []

    def complete_json(self, system, messages, schema):
        self.sent.append(json.dumps(messages))  # the project data, without the fixed instructions
        body = {key: ["a"] for key in LISTS} | {key: "a" for key in ("summary", "possible_interpretation", "uncertainty")}
        return json.dumps(body | {"hypothesis_assessment": {"verdict": self.verdict, "reasoning": MODEL_REASONING}})


X = np.arange(20.0)


def noise(seed, scale=1.0, n=20):
    return np.random.default_rng(seed).normal(0, scale, n)


RISING = 5 + 2 * X + noise(1)
FALLING = 50 - 2 * X + noise(2)


def setup(client, x=X, y=RISING, hypothesis="Height increases over time.", expect="increase", axes=("time_s", "height_cm"),
          columns=("time_s", "height_cm")):
    project = client.post("/api/projects", json={"title": "t", "research_question": "q?", "hypothesis": hypothesis}).json()
    rows = "".join(f"{float(a)},{float(b)}\n" for a, b in zip(x, y))
    dataset = share_all(client, upload(client, project["id"], ",".join(columns) + "\n" + rows).json())
    if expect:
        response = record(client, dataset, expect, *axes)
        assert response.status_code == 200, response.text
        dataset = response.json()
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    return project, dataset, analysis


def record(client, dataset, direction, x="time_s", y="height_cm"):
    return client.put(f"/api/datasets/{dataset['id']}/expectation", json={"x": x, "y": y, "direction": direction})


def interpret(client, analysis, verdict="supports"):
    provider = Says(verdict)
    client.app.state.ai = AIService(provider, 1000, require_consent=False, allow_result_text=True)
    response = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    assert response.status_code == 200, response.text
    return response.json()["interpretation"], provider


def shown(result):
    return result["content"]["hypothesis_assessment"]["verdict"]


def why(result):
    return " ".join(result["screening"]["reasons"])


# ---------------------------------------------------------------- recording the expectation

@pytest.mark.parametrize("body", [
    {"x": "time_s", "y": "time_s", "direction": "increase"}, {"x": "time_s", "y": "nope", "direction": "increase"},
    {"x": "time_s", "y": "label", "direction": "increase"}, {"x": "time_s", "y": "height_cm", "direction": "up"},
    {"x": "time_s", "y": "height_cm"}, {"x": "time_s", "y": "height_cm", "direction": "increase", "extra": 1},
])
def test_invalid_expectations_are_refused(client, project, body):
    dataset = upload(client, project["id"], "time_s,height_cm,label\n1,2,a\n2,3,b\n3,5,c\n").json()
    assert client.put(f"/api/datasets/{dataset['id']}/expectation", json=body).status_code == 422


def test_recording_before_or_after_results_is_remembered(client, project):
    dataset = upload(client, project["id"], "time_s,height_cm\n1,2\n2,3\n3,5\n").json()
    first = record(client, dataset, "increase").json()["meta"]["expectation"]
    assert first["recorded_after_results"] is False and first["recorded_at"]
    client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    unchanged = record(client, dataset, "increase").json()["meta"]["expectation"]
    assert unchanged == first  # saving the same prediction again does not rewrite its history
    changed = record(client, dataset, "decrease").json()["meta"]["expectation"]
    assert changed["recorded_after_results"] is True
    cleared = client.delete(f"/api/datasets/{dataset['id']}/expectation").json()["meta"]
    assert cleared.get("expectation") is None
    assert record(client, dataset, "increase").json()["meta"]["expectation"]["recorded_after_results"] is True


def discussion(client, project):
    report = client.post(f"/api/projects/{project['id']}/reports").json()["content"]
    return next(s["content"] for s in report["sections"] if s["key"] == "discussion")


def test_a_late_expectation_is_disclosed(client):
    _, dataset, analysis = setup(client, expect=None)
    record(client, dataset, "increase")
    result, _ = interpret(client, analysis)
    assert shown(result) == "inconclusive" and "after results" in result["screening"]["note"]


def test_the_recorded_expectation_is_never_sent_to_the_model(client):
    _, _, analysis = setup(client)
    result, provider = interpret(client, analysis)
    assert "recorded_expectation" not in provider.sent[0] and '"direction": "increase"' not in provider.sent[0]
    assert result["screening"]["expectation"]["direction"] == "increase"  # kept locally, beside the result


def test_an_expectation_about_unshared_columns_is_left_out(client):
    _, dataset, analysis = setup(client)
    client.put(f"/api/datasets/{dataset['id']}/ai-sharing", json={"columns": ["time_s"]})
    result, provider = interpret(client, analysis)
    assert "height_cm" not in provider.sent[0]
    assert result["screening"]["expectation"] is None and result["screening"]["description"] is None


def test_changing_the_expectation_marks_the_interpretation_out_of_date(client):
    _, dataset, analysis = setup(client)
    interpret(client, analysis)
    fresh = lambda: client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]["stale"]  # noqa: E731
    assert fresh() is False
    record(client, dataset, "decrease")
    assert fresh() is True


def test_offline_interpretation_stays_inconclusive_and_has_no_screening(client):
    project, _, analysis = setup(client)
    result = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    assert result["provenance"]["source"] == "local_fallback" and shown(result) == "inconclusive"
    assert "screening" not in result and "inconclusive" in discussion(client, project)


def test_a_failed_live_request_does_not_get_a_verdict(client):
    class Down(LLMProvider):
        name = model = "fake"

        def complete_json(self, *args):
            raise ProviderError("down")

    _, _, analysis = setup(client)
    client.app.state.ai = AIService(Down(), 100, require_consent=False, allow_result_text=True)
    result = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    assert shown(result) == "inconclusive" and "screening" not in result
