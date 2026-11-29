import sys

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import ai_providers, local_qwen

_THIS_COMPUTER = {"127.0.0.1", "::1", "localhost", "", None}


def _no_network(event, args):
    """Tests run with fake providers only: any lookup or connection beyond this computer fails at once."""
    if event == "socket.getaddrinfo":
        host = args[0].decode() if isinstance(args[0], bytes) else args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if host not in _THIS_COMPUTER:
        raise OSError(f"blocked: tests may not reach {host}")


sys.addaudithook(_no_network)


@pytest.fixture(autouse=True)
def no_real_anthropic(monkeypatch):
    """No test can reach Anthropic: unless it installs its own mock, any request fails the test."""
    def refuse(request):
        raise AssertionError("a test tried to send an Anthropic request without a mock")

    monkeypatch.setattr(ai_providers, "_anthropic_transport", lambda: httpx2.MockTransport(refuse))


@pytest.fixture(autouse=True)
def no_real_local_model(monkeypatch):
    """A llama-server may be running on this computer. No test may reach it."""
    def refuse(request):
        raise AssertionError("a test tried to reach the local model without a mock")

    monkeypatch.setattr(local_qwen, "_transport", lambda: httpx.MockTransport(refuse))


@pytest.fixture
def reviewed_provider(monkeypatch):
    """A pretend review record, for tests that need the application to build a provider (always mocked here).
    The shipped value is None; test_mvp_ai_readiness.py checks that."""
    monkeypatch.setattr(ai_providers, "PROVIDER_REVIEW", "tests only")


@pytest.fixture
def settings(tmp_path):
    # _env_file=None and explicit empty keys: tests never read real credentials or call a real API
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        database_url="",
        llm_provider="none",
        labmate_live_ai=False,
        anthropic_api_key="",
        llm_api_key="",
        max_upload_mb=0.2,
        max_rows=1000,
        max_columns=20,
        ai_requests_per_minute=100,
        allowed_hosts='testserver',
    )


@pytest.fixture
def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


@pytest.fixture
def project(client):
    response = client.post(
        "/api/projects",
        json={"title": "Cooling", "research_question": "How does it cool?", "hypothesis": "It cools."},
    )
    assert response.status_code == 201
    return response.json()


def share_all(client, dataset):
    """What a researcher does before using live AI: mark the measurement columns."""
    columns = [c["name"] for c in dataset["meta"]["columns"] if c["type"] == "numeric" and not c["identifier"]]
    response = client.put(f"/api/datasets/{dataset['id']}/ai-sharing", json={"columns": columns})
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, project_id, content, name="data.csv", mime="text/csv"):
    raw = content.encode() if isinstance(content, str) else content
    return client.post(f"/api/projects/{project_id}/datasets", files={"file": (name, raw, mime)})
