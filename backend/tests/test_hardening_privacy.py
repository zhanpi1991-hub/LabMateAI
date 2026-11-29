"""Planted synthetic markers: what must never be sent, and what must still arrive intact."""

import json

import pandas as pd
import pytest
from conftest import upload

from app.services import privacy
from app.services.ai_providers import Completion, LLMProvider, ProviderError
from app.services.ai_service import AIService

FILENAME = "Zzpupil_Jordan_cooling.csv"
EMAIL = "zzjordan@school.invalid"
NAME = "Jordan Zzsurname"  # a plain name in free text: cannot be detected, must be visible in the preview
# markers that live only in the dataset, the filename or an email address
FORBIDDEN = {
    "filename": "Zzpupil_Jordan", "email": "zzjordan@", "student id value": "987650", "student id column": "student_id",
    "unlabelled id value": "730000", "unlabelled id column": "reference", "roll number value": "55501",
    "irrelevant column": "shoe_size", "irrelevant value": "4343.5", "text column": "student_name",
    "text cell": "Zzfirstname", "cell email": "@pupils.invalid",
}


def dataset_csv():
    rows = ["time_s,temperature_c,student_id,reference,roll_no,shoe_size,student_name,contact"]
    for i in range(20):
        temperature = 999.125 if i == 19 else 80 - 1.5 * i + (i % 3) * 0.2
        rows.append(f"{i * 60},{temperature},{98765000 + i},{7300000 + i * 7},{55501 + i},{4343.5 + i},"
                    f"Zzfirstname{i:02d},zz{i}@pupils.invalid")
    return "\n".join(rows)


class Capture(LLMProvider):
    name, model, destination = "fake", "fake-model", "fake.invalid"

    def __init__(self):
        self.calls = []

    def complete_json(self, system, messages, schema):
        self.calls.append({"system": system, "messages": messages})
        raise ProviderError("captured")


@pytest.fixture
def study(client):
    project = client.post("/api/projects", json={
        "title": f"Cooling study of {NAME}",
        "research_question": f"How does water cool? Contact {EMAIL}.",
        "description": f"Data are in {FILENAME} (Zzpupil_Jordan_cooling).",
        "hypothesis": "It cools faster early.",
    }).json()
    dataset = upload(client, project["id"], dataset_csv(), FILENAME).json()
    described = client.patch(f"/api/datasets/{dataset['id']}/columns",
                             json={"descriptions": {"temperature_c": "Water temperature in C",
                                                    "shoe_size": "ZZHIDDENNOTE"}})
    assert described.status_code == 200, described.text
    response = client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    assert response.status_code == 201, response.text
    return {"project": project, "dataset": dataset, "analysis": response.json(),
            "base": f"/api/projects/{project['id']}"}


def share(client, study, columns=("time_s", "temperature_c")):
    return client.put(f"/api/datasets/{study['dataset']['id']}/ai-sharing", json={"columns": list(columns)})


def go_live(client, **options):
    provider = Capture()
    client.app.state.ai = AIService(provider, 1000, **options, allow_result_text=True)
    return provider


def features(client, study):
    """Every route that can send project information to a provider."""
    base, analysis = study["base"], study["analysis"]["id"]
    dataset = study["dataset"]["id"]
    # the planning worksheet is never sent itself; what it records can travel with the actions below
    experiment = client.post(f"{base}/experiments",
                             json={"topic": f"Cooling {FILENAME}", "research_question": f"Ask {EMAIL}?"})
    experiment_id = experiment.json().get("id")
    calls = {
        "interpretation": (f"/api/analyses/{analysis}/interpret", {"chart_context": "Histogram of shoe_size"}),
        "copilot": (f"{base}/assistant", {"message": "What does my data show?"}),
        "copilot with history": (f"{base}/assistant", {"message": "And now?", "history": [
            {"role": "user", "content": f"I uploaded {FILENAME.lower()}"},
            {"role": "assistant", "content": f"Dataset {FILENAME}: ask {EMAIL}"}]}),
        "explain_models": (f"{base}/ai/actions", {"action": "explain_models", "analysis_id": analysis}),
        "error_sources": (f"{base}/ai/actions", {"action": "error_sources"}),
        "draft_section": (f"{base}/ai/actions", {"action": "draft_section", "section": "discussion"}),
        "explain_chart": (f"{base}/ai/actions", {"action": "explain_chart", "chart": {
            "dataset_id": dataset, "type": "scatter", "x": "time_s", "y": "temperature_c"}}),
    }
    if experiment_id:
        calls["improve_experiment"] = (f"{base}/ai/actions",
                                       {"action": "improve_experiment", "experiment_id": experiment_id})
    return calls


