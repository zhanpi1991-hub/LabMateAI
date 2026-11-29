"""Whole-app behaviour with the real Anthropic SDK pointed at an in-process mock server.

Nothing leaves the machine: the transport is a Python function.
"""

import json
import logging

import httpx2
import pytest
from ai_mocks import mock_anthropic

from app.config import Settings
from app.main import create_app
from app.services.ai_service import AIService

KEY = "sk-ant-CANARY-7f3a9c"


def message(text, stop_reason="end_turn"):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    })


def api_error(status):
    # a hostile or careless server that echoes the credential back in its error body
    def handler(request):
        echoed = request.headers["authorization"]  # the header the SDK really sends
        assert KEY in echoed, "the echo must contain the key, or this test proves nothing"
        return httpx2.Response(status, headers={"retry-after-ms": "1"}, json={
            "type": "error", "error": {"type": "x", "message": f"rejected credential {echoed}"}
        })
    return handler


def raises(error):
    def handler(request):
        raise error
    return handler


FAILURES = {
    "timeout": (raises(httpx2.ReadTimeout("slow")), "timed out"),
    "no connection": (raises(httpx2.ConnectError("down")), "Could not connect"),
    "bad key": (api_error(401), "key was rejected"),
    "forbidden": (api_error(403), "lacks permission"),
    "unknown model": (api_error(404), "was not found"),
    "rate limited": (api_error(429), "rate limiting"),
    "server error": (api_error(500), "HTTP 500"),
    "overloaded": (api_error(529), "HTTP 529"),
    "invalid request": (api_error(400), "HTTP 400"),
    "not json at all": (lambda r: httpx2.Response(200, text="<html>proxy page</html>"), "failed unexpectedly"),
    "wrong envelope": (lambda r: httpx2.Response(200, json={"hello": "world"}), "failed unexpectedly"),
    "text is not json": (lambda r: message("Sure! Here is my answer."), "did not match the required structure"),
    "wrong schema": (lambda r: message('{"wrong": 1}'), "did not match the required structure"),
    "truncated": (lambda r: message('{"answer": "par', "max_tokens"), "cut off"),
    "refusal": (lambda r: message("", "refusal"), "declined"),
    "empty": (lambda r: message(""), "empty"),
}


def mock_ai(monkeypatch, handler, seen):
    def record(request):
        seen.append(request)
        return handler(request)

    return AIService(mock_anthropic(monkeypatch, record, key=KEY), 100, require_consent=False, allow_result_text=True)


@pytest.mark.parametrize("name", list(FAILURES))
def test_every_failure_becomes_a_labelled_fallback_without_leaking_the_key(
    client, project, caplog, monkeypatch, name
):
    handler, reason = FAILURES[name]
    seen = []
    client.app.state.ai = mock_ai(monkeypatch, handler, seen)
    with caplog.at_level(logging.DEBUG):
        response = client.post(f"/api/projects/{project['id']}/assistant", json={"message": "What is a mean?"})
    assert response.status_code == 200
    body = response.json()
    assert body["provenance"]["source"] == "local_fallback" and body["provenance"]["model"] is None
    assert reason in body["provenance"]["failure"], body["provenance"]["failure"]
    assert "NOT written by a language model" in body["provenance"]["notice"]
    assert body["answer"]  # the user still gets the offline answer
    # one request, to the fixed address, with the key only in the Authorization header
    assert len(seen) == 1 and seen[0].headers["authorization"] == f"Bearer {KEY}"
    assert str(seen[0].url).startswith("https://api.anthropic.com/v1/messages")
    assert KEY not in str(seen[0].url) and KEY.encode() not in seen[0].content
    assert KEY not in response.text and KEY not in caplog.text
    assert "CANARY" not in response.text and "CANARY" not in caplog.text


def test_successful_reply_is_labelled_live_and_still_hides_the_key(client, project, caplog, monkeypatch):
    seen = []
    client.app.state.ai = mock_ai(monkeypatch, lambda r: message('{"answer": "A mean is a sum divided by a count."}'), seen)
    with caplog.at_level(logging.DEBUG):
        response = client.post(f"/api/projects/{project['id']}/assistant", json={"message": "mean?"})
    assert response.json()["provenance"]["source"] == "live_llm"
    assert KEY not in response.text and KEY not in caplog.text
    sent = json.loads(seen[0].content)
    assert "tools" not in sent and KEY not in seen[0].content.decode()


def test_missing_key_makes_no_request_and_says_why(tmp_path):
    from fastapi.testclient import TestClient

    app = create_app(Settings(_env_file=None, data_dir=tmp_path, ai_provider="anthropic", llm_provider="auto",
                              labmate_live_ai=True, anthropic_api_key="", llm_api_key="",
                              allowed_hosts="testserver"))
    with TestClient(app) as local:
        status = local.get("/api/ai/status").json()
        assert status["live"] is False and "ANTHROPIC_API_KEY is empty" in status["configuration_problem"]
        assert local.post("/api/ai/test").json()["ok"] is False
        project = local.post("/api/projects", json={"title": "t"}).json()
        reply = local.post(f"/api/projects/{project['id']}/assistant", json={"message": "mean?"}).json()
        assert reply["provenance"]["source"] == "local_fallback" and reply["provenance"]["failure"] is None
    app.state.engine.dispose()


def test_no_api_response_contains_the_configured_key(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    app = create_app(Settings(_env_file=None, data_dir=tmp_path, ai_provider="anthropic", llm_provider="auto",
                              labmate_live_ai=True, anthropic_api_key=KEY, allowed_hosts="testserver"))
    app.state.ai = mock_ai(monkeypatch, api_error(401), [])
    with TestClient(app) as local:
        project = local.post("/api/demo").json()
        dataset = local.get(f"/api/projects/{project['id']}/datasets").json()[0]
        analysis = local.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
        base = f"/api/projects/{project['id']}"
        responses = [
            local.get(path) for path in (
                "/api/ai/status", "/api/dashboard", "/api/projects", base, f"{base}/assistant/context",
                f"/api/datasets/{dataset['id']}/preview", "/openapi.json",
            )
        ] + [
            local.post("/api/ai/test"),
            local.post(f"/api/analyses/{analysis['id']}/interpret", json={}),
            local.post(f"{base}/experiments", json={"topic": "abc", "research_question": "abc?"}),
            local.post(f"{base}/ai/actions", json={"action": "draft_section", "section": "discussion"}),
            local.post(f"{base}/reports"),
        ]
        for response in responses:
            assert "CANARY" not in response.text, str(response.url)
    app.state.engine.dispose()
    assert not any(b"CANARY" in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())
