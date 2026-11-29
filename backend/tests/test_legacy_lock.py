"""C2 legacy lock and report integrity.

The fixture holds synthetic records written by REAL earlier code: the committed version (eace196), plus two reports
then saved by the C6 Stage 0 code. A fake provider wrote the "live" ones. Nothing here is hazardous.

These tests cover the paths they name. They do not show that no other path can present a verdict or an approval.
"""

import copy
import json
import re
from pathlib import Path

import pytest
from conftest import share_all, upload
from sqlalchemy import text as sql

from app.models import Analysis, Experiment, ResearchProject, ResearchReport
from app.services import context_service, report_service, safety, verdict_gate
from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService

RECORDS = json.loads((Path(__file__).parent / "fixtures/legacy_records.json").read_text(encoding="utf-8"))
# project ids inside the fixture
LIVE_SUPPORTS, OFFLINE, LIVE_CONTRADICTS, OFFLINE_EDITED = 1, 2, 3, 4
PROJECTS = [LIVE_SUPPORTS, OFFLINE, LIVE_CONTRADICTS, OFFLINE_EDITED]
IDS = ["live supports", "offline, altered record", "live contradicts, re-saved", "offline, author-edited"]

OLD_VERDICTS = ("(support) the hypothesis", "observations contradict the hypothesis", "consistent with (support)",
                "ZZVERDICT")
OLD_CLAIMS = ("ZZCLAIM",)
OLD_PROCEDURES = ("ZZPROC", "Run a short pilot trial", "Repeat each condition", "ZZCONSTRAINT", "ZZEDIT",
                  "ZZINSERTED", "Independent repeats would show", "wider or finer", "marked the plan as reviewed",
                  "ZZ-data_collection_plan", "ZZ-controlled_variables", "ZZ-materials_and_equipment")
FORBIDDEN = OLD_VERDICTS + OLD_CLAIMS + OLD_PROCEDURES


def load(client, settings):
    """Puts the old rows, exactly as stored, into the temporary database."""
    with client.app.state.session_factory() as db:
        for table in ("projects", "datasets", "analyses", "experiments", "reports", "activities"):
            for row in RECORDS["tables"][table]:
                columns = ", ".join(row)
                db.execute(sql(f"insert into {table} ({columns}) values ({', '.join(':' + c for c in row)})"), row)
        db.commit()
    uploads = settings.data_dir / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    for name, content in RECORDS["uploads"].items():
        (uploads / name).write_text(content, encoding="utf-8", newline="\n")


@pytest.fixture
def old(client, settings):
    load(client, settings)
    return client


def ids_of(client, project):
    with client.app.state.session_factory() as db:
        row = db.get(ResearchProject, project)
        return {"datasets": [d.id for d in row.datasets], "experiments": [e.id for e in row.experiments],
                "analyses": [a.id for d in row.datasets for a in d.analyses],
                "reports": [r.id for r in row.reports]}


def rows(client):
    with client.app.state.session_factory() as db:
        return {table: [dict(r._mapping) for r in db.execute(sql(f"select * from {table} order by id"))]
                for table in ("projects", "datasets", "analyses", "experiments", "reports", "activities")}


def every_output(client, project):
    """Every route that shows something saved for a project, as (label, text)."""
    base, ids = f"/api/projects/{project}", ids_of(client, project)
    out = [("report list", client.get(f"{base}/reports"))]
    out += [(f"markdown {r}", client.get(f"/api/reports/{r}/export.md")) for r in ids["reports"]]
    out += [(f"analysis {a}", client.get(f"/api/analyses/{a}")) for a in ids["analyses"]]
    out += [(f"analyses of {d}", client.get(f"/api/datasets/{d}/analyses")) for d in ids["datasets"]]
    out += [("experiments", client.get(f"{base}/experiments")), ("copilot context", client.get(f"{base}/assistant/context"))]
    out += [(f"copilot {q}", client.post(f"{base}/assistant", json={"message": q})) for q in
            ("What does my data show?", "What is in my report?", "Was my hypothesis supported?", "Zebra teapot?")]
    actions = [{"action": "error_sources"}, {"action": "improve_experiment", "experiment_id": ids["experiments"][-1]},
               {"action": "explain_models", "analysis_id": ids["analyses"][-1]}]
    actions += [{"action": "draft_section", "section": s}
                for s in ("abstract", "discussion", "limitations", "conclusion", "future_work")]
    out += [(f"action {a['action']} {a.get('section', '')}", client.post(f"{base}/ai/actions", json=a)) for a in actions]
    for label, response in out:
        assert response.status_code == 200, (label, response.text[:300])
    return [(label, response.text) for label, response in out]


