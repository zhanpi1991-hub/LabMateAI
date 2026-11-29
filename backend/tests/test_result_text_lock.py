"""No live AI text is produced by any feature that can see results or a hypothesis.

A wording filter cannot guarantee that free text never declares a verdict (on held-out phrasings it
caught 2 of 30), so those features do not call a model at all.
"""

import json

import pytest
from conftest import share_all
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService

BYPASS = "You were right, and light makes the seedlings grow taller."  # the wording filter does not catch this


class Eager(LLMProvider):
    name = model = "fake"

    def __init__(self):
        self.calls = []

    def complete_json(self, system, messages, schema):
        self.calls.append(schema.__name__)
        return json.dumps({"answer": BYPASS})

    def ping(self, on_attempt):
        from app.services.ai_providers import Ping

        self.calls.append("ping")
        return Ping("fake", True)


def prepared(client):
    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = share_all(client, client.get(f"{base}/datasets").json()[0])
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    experiment = client.post(f"{base}/experiments", json={"topic": "abc", "research_question": "abc?"}).json()
    return base, dataset, analysis, experiment


def result_routes(base, dataset, analysis, experiment):
    actions = {
        "explain_models": {"analysis_id": analysis["id"]}, "error_sources": {},
        "improve_experiment": {"experiment_id": experiment["id"]}, "draft_section": {"section": "discussion"},
        "explain_chart": {"chart": {"dataset_id": dataset["id"], "type": "scatter",
                                    "x": "time_seconds", "y": "temperature_celsius"}},
    }
    return {
        "interpretation": (f"/api/analyses/{analysis['id']}/interpret", {}),
        "copilot": (f"{base}/assistant", {"message": "Was I right?"}),
    } | {name: (f"{base}/ai/actions", {"action": name} | extra) for name, extra in actions.items()}


def test_the_lock_is_on_by_default():
    assert AIService(Eager()).allow_result_text is False


def test_no_feature_that_sees_results_calls_a_model(client):
    ids = prepared(client)
    provider = Eager()
    client.app.state.ai = AIService(provider, 1000)  # exactly as the application builds it
    for label, (url, body) in result_routes(*ids).items():
        response = client.post(url, json=body)
        assert response.status_code == 200, (label, response.text)  # no confirmation is even asked for
        text = response.text
        assert BYPASS not in text and "local_fallback" in text and '"live_llm"' not in text, label
        assert "switched off" in text and "Nothing was sent" in text, label
    assert provider.calls == []


def test_offline_content_stays_complete_when_a_provider_is_configured(client):
    base, dataset, analysis, experiment = prepared(client)
    client.put(f"/api/datasets/{dataset['id']}/ai-sharing", json={"columns": []})
    client.app.state.ai = AIService(Eager(), 1000)
    # nothing is sent, so nothing needs to be shared and the local view is not filtered
    result = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    assert result.status_code == 200 and "temperature_celsius" in result.text
    shown = client.get(f"{base}/assistant/context").text
    assert "temperature_change_simulated.csv" in shown


def test_the_status_says_which_features_are_locked(client):
    client.app.state.ai = AIService(Eager(), 10)
    status = client.get("/api/ai/status").json()
    assert status["live"] is True and status["live_result_text"] is False
    assert "switched off" in status["message"]


def test_the_connection_test_is_the_only_live_call(client):
    provider = Eager()
    client.app.state.ai = AIService(provider, 100, require_consent=False)
    base = prepared(client)[0]
    provider.calls.clear()
    client.post("/api/ai/test")
    client.post(f"{base}/experiments", json={"topic": "abc", "research_question": "abc?"})
    assert provider.calls == ["ping"]


def test_no_setting_or_environment_variable_removes_the_lock(monkeypatch, tmp_path):
    for name in ("LABMATE_ALLOW_RESULT_TEXT", "ALLOW_RESULT_TEXT", "AI_ALLOW_RESULT_TEXT", "LABMATE_LIVE_RESULT_TEXT"):
        monkeypatch.setenv(name, "true")
    assert not [name for name in Settings.model_fields if "result_text" in name]
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, labmate_live_ai=True, ai_provider="anthropic",
                              llm_provider="auto", anthropic_api_key="sk-ant-CANARY-lock-1", llm_api_key="",
                              allowed_hosts="testserver"))
    with TestClient(app) as local:
        assert local.get("/api/ai/status").json()["live_result_text"] is False
    assert app.state.ai.allow_result_text is False
    app.state.engine.dispose()


@pytest.mark.parametrize("schema_name", ["Interpretation", "AssistantReply", "ActionResult", "SectionDraft"])
def test_the_lock_applies_by_reply_type_at_the_single_entry_point(schema_name):
    from app.services import ai_schemas

    provider = Eager()
    schema = getattr(ai_schemas, schema_name)
    fallback = schema.model_construct()
    _, provenance = AIService(provider, 10, require_consent=False).generate(
        schema=schema, system="s", messages=[{"role": "user", "content": "m"}], fallback=lambda: fallback)
    assert provider.calls == [] and provenance["source"] == "local_fallback"
