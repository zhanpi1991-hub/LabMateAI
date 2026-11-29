"""The Anthropic request cannot be redirected, and a key cannot leak. Fake keys, local servers only."""

import inspect
import io
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

import httpx2
import pytest
from fake_server import FakeServer, echo_error, message
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import ai_providers
from app.services.ai_providers import (
    ANTHROPIC_API_URL, UNSAFE_ENVIRONMENT, AnthropicProvider, ProviderError, build_provider, config_problem,
)
from app.services.ai_schemas import AssistantReply
from app.services.ai_service import AIService

KEY = "sk-ant-CANARY-hardening-5f21"
REAL_TRANSPORT = ai_providers._anthropic_transport  # saved before the autouse fixture replaces it
ASK = [{"role": "user", "content": "q"}]


def live_settings(**values):
    base = {"labmate_live_ai": True, "ai_provider": "anthropic", "llm_provider": "auto", "anthropic_api_key": KEY,
            "llm_api_key": "", "llm_model": ""}
    return Settings(_env_file=None, **(base | values))


def point_at(monkeypatch, server):
    """Test-only: send the real HTTP stack to a server on this computer instead of Anthropic."""
    monkeypatch.setattr(ai_providers, "ANTHROPIC_API_URL", server.url)
    monkeypatch.setattr(ai_providers, "_ALLOWED_DESTINATION", ("http", "127.0.0.1", server.port))
    monkeypatch.setattr(ai_providers, "_anthropic_transport", REAL_TRANSPORT)


# ---------------------------------------------------------------- endpoint, environment, proxy

def test_the_address_is_the_canonical_https_endpoint():
    assert ANTHROPIC_API_URL == "https://api.anthropic.com"
    assert ai_providers._ALLOWED_DESTINATION == ("https", "api.anthropic.com", 443)
    assert str(AnthropicProvider(KEY, "claude-opus-5-5", 5)._client.base_url).rstrip("/") == ANTHROPIC_API_URL


def test_nothing_lets_a_caller_choose_the_address_client_or_transport():
    parameters = set(inspect.signature(AnthropicProvider).parameters)
    assert parameters == {"api_key", "model", "timeout", "max_tokens", "max_retries"}
    assert not [name for name in Settings.model_fields if "anthropic" in name and ("url" in name or "header" in name)]