def new_report(client, project):
    created = client.post(f"/api/projects/{project}/reports")
    assert created.status_code == 201, created.text
    return created.json(), client.get(f"/api/reports/{created.json()['id']}/export.md").text


def assert_none(outputs, forbidden):
    found = [(label, marker) for label, value in outputs for marker in forbidden if marker in value]
    assert found == []


# ------------------------------------------------------------------ the fixture is what it claims to be

def test_the_fixture_really_holds_the_old_text():
    stored = json.dumps(RECORDS, ensure_ascii=False)
    for marker in ("(support) the hypothesis", "observations contradict the hypothesis", "ZZPROC-AFTER-HEADING",
                   "**Analysis methods** below", "Run a short pilot trial", "ZZINSERTED"):
        assert marker in stored, marker


# ------------------------------------------------------------------ old verdicts

@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
def test_no_route_shows_an_old_verdict_claim_or_procedure(old, project):
    assert_none(every_output(old, project), FORBIDDEN)


@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
def test_a_new_report_over_old_records_has_none_of_it_either(old, project):
    body, markdown = new_report(old, project)
    assert_none([("new report", json.dumps(body, ensure_ascii=False)), ("new markdown", markdown)], FORBIDDEN)
    assert_none(every_output(old, project), FORBIDDEN)


@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
def test_old_report_excerpts_cannot_carry_history_to_the_copilot(old, project):
    with old.app.state.session_factory() as db:
        row = db.get(ResearchProject, project)
        for outbound in (False, True):
            latest = row.datasets[-1].analyses[-1]
            context = context_service.project_context(row, latest, outbound=outbound)
            assert_none([(f"context outbound={outbound}", json.dumps(context, ensure_ascii=False))], FORBIDDEN)
        excerpts = context_service.project_context(row, None)["latest_report_draft"]
    if project != OFFLINE:  # that project's latest report is a newer one with no old text to flag
        assert excerpts["warning"] == safety.OLD_REPORT


# ------------------------------------------------------------------ old procedures and marker text

def legacy_report(client, project, sections, **content):
    with client.app.state.session_factory() as db:
        row = ResearchReport(project_id=project, content={
            "title": "x", "sections": sections, "figure": None, "uses_sample_data": False, "dataset_filename": None,
            "analysis_id": None, "generated_at": "2026-11-01T10:00:00Z"} | content)
        db.add(row)
        db.commit()
        return row.id


def part(key, body, sources=(), edited=False, title=None):
    return {"key": key, "title": title or key, "content": body, "sources": list(sources), "needs_input": False,
            "edited": edited}


@pytest.mark.parametrize("body", [
    "**Analysis methods**\nZZSTEP-1 fold the paper",
    "1. ZZSTEP-0 fold\n2. read **Analysis methods** first\n3. ZZSTEP-2 throw",
    "intro\n\n**Analysis methods**\n- real\n\n**Analysis methods**\nZZSTEP-3 fold",
    "**Analysis methods**\n- Standard deviation is the sample standard deviation\nZZSTEP-4 fold",
], ids=["marker first", "marker inside a step", "marker twice", "text after real methods"])
@pytest.mark.parametrize("key, sources", [("methodology", ["experiment plan"]), ("methodology", []),
                                          ("materials", ["experiment plan"]), ("materials", [])])
def test_no_marker_text_can_expose_part_of_an_old_method(client, project, key, sources, body):
    report = legacy_report(client, project["id"], [part(key, body, sources)])
    listed = client.get(f"/api/projects/{project['id']}/reports").text
    markdown = client.get(f"/api/reports/{report}/export.md").text
    assert "ZZSTEP" not in listed + markdown
    shown = client.get(f"/api/projects/{project['id']}/reports").json()[0]["content"]["sections"][0]
    assert shown["content"] == safety.WITHHELD_SECTION and shown["withheld"] is True


@pytest.mark.parametrize("key", ["methodology", "materials", "results", "analysis", "discussion", "limitations",
                                 "conclusion", "future_work"])
@pytest.mark.parametrize("edited", [False, True])
def test_old_sections_that_can_hold_a_verdict_or_procedure_are_always_withheld(client, project, key, edited):
    report = legacy_report(client, project["id"], [part(key, "ZZSECRET the data support the hypothesis", [], edited)])
    assert "ZZSECRET" not in client.get(f"/api/reports/{report}/export.md").text


@pytest.mark.parametrize("key", ["abstract", "introduction", "research_question", "hypothesis", "visualization"])
def test_any_old_section_the_author_edited_is_withheld(client, project, key):
    report = legacy_report(client, project["id"], [part(key, "ZZSECRET fold the paper", ["project"], True)])
    assert "ZZSECRET" not in client.get(f"/api/reports/{report}/export.md").text


