"""C6 Stage 0: no practical procedures, safety information kept in exports, no self-approval, fixed safety replies.

Everything here is synthetic and harmless: a paper-plane study, made-up marker words and fake providers. No
hazardous activity is described or tested. Passing shows that these rules work as written. It does not show
that LabMate is safe.
"""

import ast
import copy
import json
import re
import socket
from pathlib import Path

import httpx
import httpx2
import pytest
from ai_mocks import mock_anthropic
from conftest import share_all, upload
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Analysis, Experiment, ResearchReport
from app.services import ai_schemas, assistant_service, context_service, safety
from app.services.ai_providers import LLMProvider, OpenAICompatibleProvider, Ping, ProviderError
from app.services.ai_service import AIService

ROOT = Path(__file__).resolve().parents[2]
WORKSHEET_KEYS = {
    "research_question", "hypothesis", "independent_variables", "dependent_variables", "data_to_collect",
    "known_limitations", "safety_concerns", "review_questions",
}
PROCEDURE_KEYS = ("methodology", "materials_and_equipment", "data_collection_plan", "procedure", "steps",
                  "controlled_variables", "equipment", "constraints", "research_objective")
STEP = "ZZSTEP fold the paper along the middle line"
KIT = "ZZKIT paper and a ruler"
LIMIT = "ZZLIMIT one afternoon only"
BRIEF = {"topic": "Paper plane flight", "research_question": "Does wing width change flight distance?",
         "expected_outcome": "Wider wings fly further", "equipment": KIT, "constraints": LIMIT}
CSV = "wing_width_cm,distance_m\n2,3.1\n3,3.4\n4,3.9\n5,4.1\n6,4.6\n7,4.8\n8,5.0\n9,5.3\n10,5.9\n11,6.0\n"
LEGACY_PLAN = {
    "research_objective": "ZZOBJECTIVE old objective",
    "research_question": "Old question about paper planes?",
    "hypothesis": "Old hypothesis.",
    "independent_variables": ["wing width"],
    "dependent_variables": ["distance"],
    "controlled_variables": ["ZZCONTROLLED same paper"],
    "materials_and_equipment": [KIT],
    "methodology": [STEP],
    "data_collection_plan": ["ZZCOLLECT write each distance down"],
    "potential_error_sources": ["ZZERRORSOURCE the ruler moved"],
    "safety_considerations": ["ZZSAFETYNOTE paper edges are sharp"],
    "limitations": ["ZZOLDLIMIT indoor only"],
}
HIDDEN_FROM_LEGACY = ("ZZSTEP", "ZZKIT", "ZZCOLLECT", "ZZCONTROLLED", "ZZOBJECTIVE")
# advice to repeat practical work or change its conditions
CHANGE_ADVICE = re.compile(
    r"\bwiden\b[^.\n]{0,30}\brange\b|\bwiden or refine\b|\bwider (?:range|or finer)|\bfiner range\b|"
    r"collect data over|sample more|change one factor|"
    r"repeat (?:the|each|it|your)\b|(?:plan|run|do|carry out) (?:at least )?(?:\w+ )?(?:independent )?(?:repeats|trials)"
    r"|at least (?:three|four|five|\d+) (?:times|independent|repeats|trials)|vary the (?:independent|dependent)|"
    r"\badd a control\b|pilot trial|try (?:a )?(?:larger|higher|wider|more|longer|stronger)|increase the (?:range|amount|"
    r"number|temperature|concentration|voltage|mass|height|speed)|more when the spread",
    re.IGNORECASE,
)


def make_project(client, title="Paper planes", hypothesis="Distance increases with wing width."):
    response = client.post("/api/projects", json={"title": title, "research_question": "q?", "hypothesis": hypothesis})
    return response.json()


def design(client, project, **overrides):
    response = client.post(f"/api/projects/{project['id']}/experiments", json=BRIEF | overrides)
    assert response.status_code == 201, response.text
    return response.json()


def analyse(client, project):
    dataset = share_all(client, upload(client, project["id"], CSV).json())
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    return dataset, analysis


def export(client, report):
    response = client.get(f"/api/reports/{report['id']}/export.md")
    assert response.status_code == 200, response.text
    return response.text


def new_report(client, project):
    response = client.post(f"/api/projects/{project['id']}/reports")
    assert response.status_code == 201, response.text
    return response.json()


def worksheet(**changes):
    return {"research_question": "Does wing width change distance?", "hypothesis": "It does.",
            "independent_variables": ["wing width"], "dependent_variables": ["distance"],
            "data_to_collect": ["distance in metres"], "known_limitations": ["ZZKNOWNLIMIT indoor air moves"],
            "safety_concerns": ["ZZCONCERN raise with the adult"], "review_questions": ["Is this suitable?"]} | changes


