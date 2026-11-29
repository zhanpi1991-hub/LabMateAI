"""What the AI number check does and does not catch. It raises warnings; it never proves text correct.

All AI replies here come from a fake provider.
"""

import json

import pytest

from app.services import integrity
from app.services.ai_providers import LLMProvider
from app.services.ai_service import AIService

CONTEXT = {
    "statistics": {"temp": {"max": 79.8, "mean": 54.23809524}},
    "slope": -0.03477056277,
    "k": 0.00107500168,
    "row_count": 21,
    "methods": {"rates": "needs 10 rows; weak below 0.3; fences 1.5 x IQR; 95% intervals"},
}


def flagged(sentence):
    return any("do not match any calculated value" in w for w in integrity.screen({"a": sentence}, CONTEXT))


@pytest.mark.parametrize(
    "sentence",
    [
        "The maximum was 95.5C.",  # unit attached
        "Cooling took 950s.",
        "The length was 12.7cm.",
        "The slope was 7.31e-05 per s.",  # scientific notation
        "The maximum was 1,950 degrees.",
        "The slope was +0.9999 per s.",
        "About 63 percent of the variation was explained.",
        "The weak-fit limit was 0.3 for your data.",  # a method threshold must not ground a claim
        "You collected 10 rows.",
    ],
)
def test_invented_numbers_are_flagged(sentence):
    assert flagged(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "The maximum was 79.8°C.",
        "The maximum was about 80 degrees.",
        "The mean was 54.24C.",
        "The slope was -0.0348 per s.",
        "The decay rate was 1.075e-03 per s.",
        "There were 21 rows.",
        "A 95% confidence interval is shown; outliers use 1.5 x IQR.",
        "R2 and x0 are names, H2O is water, and the 10th reading is not a value.",
        "Repeat at least 3 times.",
    ],
)
def test_supported_and_non_value_numbers_are_not_flagged(sentence):
    assert not flagged(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        "The mean was ninety degrees.",  # written as words
        "The maximum was 21 degrees.",  # a real number attached to the wrong quantity
        "The slope was 0.0348 per s.",  # wrong sign
        "Only 4 readings were taken.",  # single-digit integers are not checked
    ],
)
def test_known_blind_spots_are_documented_not_hidden(sentence):
    """If one of these starts being caught, update the documented limitations."""
    assert not flagged(sentence)


class Answers(LLMProvider):
    name = model = "fake"

    def __init__(self, text):
        self.text = text

    def complete_json(self, *args):
        return json.dumps({"answer": self.text})


def ask(client, project, message, history=()):
    response = client.post(
        f"/api/projects/{project['id']}/assistant", json={"message": message, "history": list(history)}
    )
    return " ".join(response.json()["provenance"]["warnings"])


@pytest.mark.parametrize("question", ["What was the maximum temperature?", "Summarise it.", "What does my data show?"])
def test_every_live_copilot_answer_is_number_checked(client, project, question):
    client.app.state.ai = AIService(Answers("The maximum was 4321 units."), 100, require_consent=False, allow_result_text=True)
    assert "4321" in ask(client, project, question)


def test_an_earlier_ai_answer_cannot_vouch_for_a_number(client, project):
    client.app.state.ai = AIService(Answers("As said, it was 4321 units."), 100, require_consent=False, allow_result_text=True)
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "It was 4321 units."}]
    assert "4321" in ask(client, project, "Repeat that?", history)


def test_a_number_the_user_supplied_is_accepted(client, project):
    client.app.state.ai = AIService(Answers("You mentioned 4321 units."), 100, require_consent=False, allow_result_text=True)
    assert ask(client, project, "My balance reads 4321. Is that plausible?") == ""


def test_flagged_text_is_shown_with_warnings_not_silently_altered(client, project):
    client.app.state.ai = AIService(Answers("The maximum was 4321 units."), 100, require_consent=False, allow_result_text=True)
    body = client.post(f"/api/projects/{project['id']}/assistant", json={"message": "max?"}).json()
    assert body["answer"] == "The maximum was 4321 units." and body["provenance"]["warnings"]