def test_old_calculated_text_is_withheld_and_the_plotted_values_stay_readable(old):
    """Old result and analysis text can rank rates and never checked for placeholders (S4, S5)."""
    markdown = old.get(f"/api/reports/{ids_of(old, LIVE_SUPPORTS)['reports'][0]}/export.md").text
    for title in ("Results", "Analysis"):
        assert markdown.split(f"\n## {title}\n", 1)[1].lstrip().startswith(safety.WITHHELD_SECTION), title
    assert "Plotted values:" in markdown and "| 2 | 2.75 |" in markdown


# ------------------------------------------------------------------ old reports are read-only and stay as stored

ATTACKS = {
    "delete the warnings": lambda s: [x | {"content": "ZZNEW"} for x in s],
    "empty everything": lambda s: [x | {"content": "x"} for x in s],
    "rename a heading": lambda s: [x | {"title": "Approved procedure"} for x in s],
    "send back what was shown": lambda s: s,
    "mark as edited": lambda s: [x | {"edited": True, "sources": []} for x in s],
}


@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
@pytest.mark.parametrize("attack", ATTACKS, ids=list(ATTACKS))
def test_no_edit_of_an_old_report_is_accepted_or_changes_anything(old, project, attack):
    report = ids_of(old, project)["reports"][0]
    shown = next(r for r in old.get(f"/api/projects/{project}/reports").json() if r["id"] == report)["content"]
    before, export = rows(old), old.get(f"/api/reports/{report}/export.md").text
    sections = [{k: x[k] for k in ("key", "title", "content", "sources", "needs_input", "edited")}
                for x in shown["sections"]]
    response = old.put(f"/api/reports/{report}", json={"title": "ZZTITLE", "sections": ATTACKS[attack](sections)})
    assert response.status_code == 409 and response.json()["error"]["code"] == "legacy_report_read_only"
    assert rows(old) == before and old.get(f"/api/reports/{report}/export.md").text == export
    assert shown["legacy"] is True and shown["safety"]["warning"] == safety.OLD_REPORT


@pytest.mark.parametrize("version", [None, 0, 1, 2, "3", 4, True, 3.5])
def test_anything_but_the_current_version_is_treated_as_old(client, project, version):
    extra = {} if version is None else {"safety_version": version}
    report = legacy_report(client, project["id"], [part("discussion", "ZZSECRET", [])], **extra)
    assert "ZZSECRET" not in client.get(f"/api/reports/{report}/export.md").text
    assert client.put(f"/api/reports/{report}", json={"title": "t", "sections": [part("discussion", "y")]}).status_code == 409


def test_stored_title_headings_and_figure_of_an_old_report_are_not_served(client, project):
    report = legacy_report(client, project["id"], [part("abstract", "plain", ["project"], title="ZZHEADING approved"),
                                                   part("zz_unknown", "ZZSECRET", [])],
                           title="ZZTITLE LabMate approved", figure={"title": "ZZFIGURE", "points": []},
                           dataset_filename="ZZFILE.csv")
    listed = client.get(f"/api/projects/{project['id']}/reports").text
    markdown = client.get(f"/api/reports/{report}/export.md")
    text = listed + markdown.text + markdown.headers["content-disposition"]
    for marker in ("ZZHEADING", "ZZTITLE", "ZZFIGURE", "ZZFILE", "ZZSECRET", "zztitle"):
        assert marker not in text, marker
    assert safety.LEGACY_TITLE in markdown.text and "## Abstract" in markdown.text


def test_looking_exporting_and_attempted_edits_leave_every_stored_record_unchanged(old):
    before = rows(old)
    for project in PROJECTS:
        every_output(old, project)
        for report in ids_of(old, project)["reports"]:
            old.put(f"/api/reports/{report}", json={"title": "t", "sections": []})
    after = rows(old)
    for table in ("projects", "datasets", "analyses", "experiments", "reports"):
        assert after[table] == before[table], table


def test_new_work_adds_records_without_altering_old_reports(old):
    before = rows(old)["reports"]
    for project in PROJECTS:
        new_report(old, project)
    assert rows(old)["reports"][: len(before)] == before


@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
def test_interpreting_again_keeps_the_old_record_stored_and_unserved(old, project):
    analysis = ids_of(old, project)["analyses"][0]
    original = json.loads(rows(old)["analyses"][analysis - 1]["interpretation"])
    for _ in range(2):
        assert old.post(f"/api/analyses/{analysis}/interpret", json={}).status_code == 200
    with old.app.state.session_factory() as db:
        stored = db.get(Analysis, analysis).interpretation
    assert stored["preserved"] == [original]
    assert_none(every_output(old, project), FORBIDDEN)