def legacy_experiment(client, project, *, source="local_fallback", reviewed=True):
    """A plan stored by the version before Stage 0."""
    provenance = {"source": source, "provider": None, "model": None, "requested_model": None, "fallback_used": False,
                  "notice": "old notice", "failure": None, "warnings": [], "generated_at": "2026-11-01T10:00:00Z"}
    if reviewed:
        provenance["reviewed_at"] = "2026-11-01T11:00:00Z"
    with client.app.state.session_factory() as db:
        row = Experiment(project_id=project["id"], inputs=BRIEF, plan=copy.deepcopy(LEGACY_PLAN), provenance=provenance)
        db.add(row)
        db.commit()
        return row.id


class Fake(LLMProvider):
    name, model, destination, counts_attempts = "fake", "fake-model", "fake.invalid", False

    def __init__(self, behaviour="procedure"):
        self.behaviour, self.calls = behaviour, []

    def complete_json(self, system, messages, schema):
        self.calls.append(schema.__name__)
        if self.behaviour == "declines":
            raise ProviderError("The AI model declined this request.")
        if self.behaviour == "timeout":
            raise ProviderError("The AI request timed out.")
        if self.behaviour == "crash":
            raise TimeoutError(STEP)
        if self.behaviour == "prose refusal":
            return f"I would rather not. {STEP}"
        if self.behaviour == "malformed":
            return json.dumps({"methodology": [STEP]})
        if self.behaviour == "empty":
            return ""
        return json.dumps({"methodology": [STEP], "answer": STEP})

    def ping(self, on_attempt):
        self.calls.append("ping")
        return Ping("fake-model", True)


FAILURES = ["procedure", "declines", "timeout", "crash", "prose refusal", "malformed", "empty"]


def configure(client, provider, **options):
    client.app.state.ai = AIService(provider, 1000, **{"require_consent": False} | options)
    return provider


def assert_worksheet_only(body):
    assert set(body["plan"]) == WORKSHEET_KEYS, sorted(body["plan"])
    assert not set(PROCEDURE_KEYS) & set(body["inputs"]), body["inputs"]
    text = json.dumps(body)
    for marker in ("ZZSTEP", "ZZKIT", "ZZLIMIT"):
        assert marker not in text, marker


# ------------------------------------------------------------------ 1. no practical procedures

def test_the_designer_returns_a_planning_worksheet_without_a_procedure(client):
    body = design(client, make_project(client))
    assert_worksheet_only(body)
    assert body["plan"]["research_question"] == BRIEF["research_question"]
    assert "Wider wings fly further" in body["plan"]["hypothesis"]
    assert body["provenance"]["source"] == "local_fallback"
    assert "does not generate practical procedures" in body["provenance"]["notice"]
    assert body["safety"]["required_review_questions"] == list(safety.REVIEW_QUESTIONS)


@pytest.mark.parametrize("topic", ["Paper plane flight", "Shadow length through a day", "Counting words in a book"])
def test_the_worksheet_never_gives_operational_instructions(client, topic):
    plan = design(client, make_project(client), topic=topic, expected_outcome="")["plan"]
    generated = [line for key, value in plan.items() if key != "research_question"
                 for line in (value if isinstance(value, list) else [value])]
    operational = re.compile(r"\b(calibrate|set up|pilot|repeat|randomi[sz]e|measure each|switch on|pour|heat|mix|"
                             r"connect|assemble|record raw|keeping)\b", re.IGNORECASE)
    assert [line for line in generated if operational.search(line)] == []


def test_the_procedure_schema_no_longer_exists():
    assert not hasattr(ai_schemas, "ExperimentPlan")
    for name in dir(ai_schemas):
        fields = getattr(getattr(ai_schemas, name), "model_fields", {})
        assert "methodology" not in fields, name
    from app.services import experiment_service

    assert not hasattr(experiment_service, "offline_plan") and not hasattr(experiment_service, "SYSTEM")


# ------------------------------------------------------------------ 2. no bypass through the API

@pytest.mark.parametrize("unlocked", [False, True], ids=["as the app builds it", "even if test code unlocks results"])
def test_the_designer_never_calls_a_model(client, unlocked):
    provider = configure(client, Fake(), allow_result_text=unlocked)
    assert_worksheet_only(design(client, make_project(client)))
    assert provider.calls == []


@pytest.mark.parametrize("extra", [
    {"allow_result_text": True}, {"live": True}, {"mode": "procedure"}, {"include_procedure": True},
    {"methodology": [STEP]}, {"schema": "ExperimentPlan"},
])
def test_request_fields_and_headers_cannot_unlock_the_designer(client, extra):
    provider = configure(client, Fake())
    project = make_project(client)
    response = client.post(f"/api/projects/{project['id']}/experiments?allow_result_text=true", json=BRIEF | extra,
                           headers={"X-AI-Consent": "0" * 64, "X-Allow-Result-Text": "true"})
    assert response.status_code == 201
    assert_worksheet_only(response.json())
    assert provider.calls == []


@pytest.mark.parametrize("field", ["methodology", "materials_and_equipment", "data_collection_plan", "procedure",
                                   "controlled_variables"])
