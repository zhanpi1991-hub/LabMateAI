"""A small model running on this computer under llama-server, reached over loopback only.

Closed on purpose:
- the address comes from backend/.env or the default, never from a request, and must be a loopback address;
- proxy variables are ignored, redirects are not followed and no key is sent;
- each request is sent once, one at a time, and never falls back to another provider;
- it can fill only a single short text field, so it cannot produce an interpretation or any structured result;
- the model gets no tools. Only the reply's `content` is used: reasoning text is never shown;
- prompts and replies are not logged or stored.

LabMate never starts or stops llama-server.
"""

import ipaddress
import json
import re
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

from ..config import Settings
from ..log_safety import silence_transport_loggers
from .ai_providers import Completion, LLMProvider, Ping, ProviderError, answers_other_hosts, safe_model_name
from .ai_service import AIService

MAX_TOKENS = 256
TEMPERATURE = 0.2
CONNECT_TIMEOUT = 3.0
HEALTH_TIMEOUT = 3.0
MAX_BODY_BYTES = 1_000_000
MAX_TEXT_CHARS = 4000

# Qwen3 can spend its whole budget on reasoning and leave the answer empty; this switch turns that off.
NO_THINK = "/no_think"
_SWITCHES = re.compile(r"/(?:no_)?think\b", re.IGNORECASE)
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_THINK_TAG = re.compile(r"</?think>", re.IGNORECASE)

BAD_ADDRESS = (
    "LOCAL_QWEN_BASE_URL must be http:// followed by a loopback address of this computer and a port, such as "
    "http://127.0.0.1:8080, with nothing after it."
)
DISABLED = "Local Qwen is switched off (LOCAL_QWEN_ENABLED=false)."
EXPOSED = (
    "Local Qwen is unavailable because this API has no authentication: ALLOWED_HOSTS and CORS_ORIGINS must name "
    "this computer only."
)


def loopback_base_url(value: str) -> str | None:
    """The normalised address if it can only mean this computer, otherwise None."""
    if not value or any(ch.isspace() or ch in "\\@?#" or not ch.isprintable() for ch in value):
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.scheme != "http" or parts.path not in ("", "/") or port == 0:
        return None
    if host == "localhost":
        host = "127.0.0.1"  # never left to name resolution
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return None  # any other name, including look-alikes of localhost
    if not address.is_loopback or getattr(address, "ipv4_mapped", None) or getattr(address, "scope_id", None):
        return None
    shown = f"[{address}]" if address.version == 6 else str(address)
    return f"http://{shown}" + (f":{port}" if port is not None else "")


def without_thinking(text: str) -> str:
    """Exactly one /no_think, at the end. Switches already in the text are removed so none can re-enable thinking."""
    return f"{_SWITCHES.sub('', text).strip()} {NO_THINK}"


def _transport() -> httpx.BaseTransport:
    """Tests replace this with a mock transport."""
    return httpx.HTTPTransport(trust_env=False)


