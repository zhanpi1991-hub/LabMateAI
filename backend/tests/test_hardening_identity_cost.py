"""Which model answered, when live AI turns on, and what a request can cost. Mock providers only."""

import json
import time

import httpx
import httpx2
import pytest
from ai_mocks import mock_anthropic
from conftest import share_all
from fake_server import message
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import ai_providers
from app.services.ai_providers import (
    PING_MAX_TOKENS, PING_PROMPT, OpenAICompatibleProvider, build_provider, config_problem,
)
from app.services.ai_service import AIService

KEY = "sk-ant-CANARY-identity-77"
REQUESTED, OTHER = "claude-opus-5-5", "claude-opus-4-8"
ANSWER = '{"answer": "A mean is a sum divided by a count."}'


def replying(body, status=200, seen=None, headers=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        payload = body(request) if callable(body) else body
        return httpx2.Response(status, json=payload, headers={"retry-after-ms": "1"} | (headers or {}))
    return handler


def use(client, monkeypatch, handler, per_minute=100, **options):
    provider = mock_anthropic(monkeypatch, handler, key=KEY, **options)
    client.app.state.ai = AIService(provider, per_minute, require_consent=False, allow_result_text=True)
    return provider


def ask(client, project):
    return client.post(f"/api/projects/{project['id']}/assistant", json={"message": "mean?"})


# ---------------------------------------------------------------- model identity

FALLBACK_BLOCK = {"type": "fallback", "from": {"model": REQUESTED}, "to": {"model": OTHER}}
STICKY = {"input_tokens": 1, "output_tokens": 1,
          "iterations": [{"type": "fallback_message", "model": OTHER, "input_tokens": 1, "output_tokens": 1}]}


@pytest.mark.parametrize("name, reply, served, fallback", [
    ("requested model", message(ANSWER), REQUESTED, False),
    ("fallback with a block", message(model=OTHER, content=[FALLBACK_BLOCK, {"type": "text", "text": ANSWER}]),
     OTHER, True),
    ("sticky fallback, no block", message(ANSWER, model=OTHER) | {"usage": STICKY}, OTHER, True),
    ("a different model, no signal", message(ANSWER, model=OTHER), OTHER, True),
    ("hostile model text", message(ANSWER, model="<img src=x onerror=alert(1)>"), None, False),
    ("credential as model", message(ANSWER, model=KEY), None, False),
])
def test_the_label_is_the_model_the_provider_reports(client, project, monkeypatch, name, reply, served, fallback):
    use(client, monkeypatch, replying(reply))
    response = ask(client, project)
    provenance = response.json()["provenance"]
    assert provenance["source"] == "live_llm", provenance
    assert (provenance["model"], provenance["requested_model"], provenance["fallback_used"]) == \
        (served, REQUESTED, fallback)
    if served is None:
        assert "did not report which model answered" in provenance["notice"]
    elif served != REQUESTED:
        assert f"requested {REQUESTED}, but the provider reports that {OTHER} answered" in provenance["notice"]
    assert "CANARY" not in response.text and "onerror" not in response.text


def test_a_missing_model_field_is_not_replaced_by_the_configured_one(client, project, monkeypatch):
    reply = message(ANSWER)
    del reply["model"]
    use(client, monkeypatch, replying(reply))
    provenance = ask(client, project).json()["provenance"]
    assert provenance["model"] is None and provenance["requested_model"] == REQUESTED


INTERPRETATION = json.dumps({
    "summary": "s", "observations": ["o"], "possible_interpretation": "p", "variable_relationships": ["v"],
    "hypothesis_assessment": {"verdict": "inconclusive", "reasoning": "r"}, "alternative_explanations": ["a"],
    "potential_experimental_errors": ["e"], "limitations": ["l"], "follow_up_experiments": ["f"],
    "uncertainty": "u",
})


def test_every_flow_and_the_report_name_the_model_that_answered(client, monkeypatch):
    def by_schema(request):
        output = json.loads(request.content)["output_config"]
        if "format" not in output:  # the connection test asks for plain text
            return message("ready", model=OTHER)
        properties = output["format"]["schema"]["properties"]
        text = (INTERPRETATION if "uncertainty" in properties
                else '{"text": "Draft."}' if "text" in properties else ANSWER)
        return message(text, model=OTHER)

    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = share_all(client, client.get(f"{base}/datasets").json()[0])
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    use(client, monkeypatch, replying(by_schema))
    results = [
        ask(client, project).json()["provenance"],
        client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]["provenance"],
        client.post(f"{base}/ai/actions",
                    json={"action": "draft_section", "section": "discussion"}).json()["provenance"],
    ]
    for provenance in results:
        assert (provenance["model"], provenance["requested_model"]) == (OTHER, REQUESTED), provenance
    text = json.dumps(client.post(f"{base}/reports").json())
    label = f"{OTHER}; requested {REQUESTED}"
    assert f"AI-generated interpretation ({label})" in text
    assert f"interpretation ({REQUESTED})" not in text
    connection = client.post("/api/ai/test").json()
    assert connection["model"] == OTHER and f"the provider reports that {OTHER} answered" in connection["message"]


