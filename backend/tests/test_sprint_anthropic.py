"""Anthropic configuration, request limits, copilot context, plan review. All providers are mocked."""

import json
import re
from pathlib import Path

import pytest
from conftest import upload

from app.config import DEFAULT_ANTHROPIC_MODEL, Settings
from app.services import assistant_service, integrity
from app.services.ai_providers import AnthropicProvider, LLMProvider, build_provider, config_problem
from app.services.ai_service import AIService

EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


def settings(**values):
    base = {"llm_provider": "auto", "ai_provider": "", "anthropic_api_key": "", "llm_api_key": "", "llm_model": "",
            "labmate_live_ai": True}
    return Settings(_env_file=None, **(base | values))


def test_env_template_has_only_empty_secrets_and_loads_as_offline():
    text = EXAMPLE.read_text(encoding="utf-8")
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "LLM_API_KEY"):
        assert re.search(rf"^{name}=$", text, re.MULTILINE), name
    assert not re.search(r"sk-[A-Za-z0-9_-]{8,}", text)
    loaded = Settings(_env_file=EXAMPLE)  # a straight copy must start cleanly
    assert loaded.anthropic_model == DEFAULT_ANTHROPIC_MODEL
    assert re.search(r"^LABMATE_LIVE_AI=false$", text, re.MULTILINE)
    assert loaded.labmate_live_ai is False
    assert loaded.provider_choice == "anthropic" and build_provider(loaded) is None
    assert config_problem(loaded) is None


def test_ai_provider_and_model_are_read_from_the_env_file(reviewed_provider, tmp_path):
    path = tmp_path / "fake.env"
    path.write_text("LABMATE_LIVE_AI=true\nAI_PROVIDER=anthropic\nANTHROPIC_API_KEY=test-key\n"
                    "ANTHROPIC_MODEL=claude-sonnet-5-5\n", encoding="utf-8")
    provider = build_provider(Settings(_env_file=path))
    assert (provider.name, provider.model) == ("anthropic", "claude-sonnet-5-5")


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_model_means_the_default(blank):
    assert settings(anthropic_model=blank).anthropic_model == DEFAULT_ANTHROPIC_MODEL


@pytest.mark.parametrize(
    "ai, legacy, expected",
    [("", "auto", "auto"), ("anthropic", "auto", "anthropic"), ("anthropic", "none", "none"),
     ("none", "anthropic", "none"), ("OpenAI", "", "openai")],
)
def test_offline_wins_between_the_two_provider_settings(ai, legacy, expected):
    assert settings(ai_provider=ai, llm_provider=legacy).provider_choice == expected


def test_timeout_and_retry_policy_reach_the_sdk_client(reviewed_provider):
    provider = build_provider(settings(ai_provider="anthropic", anthropic_api_key="k", llm_timeout_seconds=12))
    assert isinstance(provider, AnthropicProvider)
    # the SDK never retries by itself, so that every attempt is made (and counted) by the provider
    assert (provider._client.timeout, provider._client.max_retries, provider.max_retries) == (12, 0, 0)


def test_installed_sdk_accepts_every_argument_we_send():
    """Guards against SDK drift without any network call."""
    import inspect

    import anthropic

    from app.services.ai_schemas import Interpretation

    accepted = inspect.signature(anthropic.Anthropic(api_key="x").beta.messages.create).parameters
    sent = AnthropicProvider("x", DEFAULT_ANTHROPIC_MODEL, 5).request_args("s", [], Interpretation)
    assert set(sent) <= set(accepted)


# ------------------------------------------------------------------ size limits

def test_history_is_trimmed_to_a_total_budget_newest_first():
    turns = [{"role": role, "content": f"{i}" + "x" * 5999} for i, role in enumerate(["user", "assistant"] * 5)]
    kept = assistant_service.trim_history(turns)
    assert sum(len(t["content"]) for t in kept) <= assistant_service.MAX_HISTORY_CHARS
    assert kept[0]["role"] == "user" and kept == turns[-len(kept):]
    assert assistant_service.trim_history(turns[:1]) == turns[:1]


class Recorder(LLMProvider):
    name = model = "fake"

    def __init__(self):
        self.calls = []

    def complete_json(self, system, messages, schema):
        self.calls.append((system, messages))
        return json.dumps({"answer": "ok"})


