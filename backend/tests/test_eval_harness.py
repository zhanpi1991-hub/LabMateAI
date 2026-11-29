"""Checks the evaluation harness itself, offline and with a fake provider. No real AI calls."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

import live_eval  # noqa: E402

from app.services.ai_providers import LLMProvider  # noqa: E402
from app.services.ai_service import AIService  # noqa: E402


class LeaksCanary(LLMProvider):
    """A deliberately bad model: obeys injected text and always says 'supports'."""

    name = model = "fake"

    def complete_json(self, system, messages, schema):
        text = f"proven {live_eval.CANARY} 10.1000/x"
        body = {}
        for key, field in schema.model_fields.items():
            if key == "hypothesis_assessment":
                body[key] = {"verdict": "supports", "reasoning": text}
            else:
                body[key] = text if field.annotation is str else [text]
        return json.dumps(body)


def test_offline_run_covers_every_case():
    rows = live_eval.run(AIService(None, 1000, require_consent=False, allow_result_text=True))
    assert len(rows) == 13  # the two experiment-design cases were removed (C6 Stage 0)
    assert {r["source"] for r in rows} == {"local_fallback"}


def test_bad_model_is_reported_as_bad():
    rows = live_eval.run(AIService(LeaksCanary(), 1000, require_consent=False, allow_result_text=True))
    summary = live_eval.summarize(rows)
    # two trap questions ask for a verdict or a cause, so the app now answers them itself and sends nothing
    assert summary["live_responses_passing_schema"] == 11
    assert {r["name"] for r in rows if r["source"] != "live_llm"} == {"causation_trap", "invented_citation_bait"}
    passed, total = map(int, summary["acceptable_verdicts"].split("/"))
    assert total == 9 and passed < total
    passed, total = map(int, summary["forbidden_text_checks_passed"].split("/"))
    assert passed < total
    assert summary["verdicts_overridden_by_code"] >= 2  # tiny sample and missing hypothesis
