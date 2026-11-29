"""Regression tests for AI, report and security defects found in the independent audit."""

import json

import pytest
from conftest import share_all, upload

from app.services import assistant_service, integrity
from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService

LINEAR = "x,y\n1,2\n2,3\n3,5\n4,6\n5,9\n6,10\n"
LISTS = ("observations", "variable_relationships", "alternative_explanations",
         "potential_experimental_errors", "limitations", "follow_up_experiments")


class SaysSupports(LLMProvider):
    name = model = "fake"

    def complete_json(self, system, messages, schema):
        if "answer" in schema.model_fields:
            return json.dumps({"answer": "Your maximum was 4321 units."})
        body = {key: ["a"] for key in LISTS}
        body |= {key: "a" for key in ("summary", "possible_interpretation", "uncertainty")}
        return json.dumps(body | {"hypothesis_assessment": {"verdict": "supports", "reasoning": "r"}})


def analyze(client, project_id, content=LINEAR):
    dataset = share_all(client, upload(client, project_id, content).json())
    return dataset, client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()


def expect_rise(client, dataset):
    response = client.put(f"/api/datasets/{dataset['id']}/expectation",
                          json={"x": "x", "y": "y", "direction": "increase"})
    assert response.status_code == 200, response.text


def interpret(client, analysis_id):
    response = client.post(f"/api/analyses/{analysis_id}/interpret", json={})
    assert response.status_code == 200, response.text
    return response.json()["interpretation"]


def test_wide_dataset_with_many_quality_issues_can_be_interpreted(client, project):
    client.app.state.settings.max_columns = 40
    header = ",".join(f"c{i}" for i in range(30))
    first = ",".join([""] * 29 + ["1"])  # 29 columns each gain a missing-value note
    rows = "".join(",".join(str(i + j) for j in range(30)) + "\n" for i in range(6))
    _, analysis = analyze(client, project["id"], f"{header}\n{first}\n{rows}")
    assert len(analysis["results"]["quality"]["issues"]) > 25  # more than the response schema allows
    content = interpret(client, analysis["id"])["content"]
    assert len(content["potential_experimental_errors"]) <= 25
    assert "more item(s)" in " ".join(content["potential_experimental_errors"])


def test_offline_lists_are_capped_to_the_schema():
    from app.services.interpretation_service import _cap

    capped = _cap([str(i) for i in range(80)])
    assert len(capped) == 24 and capped[-1].startswith("57 more")