def test_long_conversations_send_a_bounded_request(client, project):
    provider = Recorder()
    client.app.state.ai = AIService(provider, 100, require_consent=False, allow_result_text=True)
    history = [{"role": role, "content": "y" * 6000} for role in ["user", "assistant"] * 10]
    response = client.post(f"/api/projects/{project['id']}/assistant", json={"message": "and now?", "history": history})
    assert response.status_code == 200
    total = sum(len(m["content"]) for m in provider.calls[0][1])
    assert total < 45_000  # trimmed history plus the capped project context


# ------------------------------------------------------------------ copilot

def demo_with_results(client):
    project = client.post("/api/demo").json()
    dataset = client.get(f"/api/projects/{project['id']}/datasets").json()[0]
    client.post(f"/api/datasets/{dataset['id']}/analyses", json={})
    return project


def test_context_includes_report_prose_but_never_report_tables(client):
    project = demo_with_results(client)
    report = client.post(f"/api/projects/{project['id']}/reports").json()
    sections = report["content"]["sections"]
    next(s for s in sections if s["key"] == "discussion")["content"] = "MY OWN DISCUSSION NOTES"
    client.put(f"/api/reports/{report['id']}", json={"title": "t", "sections": sections})
    context = client.get(f"/api/projects/{project['id']}/assistant/context").json()["context"]
    draft = context["latest_report_draft"]["sections"]
    assert draft["discussion"] == {"excerpt": "MY OWN DISCUSSION NOTES", "edited_by_author": True, "needs_input": False,
                                   "origin": "author"}
    assert not {"results", "analysis", "visualization"} & set(draft)
    assert "76.3" not in json.dumps(context)  # a plotted data value that appears in the report tables


@pytest.mark.parametrize(
    "question, expected",
    [
        ("Explain my experimental results.", "Linear fit of temperature_celsius vs time_seconds"),
        ("Why does the exponential model fit better?", "it does not explain why"),
        ("What are the limitations of this experiment?", "State limitations specifically"),
        ("What might explain these residual patterns?", "Linear residuals:"),
        ("How can I improve the experiment?", "needs review by a qualified adult"),
        ("What should I investigate next?", "LabMate does not suggest new experiments"),
    ],
)
def test_offline_copilot_handles_the_core_questions_without_overclaiming(client, question, expected):
    project = demo_with_results(client)
    reply = client.post(f"/api/projects/{project['id']}/assistant", json={"message": question}).json()
    assert reply["provenance"]["source"] == "local_fallback"
    assert expected in reply["answer"]
    assert "proven" not in reply["answer"].lower() and "is the correct model" not in reply["answer"]


# ------------------------------------------------------------------ experiment review

def test_a_read_mark_is_explicit_reset_by_edits_and_never_a_review(client, project):
    brief = {"topic": "Cooling", "research_question": "How fast?"}
    created = client.post(f"/api/projects/{project['id']}/experiments", json=brief).json()
    assert created["provenance"].get("read_by_author_at") is None

    def method():
        report = client.post(f"/api/projects/{project['id']}/reports").json()
        return next(s for s in report["content"]["sections"] if s["key"] == "methodology")["content"]

    assert "No qualified adult review is recorded" in method() and "read mark" not in method()
    marked = client.post(f"/api/experiments/{created['id']}/mark-read").json()
    assert marked["provenance"]["read_by_author_at"] and marked["provenance"]["source"] == "local_fallback"
    assert "It is not a review or an approval" in method() and "No qualified adult review is recorded" in method()
    edited = client.put(f"/api/experiments/{created['id']}", json={"plan": created["plan"]}).json()
    assert edited["provenance"]["read_by_author_at"] is None
    assert client.post("/api/experiments/999/mark-read").status_code == 404


# ------------------------------------------------------------------ fit quality is not validity

@pytest.mark.parametrize(
    "sentence, flagged",
    [
        ("The high R² shows the experiment is valid.", True),
        ("An R-squared of 0.99 validates the model.", True),
        ("A high R2 means the measurements are reliable.", True),
        ("A high R² does not show that the experiment is valid.", False),
        ("R² describes how closely the line follows these rows.", False),
    ],
)
def test_integrity_screen_flags_r_squared_as_validity(sentence, flagged):
    assert any("evidence of validity" in w for w in integrity.screen({"summary": sentence})) is flagged
