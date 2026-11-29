import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import share_all, upload

from app.config import Settings
from app.models import Analysis
from app.services import integrity
from app.services.ai_providers import (
    AnthropicProvider, LLMProvider, OpenAICompatibleProvider, ProviderError, build_provider,
)
from app.services.ai_schemas import AssistantReply, Interpretation
from app.services.ai_service import AIService

CSV = "t,temp\n0,80\n1,70\n2,62\n3,55\n4,50\n5,46\n"
BRIEF = {"topic": "Cooling water", "research_question": "How fast does water cool?", "equipment": "cup, thermometer"}


def interpretation_payload(**overrides):
    payload = {
        "summary": "Temperature decreased.",
        "observations": ["Temperature fell over the run."],
        "possible_interpretation": "Heat may be transferring to the room.",
        "variable_relationships": ["temp decreased as t increased."],
        "hypothesis_assessment": {"verdict": "supports", "reasoning": "The trend is decreasing."},
        "alternative_explanations": ["Evaporation."],
        "potential_experimental_errors": ["Thermometer lag."],
        "limitations": ["One run."],
        "follow_up_experiments": ["Repeat."],
        "uncertainty": "Moderate.",
    }
    return payload | overrides


class FakeProvider(LLMProvider):
    name, model = "fake", "fake-model"

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def complete_json(self, system, messages, schema):
        self.calls.append((system, messages, schema))
        if self.error:
            raise self.error
        return self.reply if isinstance(self.reply, str) else json.dumps(self.reply)


def use(client, provider):
    client.app.state.ai = AIService(provider, per_minute=100, require_consent=False, allow_result_text=True)


def make_analysis(client, project, content=CSV):
    dataset = share_all(client, upload(client, project["id"], content).json())
    return client.post(f"/api/datasets/{dataset['id']}/analyses", json={}).json()


def stored_record(client, analysis):
    """What was saved. Saved AI text is never served again, so the tests read it here."""
    with client.app.state.session_factory() as db:
        return db.get(Analysis, analysis["id"]).interpretation


def interpret(client, analysis):
    response = client.post(f"/api/analyses/{analysis['id']}/interpret", json={})
    assert response.status_code == 200, response.text
    return response.json()["interpretation"]