class LocalQwenProvider(LLMProvider):
    name = "local_qwen"
    destination = "this computer"
    counts_attempts = True
    local_text_only = True  # lets AIService send it a restricted explanation, and nothing that sees results
    plain_prompts = True  # a very small model needs short, plain instructions

    def __init__(self, base_url: str, model: str, timeout: float):
        address = loopback_base_url(base_url)
        if address is None:
            raise ProviderError(BAD_ADDRESS)
        if safe_model_name(model) is None:
            raise ProviderError("LOCAL_QWEN_MODEL is not a valid model name.")
        silence_transport_loggers()
        self.address, self.model, self.timeout = address, model, timeout
        self._busy = threading.Lock()  # the model server handles one request at a time on this hardware
        self._client = httpx.Client(
            base_url=address, transport=_transport(), trust_env=False, follow_redirects=False,
            timeout=httpx.Timeout(timeout, connect=CONNECT_TIMEOUT),
        )

    def __repr__(self) -> str:
        return f"LocalQwenProvider(model={self.model!r})"

    def _unreachable(self) -> str:
        return (
            f"The local model server cannot be reached at {self.address}. Start llama-server on this computer, "
            "then check the connection."
        )

    def _fetch(self, method: str, path: str, timeout: float, body: dict | None = None) -> tuple[int, bytes]:
        """One HTTP request with a size limit and a deadline. Errors become fixed messages."""
        deadline = time.monotonic() + timeout
        try:
            with self._client.stream(
                method, path, json=body, timeout=httpx.Timeout(timeout, connect=CONNECT_TIMEOUT)
            ) as response:
                received = bytearray()
                for chunk in response.iter_bytes():
                    received += chunk
                    if len(received) > MAX_BODY_BYTES:
                        raise ProviderError("The local model's reply was larger than allowed.")
                    if time.monotonic() > deadline:
                        raise ProviderError(f"The local model did not answer within {timeout:g} seconds.")
                return response.status_code, bytes(received)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise ProviderError(self._unreachable()) from None
        except httpx.TimeoutException:
            raise ProviderError(f"The local model did not answer within {timeout:g} seconds.") from None
        except httpx.HTTPError:
            raise ProviderError("The connection to the local model server failed.") from None

    @staticmethod
    def _check_status(status: int) -> None:
        if status == 503:
            raise ProviderError("The local model server is still loading the model. Wait a little, then try again.")
        if status != 200:
            raise ProviderError(f"The local model server returned an error (HTTP {status}).")

    def health(self) -> tuple[bool, str]:
        """Asks the running server. A configured address alone never counts as connected."""
        try:
            status, raw = self._fetch("GET", "/health", HEALTH_TIMEOUT)
            self._check_status(status)
            if json.loads(raw).get("status") != "ok":
                raise ValueError
        except ProviderError as exc:
            return False, str(exc)
        except (ValueError, AttributeError):
            return False, "Something answered at this address, but with an unexpected health reply."
        return True, "The local model server answered its health check."

    def chat(self, system: str, messages: list[dict], on_attempt: Callable[[], None] | None = None) -> Completion:
        sent = [dict(m) for m in messages]
        if not sent or sent[-1]["role"] != "user":
            raise ProviderError("There is nothing to send to the local model.")
        sent[-1]["content"] = without_thinking(sent[-1]["content"])
        if not self._busy.acquire(blocking=False):
            raise ProviderError("The local model is busy with another request. Wait for it to finish.")
        try:
            if on_attempt:
                on_attempt()
            status, raw = self._fetch("POST", "/v1/chat/completions", self.timeout, {
                "model": self.model,
                "messages": [{"role": "system", "content": system}, *sent],
                "max_tokens": MAX_TOKENS,
                "temperature": TEMPERATURE,
                "stream": False,
            })
        finally:
            self._busy.release()
        self._check_status(status)
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            content = choice["message"].get("content")  # never reasoning_content
            finish = choice.get("finish_reason")
            if content is not None and not isinstance(content, str):
                raise TypeError("content")
            reported = data.get("model")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("The local model server returned an unexpected response format.") from None
        text = _THINK_BLOCK.sub("", content or "").strip()
        if not text or _THINK_TAG.search(text):
            raise ProviderError("The local model produced no user-facing content.")
        if finish == "length":
            raise ProviderError(f"The local model's answer was cut off at {MAX_TOKENS} tokens, so it is not shown.")
        if len(text) > MAX_TEXT_CHARS:
            raise ProviderError("The local model's reply was larger than allowed.")
        # llama-server reports a full file path; only the file name is shown or kept
        if isinstance(reported, str):
            reported = re.split(r"[\\/]", reported)[-1]
        return Completion(text, safe_model_name(reported))

    def complete_json(self, system, messages, schema: type[BaseModel], on_attempt=None):
        fields = list(schema.model_fields.items())
        if len(fields) != 1 or fields[0][1].annotation is not str:
            raise ProviderError("The local model is only used for short text explanations.")
        reply = self.chat(system, messages, on_attempt)
        # the model writes plain text; the app, not the model, puts it into the expected shape
        return Completion(json.dumps({fields[0][0]: str(reply)}), reply.model)

    def ping(self, on_attempt):
        reply = self.chat("Reply briefly.", [{"role": "user", "content": "Say that you are ready."}], on_attempt)
        return Ping(reply.model, True)


def build_local_ai(settings: Settings) -> AIService:
    """The local model's own service, independent of every cloud provider setting. Contacts nothing.

    No sharing confirmation: nothing leaves this computer, and each request follows a button press that shows
    what is being asked. The lock on features that see results stays closed.
    """
    problem, provider = None, None
    if not settings.local_qwen_enabled:
        problem = DISABLED
    elif answers_other_hosts(settings):
        problem = EXPOSED
    else:
        try:
            provider = LocalQwenProvider(
                settings.local_qwen_base_url, settings.local_qwen_model, settings.local_qwen_timeout_seconds
            )
        except ProviderError as exc:
            problem = str(exc)
    return AIService(provider, settings.ai_requests_per_minute, problem, require_consent=False)