def test_offline_results_are_called_offline_fallback(client, project):
    provenance = ask(client, project).json()["provenance"]
    assert provenance["source"] == "local_fallback" and "Offline fallback" in provenance["notice"]
    assert (provenance["model"], provenance["requested_model"]) == (None, None)
    demo = client.post("/api/demo").json()
    dataset = client.get(f"/api/projects/{demo['id']}/datasets").json()[0]
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    client.post(f"/api/projects/{demo['id']}/experiments", json={"topic": "abc", "research_question": "abc?"})
    text = json.dumps(client.post(f"/api/projects/{demo['id']}/reports").json())
    assert "Offline fallback (rule-based summary" in text and "From a planning worksheet" in text


@pytest.mark.parametrize("data, served", [({"model": "gpt-other"}, "gpt-other"), ({}, None)])
def test_openai_compatible_reports_the_response_model(data, served):
    handler = lambda r: httpx.Response(200, json=data | {"choices": [{"message": {"content": ANSWER}}]})  # noqa: E731
    provider = OpenAICompatibleProvider("k", "http://x/v1", "m", 5, transport=httpx.MockTransport(handler))
    from app.services.ai_schemas import AssistantReply

    assert provider.complete_json("s", [], AssistantReply).model == served
    assert provider.ping(lambda: None).model == served


# ---------------------------------------------------------------- activation

def configured(**values):
    base = {"llm_provider": "auto", "ai_provider": "", "anthropic_api_key": "", "llm_api_key": "", "llm_model": ""}
    return Settings(_env_file=None, **(base | values))


def test_live_ai_is_off_by_default():
    assert Settings.model_fields["labmate_live_ai"].default is False


@pytest.mark.parametrize("values", [
    {"anthropic_api_key": KEY}, {"anthropic_api_key": KEY, "ai_provider": "anthropic"},
    {"llm_api_key": KEY, "llm_model": "m", "ai_provider": "openai"},
    {"anthropic_api_key": KEY, "labmate_live_ai": True},  # opted in, but no provider chosen
    {"anthropic_api_key": KEY, "labmate_live_ai": True, "ai_provider": "anthropic", "llm_provider": "none"},
    {"labmate_live_ai": True, "ai_provider": "anthropic"},  # no key
])
def test_every_incomplete_opt_in_stays_offline(values):
    assert build_provider(configured(**values)) is None


def test_the_full_opt_in_turns_live_ai_on(reviewed_provider):
    settings = configured(anthropic_api_key=KEY, labmate_live_ai=True, ai_provider="anthropic")
    assert config_problem(settings) is None and build_provider(settings).name == "anthropic"