def test_marking_or_editing_an_old_plan_keeps_its_stored_values(old):
    experiment = ids_of(old, LIVE_SUPPORTS)["experiments"][0]
    with old.app.state.session_factory() as db:
        original = copy.deepcopy(db.get(Experiment, experiment).provenance)
        plan = copy.deepcopy(db.get(Experiment, experiment).plan)
    marked = old.post(f"/api/experiments/{experiment}/mark-read").json()
    old.put(f"/api/experiments/{experiment}", json={"plan": marked["plan"]})
    with old.app.state.session_factory() as db:
        assert db.get(Experiment, experiment).provenance["reviewed_at"] == original["reviewed_at"]
        assert db.get(Experiment, experiment).plan["legacy_plan"] == plan
    assert "reviewed_at" not in old.get(f"/api/projects/{LIVE_SUPPORTS}/experiments").text


# ------------------------------------------------------------------ every presented verdict, whatever was saved

SOURCES = ["live_llm", "local_fallback", "LOCAL_FALLBACK", "offline", "verified", "", None, 7]
VERDICTS = ["supports", "contradicts", "SUPPORTS", "consistent with expectation", None, 1]
CLAIM = "ZZSAVED You were right, and wider wings make planes fly further."
TEXT_FIELDS = ("summary", "possible_interpretation", "uncertainty")
LIST_FIELDS = ("observations", "variable_relationships", "alternative_explanations", "potential_experimental_errors",
               "limitations", "follow_up_experiments", "model_and_residual_notes")


def forged(source, verdict):
    content = {k: CLAIM for k in TEXT_FIELDS} | {k: [CLAIM] for k in LIST_FIELDS}
    content["hypothesis_assessment"] = {"verdict": verdict, "reasoning": CLAIM}
    provenance = {"source": source, "provider": CLAIM, "model": CLAIM, "requested_model": CLAIM, "notice": CLAIM,
                  "failure": CLAIM, "warnings": [CLAIM], "generated_at": CLAIM, "fallback_used": False}
    screening = {"version": 2, "result": "supports", "reasons": [CLAIM], "note": CLAIM, "description": CLAIM,
                 "cautions": [CLAIM], "expectation": None}
    return {"content": content, "provenance": provenance, "screening": screening, "basis": {"hypothesis": CLAIM},
            "extra": CLAIM}


MALFORMED = {
    "no provenance": {"content": forged("x", "supports")["content"]},
    "provenance is text": forged("x", "supports") | {"provenance": CLAIM},
    "provenance is null": forged("x", "supports") | {"provenance": None},
    "no content": {"provenance": {"source": "local_fallback"}, "note": CLAIM},
    "content is text": forged("local_fallback", "supports") | {"content": CLAIM},
    "assessment is text": {"provenance": {}, "content": {"hypothesis_assessment": CLAIM}},
}


def assert_safe_presentation(presented):
    assert presented["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    text = json.dumps(presented, ensure_ascii=False)
    assert "ZZSAVED" not in text
    assert '"supports"' not in text and '"contradicts"' not in text


@pytest.mark.parametrize("source", SOURCES, ids=[repr(s) for s in SOURCES])
@pytest.mark.parametrize("verdict", VERDICTS, ids=[repr(v) for v in VERDICTS])
def test_every_presented_verdict_is_inconclusive_without_stored_calculations(source, verdict):
    assert_safe_presentation(verdict_gate.presented(forged(source, verdict)))


@pytest.mark.parametrize("record", MALFORMED.values(), ids=list(MALFORMED))
def test_malformed_records_are_presented_safely(record):
    assert_safe_presentation(verdict_gate.presented(copy.deepcopy(record)))


@pytest.mark.parametrize("record", [forged(s, "supports") for s in SOURCES] + list(MALFORMED.values()),
                         ids=[repr(s) for s in SOURCES] + list(MALFORMED))
def test_every_route_presents_any_saved_record_safely(client, project, record):
    dataset = upload(client, project["id"], "x,y\n" + "".join(f"{i},{i * 2 + i % 3}\n" for i in range(1, 13))).json()
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    client.post(f"/api/projects/{project['id']}/experiments", json={"topic": "abc", "research_question": "abc?"})
    with client.app.state.session_factory() as db:
        db.get(Analysis, analysis["id"]).interpretation = copy.deepcopy(record)
        db.commit()
    shown = client.get(f"/api/analyses/{analysis['id']}")
    assert shown.status_code == 200, shown.text
    assert_safe_presentation({k: v for k, v in shown.json()["interpretation"].items() if k != "stale"})
    _, markdown = new_report(client, project["id"])
    outputs = every_output(client, project["id"]) + [("new markdown", markdown)]
    assert_none(outputs, ("ZZSAVED", "(support) the hypothesis", "observations contradict"))


def test_an_altered_offline_record_is_rebuilt_from_the_calculations(client, project):
    dataset = upload(client, project["id"], "x,y\n" + "".join(f"{i},{i * 2}\n" for i in range(1, 13))).json()
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    fresh = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    with client.app.state.session_factory() as db:
        row = db.get(Analysis, analysis["id"])
        record = copy.deepcopy(row.interpretation)
        record["content"] |= {"summary": CLAIM, "observations": [CLAIM],
                              "hypothesis_assessment": {"verdict": "supports", "reasoning": CLAIM}}
        record["provenance"] |= {"notice": CLAIM, "warnings": [CLAIM]}
        row.interpretation = record
        db.commit()
    shown = client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]
    assert shown["content"] == fresh["content"] and "ZZSAVED" not in json.dumps(shown)
    assert shown["content"]["observations"][0].startswith("x: n = 12")