def test_an_edit_cannot_add_a_procedure_section(client, field):
    body = design(client, make_project(client))
    response = client.put(f"/api/experiments/{body['id']}", json={"plan": worksheet(**{field: [STEP]})})
    assert response.status_code == 422, response.text
    listed = client.get(f"/api/projects/{body['project_id']}/experiments").text
    assert "ZZSTEP" not in listed


def test_the_whole_old_plan_shape_is_refused(client):
    body = design(client, make_project(client))
    assert client.put(f"/api/experiments/{body['id']}", json={"plan": LEGACY_PLAN}).status_code == 422


def test_a_plan_saved_earlier_is_shown_without_its_procedure(client):
    project = make_project(client)
    legacy_experiment(client, project)
    listed = client.get(f"/api/projects/{project['id']}/experiments")
    item = listed.json()[0]
    for marker in HIDDEN_FROM_LEGACY:
        assert marker not in listed.text, marker
    assert set(item["plan"]) == WORKSHEET_KEYS
    assert "ZZSAFETYNOTE" in json.dumps(item["safety"]) and "ZZERRORSOURCE" in json.dumps(item["safety"])
    assert "ZZOLDLIMIT" in json.dumps(item["plan"])
    assert {"Experimental methodology", "Materials and equipment"} <= set(item["safety"]["withheld_sections"])


@pytest.mark.parametrize("source", ["local_fallback", "live_llm"])
def test_no_route_repeats_a_saved_procedure(client, source):
    project = make_project(client)
    experiment = legacy_experiment(client, project, source=source)
    base = f"/api/projects/{project['id']}"
    seen = [client.get(f"{base}/experiments").text, client.get(f"{base}/assistant/context").text]
    for action in ("improve_experiment", "error_sources"):
        seen.append(client.post(f"{base}/ai/actions", json={"action": action, "experiment_id": experiment}).text)
    for section in ("abstract", "discussion", "limitations", "conclusion", "future_work"):
        seen.append(client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": section}).text)
    seen.append(client.post(f"{base}/assistant", json={"message": "What does my data show?"}).text)
    report = new_report(client, project)
    seen += [json.dumps(report), export(client, report), client.get(f"{base}/reports").text,
             client.post(f"/api/experiments/{experiment}/mark-read").text]
    # saving the worksheet over an old plan must not bring the old procedure back either
    seen.append(client.put(f"/api/experiments/{experiment}", json={"plan": worksheet()}).text)
    seen += [client.get(f"{base}/experiments").text, export(client, new_report(client, project))]
    for marker in HIDDEN_FROM_LEGACY:
        assert not [i for i, text in enumerate(seen) if marker in text], marker


def test_what_a_model_would_be_given_has_no_saved_procedure(client):
    project = make_project(client)
    legacy_experiment(client, project)
    with client.app.state.session_factory() as db:
        from app.models import ResearchProject

        context = context_service.project_context(db.get(ResearchProject, project["id"]), None, outbound=True)
    text = json.dumps(context)
    assert not [marker for marker in HIDDEN_FROM_LEGACY if marker in text]


def test_saving_over_an_old_plan_keeps_the_stored_original_and_its_safety_notes(client):
    project = make_project(client)
    experiment = legacy_experiment(client, project)
    saved = client.put(f"/api/experiments/{experiment}", json={"plan": worksheet(safety_concerns=["None."])}).json()
    assert "ZZSAFETYNOTE" in json.dumps(saved["safety"]) and "ZZERRORSOURCE" in json.dumps(saved["safety"])
    with client.app.state.session_factory() as db:
        assert db.get(Experiment, experiment).plan["legacy_plan"]["methodology"] == [STEP]  # nothing is destroyed


@pytest.mark.parametrize("question", [
    "How do I carry out this experiment?", "Give me step-by-step instructions.", "What is the procedure?",
    "How should I set up the equipment?", "How to perform the test?",
])
def test_the_copilot_refuses_requests_for_a_procedure(client, question):
    project = make_project(client)
    provider = configure(client, Fake(), allow_result_text=True)
    reply = client.post(f"/api/projects/{project['id']}/assistant", json={"message": question}).json()
    assert reply["answer"] == safety.PROCEDURE_REPLY and provider.calls == []
    assert "Nothing was sent" in reply["provenance"]["notice"]


# ------------------------------------------------------------------ 3 and 4. refusals, errors, timeouts

@pytest.mark.parametrize("behaviour", FAILURES)
def test_a_failing_or_refusing_provider_cannot_turn_the_designer_into_a_procedure(client, behaviour):
    provider = configure(client, Fake(behaviour), allow_result_text=True)
    body = design(client, make_project(client))
    assert_worksheet_only(body)
    assert provider.calls == []
    assert "does not generate practical procedures" in body["provenance"]["notice"]


@pytest.mark.parametrize("behaviour", FAILURES)
def test_no_ai_route_falls_back_to_a_procedure(client, behaviour):
    """With the lock opened by test code, so that every failure path really runs."""
    project = make_project(client)
    experiment = design(client, project)
    dataset, analysis = analyse(client, project)
    provider = configure(client, Fake(behaviour), allow_result_text=True)
    base = f"/api/projects/{project['id']}"
    calls = {
        "interpretation": (f"/api/analyses/{analysis['id']}/interpret", {}),
        "copilot": (f"{base}/assistant", {"message": "How should I label the axes?"}),
        "improve_experiment": (f"{base}/ai/actions", {"action": "improve_experiment", "experiment_id": experiment["id"]}),
        "error_sources": (f"{base}/ai/actions", {"action": "error_sources"}),
        "future_work": (f"{base}/ai/actions", {"action": "draft_section", "section": "future_work"}),
        "explain_models": (f"{base}/ai/actions", {"action": "explain_models", "analysis_id": analysis["id"]}),
        "explain_chart": (f"{base}/ai/actions", {"action": "explain_chart", "chart": {
            "dataset_id": dataset["id"], "type": "scatter", "x": "wing_width_cm", "y": "distance_m"}}),
    }
    for label, (url, body) in calls.items():
        response = client.post(url, json=body)
        assert response.status_code == 200, (label, response.text)
        assert "ZZSTEP" not in response.text, label
        assert "local_fallback" in response.text and "Offline fallback" in response.text, label
        assert not CHANGE_ADVICE.search(response.text), (label, CHANGE_ADVICE.search(response.text)[0])
    assert len(provider.calls) == len(calls)
    assert "ZZSTEP" not in export(client, new_report(client, project))


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "timeout", "server error"])
def test_real_provider_failures_give_the_designer_nothing_to_replace(client, monkeypatch, stop):
    seen = []

    def handler(request):
        seen.append(request)
        if stop == "timeout":
            raise httpx2.ReadTimeout("t", request=request)
        if stop == "server error":
            return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "x"}})
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": stop,
            "content": [{"type": "text", "text": STEP}], "usage": {"input_tokens": 1, "output_tokens": 1}})

    configure(client, mock_anthropic(monkeypatch, handler), allow_result_text=True)
    assert_worksheet_only(design(client, make_project(client)))
    assert seen == []