def test_status_and_offline_fallback_are_labelled(client, project):
    assert client.get("/api/ai/status").json()["live"] is False
    result = interpret(client, make_analysis(client, project))
    assert result["provenance"]["source"] == "local_fallback"
    assert "NOT written by a language model" in result["provenance"]["notice"]
    assert result["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"


def test_valid_live_output_is_accepted_and_raw_rows_are_not_sent(client, project):
    provider = FakeProvider(interpretation_payload())
    use(client, provider)
    # 61.234567 is an ordinary raw value: not a min, max, median or quartile
    analysis = make_analysis(client, project, CSV.replace("2,62", "2,61.234567"))
    result = interpret(client, analysis)
    assert result["provenance"]["source"] == "live_llm"
    # this fake does not report who answered, so the configured model is not claimed
    assert result["provenance"]["model"] is None
    assert result["provenance"]["requested_model"] == "fake-model"
    assert "did not report which model answered" in stored_record(client, analysis)["provenance"]["notice"]
    assert result["provenance"]["withheld"] is True
    # the only warning: the model offered a verdict, and the policy removes every verdict
    assert result["provenance"]["warnings"] == ["The model offered a verdict. It was removed."]
    assert result["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    prompt = provider.calls[0][1][0]["content"]
    assert "calculated_statistics" in prompt and "How does it cool?" in prompt
    assert "61.234567" not in prompt


@pytest.mark.parametrize(
    "reply",
    [
        "not json at all",
        {"summary": "missing everything else"},
        interpretation_payload(hypothesis_assessment={"verdict": "proven", "reasoning": "x"}),
        interpretation_payload(extra_field="unexpected"),
    ],
)
def test_invalid_ai_output_is_discarded(client, project, reply):
    use(client, FakeProvider(reply))
    analysis = make_analysis(client, project)
    result = interpret(client, analysis)
    assert result["provenance"]["source"] == "local_fallback"
    assert "did not match the required structure" in stored_record(client, analysis)["provenance"]["failure"]


@pytest.mark.parametrize("error", [ProviderError("The AI request timed out."), RuntimeError("boom secret")])
def test_provider_failure_falls_back_without_leaking(client, project, error):
    use(client, FakeProvider(error=error))
    result = interpret(client, make_analysis(client, project))
    assert result["provenance"]["source"] == "local_fallback"
    assert "secret" not in json.dumps(result)


def test_integrity_screen_flags_overclaiming(client, project):
    summary = "This proves the hypothesis and is statistically significant (Smith et al.)."
    interpretation = "Time causes the drop. The slope is -123.45 per second."
    use(client, FakeProvider(interpretation_payload(summary=summary, possible_interpretation=interpretation)))
    analysis = make_analysis(client, project)
    served = interpret(client, analysis)
    assert "-123.45" not in json.dumps(served) and "proves" not in served["content"]["summary"]
    result = stored_record(client, analysis)
    # before storing, the declaring sentences are withheld; what remains is still screened
    kept = result["content"]["summary"] + result["content"]["possible_interpretation"]
    assert "proves" not in kept and "Time causes" not in kept and "-123.45" in kept
    warnings = " ".join(result["provenance"]["warnings"])
    assert "withheld" in warnings and "-123.45" in warnings
    # the warning screen itself is unchanged
    screened = " ".join(integrity.screen({"a": summary, "b": interpretation}, {}))
    for fragment in ("certainty language", "significance", "causal wording", "citation"):
        assert fragment in screened


def test_integrity_screen_accepts_negations_and_grounded_numbers():
    content = {"a": "This does not prove causation. We cannot claim statistical significance.", "b": "Mean 60.5."}
    assert integrity.screen(content, {"mean": 60.5000001}) == []


def test_verdict_is_forced_inconclusive_for_tiny_data(client, project):
    use(client, FakeProvider(interpretation_payload()))
    result = interpret(client, make_analysis(client, project, "t,temp\n0,80\n1,70\n2,62\n"))
    assert result["content"]["hypothesis_assessment"]["verdict"] == "inconclusive"
    assert result["provenance"]["warnings"][-1] == "The model offered a verdict. It was removed."


def test_planning_worksheet_offline_then_edit(client, project):
    created = client.post(f"/api/projects/{project['id']}/experiments", json=BRIEF).json()
    assert created["provenance"]["source"] == "local_fallback"
    assert "methodology" not in created["plan"] and "materials_and_equipment" not in created["plan"]
    assert "[Requires user input]" in created["plan"]["hypothesis"]
    plan = created["plan"] | {"hypothesis": "Edited hypothesis"}
    updated = client.put(f"/api/experiments/{created['id']}", json={"plan": plan}).json()
    assert updated["plan"]["hypothesis"] == "Edited hypothesis"
    assert updated["provenance"]["edited"] is True
    bad = client.put(f"/api/experiments/{created['id']}", json={"plan": plan | {"data_to_collect": []}})
    assert bad.status_code == 422 and "data to collect" in bad.json()["error"]["message"]
    assert client.delete(f"/api/experiments/{created['id']}").status_code == 204


def test_assistant_uses_project_context(client, project):
    make_analysis(client, project)
    reply = client.post(
        f"/api/projects/{project['id']}/assistant", json={"message": "What does my data show?"}
    ).json()
    assert reply["provenance"]["source"] == "local_fallback"
    assert "How does it cool?" in reply["answer"] and "Linear fit of temp vs t" in reply["answer"]
    concept = client.post(
        f"/api/projects/{project['id']}/assistant", json={"message": "Explain correlation"}
    ).json()
    assert "Pearson" in concept["answer"]


def test_assistant_live_history_starts_with_user(client, project):
    provider = FakeProvider({"answer": "Because."})
    use(client, provider)
    history = [{"role": "assistant", "content": "Hello"}, {"role": "user", "content": "Hi"},
               {"role": "assistant", "content": "Yes?"}]
    reply = client.post(
        f"/api/projects/{project['id']}/assistant", json={"message": "Why?", "history": history}
    ).json()
    assert reply["answer"] == "Because."
    assert [m["role"] for m in provider.calls[0][1]] == ["user", "assistant", "user"]
    system, messages, _ = provider.calls[0]
    assert "Cooling" not in system  # project text is untrusted: never in the system prompt
    assert "Cooling" in messages[0]["content"] and messages[-1]["content"] == "Why?"


def test_provider_selection(reviewed_provider):
    def settings(**kw):
        base = {"anthropic_api_key": "", "llm_api_key": "", "llm_model": "", "llm_provider": "auto",
                "labmate_live_ai": True}
        return Settings(_env_file=None, **(base | kw))

    assert build_provider(settings()) is None
    assert build_provider(settings(llm_provider="anthropic", anthropic_api_key="k")).name == "anthropic"
    openai = settings(llm_provider="openai", llm_api_key="k", llm_model="m")
    assert build_provider(openai).name == "openai-compatible"
    assert build_provider(settings(anthropic_api_key="k")) is None  # "auto" never turns live AI on
    assert build_provider(settings(llm_provider="none", anthropic_api_key="k")) is None


class FakeAnthropic:
    def __init__(self, stop_reason="end_turn", text='{"answer": "ok"}'):
        self.captured = None
        response = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])

        def create(**kwargs):
            self.captured = kwargs
            return response

        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