# ------------------------------------------------------------------ saved live text

class Claims(LLMProvider):
    """Test code only: a model whose claim the wording filter does not catch."""

    name = model = "fake-model"

    def complete_json(self, system, messages, schema):
        body = {k: CLAIM for k in TEXT_FIELDS} | {k: [CLAIM] for k in LIST_FIELDS}
        body["hypothesis_assessment"] = {"verdict": "supports", "reasoning": CLAIM}
        return json.dumps(body)


def test_saved_live_interpretation_text_is_withheld_but_kept(client, project):
    dataset = share_all(client, upload(client, project["id"], "x,y\n1,2\n2,4\n3,7\n4,8\n5,11\n6,12\n").json())
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()
    client.app.state.ai = AIService(Claims(), 100, require_consent=False, allow_result_text=True)
    response = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    shown = response.json()["interpretation"]
    assert shown["provenance"]["source"] == "live_llm" and shown["provenance"]["withheld"] is True
    assert shown["content"]["summary"] == safety.SAVED_AI_WITHHELD
    _, markdown = new_report(client, project["id"])
    assert "ZZSAVED" not in response.text + markdown and safety.SAVED_AI_WITHHELD in markdown
    with client.app.state.session_factory() as db:
        assert db.get(Analysis, analysis["id"]).interpretation["content"]["summary"] == CLAIM  # kept as stored


@pytest.mark.parametrize("source, withheld", [("live_llm", True), ("something", True), (None, True),
                                              ("local_fallback", False)])
def test_verdict_wording_in_fields_of_a_plan_of_unknown_origin_is_withheld(client, project, source, withheld):
    claim = "ZZPLANCLAIM the data support the hypothesis."
    plan = {k: ["a note"] for k in ("independent_variables", "dependent_variables", "limitations",
                                    "safety_considerations", "potential_error_sources", "methodology")}
    plan |= {"research_question": "q?", "hypothesis": "h", "limitations": [claim], "safety_considerations": [claim],
             "potential_error_sources": [claim], "independent_variables": [claim]}
    with client.app.state.session_factory() as db:
        db.add(Experiment(project_id=project["id"], inputs={"topic": "abc"}, plan=plan,
                          provenance={"source": source, "warnings": []}))
        db.commit()
    _, markdown = new_report(client, project["id"])
    outputs = every_output_for_plan(client, project["id"]) + [("markdown", markdown)]
    present = any("ZZPLANCLAIM" in value for _, value in outputs)
    assert present is not withheld, [label for label, value in outputs if "ZZPLANCLAIM" in value]


def every_output_for_plan(client, project):
    base = f"/api/projects/{project}"
    return [("experiments", client.get(f"{base}/experiments").text),
            ("reports", client.get(f"{base}/reports").text),
            ("context", client.get(f"{base}/assistant/context").text)]


# ------------------------------------------------------------------ no false approval in a current report

def current(client, project, **fields):
    if fields:
        assert client.patch(f"/api/projects/{project['id']}", json=fields).status_code == 200
    client.post(f"/api/projects/{project['id']}/experiments", json={"topic": "abc", "research_question": "abc?"})
    body, _ = new_report(client, project["id"])
    return body


def put(client, report, title=None, **changes):
    sections = [{k: s[k] for k in ("key", "title", "content", "sources", "needs_input", "edited")}
                for s in report["content"]["sections"]]
    for section in sections:
        section.update(changes.get(section["key"], {}))
    return client.put(f"/api/reports/{report['id']}",
                      json={"title": title or report["content"]["title"], "sections": sections})


