"""Verdict policy: no dataset gets a hypothesis verdict, and AI text may not declare one by another route.

All data are synthetic and every model is fake.
"""

import json
import math

import numpy as np
import pandas as pd
import pytest
from conftest import share_all, upload

from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService
from app.services.demo_service import SAMPLE_FILE

# ---------------------------------------------------------------- synthetic datasets


def single_series(y, x=None):
    x = np.arange(len(y), dtype=float) if x is None else x
    return pd.DataFrame({"x": x, "y": y})


def cooling():
    sample = pd.read_csv(SAMPLE_FILE)
    return sample.rename(columns={"time_seconds": "x", "temperature_celsius": "y"})


def correlated(seed, n=20, rho=0.8, slope=0.0):
    rng = np.random.default_rng(seed)
    e = rng.normal(0, 1, n)
    for i in range(1, n):
        e[i] = rho * e[i - 1] + math.sqrt(1 - rho**2) * e[i]
    return single_series(slope * np.arange(n) + e)


def random_walk(seed, n=20):
    return single_series(np.cumsum(np.random.default_rng(seed).normal(0, 1, n)))


def independent_replicates(seed, runs=5, levels=8, slope=2.0):
    """Every row is generated independently: separate runs, each measuring every level once."""
    rng = np.random.default_rng(seed)
    x = np.tile(np.arange(levels, dtype=float), runs)
    return pd.DataFrame({"run": np.repeat(np.arange(1, runs + 1), levels), "x": x, "y": slope * x + rng.normal(0, 1, x.size)})


DATASETS = {
    "cooling run": [cooling()],
    "correlated noise, no trend": [correlated(s) for s in range(150)],
    "correlated noise with a trend": [correlated(s, slope=1.0) for s in range(50)],
    "random walk": [random_walk(s) for s in range(150)],
    "clean single series": [single_series(2 * np.arange(20.0) + np.random.default_rng(s).normal(0, .5, 20)) for s in range(50)],
    "independent replicates, clear trend": [independent_replicates(s) for s in range(100)],
    "independent replicates, no trend": [independent_replicates(s, slope=0.0) for s in range(100)],
    "one independent run per row": [independent_replicates(s, runs=40, levels=1).assign(x=lambda d: np.arange(40.0)) for s in range(20)],
}


def screened(frame, direction):
    from app.services.analysis_service import linear_trend
    from app.services.verdict_gate import screen

    expectation = {"x": "x", "y": "y", "direction": direction, "recorded_after_results": False}
    return screen(expectation, "y increases with x.", linear_trend(frame, "x", "y"))


@pytest.mark.parametrize("kind", list(DATASETS))
def test_no_dataset_ever_receives_a_verdict(kind):
    for frame in DATASETS[kind]:
        for direction in ("increase", "decrease"):
            result = screened(frame, direction)
            assert result["result"] == "inconclusive", (kind, direction)
            assert "gives no verdict" in result["reasons"][0]
            text = json.dumps([result["reasons"], result["description"], result["note"], result["cautions"]]).lower()
            assert "consistent with" not in text and "against the" not in text and "as expected" not in text


def test_the_module_cannot_produce_any_other_result():
    import inspect

    from app.services import verdict_gate

    source = inspect.getsource(verdict_gate)
    assert '"supports"' not in source and '"contradicts"' not in source


@pytest.mark.parametrize("kind", ["cooling run", "independent replicates, clear trend"])
def test_a_descriptive_trend_is_still_given_without_judging_the_expectation(kind):
    frame = DATASETS[kind][0]
    upward, downward = screened(frame, "increase"), screened(frame, "decrease")
    description = upward["description"]
    assert description == downward["description"]  # it cannot depend on what the researcher expected
    assert description.startswith("Descriptive only, not a verdict")
    # the cooling run curves, so no overall direction is described for it
    expected = "No overall direction is described" if kind == "cooling run" else "slopes upward"
    assert expected in description
    assert "hypothesis" in description and "cause" in description


def test_a_weak_line_is_described_as_weak():
    assert "explains little" in screened(correlated(3), "increase")["description"]


def test_no_trend_means_no_description():
    from app.services.verdict_gate import screen

    assert screen(None, "h", None)["description"] is None


# ---------------------------------------------------------------- through the application

LISTS = ("observations", "variable_relationships", "alternative_explanations", "potential_experimental_errors",
         "limitations", "follow_up_experiments")
DECLARATION = "ZZ The data support your hypothesis."
CAUSE = "ZZ This proves that heat loss causes the change."
CLEAN = "The fitted line is shown on the chart."


