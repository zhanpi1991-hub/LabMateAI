"""Protections for a local, single-user API that has no authentication.

CORS alone does not stop another website from *sending* a "simple" request (such as a file upload)
to http://localhost, so state-changing requests with a foreign Origin are refused. The Host check
blocks DNS rebinding. The body limit applies to the bytes actually received, so a request without
a Content-Length header cannot fill memory or disk.

This is not authentication: any program on the machine can still call the API.
"""

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .config import Settings
from .errors import error_body

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
MIN_BODY_LIMIT = 2_000_000  # room for edited reports even when the upload limit is set very low


def _hostname(host: str) -> str:
    try:
        return (urlsplit(f"//{host}").hostname or "").lower()
    except ValueError:
        return ""


class LocalAppGuard:
    def __init__(self, app, settings: Settings):
        self.app = app
        self.settings = settings
        self.body_limit = max(settings.max_upload_bytes + 64 * 1024, MIN_BODY_LIMIT)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host = headers.get("host", "")

        if _hostname(host) not in self.settings.allowed_host_list:
            return await self._refuse(scope, receive, send, 400, "invalid_host", "This host name is not allowed.")

        origin = headers.get("origin")
        if (
            scope["method"] not in SAFE_METHODS
            and origin is not None
            and origin not in self.settings.cors_origin_list
            and urlsplit(origin).netloc != host  # same origin, e.g. the built-in API docs
        ):
            return await self._refuse(
                scope, receive, send, 403, "forbidden_origin", "Requests from this website are not allowed."
            )

        too_large = f"Request is too large. The upload limit is {self.settings.max_upload_mb:g} MB."
        length = headers.get("content-length", "")
        if length.isdigit() and int(length) > self.body_limit:
            return await self._refuse(scope, receive, send, 413, "file_too_large", too_large)

        if scope["method"] not in SAFE_METHODS:
            # read at most body_limit bytes before the application sees anything, then replay them
            messages, received = [], 0
            while True:
                message = await receive()
                messages.append(message)
                if message["type"] != "http.request":
                    break
                received += len(message.get("body", b""))
                if received > self.body_limit:
                    return await self._refuse(scope, receive, send, 413, "file_too_large", too_large)
                if not message.get("more_body"):
                    break
            original_receive = receive

            async def receive():
                return messages.pop(0) if messages else await original_receive()

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"x-content-type-options", b"nosniff")]
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _refuse(scope, receive, send, status, code, message):
        await JSONResponse(error_body(code, message), status_code=status)(scope, receive, send)