def confirmed_post(client, url, body):
    """What the browser does: read the preview, then send with its token."""
    first = client.post(url, json=body)
    assert first.status_code == 428, (url, first.status_code, first.text[:300])
    preview = first.json()["error"]["details"]
    second = client.post(url, json=body, headers={"X-AI-Consent": preview["token"]})
    assert second.status_code in (200, 201), (url, second.text[:300])
    return preview, second


# ---------------------------------------------------------------- confirmation

def test_confirmation_is_required_by_default():
    assert AIService(Capture(), allow_result_text=True).require_consent is True


def test_nothing_is_sent_without_confirming_and_the_preview_is_exactly_what_is_sent(client, study):
    share(client, study)
    provider = go_live(client)
    for label, (url, body) in features(client, study).items():
        provider.calls.clear()
        first = client.post(url, json=body)
        assert first.status_code == 428 and provider.calls == [], label
        wrong = client.post(url, json=body, headers={"X-AI-Consent": "0" * 64})
        assert wrong.status_code == 428 and provider.calls == [], label
        preview, _ = confirmed_post(client, url, body)
        assert provider.calls == [{"system": preview["instructions"], "messages": preview["messages"]}], label
        assert preview["destination"] == "fake.invalid" and preview["requested_model"] == "fake-model"


def test_a_confirmation_does_not_cover_changed_content(client, study):
    share(client, study)
    provider = go_live(client)
    url = f"{study['base']}/assistant"
    token = client.post(url, json={"message": "first"}).json()["error"]["details"]["token"]
    for body in ({"message": "second"}, {"message": "first", "history": [{"role": "user", "content": "x"}]}):
        assert client.post(url, json=body, headers={"X-AI-Consent": token}).status_code == 428
    share(client, study, ["time_s"])  # the same question, but different data would go with it
    assert client.post(url, json={"message": "first"}, headers={"X-AI-Consent": token}).status_code == 428
    assert provider.calls == []


def test_refused_requests_save_nothing(client, study):
    share(client, study)
    go_live(client)
    client.post(f"/api/analyses/{study['analysis']['id']}/interpret", json={})
    client.post(f"{study['base']}/assistant", json={"message": "abc"})
    assert client.get(f"/api/analyses/{study['analysis']['id']}").json()["interpretation"] is None