@pytest.mark.parametrize("name", UNSAFE_ENVIRONMENT)
@pytest.mark.parametrize("value", ["https://attacker.invalid", ANTHROPIC_API_URL, ""])
def test_unsafe_variables_keep_live_ai_off_even_when_they_look_harmless(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    problem = config_problem(live_settings())
    assert name in problem and "attacker" not in problem
    assert build_provider(live_settings()) is None
    with pytest.raises(ProviderError):
        AnthropicProvider(KEY, "claude-opus-5-5", 5)


@pytest.mark.parametrize("name", UNSAFE_ENVIRONMENT)
def test_a_variable_set_after_startup_blocks_the_request(monkeypatch, name):
    seen = []
    monkeypatch.setattr(ai_providers, "_anthropic_transport",
                        lambda: httpx2.MockTransport(lambda r: seen.append(r) or httpx2.Response(200, json=message())))
    provider = AnthropicProvider(KEY, "claude-opus-5-5", 5)
    monkeypatch.setenv(name, "https://attacker.invalid")
    with pytest.raises(ProviderError, match=name):
        provider.complete_json("s", ASK, AssistantReply)
    assert seen == []


@pytest.mark.parametrize("target", [
    "https://attacker.invalid", "http://api.anthropic.com", "https://api.anthropic.com:8443",
    "https://api.anthropic.com.attacker.invalid",
])
def test_a_request_to_any_other_destination_is_stopped_before_it_leaves(monkeypatch, target):
    seen = []
    monkeypatch.setattr(ai_providers, "_anthropic_transport",
                        lambda: httpx2.MockTransport(lambda r: seen.append(r) or httpx2.Response(200, json=message())))
    provider = AnthropicProvider(KEY, "claude-opus-5-5", 5, max_retries=0)
    provider._client = provider._client.with_options(base_url=target)  # simulate a programming error
    with pytest.raises(ProviderError):
        provider.complete_json("s", ASK, AssistantReply)
    assert seen == []


def test_proxy_variables_are_ignored_by_the_real_network_stack(monkeypatch):
    with FakeServer() as api, FakeServer() as proxy:
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            monkeypatch.setenv(name, proxy.url)
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        point_at(monkeypatch, api)
        AnthropicProvider(KEY, "claude-opus-5-5", 5).complete_json("s", ASK, AssistantReply)
        assert (len(api.requests), len(proxy.requests)) == (1, 0)
        # control: a client that trusts the environment really would have used that proxy
        with httpx2.Client(trust_env=True) as trusting:
            trusting.post(f"{api.url}/control", json={})
        assert len(proxy.requests) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirects_are_not_followed(monkeypatch, status):
    with FakeServer() as elsewhere:
        with FakeServer(lambda h, b: (status, {"location": f"{elsewhere.url}/v1/messages"}, {})) as api:
            point_at(monkeypatch, api)
            with pytest.raises(ProviderError, match=f"HTTP {status}"):
                AnthropicProvider(KEY, "claude-opus-5-5", 5, max_retries=0).complete_json(
                    "s", [{"role": "user", "content": "ZZ private project text"}], AssistantReply)
            assert len(api.requests) == 1 and elsewhere.requests == []


def test_openai_compatible_client_ignores_proxies_and_redirects():
    provider = ai_providers.OpenAICompatibleProvider("k", "http://x/v1", "m", 5)
    assert provider._client.trust_env is False and provider._client.follow_redirects is False


# ---------------------------------------------------------------- key leaks

def exercise_every_ai_path(client):
    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = client.get(f"{base}/datasets").json()[0]
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    report = client.post(f"{base}/reports").json()
    return [
        client.get("/api/ai/status"), client.post("/api/ai/test"),
        client.post(f"{base}/assistant", json={"message": "What is a mean?"}),
        client.post(f"/api/analyses/{analysis['id']}/interpret", json={}),
        client.post(f"{base}/experiments", json={"topic": "abc", "research_question": "abc?"}),
        client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": "discussion"}),
        client.get(f"{base}/assistant/context"), client.get(f"/api/reports/{report['id']}/export.md"),
        client.post(f"{base}/reports"), client.get("/openapi.json"), client.get("/api/dashboard"),
    ]


def success_echo(headers, body):
    return 200, {}, message(json.dumps({"answer": f"your header was {headers['authorization']}"}),
                            model=headers["authorization"].split()[-1])


@pytest.mark.parametrize("reply", [echo_error(401), echo_error(403), echo_error(500), echo_error(429), success_echo],
                         ids=["rejected", "forbidden", "server error", "rate limited", "success body echo"])
def test_an_echoed_credential_appears_nowhere(reviewed_provider, monkeypatch, tmp_path, caplog, capfd, reply):
    sent_back = []

    def recording(headers, body):
        result = reply(headers, body)
        sent_back.append(json.dumps(result[2]))
        return result

    data = tmp_path / "data"
    root_log = io.StringIO()
    handler = logging.StreamHandler(root_log)
    logging.getLogger().addHandler(handler)
    try:
        with FakeServer(recording) as api:
            point_at(monkeypatch, api)
            app = create_app(live_settings(data_dir=data, allowed_hosts="localhost", ai_requests_per_minute=100))
            app.state.ai.require_consent = False  # consent has its own tests
            app.state.ai.allow_result_text = True  # the lock has its own tests
            with caplog.at_level(logging.DEBUG), TestClient(app, base_url="http://localhost") as client:
                responses = exercise_every_ai_path(client)
            app.state.engine.dispose()
            # the test means something only if the real header arrived and the key was really sent back
            assert api.requests and all(h["authorization"] == f"Bearer {KEY}" for _, h, _ in api.requests)
            assert sent_back and all(KEY in body for body in sent_back)
    finally:
        logging.getLogger().removeHandler(handler)
    output = capfd.readouterr()
    for label, text in {
        "responses": "".join(r.text for r in responses), "response headers": str([dict(r.headers) for r in responses]),
        "caplog": caplog.text, "root log": root_log.getvalue(), "stdout": output.out, "stderr": output.err,
    }.items():
        assert "CANARY" not in text, label
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert any(p.suffix == ".db" for p in files)
    assert not [p.name for p in files if b"CANARY" in p.read_bytes()]


MALFORMED = {
    "line break": "sk-ant-CANARY-first\nCANARY-second", "carriage return": "sk-ant-CANARY\r",
    "space": "sk-ant-CANARY half", "tab": "sk-ant-CANARY\t", "non-ascii": "sk-ant-CANARY-–dash",
    "null": "sk-ant-CANARY\x00",
}


@pytest.mark.parametrize("name", list(MALFORMED))
def test_a_malformed_key_is_refused_before_any_request_without_showing_it(tmp_path, caplog, name):
    settings = live_settings(anthropic_api_key=MALFORMED[name], data_dir=tmp_path, allowed_hosts="testserver")
    assert "contains spaces, line breaks or non-ASCII" in config_problem(settings)
    assert build_provider(settings) is None
    with pytest.raises(ProviderError) as caught:
        AnthropicProvider(MALFORMED[name], "claude-opus-5-5", 5)
    assert "CANARY" not in str(caught.value)
    app = create_app(settings)  # the autouse transport would fail the test if anything were sent
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        responses = exercise_every_ai_path(client)
    app.state.engine.dispose()
    assert "CANARY" not in "".join(r.text for r in responses) + caplog.text
    assert not [p for p in tmp_path.rglob("*") if p.is_file() and b"CANARY" in p.read_bytes()]


def test_a_key_pasted_into_the_model_setting_is_not_echoed():
    settings = live_settings(anthropic_model=KEY)
    assert config_problem(settings) == "ANTHROPIC_MODEL is not a valid model name."
    assert build_provider(settings) is None


def test_settings_and_providers_do_not_show_keys_when_printed(reviewed_provider):
    settings = live_settings(llm_api_key="sk-CANARY-other")
    shown = repr(settings) + str(settings) + str(settings.model_dump()) + repr(build_provider(live_settings()))
    assert "CANARY" not in shown
    with pytest.raises(ValueError) as caught:
        Settings(_env_file=None, llm_max_output_tokens="sk-ant-CANARY-in-the-wrong-box")
    assert "CANARY" not in str(caught.value)


@pytest.mark.parametrize("scenario", ["echoed rejection", "malformed key", "cannot connect"])
def test_debug_logging_cannot_expose_keys_or_text(tmp_path, scenario):
    """A separate process, because ANTHROPIC_LOG is applied when the SDK is first imported."""
    environment = {k: v for k, v in os.environ.items()
                   if not k.upper().startswith(("ANTHROPIC_", "LLM_", "AI_", "LABMATE_"))}
    environment |= {"ANTHROPIC_LOG": "debug", "PYTHONDONTWRITEBYTECODE": "1"}
    script = Path(__file__).with_name("debug_logging_probe.py")
    result = subprocess.run([sys.executable, str(script), scenario, str(tmp_path)], env=environment,
                            capture_output=True, text=True, timeout=120, cwd=script.parent.parent)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-4000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"scenario": scenario, "leaked": [], "control_logs_when_not_silenced": True}