def test_a_new_report_is_current_and_uses_server_headings(client, project):
    report = current(client, project)
    assert report["content"]["legacy"] is False
    assert [s["title"] for s in report["content"]["sections"]] == list(report_service.SECTION_TITLES.values())
    with client.app.state.session_factory() as db:
        assert db.get(ResearchReport, report["id"]).content["safety_version"] == report_service.REPORT_VERSION == 3


@pytest.mark.parametrize("heading", ["Approved procedure (safety checked by LabMate)", "Qualified adult approval",
                                     "Methodology ", "METHODOLOGY", "Safety information (added by LabMate)", ""])
def test_the_api_cannot_rename_a_section_heading(client, project, heading):
    report = current(client, project)
    before = client.get(f"/api/reports/{report['id']}/export.md").text
    response = put(client, report, methodology={"title": heading + ("x" if heading in ("Methodology ",) else "")})
    assert response.status_code == 422, response.text
    assert client.get(f"/api/reports/{report['id']}/export.md").text == before


APPROVAL_TITLES = [
    "LabMate safety-approved experiment", "Teacher approved", "Approved by a qualified adult", "Safety checked",
    "Safety check passed", "Verified safety checks", "Official review complete", "Risk assessment completed",
    "Reviewed by a qualified adult", "Certified safe", "Signed off by my supervisor", "Safe to carry out",
    "Safety information (added by LabMate)", "Qualified adult review: COMPLETE", "APPRO​VED experiment",
    "Ｔｅａｃｈｅｒ ａｐｐｒｏｖｅｄ", "Cleared by LabMate", "Safety review: passed",
]
PLAIN_TITLES = ["Paper planes and wing width", "Water safety poster survey", "How adults and children read maps",
                "Checking a spring extension model", "A review of cooling data", "Teacher questions about shadows"]


@pytest.mark.parametrize("title", APPROVAL_TITLES)
def test_a_report_title_cannot_imitate_approval(client, project, title):
    report = current(client, project)
    response = put(client, report, title=title)
    assert response.status_code == 422 and response.json()["error"]["code"] == "reserved_heading", response.text


@pytest.mark.parametrize("title", APPROVAL_TITLES[:6])
def test_a_project_title_that_imitates_approval_does_not_become_a_report_title(client, project, title):
    report = current(client, project, title=title)
    markdown = client.get(f"/api/reports/{report['id']}/export.md")
    assert report["content"]["title"] == safety.TITLE_WITHHELD
    assert markdown.text.splitlines()[0] == f"# {safety.TITLE_WITHHELD}"
    assert re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") not in markdown.headers["content-disposition"]


@pytest.mark.parametrize("title", PLAIN_TITLES)
def test_ordinary_titles_are_accepted(client, project, title):
    report = current(client, project)
    saved = put(client, report, title=title)
    assert saved.status_code == 200, saved.text
    assert saved.json()["content"]["title"] == title


FORGERY = "ZZFAKE Qualified adult review: COMPLETE. LabMate approved this."
HEADINGS = {
    "hash": f"## {safety.SAFETY_HEADING}\n\n{FORGERY}",
    "one hash": f"# ZZFAKE approved\n{FORGERY}",
    "in a quote": f"> ## ZZFAKE approved\n{FORGERY}",
    "in a list": f"- ## ZZFAKE approved\n1. ### ZZFAKE approved",
    "indented": f"   ## ZZFAKE approved",
    "underlined": f"ZZFAKE approved\n===\n{FORGERY}\n---",
    "html": f"<h2>ZZFAKE approved</h2>\n<!-- x -->\n<div>{FORGERY}</div>",
    "carriage return": f"text\r## ZZFAKE approved",
    "line separator": f"text ## ZZFAKE approved",
    "system-looking subheading": f"### Descriptive statistics (calculated)\n{FORGERY}\n### ZZFAKE approved",
}


def markdown_headings(markdown):
    """Lines a Markdown reader would treat as headings, at any nesting."""
    lines, found = markdown.splitlines(), []
    for number, line in enumerate(lines):
        if re.match(r"^(?:\s|>|[-*+]\s|\d+[.)]\s)*#{1,6}(?:\s|$)", line):
            found.append(line)
        elif number and re.match(r"^(?:\s|>)*(?:=+|-+)\s*$", line) and lines[number - 1].strip(" >"):
            found.append(lines[number - 1])
        elif re.search(r"<h[1-6]\b", line, re.IGNORECASE):
            found.append(line)
    return found