def test_an_inherited_key_alone_makes_no_request(reviewed_provider, monkeypatch, tmp_path):
    for name in ("LABMATE_LIVE_AI", "AI_PROVIDER", "LLM_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    for extra in ({}, {"AI_PROVIDER": "anthropic"}, {"LABMATE_LIVE_AI": "true"}):
        for name, value in extra.items():
            monkeypatch.setenv(name, value)
        app = create_app(Settings(_env_file=None, data_dir=tmp_path, allowed_hosts="testserver"))
        with TestClient(app) as client:
            status = client.get("/api/ai/status").json()
            assert status["live"] is False and status["configuration_problem"] is None  # the key is not even read
            assert client.post("/api/ai/test").json()["ok"] is False
            project = client.post("/api/projects", json={"title": "t"}).json()
            assert ask(client, project).json()["provenance"]["source"] == "local_fallback"
        app.state.engine.dispose()


def test_a_copy_of_the_example_file_with_only_a_key_added_stays_offline(tmp_path):
    from pathlib import Path

    example = (Path(__file__).parent.parent / ".env.example").read_text(encoding="utf-8")
    copy = tmp_path / "copy.env"
    copy.write_text(example.replace("\nANTHROPIC_API_KEY=\n", f"\nANTHROPIC_API_KEY={KEY}\n"), encoding="utf-8")
    settings = Settings(_env_file=copy)
    assert settings.anthropic_api_key.get_secret_value() == KEY and build_provider(settings) is None


# ---------------------------------------------------------------- connection test

def test_the_connection_test_request_is_fixed_and_minimal(client, monkeypatch):
    client.post("/api/projects", json={"title": "ZZPRIVATE"})
    seen = []
    use(client, monkeypatch, replying(message("ready"), seen=seen), max_retries=3)
    result = client.post("/api/ai/test").json()
    assert result["ok"] is True and result["model"] == REQUESTED
    body = json.loads(seen[0].content)
    assert 64 <= body["max_tokens"] == PING_MAX_TOKENS <= 128
    assert body == {"model": REQUESTED, "max_tokens": PING_MAX_TOKENS,
                    "messages": [{"role": "user", "content": PING_PROMPT}], "output_config": {"effort": "low"}}
    assert "anthropic-beta" not in seen[0].headers and len(seen) == 1
    assert seen[0].extensions["timeout"]["read"] == ai_providers.PING_PHASE_TIMEOUT


@pytest.mark.parametrize("status", [400, 401, 403, 404, 408, 429, 500, 529])
def test_the_connection_test_never_retries_and_never_reports_failure_as_success(
    client, monkeypatch, status
):
    seen = []
    use(client, monkeypatch, replying({"type": "error", "error": {"type": "x", "message": "x"}}, status, seen),
        max_retries=3)
    result = client.post("/api/ai/test").json()
    assert result["ok"] is False and result["model"] is None and len(seen) == 1


@pytest.mark.parametrize("reply", [
    {"hello": "world"}, message("x", stop_reason="refusal"), message("x", stop_reason="tool_use"),
    message("x", stop_reason=None),
])
def test_an_unexpected_reply_is_not_a_successful_connection(client, monkeypatch, reply):
    use(client, monkeypatch, replying(reply))
    assert client.post("/api/ai/test").json()["ok"] is False


def test_a_reply_cut_off_at_the_test_limit_is_reported_as_such(client, monkeypatch):
    use(client, monkeypatch, replying(message("", stop_reason="max_tokens", content=[])))
    result = client.post("/api/ai/test").json()
    assert result["ok"] is True and "token test limit before finishing" in result["message"]


def test_offline_is_never_reported_as_a_successful_connection(client):
    result = client.post("/api/ai/test").json()
    assert result["ok"] is False and "No request was made" in result["message"]


def test_the_connection_test_has_a_total_time_limit(client, monkeypatch):
    monkeypatch.setattr(ai_providers, "PING_TOTAL_TIMEOUT", 0.3)

    def slow(request):
        time.sleep(3)  # each network phase could be within its own limit while the total is not
        return httpx2.Response(200, json=message("ready"))

    use(client, monkeypatch, slow)
    started = time.monotonic()
    result = client.post("/api/ai/test").json()
    assert result["ok"] is False and "did not finish within 0.3 seconds" in result["message"]
    assert time.monotonic() - started < 2.5


# ---------------------------------------------------------------- rate limit

def failing(seen, status=529):
    return replying({"type": "error", "error": {"type": "x", "message": "x"}}, status, seen)


def test_every_http_attempt_counts_against_the_limit(client, project, monkeypatch):
    seen = []
    use(client, monkeypatch, failing(seen), per_minute=100, max_retries=2)
    ask(client, project)
    assert len(seen) == 3 and len(client.app.state.ai.limiter._hits) == 3


def test_the_limit_stops_retries_and_keeps_the_real_reason(client, project, monkeypatch):
    seen = []
    use(client, monkeypatch, failing(seen), per_minute=2, max_retries=3)
    response = ask(client, project)
    assert len(seen) == 2 and response.status_code == 200
    assert "HTTP 529" in response.json()["provenance"]["failure"]
    again = ask(client, project)
    assert again.status_code == 429 and len(seen) == 2


def test_a_client_error_is_not_retried(client, project, monkeypatch):
    seen = []
    use(client, monkeypatch, failing(seen, 401), max_retries=3)
    ask(client, project)
    assert len(seen) == 1


def test_connection_tests_count_against_the_limit(client, monkeypatch):
    seen = []
    use(client, monkeypatch, replying(message("ready"), seen=seen), per_minute=1)
    assert [client.post("/api/ai/test").status_code for _ in range(2)] == [200, 429]
    assert len(seen) == 1


def test_a_rejected_openai_request_is_one_attempt():
    attempts = []
    handler = lambda r: httpx.Response(400, json={"error": "x"})  # noqa: E731
    provider = OpenAICompatibleProvider("k", "http://x/v1", "m", 5, transport=httpx.MockTransport(handler))
    from app.services.ai_providers import ProviderError
    from app.services.ai_schemas import AssistantReply

    with pytest.raises(ProviderError):
        provider.complete_json("s", [], AssistantReply, on_attempt=lambda: attempts.append(1))
    assert len(attempts) == 1