def with_client(fake, model="claude-opus-5-5"):
    provider = AnthropicProvider("k", model, 5, max_retries=0)
    provider._client = fake
    return provider


def test_anthropic_provider_request_and_stop_reasons():
    fake = FakeAnthropic()
    provider = with_client(fake)
    assert provider.complete_json("sys", [{"role": "user", "content": "q"}], AssistantReply) == '{"answer": "ok"}'
    assert "fallbacks" not in fake.captured and "betas" not in fake.captured
    assert fake.captured["output_config"]["format"]["type"] == "json_schema"
    assert "temperature" not in fake.captured and "tool_choice" not in fake.captured
    older = with_client(fake, "claude-haiku-4-5")
    assert "effort" not in older.request_args("s", [], Interpretation)["output_config"]
    for reason in ("refusal", "max_tokens"):
        with pytest.raises(ProviderError):
            with_client(FakeAnthropic(reason)).complete_json("s", [], AssistantReply)


def test_anthropic_provider_over_mocked_http(monkeypatch):
    """Runs the real SDK against a mock transport to check the request it actually sends."""
    import httpx2
    from ai_mocks import mock_anthropic

    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta")
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": '{"answer": "ok"}'}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
        })

    provider = mock_anthropic(monkeypatch, handler, key="test")
    assert provider.complete_json("s", [{"role": "user", "content": "q"}], Interpretation) == '{"answer": "ok"}'
    assert "server-side-fallback" not in (seen["beta"] or "") and "fallbacks" not in seen["body"]
    assert seen["body"]["output_config"]["effort"] == "medium"


def test_openai_compatible_provider():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        if "response_format" in body:
            return httpx.Response(400, json={"error": "unsupported"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer": "hi"}'}, "finish_reason": "stop"}]})

    provider = OpenAICompatibleProvider("k", "http://x/v1", "m", 5, transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="HTTP 400"):  # reported, never resent with fewer parameters
        provider.complete_json("s", [{"role": "user", "content": "q"}], AssistantReply)
    assert len(calls) == 1

    accepting = OpenAICompatibleProvider("k", "http://x/v1", "m", 5, transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": '{"answer": "hi"}'},
                                                         "finish_reason": "stop"}]})))
    assert accepting.complete_json("s", [{"role": "user", "content": "q"}], AssistantReply) == '{"answer": "hi"}'

    failing = OpenAICompatibleProvider(
        "sk-secret", "http://x/v1", "m", 5, transport=httpx.MockTransport(lambda r: httpx.Response(401, text="sk-secret"))
    )
    with pytest.raises(ProviderError) as info:
        failing.complete_json("s", [], AssistantReply)
    assert "sk-secret" not in str(info.value)
