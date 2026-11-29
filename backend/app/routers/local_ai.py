"""The local model. Every request here follows an explicit action in Settings.

No route accepts an address, a model name, a prompt, a project, a dataset or an analysis.
"""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from ..errors import AppError
from ..models import Dataset
from ..security import from_another_computer
from ..services import restricted_assistant
from ..services.ai_service import REMOTE_CLIENT, AIService
from ..services.ai_providers import ProviderError

router = APIRouter(prefix="/api/ai/local", tags=["local-ai"])

TEST_SYSTEM = "You are a friendly assistant. Answer in one short sentence. Use no numbers."
TEST_PROMPT = "Say that you are ready to help explain science words."


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExplainRequest(_Closed):
    task: Literal[restricted_assistant.TASKS]
    topic: str = Field(default="", max_length=80)
    research_question: str = Field(default="", max_length=restricted_assistant.MAX_QUESTION_CHARS)


class WordingRequest(_Closed):
    passage: str = Field(min_length=1, max_length=restricted_assistant.MAX_PASSAGE_CHARS)


def _blocked(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    return REMOTE_CLIENT.replace("Live AI", "The local model") if from_another_computer(peer, request.headers) else None


def _service(request: Request) -> AIService:
    service: AIService = request.app.state.local_ai
    reason = _blocked(request) or (None if service.provider else service.config_problem)
    if reason:
        raise AppError(reason, status=403, code="local_ai_unavailable")
    return service


def _bound(request: Request) -> AIService:
    """The service with the uploaded filenames to remove from typed text."""
    service = _service(request)
    with request.app.state.session_factory() as db:
        filenames = [name for (name,) in db.query(Dataset.filename).all()]
    return service.bound(None, filenames)


def _answer(result: dict) -> dict:
    provenance = result["provenance"]
    return {
        "text": result["text"], "source": provenance["source"], "notice": provenance["notice"],
        "model": provenance["model"],
    }


@router.get("/status")
def status(request: Request):
    """Contacts the local server's health check. Called only while Local Qwen is selected."""
    service: AIService = request.app.state.local_ai
    provider = service.provider
    blocked = _blocked(request)
    base = {"provider": "local_qwen", "name": "Local Qwen3", "connected": False, "address": None, "model": None}
    if blocked or not provider:
        return base | {"message": blocked or service.config_problem}
    connected, message = provider.health()
    return base | {"connected": connected, "message": message, "address": provider.address, "model": provider.model}


@router.get("/tasks")
def tasks():
    return {
        "topics": {task: list(topics) for task, topics in restricted_assistant.TOPICS.items()},
        "max_question_characters": restricted_assistant.MAX_QUESTION_CHARS,
        "max_passage_characters": restricted_assistant.MAX_PASSAGE_CHARS,
    }


@router.post("/test")
def test_prompt(request: Request):
    """One fixed short prompt. It takes no input from the caller."""
    service = _service(request)
    failed = {"ok": False, "reply": None, "model": None}
    try:
        reply = service.provider.chat(
            TEST_SYSTEM, [{"role": "user", "content": TEST_PROMPT}], on_attempt=service.limiter.check
        )
    except ProviderError as exc:
        return failed | {"message": str(exc)}
    if restricted_assistant.breaks_a_rule(str(reply)):
        return failed | {"message": "The local model answered, but its reply broke the assistant's rules, so it "
                                    "is not shown. Try again."}
    return {"ok": True, "reply": str(reply), "model": reply.model, "message": "The local model replied."}


@router.post("/explain")
def explain(body: ExplainRequest, request: Request):
    service = _bound(request)
    try:
        result = restricted_assistant.ask(service, body.task, body.topic, body.research_question)
    except restricted_assistant.NotAllowed as exc:
        raise AppError(str(exc), status=422, code="not_allowed") from None
    return _answer(result)


@router.post("/wording")
def wording(body: WordingRequest, request: Request):
    """A suggested rewrite of a passage the user typed here. Nothing is saved or put into a report."""
    service = _bound(request)
    try:
        result = restricted_assistant.improve_wording(service, body.passage)
    except restricted_assistant.NotAllowed as exc:
        raise AppError(str(exc), status=422, code="not_allowed") from None
    return _answer(result)
