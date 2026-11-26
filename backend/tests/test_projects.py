from conftest import upload


def test_create_and_read_project(client, project):
    assert project["title"] == "Cooling"
    assert project["status"] == "planning"
    assert client.get(f"/api/projects/{project['id']}").json()["hypothesis"] == "It cools."
    assert [p["id"] for p in client.get("/api/projects").json()] == [project["id"]]


def test_project_validation(client):
    response = client.post("/api/projects", json={"title": "   "})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert client.post("/api/projects", json={"title": "x", "status": "nope"}).status_code == 422


def test_update_project(client, project):
    response = client.patch(f"/api/projects/{project['id']}", json={"title": "New", "status": "completed"})
    assert response.status_code == 200
    body = response.json()
    assert (body["title"], body["status"], body["hypothesis"]) == ("New", "completed", "It cools.")


def test_delete_project_removes_children_and_files(client, project, settings):
    dataset = upload(client, project["id"], "a,b\n1,2\n3,4\n").json()
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    assert len(list(settings.upload_dir.iterdir())) == 1

    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404
    assert client.get(f"/api/datasets/{dataset['id']}/preview").status_code == 404
    assert client.get(f"/api/analyses/{analysis['id']}").status_code == 404
    assert list(settings.upload_dir.iterdir()) == []


def test_not_found_has_consistent_error_shape(client):
    response = client.get("/api/projects/999")
    assert response.status_code == 404
    assert response.json()["error"] == {"code": "not_found", "message": "Project not found.", "details": None}
    assert client.get("/api/nothing").json()["error"]["code"] == "http_error"


def test_dashboard_counts_real_records(client, project):
    empty_totals = client.get("/api/dashboard").json()["totals"]
    assert empty_totals == {"projects": 1, "datasets": 0, "analyses": 0, "reports": 0}
    dataset = upload(client, project["id"], "a,b\n1,2\n3,4\n").json()
    client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    body = client.get("/api/dashboard").json()
    assert body["totals"] == {"projects": 1, "datasets": 1, "analyses": 1, "reports": 0}
    assert body["recent_analyses"][0]["row_count"] == 2
    assert body["activity"][0]["kind"] == "analysis"
