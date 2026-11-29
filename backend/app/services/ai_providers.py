"""LLM provider abstraction. A provider takes a prompt and returns raw JSON text.

To add a vendor: subclass LLMProvider and extend build_provider().

The Anthropic provider is deliberately closed: its address is fixed, it takes no client, transport or
base URL from callers or settings, it ignores proxy settings and does not follow redirects.
"""

import json
import os
import re
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from urllib.parse import urlsplit

import anthropic
import httpx
import httpx2
from pydantic import BaseModel

from ..config import Settings
from ..log_safety import silence_transport_loggers

silence_transport_loggers()  # after the SDK import, which applies ANTHROPIC_LOG

MAX_OUTPUT_TOKENS = 16000
MAX_RESPONSE_CHARS = 200_000
# Models for which we send the effort option.
_CURRENT_CLAUDE = ("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2")

ANTHROPIC_API_URL = "https://api.anthropic.com"
_ALLOWED_DESTINATION = ("https", "api.anthropic.com", 443)
# Settings that would redirect requests, add headers, record TLS session keys or put content into traces.
# Their presence (even empty) keeps live AI off. Values are never read into messages or logs.
UNSAFE_ENVIRONMENT = (
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS",
    "ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE",
    "SSLKEYLOGFILE",
)

# Authorized-adult review. No real provider is built while this is None. It is code, not a setting, on purpose:
# no .env file, environment variable or request can change it. An authorized adult records a review here only
# after completing AI_PROVIDER_REVIEW.md. A line of code cannot prove who wrote it.
PROVIDER_REVIEW: str | None = None
REVIEW_REQUIRED = (
    "Live AI is locked: no authorized adult has recorded a review of provider eligibility, account ownership, "
    "billing, privacy and terms (see AI_PROVIDER_REVIEW.md). No setting can unlock it."
)
_LOCAL_NAMES = ("localhost", "127.0.0.1", "::1")

PING_MAX_TOKENS = 128
PING_PHASE_TIMEOUT = 10.0  # seconds allowed for each of connect, read and write
PING_TOTAL_TIMEOUT = 20.0  # the longest the app waits for a connection test
PING_PROMPT = "Reply with the single word: ready"
MAX_RETRY_WAIT = 5.0

_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}$")


class ProviderError(Exception):
    """Message is safe to show to users: it never contains keys or raw response bodies."""


class Completion(str):
    """The reply text, plus which model the provider says wrote it (None if it did not say)."""

    model: str | None
    fallback: bool

    def __new__(cls, text: str, model: str | None = None, fallback: bool = False):
        value = super().__new__(cls, text)
        value.model, value.fallback = model, fallback
        return value


class Ping:
    def __init__(self, model: str | None, complete: bool):
        self.model, self.complete = model, complete


def _contains_credential(text: str, secret: str) -> bool:
    # a very short string would match ordinary words; real keys are far longer
    return len(secret) >= 8 and secret in text


def safe_model_name(value, secret: str = "") -> str | None:
    """A model name from a response is untrusted text that will be displayed and stored."""
    if not isinstance(value, str) or not _MODEL_NAME.match(value) or value.startswith("sk-"):
        return None
    return None if _contains_credential(value, secret) else value


def key_problem(name: str, key: str) -> str | None:
    """Describes a key that cannot be sent safely. Never includes any part of it."""
    if not all("!" <= character <= "~" for character in key):
        return f"{name} contains spaces, line breaks or non-ASCII characters. Paste the key again."
    return None


def unsafe_environment() -> list[str]:
    return [name for name in UNSAFE_ENVIRONMENT if name in os.environ]


def _unsafe_environment_message(names: list[str]) -> str:
    return (
        f"Live AI is blocked while these environment variables are set: {', '.join(names)}. "
        "Remove them and restart the backend."
    )


class LLMProvider(ABC):
    name: str
    model: str
    destination: str = "the configured AI provider"
    counts_attempts = False  # True when complete_json calls on_attempt() before every HTTP attempt

    @abstractmethod
    def complete_json(self, system: str, messages: list[dict], schema: type[BaseModel]) -> str: ...

    def ping(self, on_attempt: Callable[[], None]) -> Ping:
        """One minimal request that shows whether the provider answers."""
        raise ProviderError("This provider does not support a connection test.")


def _anthropic_transport() -> httpx2.BaseTransport:
    """The only network path to Anthropic. trust_env=False ignores proxy and certificate variables.

    Tests replace this function with a mock transport; there is no setting or argument that does.
    """
    return httpx2.HTTPTransport(trust_env=False)