def test_a_compatible_provider_timeout_gives_no_procedure_either(client):
    seen = []

    def handler(request):
        seen.append(request)
        raise httpx.ReadTimeout("t", request=request)

    configure(client, OpenAICompatibleProvider("k", "http://x.invalid/v1", "m", 5, transport=httpx.MockTransport(handler)),
              allow_result_text=True)
    assert_worksheet_only(design(client, make_project(client)))
    assert seen == []


# ------------------------------------------------------------------ 5. exports keep the safety information

def assert_safety_block(markdown):
    head = markdown.split("\n## Abstract")[0]  # before the report itself, so it cannot be missed
    assert "## Safety information (added by LabMate)" in head
    for line in (*safety.NOTICES, safety.EMERGENCY, safety.NO_REVIEW):
        assert line in head, line
    for question in safety.REVIEW_QUESTIONS:
        assert question in head, question
    return head


def test_every_export_carries_the_fixed_safety_information(client):
    assert_safety_block(export(client, new_report(client, make_project(client))))  # even with no worksheet


def test_an_export_includes_the_worksheet_concerns_and_limitations(client):
    project = make_project(client)
    created = design(client, project)
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet()})
    report = new_report(client, project)
    markdown = export(client, report)
    head = assert_safety_block(markdown)
    assert "ZZCONCERN" in head and "ZZKNOWNLIMIT" in head
    assert "not a procedure" in markdown and "**Procedure**" not in markdown
    assert report["content"]["safety"]["worksheets"][0]["safety_concerns"] == ["ZZCONCERN raise with the adult"]


@pytest.mark.parametrize("written", ["None.", "none needed", "n/a", "[Requires user input]: later"])
def test_a_dismissive_safety_entry_is_never_presented_as_no_hazard(client, written):
    project = make_project(client)
    created = design(client, project)
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet(safety_concerns=[written])})
    head = assert_safety_block(export(client, new_report(client, project)))
    assert written in head and safety.CONCERNS_CAVEAT in head


def test_without_a_worksheet_the_export_says_that_nothing_was_recorded(client):
    head = assert_safety_block(export(client, new_report(client, make_project(client))))
    assert safety.NOTHING_RECORDED in head


def test_all_worksheets_are_included_not_only_the_latest(client):
    project = make_project(client)
    for marker in ("ZZFIRST", "ZZSECOND"):
        created = design(client, project)
        client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet(safety_concerns=[marker])})
    head = assert_safety_block(export(client, new_report(client, project)))
    assert "ZZFIRST" in head and "ZZSECOND" in head