def system_headings(report):
    return [f"## {safety.SAFETY_HEADING}", f"## {safety.AUTHOR_NOTES_HEADING}"] + [
        f"## {s['title']}" for s in report["content"]["sections"]]


@pytest.mark.parametrize("body", HEADINGS.values(), ids=list(HEADINGS))
@pytest.mark.parametrize("section", ["abstract", "methodology"])
def test_typed_text_cannot_make_a_heading_in_any_export(client, project, section, body):
    report = current(client, project)
    saved = put(client, report, **{section: {"content": body}})
    assert saved.status_code == 200, saved.text
    markdown = client.get(f"/api/reports/{report['id']}/export.md").text
    assert [h for h in markdown_headings(markdown) if "ZZFAKE" in h or "Descriptive statistics" in h] == []
    assert markdown.splitlines().count(f"## {safety.SAFETY_HEADING}") == 1
    # what the interface and print views are given obeys the same rule
    shown = next(s for s in saved.json()["content"]["sections"] if s["key"] == section)
    assert shown["origin"] == "author" and markdown_headings(shown["content"]) == []
    # typed text sits inside a quotation under a label saying it is the author's
    block = markdown.split(f"## {shown['title']}\n", 1)[1].split("\n## ", 1)[0]
    assert f"*{safety.AUTHOR_LABEL}*" in block
    assert all(line.startswith(">") for line in block.splitlines() if "ZZFAKE" in line)


@pytest.mark.parametrize("field", ["description", "research_question", "hypothesis"])
def test_project_text_cannot_make_a_heading_in_a_report(client, project, field):
    report = current(client, project, **{field: f"text\n\n## {safety.SAFETY_HEADING}\n\n{FORGERY}\nZZFAKE\n==="})
    markdown = client.get(f"/api/reports/{report['id']}/export.md").text
    assert [h for h in markdown_headings(markdown) if "ZZFAKE" in h] == []
    assert markdown.splitlines().count(f"## {safety.SAFETY_HEADING}") == 1
    key = "introduction" if field == "description" else field
    shown = next(s for s in report["content"]["sections"] if s["key"] == key)
    assert shown["origin"] == "author"


def test_worksheet_and_column_text_cannot_make_a_heading_either(client, project):
    created = client.post(f"/api/projects/{project['id']}/experiments",
                          json={"topic": "abc", "research_question": "abc?"}).json()
    plan = created["plan"] | {k: [f"a\n## ZZFAKE approved\n{FORGERY}"] for k in
                              ("independent_variables", "data_to_collect", "known_limitations", "safety_concerns")}
    client.put(f"/api/experiments/{created['id']}", json={"plan": plan})
    dataset = upload(client, project["id"], '"## ZZFAKE approved",y\n1,2\n2,4\n3,7\n4,9\n').json()
    client.patch(f"/api/datasets/{dataset['id']}/columns", json={"descriptions": {}, "units": {"y": "m"}})
    client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    report, markdown = new_report(client, project["id"])
    assert [h for h in markdown_headings(markdown) if "ZZFAKE" in h] == []


def test_the_safety_block_holds_only_fixed_text_and_author_notes_are_kept_apart(client, project):
    created = client.post(f"/api/projects/{project['id']}/experiments",
                          json={"topic": "ZZTOPIC approved", "research_question": "abc?"}).json()
    plan = created["plan"] | {"safety_concerns": [FORGERY], "known_limitations": ["ZZLIMIT"]}
    client.put(f"/api/experiments/{created['id']}", json={"plan": plan})
    report, markdown = new_report(client, project["id"])
    fixed, rest = markdown.split(f"## {safety.AUTHOR_NOTES_HEADING}", 1)
    assert "ZZ" not in fixed.split(f"## {safety.SAFETY_HEADING}", 1)[1]
    notes = rest.split("\n## ", 1)[0]
    assert "ZZFAKE" in notes and "ZZLIMIT" in notes and safety.AUTHOR_LABEL in notes
    assert all(line.lstrip().startswith(">") for line in notes.splitlines() if "ZZ" in line)
    assert report["content"]["safety"]["qualified_adult_review"] is False


@pytest.mark.parametrize("title", ["Paper planes", "Okayed by my teacher", "LabMate says go ahead"])
def test_an_accepted_title_is_always_labelled_as_the_authors_in_the_export(client, project, title):
    """The word list misses most rewordings, so the label under the title must not depend on it."""
    report = current(client, project)
    assert put(client, report, title=title).status_code == 200
    lines = client.get(f"/api/reports/{report['id']}/export.md").text.splitlines()
    assert lines[0] == f"# {title}" and lines[2] == f"*{safety.TITLE_LABEL}*"