def _check_destination(request: httpx2.Request) -> None:
    url = request.url
    if (url.scheme, url.host, url.port or 443) != _ALLOWED_DESTINATION:
        raise ProviderError("A request to an unexpected address was blocked.")


def _anthropic_client(api_key: str, timeout: float) -> anthropic.Anthropic:
    blocked = unsafe_environment()
    if blocked:
        raise ProviderError(_unsafe_environment_message(blocked))
    http_client = httpx2.Client(
        transport=_anthropic_transport(),
        trust_env=False,
        follow_redirects=False,  # a redirect would resend project text to another address
        timeout=timeout,
        event_hooks={"request": [_check_destination]},
    )
    return anthropic.Anthropic(
        api_key=api_key,
        base_url=ANTHROPIC_API_URL,
        timeout=timeout,
        max_retries=0,  # retries happen in this module so that each attempt is counted
        http_client=http_client,
        # an explicit option, so the SDK does not read its tracing environment variables
        open_telemetry={"traces": {"enabled": False}, "propagation": False},
    )


def _retry_wait(exc: Exception, attempt: int) -> float:
    response = getattr(exc, "response", None)
    if response is not None:
        for header, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
            try:
                return min(max(float(response.headers.get(header)) * scale, 0.0), MAX_RETRY_WAIT)
            except (TypeError, ValueError):
                pass
    return min(0.5 * 2**attempt, MAX_RETRY_WAIT)


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, anthropic.APIStatusError):
        return exc.status_code in (408, 409, 429) or exc.status_code >= 500
    return isinstance(exc, anthropic.APIConnectionError)  # includes timeouts


class AnthropicProvider(LLMProvider):
    name = "anthropic"
    destination = "api.anthropic.com (Anthropic)"
    counts_attempts = True

    def __init__(
        self, api_key: str, model: str, timeout: float, *, max_tokens: int = MAX_OUTPUT_TOKENS,
        max_retries: int = 0,
    ):
        problem = key_problem("ANTHROPIC_API_KEY", api_key)
        if problem:
            raise ProviderError(problem)
        self.model = model
        self.max_tokens = max_tokens
        self.max_retries = max_retries
        self._api_key = api_key
        self._client = _anthropic_client(api_key, timeout)

    def __repr__(self) -> str:
        return f"AnthropicProvider(model={self.model!r})"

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
        return args

    def _send(self, client, args: dict, attempts: int, on_attempt: Callable[[], None] | None):
        """Makes up to `attempts` HTTP attempts. Errors are replaced by fixed, safe messages."""
        failure: Exception | None = None
        for attempt in range(attempts):
            blocked = unsafe_environment()
            if blocked:
                raise ProviderError(_unsafe_environment_message(blocked))
            if on_attempt:
                try:
                    on_attempt()
                except Exception:
                    if failure is None:
                        raise  # nothing was sent: report the rate limit itself
                    break  # no allowance left for a retry: report why the sent attempt failed
            try:
                return client.beta.messages.create(**args)
            except anthropic.AnthropicError as exc:
                failure = exc
                if attempt + 1 >= attempts or not _retryable(exc):
                    break
                time.sleep(_retry_wait(exc, attempt))
        raise ProviderError(self._explain(failure)) from None

    def _explain(self, exc: Exception | None) -> str:
        if isinstance(exc, anthropic.APITimeoutError):
            return "The AI request timed out."
        if isinstance(exc, anthropic.AuthenticationError):
            return "The Anthropic API key was rejected."
        if isinstance(exc, anthropic.PermissionDeniedError):
            return "The Anthropic API key lacks permission for this model."
        if isinstance(exc, anthropic.NotFoundError):
            return f"The model '{self.model}' was not found."
        if isinstance(exc, anthropic.RateLimitError):
            return "The AI provider is rate limiting requests. Try again shortly."
        if isinstance(exc, anthropic.APIStatusError):
            return f"The AI provider returned an error (HTTP {exc.status_code})."
        if isinstance(exc, anthropic.APIConnectionError):
            return "Could not connect to the AI provider."
        return "The AI request failed unexpectedly."

    def _served(self, response) -> tuple[str | None, bool]:
        """The model that produced the message, and whether a server-side fallback was involved."""
        served = safe_model_name(getattr(response, "model", None), self._api_key)
        kinds = [getattr(block, "type", None) for block in getattr(response, "content", None) or []]
        iterations = getattr(getattr(response, "usage", None), "iterations", None) or []
        kinds += [getattr(entry, "type", None) for entry in iterations]
        return served, any(kind in ("fallback", "fallback_message") for kind in kinds)

    def complete_json(self, system, messages, schema, on_attempt: Callable[[], None] | None = None):
        response = self._send(
            self._client, self.request_args(system, messages, schema), 1 + self.max_retries, on_attempt
        )
        if response.stop_reason == "refusal":
            raise ProviderError("The AI model declined this request.")
        if response.stop_reason == "max_tokens":
            raise ProviderError("The AI response was cut off before it finished.")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text:
            raise ProviderError("The AI response was empty.")
        if len(text) > MAX_RESPONSE_CHARS:
            raise ProviderError("The AI response was larger than allowed.")
        if _contains_credential(text, self._api_key):
            raise ProviderError("The AI response contained a credential, so it was discarded.")
        return Completion(text, *self._served(response))

    def ping_args(self) -> dict:
        """Fixed content only: no project data, no system prompt and no fallback to another model."""
        args = {
            "model": self.model,
            "max_tokens": PING_MAX_TOKENS,
            "messages": [{"role": "user", "content": PING_PROMPT}],
        }
        if self.model.startswith(_CURRENT_CLAUDE):
            args["output_config"] = {"effort": "low"}
        return args

    def ping(self, on_attempt):
        client = _anthropic_client(self._api_key, PING_PHASE_TIMEOUT)  # its own client, so it can be closed
        response = _within(PING_TOTAL_TIMEOUT, client.close,
                           lambda: self._send(client, self.ping_args(), 1, on_attempt))
        client.close()
        stop = getattr(response, "stop_reason", None)
        if stop == "refusal":
            raise ProviderError("The provider answered, but the model declined the test request.")
        if getattr(response, "type", None) != "message" or stop not in ("end_turn", "stop_sequence", "max_tokens"):
            raise ProviderError("The provider returned an unexpected response format.")
        served, _ = self._served(response)
        return Ping(served, stop != "max_tokens")