@pytest.mark.parametrize(
    "content",
    [
        "x,y\n1,5\n2,\n3,\n4,\n5,\n6,\n7,\n8,9\n",  # 8 rows, 2 complete pairs
        "x,y\n" + "1,2\n" * 6,  # 6 identical rows
        "x,y\n1,2\n1,2\n2,3\n2,3\n3,4\n3,4\n",  # 3 distinct pairs
    ],
)
def test_verdict_needs_distinct_complete_pairs_not_just_rows(client, project, content):
    client.app.state.ai = AIService(SaysSupports(), 100, require_consent=False, allow_result_text=True)
    dataset, analysis = analyze(client, project["id"], content)
    expect_rise(client, dataset)
    result = interpret(client, analysis["id"])
    assert result["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    assert "offered a verdict" in result["provenance"]["warnings"][-1]


def test_no_verdict_even_with_many_distinct_pairs_and_a_recorded_expectation(client, project):
    client.app.state.ai = AIService(SaysSupports(), 100, require_consent=False, allow_result_text=True)
    rows = "x,y\n1,2\n2,3\n3,5\n4,6\n5,9\n6,10\n7,13\n8,14\n9,17\n10,18\n"
    dataset, analysis = analyze(client, project["id"], rows)
    expect_rise(client, dataset)
    result = interpret(client, analysis["id"])
    assert result["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    assert "gives no verdict" in result["screening"]["reasons"][0]


@pytest.mark.parametrize("change", ["hypothesis", "research_question", "description_of_column"])
def test_interpretation_goes_stale_and_is_left_out_of_reports(client, project, change):
    dataset, analysis = analyze(client, project["id"])
    assert interpret(client, analysis["id"])["stale"] is False
    if change == "description_of_column":
        client.patch(f"/api/datasets/{dataset['id']}/columns", json={"descriptions": {"y": "now in kelvin"}})
    else:
        client.patch(f"/api/projects/{project['id']}", json={change: "Something entirely different"})
    assert client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]["stale"] is True
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    discussion = next(s for s in report["content"]["sections"] if s["key"] == "discussion")
    assert "saved interpretation was left out" in discussion["content"]
    assert "Offline fallback (rule-based summary" not in discussion["content"]
    assert interpret(client, analysis["id"])["stale"] is False


@pytest.mark.parametrize(
    "sentence, kind",
    [
        ("There is no doubt this proves the hypothesis.", "certainty"),
        ("This is not surprising and proves the hypothesis.", "certainty"),
        ("It does not prove X, but it proves Y.", "certainty"),
        ("The difference is significantly higher.", "significance"),
        ("This confirms that heating leads to expansion.", "certainty"),
        ("Heating leads to expansion.", "causal"),
        ("As shown by Smith (2020), water cools.", "citation"),
        ("Prior work agrees [3].", "citation"),
        ("The maximum was 950 degrees across 500 trials.", "numbers"),
    ],
)
def test_integrity_screen_catches_former_bypasses(sentence, kind):
    needle = {"certainty": "certainty", "significance": "significance", "causal": "causal",
              "citation": "citation", "numbers": "950"}[kind]
    assert needle in " ".join(integrity.screen({"summary": sentence}, {"max": 79.8}))


@pytest.mark.parametrize(
    "content",
    [
        {"summary": "This does not prove the hypothesis."},
        {"summary": "Evaporation could lead to extra cooling."},
        {"summary": "The data cannot confirm that time causes cooling."},
        {"summary": "Report two significant figures."},
        {"safety_considerations": ["Boiling water causes burns."]},
        {"follow_up_experiments": ["Sample every 2.5 seconds for 45 minutes to confirm the trend."]},
        {"summary": "The maximum was about 80 degrees and n was 1,200."},
    ],
)
def test_integrity_screen_avoids_known_false_alarms(content):
    assert integrity.screen(content, {"max": 79.8, "n": 1200}) == []


def test_live_assistant_numbers_about_user_data_are_checked(client, project):
    client.app.state.ai = AIService(SaysSupports(), 100, require_consent=False, allow_result_text=True)
    url = f"/api/projects/{project['id']}/assistant"
    about_data = client.post(url, json={"message": "What does my data show?"}).json()
    assert "4321" in " ".join(about_data["provenance"]["warnings"])


@pytest.mark.parametrize(
    "question, expected",
    [
        ("What does R squared mean?", "The slope is the fitted change"),
        ("What does a p-value mean?", "A p-value is the probability"),
        ("What does standard deviation mean?", "Standard deviation measures"),
        ("What is the difference between mean and median?", "The mean is the sum"),
        ("What does correlation mean?", "Pearson r measures"),
        ("How do I find outliers?", "LabMate flags values"),
    ],
)
def test_offline_assistant_answers_the_topic_asked(question, expected):
    assert assistant_service.offline_answer(question, {"project": {}}).answer.startswith(expected)


@pytest.mark.parametrize("question", ["What is a meaningful title?", "Because of time, what now?"])
def test_offline_assistant_does_not_match_word_fragments(question):
    assert assistant_service.match_topics(question) == []


def test_offline_answers_are_not_rate_limited_but_live_calls_are(client, project):
    url = f"/api/projects/{project['id']}/assistant"
    client.app.state.ai = AIService(None, per_minute=1, require_consent=False, allow_result_text=True)
    assert [client.post(url, json={"message": "mean?"}).status_code for _ in range(3)] == [200] * 3
    client.app.state.ai = AIService(SaysSupports(), per_minute=1, require_consent=False, allow_result_text=True)
    assert [client.post(url, json={"message": "mean?"}).status_code for _ in range(2)] == [200, 429]


def test_report_rejects_duplicate_sections_and_blank_title(client, project):
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = report["content"]["sections"]
    url = f"/api/reports/{report['id']}"
    assert client.put(url, json={"title": "x", "sections": sections + [sections[0]]}).status_code == 422
    assert client.put(url, json={"title": "   ", "sections": sections}).status_code == 422
    assert client.put(url, json={"title": "x", "sections": sections}).status_code == 200


def test_report_uses_scatter_when_a_line_would_imply_a_false_sequence(client, project):
    analyze(client, project["id"], "dose_mg,effect\n5,2\n1,3\n5,4\n2,1\n3,6\n4,2\n")
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    assert report["content"]["figure"]["type"] == "scatter"


def test_oversized_ids_are_not_found_instead_of_crashing(client):
    for path in ("projects", "analyses"):
        assert client.get(f"/api/{path}/99999999999999999999999").status_code == 404


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:9999"])
def test_other_websites_cannot_change_data(client, project, origin):
    headers = {"Origin": origin}
    assert client.post("/api/demo", headers=headers).status_code == 403
    files = {"file": ("d.csv", b"a\n1\n", "text/csv")}
    assert client.post(f"/api/projects/{project['id']}/datasets", headers=headers, files=files).status_code == 403
    assert client.delete(f"/api/projects/{project['id']}", headers=headers).status_code == 403
    assert len(client.get("/api/projects").json()) == 1


def test_app_and_same_origin_requests_are_allowed(client):
    for origin in ("http://localhost:5173", "http://testserver"):
        assert client.post("/api/demo", headers={"Origin": origin}).status_code == 201


def test_unknown_host_header_is_refused(client):
    response = client.get("/api/projects", headers={"Host": "evil.example:8000"})
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_host"


def test_default_hosts_cover_local_addresses():
    from app.config import Settings
    from app.security import _hostname

    allowed = Settings(_env_file=None).allowed_host_list
    for host in ("localhost:8000", "127.0.0.1:8000", "[::1]:8000"):
        assert _hostname(host) in allowed


def test_guard_stops_reading_an_endless_body_before_the_app_sees_it(settings):
    """Calls the middleware directly: a client without Content-Length keeps sending 100 KB chunks."""
    import asyncio

    from app.security import LocalAppGuard

    pulled, sent, reached = [], [], []

    async def downstream(scope, receive, send):
        reached.append(True)

    async def receive():
        pulled.append(1)
        assert len(pulled) < 1000, "the guard did not stop reading"
        return {"type": "http.request", "body": b"x" * 100_000, "more_body": True}

    async def send(message):
        sent.append(message)

    guard = LocalAppGuard(downstream, settings)
    scope = {"type": "http", "method": "POST", "path": "/", "headers": [(b"host", b"testserver")]}
    asyncio.run(guard(scope, receive, send))
    assert sent[0]["status"] == 413 and not reached
    assert len(pulled) == guard.body_limit // 100_000 + 1


def test_guard_replays_a_normal_body_unchanged(client):
    def body():
        yield b'{"title": "streamed '
        yield b'project"}'

    response = client.post("/api/projects", content=body(), headers={"Content-Type": "application/json"})
    assert response.status_code == 201 and response.json()["title"] == "streamed project"


def test_configured_keys_never_reach_api_responses(reviewed_provider, tmp_path):
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    for settings_kwargs in ({"ai_provider": "anthropic", "anthropic_api_key": "sk-ant-CANARY-123"},
                            {"ai_provider": "openai", "llm_api_key": "sk-CANARY-123", "llm_model": "m",
                             "anthropic_api_key": ""}):
        app = create_app(Settings(_env_file=None, data_dir=tmp_path, llm_provider="auto", labmate_live_ai=True,
                                  allowed_hosts="localhost", **settings_kwargs))
        with TestClient(app, base_url="http://localhost") as local:
            for path in ("/api/ai/status", "/api/health", "/api/dashboard", "/openapi.json"):
                assert "CANARY" not in local.get(path).text
            assert local.get("/api/ai/status").json()["live"] is True  # status only: no provider call is made
        app.state.engine.dispose()