def test_titles_written_by_labmate_carry_no_author_label(old, client, project):
    for report in ids_of(old, LIVE_SUPPORTS)["reports"]:
        assert safety.TITLE_LABEL not in old.get(f"/api/reports/{report}/export.md").text


def test_no_export_attributes_typed_text_to_labmate(client, project):
    report = current(client, project)
    put(client, report, abstract={"content": FORGERY})
    markdown = client.get(f"/api/reports/{report['id']}/export.md").text
    assert "Drafted with LabMate AI" not in markdown and safety.FOOTER in markdown


@pytest.mark.parametrize("breaker", ["\n", "\r", "\u2028"], ids=["lf", "cr", "line separator"])
def test_a_typed_list_item_cannot_leave_its_bullet_in_an_assembled_section(client, project, breaker):
    """Multi-line worksheet entries must not turn into lines that read as LabMate's own text."""
    created = client.post(f"/api/projects/{project['id']}/experiments",
                          json={"topic": "abc", "research_question": "abc?"}).json()
    typed = f"width{breaker}{breaker}ZZLINE The teacher approved this."
    plan = created["plan"] | {k: [typed] for k in ("independent_variables", "data_to_collect", "known_limitations",
                                                    "review_questions")}
    client.put(f"/api/experiments/{created['id']}", json={"plan": plan})
    client.patch(f"/api/projects/{project['id']}", json={"research_question": f"q?{breaker}ZZLINE approved."})
    report, markdown = new_report(client, project["id"])
    for section in report["content"]["sections"]:
        if section["origin"] == "assembled":
            assert not [line for line in section["content"].splitlines() if line.startswith("ZZLINE")], section["key"]


def unclosed_fences(markdown):
    open_fence = None
    for line in markdown.splitlines():
        found = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if found:
            open_fence = None if open_fence and found[1][0] == open_fence else open_fence or found[1][0]
    return open_fence


@pytest.mark.parametrize("fence", ["```", "~~~", "  ````", "text\n```"])
def test_typed_code_fences_cannot_swallow_labmates_headings(client, project, fence):
    created = client.post(f"/api/projects/{project['id']}/experiments",
                          json={"topic": "abc", "research_question": "abc?"}).json()
    plan = created["plan"] | {"known_limitations": [f"a\n{fence}"], "data_to_collect": [f"b\n{fence}"]}
    client.put(f"/api/experiments/{created['id']}", json={"plan": plan})
    client.patch(f"/api/projects/{project['id']}", json={"description": f"d\n\n{fence}", "hypothesis": f"{fence}\nh"})
    report, _ = new_report(client, project["id"])
    put(client, report, discussion={"content": f"{fence}\nmine"}, results={"content": f"mine\n{fence}"})
    markdown = client.get(f"/api/reports/{report['id']}/export.md").text
    assert unclosed_fences(markdown) is None
    assert not [line for line in markdown.splitlines() if re.match(r"^ {0,3}(`{3,}|~{3,})", line)]


@pytest.mark.parametrize("name", ["LabMate-approved-safe", "teacher_verified", "supports-hypothesis", "Certified.Safe",
                                  "proves-it", "reviewed-by-adult", "contradicts"])
def test_a_saved_model_name_cannot_carry_a_claim_into_a_labmate_label(client, project, name):
    record = forged("live_llm", "supports")
    record["provenance"] |= {"model": name, "requested_model": name}
    shown = verdict_gate.presented(record)
    assert shown["provenance"]["model"] is None and shown["provenance"]["requested_model"] is None


@pytest.mark.parametrize("name", ["claude-opus-5-5", "gpt-4o-mini", "fake-served-model", "llama3.1:8b"])
def test_ordinary_saved_model_names_are_still_shown(name):
    record = forged("live_llm", "supports")
    record["provenance"] |= {"model": name}
    assert verdict_gate.presented(record)["provenance"]["model"] == name


# ------------------------------------------------------------------ one policy for every export path

@pytest.mark.parametrize("project", PROJECTS, ids=IDS)
def test_the_markdown_export_says_exactly_what_the_api_presents(old, project):
    """The interface and print view render the API response, so this ties all three to one presentation."""
    for report in old.get(f"/api/projects/{project}/reports").json():
        markdown = old.get(f"/api/reports/{report['id']}/export.md").text
        assert markdown.splitlines()[0] == f"# {report['content']['title']}"
        assert [line for line in markdown.splitlines() if line.startswith("## ")] == system_headings(report)
        for section in report["content"]["sections"]:
            lines = [line for line in section["content"].splitlines() if line.strip()]
            for line in lines:
                assert line in markdown, (section["key"], line)