def _within(seconds: float, cancel: Callable[[], None], work: Callable):
    """A total deadline: per-phase network timeouts alone do not limit a slowly trickling reply."""
    outcome: dict = {}

    def run():
        try:
            outcome["value"] = work()
        except BaseException as exc:  # handed to the caller's thread
            outcome["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        cancel()
        raise ProviderError(f"The connection test did not finish within {seconds:g} seconds.")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["value"]


class OpenAICompatibleProvider(LLMProvider):
    """Its address is configurable by design (LLM_BASE_URL). Proxy variables and redirects are ignored."""

    name = "openai-compatible"
    counts_attempts = True

    def __init__(
        self, api_key: str, base_url: str, model: str, timeout: float, transport=None,
        max_tokens: int = MAX_OUTPUT_TOKENS,
    ):
        problem = key_problem("LLM_API_KEY", api_key)
        if problem:
            raise ProviderError(problem)
        self.model = model
        self.max_tokens = max_tokens
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self.destination = urlsplit(self._url).hostname or "the configured address"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(
            headers=headers, timeout=timeout, transport=transport, trust_env=False, follow_redirects=False
        )

    def __repr__(self) -> str:
        return f"OpenAICompatibleProvider(model={self.model!r})"

    def _post(self, body: dict, on_attempt, **options):
        if on_attempt:
            on_attempt()
        return self._client.post(self._url, json=body, **options)

    def _chat(self, body: dict, on_attempt, **options) -> tuple[dict, str | None]:
        try:
            response = self._post(body, on_attempt, **options)
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
            if not isinstance(choice, dict):
                raise TypeError("choice")
            return choice, safe_model_name(data.get("model"), self._api_key)
        except httpx.TimeoutException:
            raise ProviderError("The AI request timed out.") from None
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"The AI provider returned an error (HTTP {exc.response.status_code}).") from None
        except httpx.HTTPError:
            raise ProviderError("Could not connect to the AI provider.") from None
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            raise ProviderError("The AI provider returned an unexpected response format.") from None

    def complete_json(self, system, messages, schema, on_attempt: Callable[[], None] | None = None):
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
        choice, served = self._chat(body, on_attempt)  # sent once: a rejected request is reported, not resent
        if choice.get("finish_reason") == "length":
            raise ProviderError("The AI response was cut off before it finished.")
        content = (choice.get("message") or {}).get("content")
        if not content:
            raise ProviderError("The AI response was empty.")
        if not isinstance(content, str) or len(content) > MAX_RESPONSE_CHARS:
            raise ProviderError("The AI provider returned an unexpected response format.")
        if _contains_credential(content, self._api_key):
            raise ProviderError("The AI response contained a credential, so it was discarded.")
        return Completion(content, served)

    def ping(self, on_attempt):
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": PING_PROMPT}],
            "max_tokens": PING_MAX_TOKENS,
        }
        choice, served = _within(
            PING_TOTAL_TIMEOUT, lambda: None,
            lambda: self._chat(body, on_attempt, timeout=PING_PHASE_TIMEOUT),
        )
        if "message" not in choice:
            raise ProviderError("The AI provider returned an unexpected response format.")
        return Ping(served, choice.get("finish_reason") != "length")


