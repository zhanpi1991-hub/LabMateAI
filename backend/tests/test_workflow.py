"""End-to-end API workflow, plus report generation."""

from conftest import upload

from app.services.demo_service import SAMPLE_FILE


def test_full_research_workflow(client):
    project = client.post("/api/projects", json={
        "title": "Temperature Change", "research_question": "How does water cool?",
        "hypothesis": "Temperature decreases over time.", "field": "Physics",
    }).json()
    dataset = upload(client, project["id"], SAMPLE_FILE.read_bytes(), "cooling.csv").json()
    assert client.get(f"/api/datasets/{dataset['id']}/preview").json()["total"] == 21
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    trend = analysis["results"]["trend"]
    assert (trend["x"], trend["y"]) == ("time_seconds", "temperature_celsius")
    assert trend["slope"] < 0 and trend["reading"]["described"] is False  # the cooling curve is not one direction
    assert analysis["statistics"]["temperature_celsius"]["max"] == 79.8
    assert trend["notes"], "the exponential cooling curve should be flagged as non-linear"
    chart = client.get(f"/api/datasets/{dataset['id']}/chart",
                       params={"type": "line", "x": trend["x"], "y": trend["y"]}).json()
    assert len(chart["points"]) == 21
    assert client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).status_code == 200

    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = {s["key"]: s for s in report["content"]["sections"]}
    assert list(sections) == [
        "abstract", "introduction", "research_question", "hypothesis", "methodology", "materials",
        "results", "analysis", "visualization", "discussion", "limitations", "conclusion", "future_work",
    ]
    assert report["content"]["uses_sample_data"] is False
    assert "79.8" in sections["results"]["content"]
    assert len(report["content"]["figure"]["points"]) == 21
    for key in ("introduction", "methodology", "materials", "conclusion"):
        assert sections[key]["needs_input"], key
    assert "Offline fallback (rule-based summary" in sections["discussion"]["content"]

    content = report["content"]
    for s in content["sections"]:
        if s["key"] == "conclusion":
            s["content"] = "The water cooled during the run."
    saved = client.put(f"/api/reports/{report['id']}",
                       json={"title": "My report", "sections": content["sections"]}).json()
    conclusion = next(s for s in saved["content"]["sections"] if s["key"] == "conclusion")
    assert conclusion["edited"] and not conclusion["needs_input"]

    export = client.get(f"/api/reports/{report['id']}/export.md")
    assert export.status_code == 200
    assert 'filename="my-report.md"' in export.headers["content-disposition"]
    assert "# My report" in export.text and "The water cooled during the run." in export.text
    assert client.get(f"/api/projects/{project['id']}").json()["status"] == "reporting"


def test_report_without_data_invents_nothing(client, project):
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = {s["key"]: s for s in report["content"]["sections"]}
    for key in ("methodology", "materials", "results", "visualization", "conclusion"):
        assert sections[key]["needs_input"], key
    assert report["content"]["figure"] is None
    assert client.put(f"/api/reports/{report['id']}", json={"title": "x", "sections": []}).status_code == 422
    assert client.delete(f"/api/reports/{report['id']}").status_code == 204


def test_demo_project_is_labelled_as_simulated(client):
    project = client.post("/api/demo").json()
    assert project["is_sample"] is True
    dataset = client.get(f"/api/projects/{project['id']}/datasets").json()[0]
    assert dataset["is_sample"] is True and "simulated" in dataset["filename"]
    client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    assert report["content"]["uses_sample_data"] is True
    markdown = client.get(f"/api/reports/{report['id']}/export.md").text
    assert "SIMULATED sample data" in markdown


def test_unfilled_plan_placeholders_keep_report_sections_incomplete(client, project):
    client.post(f"/api/projects/{project['id']}/experiments",
                json={"topic": "Cooling", "research_question": "How fast?"})
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = report["content"]["sections"]
    for s in sections:
        if s["key"] == "methodology":  # remove only the report's own prompt, keep the plan's placeholders
            s["content"] = s["content"].split("**Procedure**")[0]
            assert "[Requires user input]" in s["content"]
    saved = client.put(f"/api/reports/{report['id']}", json={"title": "t", "sections": sections}).json()
    assert next(s for s in saved["content"]["sections"] if s["key"] == "methodology")["needs_input"]