def test_unhandled_errors_are_answered_and_logged_without_their_message(settings, caplog, capfd):
    app = create_app(settings)

    @app.get("/api/explode")
    def explode():
        raise RuntimeError("ZZSECRET Authorization: Bearer sk-ant-CANARY and ZZ user text")

    # raise_server_exceptions=True: the test would fail if the error travelled on to the web server's logger
    with caplog.at_level(logging.DEBUG), TestClient(app) as client:
        response = client.get("/api/explode")
    app.state.engine.dispose()
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    everything = response.text + caplog.text + "".join(capfd.readouterr())
    assert "ZZ" not in everything and "CANARY" not in everything
    assert "RuntimeError" in caplog.text and "test_hardening_transport.py" in caplog.text


def test_unexpected_provider_errors_log_only_types_and_locations(caplog):
    class Explodes(ai_providers.LLMProvider):
        name = model = "fake"

        def complete_json(self, *args):
            try:
                raise KeyError("ZZINNER sk-ant-CANARY")
            except KeyError as inner:
                raise RuntimeError("ZZOUTER") from inner

    with caplog.at_level(logging.DEBUG):
        AIService(Explodes(), require_consent=False, allow_result_text=True).generate(
            schema=AssistantReply, system="s", messages=ASK, fallback=lambda: AssistantReply(answer="offline"))
    assert "RuntimeError" in caplog.text and "KeyError" in caplog.text
    assert "ZZ" not in caplog.text and "CANARY" not in caplog.text
