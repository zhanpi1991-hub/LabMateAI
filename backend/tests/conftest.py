import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    # _env_file=None and explicit empty keys: tests never read real credentials or call a real API
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        database_url="",
        llm_provider="none",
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


def upload(client, project_id, content, name="data.csv", mime="text/csv"):
    raw = content.encode() if isinstance(content, str) else content
    return client.post(f"/api/projects/{project_id}/datasets", files={"file": (name, raw, mime)})