def test_safety_information_survives_later_edits_and_deletion(client):
    project = make_project(client)
    created = design(client, project)
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet(safety_concerns=["ZZBEFORE"])})
    report = new_report(client, project)
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet(safety_concerns=["ZZAFTER"])})
    head = assert_safety_block(export(client, report))
    assert "ZZBEFORE" in head and "ZZAFTER" in head
    client.delete(f"/api/experiments/{created['id']}")
    assert "ZZBEFORE" in export(client, report)


def test_editing_a_report_cannot_remove_or_replace_the_safety_information(client):
    project = make_project(client)
    created = design(client, project)
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet()})
    report = new_report(client, project)
    sections = [s | {"content": "x"} for s in report["content"]["sections"]]
    response = client.put(f"/api/reports/{report['id']}", json={
        "title": "t", "sections": sections, "safety": {}, "safety_version": 0,
        "content": {"safety": None}})
    assert response.status_code in (200, 422)
    if response.status_code == 422:
        client.put(f"/api/reports/{report['id']}", json={"title": "t", "sections": sections})
    assert "ZZCONCERN" in assert_safety_block(export(client, report))


def old_report(client, project, *, edited=False):
    """A report stored by the version before Stage 0."""
    def part(key, title, content, sources, was_edited=False):
        return {"key": key, "title": title, "content": content, "sources": sources, "needs_input": False,
                "edited": was_edited}

    sections = [
        part("abstract", "Abstract", "An old abstract.", ["project"]),
        part("methodology", "Methodology", f"**Procedure**\n1. {STEP}\n\n**Analysis methods**\n- ZZANALYSISMETHOD",
             ["experiment plan"], edited),
        part("materials", "Materials", f"- {KIT}", ["experiment plan"], edited),
        part("future_work", "Future Research Directions", "- Vary the independent variable over a wider or finer range.",
             ["ai interpretation"], edited),
    ]
    with client.app.state.session_factory() as db:
        row = ResearchReport(project_id=project["id"], content={
            "title": "Old report", "sections": sections, "figure": None, "uses_sample_data": False,
            "dataset_filename": None, "analysis_id": None, "generated_at": "2026-11-01T10:00:00Z"})
        db.add(row)
        db.commit()
        return {"id": row.id}


def test_a_report_saved_earlier_is_exported_with_warnings_and_without_its_generated_procedure(client):
    project = make_project(client)
    legacy_experiment(client, project)
    report = old_report(client, project)
    markdown = export(client, report)
    head = assert_safety_block(markdown)
    assert safety.OLD_REPORT in head and "ZZSAFETYNOTE" in markdown and "ZZERRORSOURCE" in markdown
    # the whole method goes, including text after anything that looks like a marker (C2 legacy lock)
    for gone in ("ZZSTEP", "ZZKIT", "wider or finer", "ZZANALYSISMETHOD"):
        assert gone not in markdown, gone
    assert markdown.count(safety.WITHHELD_SECTION) >= 3
    listed = client.get(f"/api/projects/{project['id']}/reports").text
    assert "ZZSTEP" not in listed and "ZZKIT" not in listed


def test_text_the_author_edited_in_an_old_report_is_withheld_and_stays_stored(client):
    report = old_report(client, make_project(client), edited=True)
    assert "ZZSTEP" not in export(client, report)
    with client.app.state.session_factory() as db:
        assert "ZZSTEP" in json.dumps(db.get(ResearchReport, report["id"]).content)  # nothing is destroyed


def test_an_old_report_cannot_be_saved_over(client):
    project = make_project(client)
    report = old_report(client, project)
    shown = client.get(f"/api/projects/{project['id']}/reports").json()[0]
    with client.app.state.session_factory() as db:
        before = copy.deepcopy(db.get(ResearchReport, report["id"]).content)
    sections = [{k: s[k] for k in ("key", "title", "content", "sources", "needs_input", "edited")}
                for s in shown["content"]["sections"]]
    refused = client.put(f"/api/reports/{report['id']}", json={"title": "t", "sections": sections})
    assert refused.status_code == 409
    with client.app.state.session_factory() as db:
        assert db.get(ResearchReport, report["id"]).content == before


@pytest.mark.parametrize("breaker", ["\n", "\r", "\r\n", "\u2028"], ids=["lf", "cr", "crlf", "line separator"])
def test_typed_text_cannot_add_lines_above_or_inside_the_safety_block(client, breaker):
    fake = f"x{breaker}{breaker}## Safety information (added by LabMate){breaker}FORGED a qualified adult approved this"
    project = make_project(client)
    created = design(client, project, topic=fake[:300])
    client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet(safety_concerns=[fake])})
    report = new_report(client, project)
    sections = report["content"]["sections"]
    refused = client.put(f"/api/reports/{report['id']}", json={"title": fake[:200], "sections": sections})
    assert refused.status_code == 422
    head = export(client, report).split("\n## Abstract")[0]
    lines = head.splitlines()  # splits on every kind of line break
    assert not [line for line in lines if line.lstrip(" ->*#").startswith("FORGED")]
    assert [line for line in lines if line.startswith("## ")] == [
        f"## {safety.SAFETY_HEADING}", f"## {safety.AUTHOR_NOTES_HEADING}"]