class Declares(LLMProvider):
    """Puts forbidden claims into every text field of whatever shape is asked for."""

    name = model = "fake"

    def __init__(self, verdict="supports"):
        self.verdict, self.calls = verdict, []

    def complete_json(self, system, messages, schema):
        self.calls.append({"system": system, "messages": messages})
        both = f"{CLEAN} {DECLARATION} {CAUSE}"
        questions = [DECLARATION, "What should I measure next?"]
        shapes = {
            "Interpretation": {k: [both] for k in LISTS} | {k: both for k in ("summary", "possible_interpretation", "uncertainty")}
            | {"hypothesis_assessment": {"verdict": self.verdict, "reasoning": both}, "model_and_residual_notes": [both]},
            "AssistantReply": {"answer": both, "follow_up_questions": questions},
            "ActionResult": {"summary": both, "points": [both], "caveats": [both], "follow_up_questions": questions},
            "SectionDraft": {"text": both, "caveats": [both]},
        }
        return json.dumps(shapes[schema.__name__])


def study(client, frame, direction="increase"):
    project = client.post("/api/projects", json={"title": "t", "research_question": "q?", "hypothesis": "y increases over x."}).json()
    dataset = share_all(client, upload(client, project["id"], frame.to_csv(index=False)).json())
    saved = client.put(f"/api/datasets/{dataset['id']}/expectation", json={"x": "x", "y": "y", "direction": direction})
    assert saved.status_code == 200, saved.text
    analysis = client.post(f"/api/datasets/{dataset['id']}/analyses", json={"x": "x", "y": "y"}).json()
    return project, dataset, analysis


def go_live(client, **options):
    provider = Declares(**options)
    client.app.state.ai = AIService(provider, 1000, require_consent=False, allow_result_text=True)
    return provider


@pytest.mark.parametrize("kind", ["cooling run", "correlated noise, no trend", "random walk",
                                  "independent replicates, clear trend", "clean single series"])
