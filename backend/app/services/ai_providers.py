"""LLM provider abstraction. A provider takes a prompt and returns raw JSON text.

To add a vendor: subclass LLMProvider and extend build_provider().
"""

import json
from abc import ABC, abstractmethod

import anthropic
import httpx
from pydantic import BaseModel

from ..config import Settings

MAX_OUTPUT_TOKENS = 16000
MAX_RESPONSE_CHARS = 200_000
# Models for which we send adaptive-effort and server-side refusal fallback options.
_CURRENT_CLAUDE = ("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2")


class ProviderError(Exception):
    """Message is safe to show to users: it never contains keys or raw response bodies."""


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def complete_json(self, system: str, messages: list[dict], schema: type[BaseModel]) -> str: ...


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(
        self, api_key: str, model: str, timeout: float, client=None, max_tokens: int = MAX_OUTPUT_TOKENS,
        max_retries: int = 1,
    ):
        self.model = model
        self.max_tokens = max_tokens
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=max_retries)

    def request_args(self, system: str, messages: list[dict], schema: type[BaseModel]) -> dict:
        args = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            "output_config": {"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}},
        }
        if self.model.startswith(_CURRENT_CLAUDE):
            args["output_config"]["effort"] = "medium"
            args["betas"] = ["server-side-fallback-2026-07-01"]
            args["fallbacks"] = "default"
        return args

    def complete_json(self, system, messages, schema):
        try:
            response = self._client.beta.messages.create(**self.request_args(system, messages, schema))
        except anthropic.APITimeoutError:
            raise ProviderError("The AI request timed out.")
        except anthropic.AuthenticationError:
            raise ProviderError("The Anthropic API key was rejected.")
        except anthropic.PermissionDeniedError:
            raise ProviderError("The Anthropic API key lacks permission for this model.")
        except anthropic.NotFoundError:
            raise ProviderError(f"The model '{self.model}' was not found.")
        except anthropic.RateLimitError:
            raise ProviderError("The AI provider is rate limiting requests. Try again shortly.")
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"The AI provider returned an error (HTTP {exc.status_code}).")
        except anthropic.APIConnectionError:
            raise ProviderError("Could not connect to the AI provider.")

        if response.stop_reason == "refusal":
            raise ProviderError("The AI model declined this request.")
        if response.stop_reason == "max_tokens":
            raise ProviderError("The AI response was cut off before it finished.")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text:
            raise ProviderError("The AI response was empty.")
        if len(text) > MAX_RESPONSE_CHARS:
            raise ProviderError("The AI response was larger than allowed.")
        return text


class OpenAICompatibleProvider(LLMProvider):
    name = "openai-compatible"

    def __init__(
        self, api_key: str, base_url: str, model: str, timeout: float, transport=None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ):
        self.model = model
        self.max_tokens = max_tokens
        self._url = base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(headers=headers, timeout=timeout, transport=transport)

    def complete_json(self, system, messages, schema):
        instructions = (
            f"{system}\n\nReply with ONE JSON object only, matching this JSON Schema:\n"
            f"{json.dumps(schema.model_json_schema())}"
        )
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": instructions}, *messages],
            "response_format": {"type": "json_object"},
            "max_tokens": self.max_tokens,
        }
        try:
            response = self._client.post(self._url, json=body)
            if response.status_code == 400:  # some servers reject these optional parameters
                body.pop("response_format")
                body.pop("max_tokens")
                response = self._client.post(self._url, json=body)
            response.raise_for_status()
            choice = response.json()["choices"][0]
            if choice.get("finish_reason") == "length":
                raise ProviderError("The AI response was cut off before it finished.")
            content = choice["message"]["content"]
        except httpx.TimeoutException:
            raise ProviderError("The AI request timed out.")
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"The AI provider returned an error (HTTP {exc.response.status_code}).")
        except httpx.HTTPError:
            raise ProviderError("Could not connect to the AI provider.")
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("The AI provider returned an unexpected response format.")
        if not content:
            raise ProviderError("The AI response was empty.")
        if not isinstance(content, str) or len(content) > MAX_RESPONSE_CHARS:
            raise ProviderError("The AI provider returned an unexpected response format.")
        return content


def config_problem(settings: Settings) -> str | None:
    """Explains a setting that silently results in offline mode. Never includes a key."""
    choice = settings.provider_choice
    if choice not in ("auto", "anthropic", "openai", "none"):
        return "AI_PROVIDER (or LLM_PROVIDER) is not recognised. Use auto, anthropic, openai or none."
    if choice == "none":
        return None
    if choice == "auto":
        if settings.anthropic_api_key:
            return None
        if not settings.llm_api_key:
            return None
        choice = "openai"
    if choice == "anthropic" and not settings.anthropic_api_key:
        return "The provider is set to anthropic but ANTHROPIC_API_KEY is empty."
    if choice == "openai":
        if not settings.llm_model:
            return "An OpenAI-compatible provider needs LLM_MODEL to be set."
        if not settings.llm_base_url.startswith(("https://", "http://")):
            return "LLM_BASE_URL must start with https:// or http://."
    return None


def build_provider(settings: Settings) -> LLMProvider | None:
    if config_problem(settings):
        return None
    choice = settings.provider_choice
    if choice == "auto":
        choice = "anthropic" if settings.anthropic_api_key else "openai" if settings.llm_api_key else "none"
    if choice == "anthropic" and settings.anthropic_api_key:
        return AnthropicProvider(
            settings.anthropic_api_key, settings.anthropic_model, settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_output_tokens, max_retries=settings.llm_max_retries,
        )
    if choice == "openai" and settings.llm_model:
        return OpenAICompatibleProvider(
            settings.llm_api_key, settings.llm_base_url, settings.llm_model, settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_output_tokens,
        )
    return None