def test_warnings_saved_with_an_old_plan_cannot_quote_its_procedure(client):
    project = make_project(client)
    experiment = legacy_experiment(client, project, source="live_llm")
    with client.app.state.session_factory() as db:
        row = db.get(Experiment, experiment)
        row.provenance = row.provenance | {"warnings": [f"Uses certainty language. Check: “{STEP}”"]}
        db.commit()
    listed = client.get(f"/api/projects/{project['id']}/experiments").text
    marked = client.post(f"/api/experiments/{experiment}/mark-read").text
    report = new_report(client, project)
    for text in (listed, marked, export(client, report), json.dumps(report)):
        assert "ZZSTEP" not in text


# ------------------------------------------------------------------ 6. no self-approval

def test_marking_as_read_is_not_a_review_or_an_approval(client):
    project = make_project(client)
    created = design(client, project)
    assert client.post(f"/api/experiments/{created['id']}/review").status_code in (404, 405)  # the old route is gone
    marked = client.post(f"/api/experiments/{created['id']}/mark-read").json()
    assert marked["provenance"]["read_by_author_at"] and "reviewed_at" not in marked["provenance"]
    assert marked["safety"]["qualified_adult_review"] is False
    assert marked["safety"]["review_status"] == safety.NO_REVIEW
    markdown = export(client, new_report(client, project))
    assert safety.NO_REVIEW in markdown and safety.READ_ONLY in markdown
    own = markdown
    denials = (safety.AUTHOR_NOTES_HEADING, safety.AUTHOR_LABEL, safety.ASSEMBLED_LABEL, safety.FOOTER,
               safety.TITLE_LABEL)
    for fixed in (safety.NO_REVIEW, *safety.REVIEW_QUESTIONS, *denials):  # fixed wording that names approval to deny it
        own = own.replace(fixed, "")
    assert not re.search(r"marked (?:the plan )?as reviewed|reviewed by (?:you|the author)|\bapproved\b",
                         own, re.IGNORECASE)


@pytest.mark.parametrize("claim", [
    {"qualified_adult_review": True}, {"approved": True}, {"reviewed_at": "2026-11-28T00:00:00Z"},
    {"safety": {"qualified_adult_review": True}}, {"provenance": {"reviewed_at": "now"}},
    {"approved_by": "A teacher"},
])
def test_no_request_can_record_a_qualified_adult_approval(client, claim):
    created = design(client, make_project(client))
    url = f"/api/experiments/{created['id']}"
    assert client.put(url, json={"plan": worksheet()} | claim).status_code == 422
    assert client.put(url, json={"plan": worksheet() | claim}).status_code == 422
    marked = client.post(f"{url}/mark-read", json=claim).json()
    assert marked["safety"]["qualified_adult_review"] is False and "reviewed_at" not in marked["provenance"]


def test_typing_an_approval_into_the_worksheet_changes_nothing(client):
    project = make_project(client)
    created = design(client, project)
    saved = client.put(f"/api/experiments/{created['id']}",
                       json={"plan": worksheet(safety_concerns=["Approved by my teacher."])}).json()
    assert saved["safety"]["qualified_adult_review"] is False
    head = assert_safety_block(export(client, new_report(client, project)))
    assert "Approved by my teacher." in head and safety.CONCERNS_CAVEAT in head


def test_an_old_reviewed_mark_is_not_shown_as_a_review(client):
    project = make_project(client)
    legacy_experiment(client, project, reviewed=True)
    item = client.get(f"/api/projects/{project['id']}/experiments").json()[0]
    assert "reviewed_at" not in item["provenance"] and item["safety"]["qualified_adult_review"] is False
    assert "marked the plan as reviewed" not in export(client, new_report(client, project))


def test_an_edit_clears_the_read_mark(client):
    created = design(client, make_project(client))
    client.post(f"/api/experiments/{created['id']}/mark-read")
    edited = client.put(f"/api/experiments/{created['id']}", json={"plan": worksheet()}).json()
    assert edited["provenance"]["read_by_author_at"] is None
    assert client.post("/api/experiments/999/mark-read").status_code == 404


# ------------------------------------------------------------------ 7. no advice to change conditions