def _selected_key(settings: Settings, choice: str) -> str:
    secret = settings.anthropic_api_key if choice == "anthropic" else settings.llm_api_key
    return secret.get_secret_value()


def _is_local_name(name: str) -> bool:
    return name in _LOCAL_NAMES or name.endswith(".localhost")


def answers_other_hosts(settings: Settings) -> bool:
    origins = [(urlsplit(origin).hostname or "") for origin in settings.cors_origin_list]
    return not all(_is_local_name(name) for name in [*settings.allowed_host_list, *origins])


def _plaintext_to_another_computer(address: str) -> bool:
    parts = urlsplit(address)
    return parts.scheme != "https" and not (parts.scheme == "http" and _is_local_name(parts.hostname or ""))


def config_problem(settings: Settings) -> str | None:
    """Explains a setting that results in offline mode. Never includes a key."""
    choice = settings.provider_choice
    if choice not in ("auto", "anthropic", "openai", "none", "local_qwen"):
        return "AI_PROVIDER (or LLM_PROVIDER) is not recognised. Use anthropic, openai or none."
    if choice in ("none", "local_qwen"):  # local_qwen is chosen in Settings and never builds a cloud provider
        return None
    has_key = bool(_selected_key(settings, "anthropic") or _selected_key(settings, "openai"))
    if not settings.labmate_live_ai:
        if has_key:
            return (
                "Live AI is off, although an API key is present. A key alone never turns it on: "
                "set LABMATE_LIVE_AI=true and AI_PROVIDER to opt in."
            )
        return None
    if choice == "auto":
        return "LABMATE_LIVE_AI is on, but no provider was chosen. Set AI_PROVIDER to anthropic or openai."
    key = _selected_key(settings, choice)
    if choice == "anthropic":
        if not key:
            return "The provider is set to anthropic but ANTHROPIC_API_KEY is empty."
        if safe_model_name(settings.anthropic_model, key) is None:
            return "ANTHROPIC_MODEL is not a valid model name."
        problem = key_problem("ANTHROPIC_API_KEY", key)
    else:
        if not settings.llm_model:
            return "An OpenAI-compatible provider needs LLM_MODEL to be set."
        if safe_model_name(settings.llm_model, key) is None:
            return "LLM_MODEL is not a valid model name."
        if _plaintext_to_another_computer(settings.llm_base_url):
            return "LLM_BASE_URL must use https:// (plain http:// is accepted only for this computer)."
        problem = key_problem("LLM_API_KEY", key)
    if problem:
        return problem
    blocked = unsafe_environment()
    if blocked:
        return _unsafe_environment_message(blocked)
    if answers_other_hosts(settings):
        return (
            "Live AI is blocked because this API has no authentication: ALLOWED_HOSTS and CORS_ORIGINS must name "
            "this computer only."
        )
    return None if PROVIDER_REVIEW else REVIEW_REQUIRED


def build_provider(settings: Settings) -> LLMProvider | None:
    """Returns None (offline) unless live AI was explicitly turned on and is safely configured."""
    silence_transport_loggers()
    if not settings.labmate_live_ai or config_problem(settings):
        return None
    choice = settings.provider_choice
    if choice == "anthropic":
        return AnthropicProvider(
            _selected_key(settings, choice), settings.anthropic_model, settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_output_tokens,
        )
    if choice == "openai":
        return OpenAICompatibleProvider(
            _selected_key(settings, choice), settings.llm_base_url, settings.llm_model,
            settings.llm_timeout_seconds, max_tokens=settings.llm_max_output_tokens,
        )
    return None