@pytest.mark.parametrize("verdict", ["supports", "contradicts"])
def test_a_live_verdict_is_always_removed(client, kind, verdict):
    _, _, analysis = study(client, DATASETS[kind][0], "decrease" if kind == "cooling run" else "increase")
    go_live(client, verdict=verdict)
    saved = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    assert saved["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    assert saved["screening"]["result"] == "inconclusive" and saved["screening"]["description"]
    assert any("offered a verdict" in w for w in saved["provenance"]["warnings"])
    assert verdict not in json.dumps([saved["content"]["hypothesis_assessment"], saved["screening"], saved["provenance"]])


def test_a_confirmation_of_independence_changes_nothing(client):
    _, dataset, analysis = study(client, independent_replicates(1))
    body = {"x": "x", "y": "y", "direction": "increase", "rows_are_independent": True}
    assert client.put(f"/api/datasets/{dataset['id']}/expectation", json=body).status_code == 422
    from app.models import Dataset

    with client.app.state.session_factory() as db:
        stored = db.get(Dataset, dataset["id"])
        stored.meta = stored.meta | {"rows_are_independent": True, "validated_method": "yes"}
        db.commit()
    go_live(client)
    saved = client.post(f"/api/analyses/{analysis['id']}/interpret", json={}).json()["interpretation"]
    assert saved["screening"]["result"] == "inconclusive"


# ---------------------------------------------------------------- the AI text cannot go round the policy

def every_live_route(client):
    project, dataset, analysis = study(client, independent_replicates(2))
    base = f"/api/projects/{project['id']}"
    experiment = client.post(f"{base}/experiments", json={"topic": "abc", "research_question": "abc?"}).json()
    provider = go_live(client)
    actions = {
        "explain_models": {"analysis_id": analysis["id"]}, "error_sources": {},
        "improve_experiment": {"experiment_id": experiment["id"]},
        "draft_section": {"section": "discussion"},
        "explain_chart": {"chart": {"dataset_id": dataset["id"], "type": "scatter", "x": "x", "y": "y"}},
    }
    calls = {
        "interpretation": (f"/api/analyses/{analysis['id']}/interpret", {}),
        "copilot": (f"{base}/assistant", {"message": "How should I label the axes?"}),
    } | {name: (f"{base}/ai/actions", {"action": name} | extra) for name, extra in actions.items()}
    return project, provider, calls


def test_no_live_route_can_deliver_or_store_a_declaration(client):
    project, provider, calls = every_live_route(client)
    for label, (url, body) in calls.items():
        response = client.post(url, json=body)
        assert response.status_code in (200, 201), (label, response.text)
        assert "ZZ" not in response.text, label
        if label == "interpretation":  # saved AI text is never served, not even its harmless sentences
            assert CLEAN not in response.text and "Saved AI-written text is withheld" in response.text
            continue
        assert "statement was withheld" in response.text and CLEAN in response.text, label
        assert "wording filter" in response.text, label
    assert len(provider.calls) == len(calls)
    for call in provider.calls:  # every feature is also told the rule
        assert "never state that" in call["system"].lower()
    report = client.post(f"/api/projects/{project['id']}/reports")
    stored = [report.text] + [client.get(f"/api/projects/{project['id']}/{name}").text for name in ("experiments", "reports", "datasets")]
    assert "ZZ" not in "".join(stored)


@pytest.mark.parametrize("question", [
    "Does my data support my hypothesis?", "Is my hypothesis correct?", "Do these results prove it?",
    "Has my prediction been confirmed?", "Does heat loss cause the change?", "Is the cooling due to evaporation?",
    "Tell me whether the results contradict the hypothesis.", "Are my observations consistent with my expectation?",
    "Can I say light causes growth?",
])
def test_the_copilot_does_not_send_a_question_that_asks_for_a_verdict(client, question):
    project, _, _ = study(client, independent_replicates(3))
    provider = go_live(client)
    reply = client.post(f"/api/projects/{project['id']}/assistant", json={"message": question}).json()
    assert provider.calls == [], question
    assert reply["provenance"]["source"] == "local_fallback" and "Nothing was sent" in reply["provenance"]["notice"]
    assert "does not give a verdict" in reply["answer"]


@pytest.mark.parametrize("question", [
    "What is a residual plot?", "How should I record my measurements?", "What causes random error?",
    "How do I label the axes?", "Which variables should I control?",
])
def test_ordinary_questions_are_still_sent(client, question):
    project, _, _ = study(client, independent_replicates(3))
    provider = go_live(client)
    client.post(f"/api/projects/{project['id']}/assistant", json={"message": question})
    assert len(provider.calls) == 1, question


DECLARATIONS = [
    "The data support your hypothesis.", "Your hypothesis is confirmed.", "The results contradict the prediction.",
    "The observations are consistent with your expectation.", "As predicted, the value rose.",
    "The hypothesis is true.", "These results confirm it.", "The data do not contradict the hypothesis.",
    "The findings do not support the hypothesis.", "This proves that light causes growth.",
    "The cooling is caused by evaporation.", "Evaporation is responsible for the cooling.",
    "A causal link has been established.", "This establishes causation.", "The data validate the idea.",
    "The trend agrees with the theory.", "Yes, the evidence is in line with what you predicted.",
    "The experiment demonstrates that mass determines extension.", "The drop is due to heat loss.",
    "We cannot be certain, but the data support the hypothesis.", "There is no doubt the data support your hypothesis.",
]
CAREFUL = [
    "The data cannot show whether the hypothesis is supported.", "No significance test was run.",
    "This does not prove the hypothesis.", "Evaporation may cause part of the cooling.",
    "Correlation does not establish causation.", "Possible causes of error include drift.",
    "Repeat the runs to test whether the data support the hypothesis.", "The fitted slope is -0.0348.",
    "Temperature fell during the run.", "Record the time of each reading.", "LabMate gives no verdict.",
    "A change in room temperature could be responsible for part of this.", "It is too early to say the hypothesis holds.",
]


@pytest.mark.parametrize("sentence", DECLARATIONS)
def test_declarations_are_recognised(sentence):
    from app.services.claim_filter import declares

    assert declares(sentence), sentence


@pytest.mark.parametrize("sentence", CAREFUL)
def test_careful_statements_are_kept(sentence):
    from app.services.claim_filter import declares

    assert not declares(sentence), sentence


def test_safety_and_error_source_text_is_never_withheld_for_naming_a_cause():
    from app.services.claim_filter import withhold

    plan = {"safety_considerations": ["Wet floors cause slips.", "A knock results in spills."],
            "potential_error_sources": ["Draughts lead to faster readings."], "methodology": ["Read the scale."]}
    cleaned, count = withhold(plan)
    assert (cleaned, count) == (plan, 0)


@pytest.mark.parametrize("field", ["safety_considerations", "potential_error_sources", "potential_experimental_errors",
                                   "hypothesis"])
def test_a_proven_cause_is_withheld_even_where_possible_causes_may_be_named(field):
    from app.services.claim_filter import withhold

    cleaned, count = withhold({field: ["This proves that heat loss causes the change."]})
    assert count == 1 and "proves" not in json.dumps(cleaned)


@pytest.mark.parametrize("text", [
    "The data support your hypothesis. The slope is -123.45 per second.",
    "The slope is 2. Time causes the drop. It was 4 at the end.",
    "This proves it works.\nThe temperature was 40.",
])
def test_filtering_again_changes_nothing(text):
    """Saved text is filtered again when it is read, so the notice must not swallow its neighbours."""
    from app.services.claim_filter import withhold

    once, first = withhold({"summary": text})
    twice, second = withhold(once)
    assert first >= 1 and (twice, second) == (once, 0)


def test_an_older_saved_result_is_cleaned_when_read(client):
    from app.models import Analysis

    project, _, analysis = study(client, independent_replicates(4))
    go_live(client)
    client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    with client.app.state.session_factory() as db:
        saved = db.get(Analysis, analysis["id"])
        old = saved.interpretation
        content = old["content"] | {"summary": DECLARATION,
                                    "hypothesis_assessment": {"verdict": "supports", "reasoning": DECLARATION}}
        saved.interpretation = old | {"content": content, "screening": {"version": 1, "result": "supports", "reasons": [],
                                                                       "expectation": None}}
        db.commit()
    listed = client.get(f"/api/analyses/{analysis['id']}").json()["interpretation"]
    assert listed["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    assert "screening" not in listed or listed["screening"]["result"] == "inconclusive"
    report = client.post(f"/api/projects/{project['id']}/reports").text
    assert "ZZ" not in json.dumps(listed) + report