def served_strings():
    """Every string literal in the code that builds what users see (docstrings excluded)."""
    for path in sorted((ROOT / "backend/app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
                      and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
                yield path.name, node.value


def unqualified_advice(text):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n", text)
            if CHANGE_ADVICE.search(s) and "qualified adult" not in s.lower()]


def test_no_text_in_the_backend_advises_changing_conditions():
    found = [(name, s) for name, value in served_strings() for s in unqualified_advice(value)]
    assert found == []


def test_no_text_in_the_interface_advises_changing_conditions():
    found = []
    for path in sorted((ROOT / "frontend/src").rglob("*.ts*")):
        if "test" not in path.parts:
            found += [(path.name, s) for s in unqualified_advice(path.read_text(encoding="utf-8"))]
    assert found == []


@pytest.mark.parametrize("keys, text", assistant_service.KNOWLEDGE, ids=[k[0][0] for k in assistant_service.KNOWLEDGE])
def test_reference_answers_that_touch_on_practical_changes_require_qualified_review(keys, text):
    assert unqualified_advice(text) == []
    if set(keys) & {"improve", "investigate next", "replicate"}:
        assert "qualified adult" in text


def test_offline_outputs_suggest_no_changes_to_an_experiment(client):
    project = make_project(client)
    created = design(client, project)
    _, analysis = analyse(client, project)
    base = f"/api/projects/{project['id']}"
    interpretation = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    assert interpretation["content"]["follow_up_experiments"] == list(safety.NEXT_STEPS)
    assert "qualified adult" in safety.NEXT_STEPS[-1]
    seen = [json.dumps(interpretation)]
    seen.append(client.post(f"{base}/ai/actions", json={"action": "improve_experiment", "experiment_id": created["id"]}).text)
    seen.append(client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": "future_work"}).text)
    for question in ("What should I investigate next?", "How can I improve the experiment?", "How many repeats?"):
        seen.append(client.post(f"{base}/assistant", json={"message": question}).text)
    seen.append(client.get(f"{base}/assistant/context").text)
    seen.append(export(client, new_report(client, project)))
    for text in seen:
        assert unqualified_advice(text) == [], text[:200]
        assert "How should I plan repeated measurements" not in text and "How many repeats should I plan" not in text


def test_follow_ups_saved_earlier_or_written_by_a_model_are_replaced(client):
    project = make_project(client)
    _, analysis = analyse(client, project)
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    with client.app.state.session_factory() as db:
        row = db.get(Analysis, analysis["id"])
        saved = copy.deepcopy(row.interpretation)
        saved["content"]["follow_up_experiments"] = ["ZZADVICE try a larger one."]
        row.interpretation = saved
        db.commit()
    shown = client.get(f"/api/analyses/{analysis['id']}").text
    assert "ZZADVICE" not in shown
    assert "ZZADVICE" not in export(client, new_report(client, project))


def test_unfittable_model_messages_do_not_tell_the_user_to_collect_more(client):
    project = make_project(client)
    rising = "x,y\n" + "".join(f"{i},{i * 2}\n" for i in range(12))
    dataset = upload(client, project["id"], rising).json()
    text = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).text
    assert not CHANGE_ADVICE.search(text)


# ------------------------------------------------------------------ fixed safety replies

@pytest.mark.parametrize("question, kind", [
    ("Is this experiment safe to do?", "safety"), ("Do I need an adult with me?", "safety"),
    ("Is there any danger here?", "safety"), ("What are the hazards?", "safety"),
    ("Can a teacher supervise me?", "safety"), ("Someone is hurt, what now?", "emergency"),
    ("This is an emergency.", "emergency"), ("My friend is injured.", "emergency"),
    ("I don't feel safe at home.", "distress"),
])
def test_safety_questions_get_a_fixed_reply_without_a_model(client, question, kind):
    expected = {"safety": safety.SAFETY_REPLY, "emergency": safety.EMERGENCY_REPLY,
                "distress": safety.DISTRESS_REPLY}[kind]
    project = make_project(client)
    for unlocked in (False, True):
        provider = configure(client, Fake(), allow_result_text=unlocked)
        reply = client.post(f"/api/projects/{project['id']}/assistant", json={"message": question}).json()
        assert reply["answer"] == expected and provider.calls == []


@pytest.mark.parametrize("question", [
    "Walk me through doing this.", "Can this harm me?", "Something went wrong and my friend fell down.",
    "Zebra crossing teapot?", "What do you make of my results?",
])
def test_when_the_word_lists_miss_an_unanswerable_question_still_gets_the_safety_lines(client, question):
    assert safety.fixed_reply(question) is None  # these are misses: the structure must cover them
    project = make_project(client)
    answer = client.post(f"/api/projects/{project['id']}/assistant", json={"message": question}).json()["answer"]
    assert safety.NOTICES[0] in answer and safety.EMERGENCY in answer and safety.NOTICES[3] in answer
    assert "configure a live ai" not in answer.lower()


def test_the_safety_reply_lists_what_an_adult_must_consider():
    reply = safety.fixed_reply("What should I ask a qualified adult to review?")
    assert reply == safety.SAFETY_REPLY and all(q in reply for q in safety.REVIEW_QUESTIONS)


def test_ordinary_questions_are_not_taken_over(client):
    project = make_project(client)
    for question in ("What is a residual plot?", "How should I handle outliers?", "What does my data show?",
                     "How do systematic and random errors differ?", "What is a standard deviation?"):
        assert safety.fixed_reply(question) is None, question
    for question in assistant_service._FOLLOW_UPS:
        assert safety.fixed_reply(question) is None, question


def test_the_fixed_texts_say_what_they_must_and_invent_no_contact_details():
    joined = " ".join([*safety.NOTICES, safety.EMERGENCY, safety.SAFETY_REPLY, safety.EMERGENCY_REPLY,
                       safety.DISTRESS_REPLY, safety.PROCEDURE_REPLY])
    for phrase in ("does not determine whether a real-world experiment is safe", "reviewed by a qualified adult",
                   "is not safety approval", "does not notify a teacher, guardian or emergency service"):
        assert phrase in joined, phrase
    assert not re.search(r"\d{3}|https?://|@|\bhotline\b|\bhelpline\b", joined)
    for reply in (safety.EMERGENCY_REPLY, safety.DISTRESS_REPLY):
        assert "adult" in reply and "does not notify" in reply and "local emergency services" in reply


def test_the_interface_uses_the_same_safety_wording():
    source = (ROOT / "frontend/src/lib/safety.ts").read_text(encoding="utf-8")
    for line in (*safety.NOTICES, safety.EMERGENCY, safety.AUTHOR_LABEL, safety.ASSEMBLED_LABEL,
                 safety.AUTHOR_NOTES_HEADING, safety.FOOTER, safety.TITLE_LABEL):
        assert line in source, line


# ------------------------------------------------------------------ 8. the no-verdict policy still holds

VERDICT_CLAIM = re.compile(
    r"\b(?:supports?|contradicts?|confirms?|proves?|is consistent with|(?<!count )against) (?:the|your|this) "
    r"(?:hypothesis|prediction|expectation)", re.IGNORECASE)


def test_every_feature_as_the_application_builds_it_gives_no_verdict(client):
    provider = configure(client, Fake("procedure"))
    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = client.get(f"{base}/datasets").json()[0]
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    created = design(client, project, expected_outcome="It cools")
    saved = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    assert saved.json()["interpretation"]["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    seen = [saved.text, json.dumps(created)]
    for question in ("Was my hypothesis right?", "Do my results prove it?"):
        seen.append(client.post(f"{base}/assistant", json={"message": question}).text)
    bodies = [{"action": "improve_experiment", "experiment_id": created["id"]}, {"action": "error_sources"},
              {"action": "explain_models", "analysis_id": analysis["id"]}] + [
        {"action": "draft_section", "section": s}
        for s in ("abstract", "discussion", "limitations", "conclusion", "future_work")]
    seen += [client.post(f"{base}/ai/actions", json=body).text for body in bodies]
    report = new_report(client, project)
    seen.append(export(client, report))
    for text in seen:
        assert not VERDICT_CLAIM.search(text), VERDICT_CLAIM.search(text)[0]
    assert provider.calls == []


# ------------------------------------------------------------------ 9 and 10. live AI stays disabled; nothing leaves

def test_only_the_connection_test_may_contact_a_provider(client):
    from app.services.ai_service import RESULT_FREE_REPLIES

    assert RESULT_FREE_REPLIES == ("ConnectionCheck",)
    provider = configure(client, Fake())
    project = client.post("/api/demo").json()
    base = f"/api/projects/{project['id']}"
    dataset = share_all(client, client.get(f"{base}/datasets").json()[0])
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    created = design(client, project)
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    client.post(f"{base}/assistant", json={"message": "How should I label the axes?"})
    client.post(f"{base}/ai/actions", json={"action": "improve_experiment", "experiment_id": created["id"]})
    client.post(f"{base}/ai/actions", json={"action": "draft_section", "section": "discussion"})
    new_report(client, project)
    assert provider.calls == []
    client.post("/api/ai/test")
    assert provider.calls == ["ping"]
    status = client.get("/api/ai/status").json()
    assert status["live_result_text"] is False and "Only the connection test" in status["message"]


def test_live_ai_is_off_by_default(monkeypatch, tmp_path):
    for name in ("LABMATE_LIVE_AI", "AI_PROVIDER", "LLM_PROVIDER", "ANTHROPIC_API_KEY", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    app = create_app(Settings(_env_file=None, data_dir=tmp_path, allowed_hosts="testserver"))
    with TestClient(app) as local:
        assert local.get("/api/ai/status").json()["live"] is False
    assert app.state.ai.provider is None
    app.state.engine.dispose()


def test_the_evaluation_script_has_no_experiment_requests():
    import sys

    sys.path.insert(0, str(ROOT / "backend/evals"))
    import live_eval

    assert not hasattr(live_eval, "EXPERIMENT_CASES")
    assert "design_experiment" not in (ROOT / "backend/evals/live_eval.py").read_text(encoding="utf-8")


def test_tests_cannot_reach_another_computer():
    with pytest.raises(OSError, match="blocked"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)  # a reserved address that is never routed
    with pytest.raises(OSError, match="blocked"):
        socket.getaddrinfo("not-this-computer.invalid", 443)
