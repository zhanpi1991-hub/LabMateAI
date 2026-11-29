"""Builds the production Anthropic provider over a mock transport. Only tests can do this."""

import httpx2

from app.services import ai_providers
from app.services.ai_providers import AnthropicProvider


def mock_anthropic(monkeypatch, handler, key="sk-ant-CANARY", model="claude-opus-5-5", **options):
    monkeypatch.setattr(ai_providers, "_anthropic_transport", lambda: httpx2.MockTransport(handler))
    options.setdefault("max_retries", 0)
    return AnthropicProvider(key, model, 5, **options)
