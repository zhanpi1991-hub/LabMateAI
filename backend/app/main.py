import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .config import Settings
from .database import make_session_factory
from .errors import AppError, error_body
from .routers import datasets, projects, research
from .security import LocalAppGuard
from .services.ai_providers import build_provider, config_problem
from .services.ai_service import AIService

log = logging.getLogger("labmate")


def create_app(settings: Settings | None = None, ai: AIService | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title="LabMate AI API",
        version="0.1.0",
        description="Scientific research workspace. Statistics are computed deterministically; "
        "AI output is labelled with its true source.",
    )
    app.state.settings = settings
    app.state.engine, app.state.session_factory = make_session_factory(settings.resolved_database_url)
    app.state.ai = ai or AIService(
        build_provider(settings), settings.ai_requests_per_minute, config_problem(settings)
    )

    app.add_middleware(LocalAppGuard, settings=settings)

    # added after the guard so CORS headers are also present on its responses
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_request, exc: AppError):
        return JSONResponse(error_body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()
        ]
        summary = "; ".join(f"{d['field'] or 'request'}: {d['message']}" for d in details[:3])
        return JSONResponse(error_body("validation_error", summary, details), status_code=422)

    @app.exception_handler(HTTPException)
    async def handle_http(_request, exc: HTTPException):
        return JSONResponse(error_body("http_error", str(exc.detail)), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def handle_unexpected(_request, exc: Exception):
        log.exception("Unhandled error")
        return JSONResponse(error_body("internal_error", "Something went wrong on the server."), status_code=500)

    @app.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok"}

    @app.get("/api/ai/status", tags=["system"])
    def ai_status():
        return app.state.ai.status() | {
            "limits": {
                "max_upload_mb": settings.max_upload_mb,
                "max_rows": settings.max_rows,
                "max_columns": settings.max_columns,
            }
        }

    @app.post("/api/ai/test", tags=["ai"])
    def ai_test():
        """Makes one tiny provider request. Only called when the user presses the test button."""
        return app.state.ai.test_connection()

    for module in (projects, datasets, research):
        app.include_router(module.router)
    return app


def __getattr__(name: str):
    """Builds the server's app only when `app.main:app` is requested, so importing this module
    (as the tests do) never reads backend/.env or opens the real workspace database."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