def test_the_browser_may_send_the_confirmation_header(client):
    response = client.options("/api/ai/test", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-ai-consent"})
    assert response.status_code == 200


# ---------------------------------------------------------------- planted markers

def test_planted_identifiers_and_filenames_never_leave_and_measurements_arrive_intact(client, study):
    # saved free text that mentions excluded data: an offline interpretation and a report draft
    client.post(f"/api/analyses/{study['analysis']['id']}/interpret", json={})
    report = client.post(f"{study['base']}/reports").json()
    assert FILENAME in json.dumps(report)  # the local report does name the file: it must not travel
    assert share(client, study).status_code == 200
    provider = go_live(client)
    sent = {}
    for label, (url, body) in features(client, study).items():
        confirmed_post(client, url, body)
        call = provider.calls[-1]
        sent[label] = call["system"] + json.dumps(call["messages"], ensure_ascii=False)
    for label, payload in sent.items():
        for what, marker in FORBIDDEN.items():
            assert marker.lower() not in payload.lower(), (label, what)
        assert "ZZHIDDENNOTE" not in payload, label

    statistics = study["analysis"]["statistics"]["temperature_c"]
    slope = study["analysis"]["results"]["trend"]["slope"]
    for label in ("interpretation", "copilot", "explain_models", "error_sources", "draft_section", "explain_chart"):
        payload = sent[label]
        assert "temperature_c" in payload and "time_s" in payload, label
        assert "Water temperature in C" in payload, label
    for label in ("interpretation", "copilot", "explain_chart"):
        for value in (statistics["mean"], statistics["median"], statistics["min"], slope):
            assert json.dumps(value) in sent[label], (label, value)
    assert "999.125" in sent["interpretation"]  # a flagged outlier of a shared measurement


def test_personal_information_in_project_fields(client, study):
    """Filenames and email addresses are removed. A plain name is NOT detected: the preview shows it."""
    share(client, study)
    go_live(client)
    preview = client.post(f"{study['base']}/assistant", json={"message": "hi"}).json()["error"]["details"]
    text = preview["messages"][0]["content"]
    assert privacy.EMAIL_PLACEHOLDER in text and privacy.UPLOAD_PLACEHOLDER in text
    assert EMAIL not in text and "Zzpupil_Jordan" not in text
    assert NAME in text  # a documented limitation, pinned here so nobody mistakes it for protection


def test_with_nothing_shared_no_dataset_content_is_sent(client, study):
    provider = go_live(client)
    refused = [f"/api/analyses/{study['analysis']['id']}/interpret", f"{study['base']}/ai/actions"]
    assert client.post(refused[0], json={}).json()["error"]["code"] == "nothing_shared"
    for body in ({"action": "explain_models", "analysis_id": study["analysis"]["id"]},
                 {"action": "explain_chart", "chart": {"dataset_id": study["dataset"]["id"], "type": "scatter",
                                                       "x": "time_s", "y": "temperature_c"}}):
        assert client.post(refused[1], json=body).json()["error"]["code"] == "nothing_shared"
    assert provider.calls == []
    preview, _ = confirmed_post(client, f"{study['base']}/assistant", {"message": "What do you see?"})
    payload = json.dumps(preview["messages"])
    for marker in [*FORBIDDEN.values(), "temperature_c", "time_s", "999.125", "Water temperature"]:
        assert marker.lower() not in payload.lower(), marker


@pytest.mark.parametrize("chart", [
    {"type": "bar", "x": "student_name", "y": "temperature_c"},
    {"type": "scatter", "x": "student_id", "y": "temperature_c"},
    {"type": "scatter", "x": "time_s", "y": "shoe_size"},
    {"type": "histogram", "x": "reference"},
])
def test_a_chart_with_an_unshared_column_cannot_be_explained_live(client, study, chart):
    share(client, study)
    provider = go_live(client)
    response = client.post(f"{study['base']}/ai/actions", json={
        "action": "explain_chart", "chart": {"dataset_id": study["dataset"]["id"], **chart}})
    assert response.json()["error"]["code"] == "nothing_shared" and provider.calls == []


def test_the_copilot_context_preview_is_filtered_when_live(client, study):
    offline = json.dumps(client.get(f"{study['base']}/assistant/context").json()["context"])
    assert FILENAME in offline  # offline mode keeps the full local view
    share(client, study)
    go_live(client)
    shown = json.dumps(client.get(f"{study['base']}/assistant/context").json()["context"])
    assert "temperature_c" in shown
    for what, marker in FORBIDDEN.items():
        assert marker.lower() not in shown.lower(), what


def test_a_failed_live_request_falls_back_using_shared_data_only(client, study):
    share(client, study)
    go_live(client, require_consent=False)
    reply = client.post(f"{study['base']}/assistant", json={"message": "What does my data show?"}).json()
    assert reply["provenance"]["source"] == "local_fallback"
    # this answer can come back to the provider as chat history, so it must not hold excluded content
    for marker in ("shoe_size", "student_id", "987650", "4343"):
        assert marker not in reply["answer"], marker


# ---------------------------------------------------------------- identifiers

@pytest.mark.parametrize("column", ["student_id", "reference", "roll_no", "student_name", "contact", "nope"])
def test_identifier_text_and_unknown_columns_cannot_be_shared(client, study, column):
    response = share(client, study, [column])
    assert response.status_code == 422, column
    assert response.json()["error"]["code"] in ("identifier_column", "invalid_column")


def test_identifiers_are_not_analysed_as_measurements(client, study):
    analysis = study["analysis"]
    assert set(analysis["statistics"]) == {"time_s", "temperature_c", "shoe_size"}
    assert (analysis["results"]["trend"]["x"], analysis["results"]["trend"]["y"]) == ("time_s", "temperature_c")
    pairs = {p["a"] for p in analysis["results"]["correlation"]["pairs"]} \
        | {p["b"] for p in analysis["results"]["correlation"]["pairs"]}
    assert not pairs & {"student_id", "reference", "roll_no"}
    assert any("'student_id' looks like an identifier" in i for i in analysis["results"]["quality"]["issues"])
    url = f"/api/datasets/{study['dataset']['id']}/analyses"
    for body in ({"columns": ["student_id"]}, {"x": "reference", "y": "temperature_c"}):
        assert client.post(url, json=body).json()["error"]["code"] == "identifier_column", body


def test_a_dataset_saved_before_the_identifier_flag_is_flagged_when_listed(client, study):
    from app.models import Dataset

    with client.app.state.session_factory() as db:
        saved = db.get(Dataset, study["dataset"]["id"])
        saved.meta = saved.meta | {"columns": [
            {k: v for k, v in c.items() if k not in ("identifier", "share_with_ai")} for c in saved.meta["columns"]]}
        db.commit()
    listed = client.get(f"{study['base']}/datasets").json()[0]["meta"]["columns"]
    flags = {c["name"]: c["identifier"] for c in listed}
    assert flags["student_id"] and flags["roll_no"] and not flags["temperature_c"]
    # the value rule needs the file, so it applies when analysing or saving sharing, not when listing
    assert flags["reference"] is False
    assert share(client, study, ["reference"]).json()["error"]["code"] == "identifier_column"


def test_an_old_analysis_that_included_identifiers_is_still_filtered(client, study):
    """Analyses saved before this change may hold statistics for identifier columns."""
    from app.models import Analysis

    with client.app.state.session_factory() as db:
        saved = db.get(Analysis, study["analysis"]["id"])
        saved.statistics = saved.statistics | {"student_id": {"count": 20, "min": 98765000, "max": 98765019}}
        saved.results = saved.results | {"outliers": saved.results["outliers"] | {
            "student_id": {"total": 1, "points": [{"row": 1, "value": 98765000}]}}}
        db.commit()
    share(client, study)
    go_live(client)
    for url, body in ((f"/api/analyses/{study['analysis']['id']}/interpret", {}),
                      (f"{study['base']}/assistant", {"message": "q"})):
        preview = client.post(url, json=body).json()["error"]["details"]
        assert "987650" not in json.dumps(preview["messages"]) and "student_id" not in json.dumps(preview["messages"])


@pytest.mark.parametrize("name", [
    "student_id", "StudentID", "id", "pupil_number", "participant", "subjectCode", "roll_no", "email",
    "patient_name", "surname", "date_of_birth_dob", "phone", "nhs_number", "admission_no", "user_id",
])
def test_identifier_names(name):
    assert privacy.identifier_name(name), name


@pytest.mark.parametrize("name", [
    "temperature_c", "time_s", "number_of_bubbles", "reaction_time_ms", "width_mm", "species_count",
    "subject_count_total", "cell_density", "paid_amount", "humidity", "sample_mass_g",
])
def test_measurement_names_are_not_called_identifiers(name):
    assert not privacy.identifier_name(name), name


def test_value_rule_and_its_limits():
    ids = pd.Series([7300001, 7300009, 7300017, 7300040])
    assert privacy.is_identifier("reference", ids)
    for name in ("timestamp_ms", "cell_count", "time"):  # large unique integers that are measurements
        assert not privacy.is_identifier(name, ids), name
    assert not privacy.is_identifier("reading", pd.Series([7300001.5, 7300009.0, 7300017.0]))
    assert not privacy.is_identifier("reading", pd.Series([7300001, 7300001, 7300017]))
    # documented gaps: short or oddly named identifiers are not detected, so sharing is opt-in
    assert not privacy.is_identifier("ref", pd.Series([1021, 1544, 1999, 2300]))


def test_sharing_defaults_to_nothing_and_samples_are_simulated(client, study):
    assert privacy.shareable_columns(type("D", (), {"meta": study["dataset"]["meta"], "is_sample": False})) == []
    assert not any(c["share_with_ai"] for c in study["dataset"]["meta"]["columns"])
    demo = client.post("/api/demo").json()
    dataset = client.get(f"/api/projects/{demo['id']}/datasets").json()[0]
    assert dataset["is_sample"] is True


@pytest.mark.parametrize("text, expected", [
    ("see Zzpupil_Jordan_cooling.CSV now", "see [uploaded file] now"),
    ("the Zzpupil_Jordan_cooling run", "the [uploaded file] run"),
    ("the cooling of water", "the cooling of water"),
    ("mail a.b+c@x.school.invalid!", "mail [email removed]!"),
])
def test_scrubbing(text, expected):
    assert privacy.scrub_text(text, [FILENAME, "cooling.csv"]) == expected


def test_completion_is_text_with_a_reported_model():
    value = Completion("abc", "m", True)
    assert value == "abc" and (value.model, value.fallback) == ("m", True) and Completion("x").model is None
