class AppError(Exception):
    """Expected, user-facing error. Rendered as {"error": {code, message, details}}."""

    def __init__(self, message: str, *, status: int = 400, code: str = "bad_request", details=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.details = details


class NotFound(AppError):
    def __init__(self, what: str):
        super().__init__(f"{what} not found.", status=404, code="not_found")


def error_body(code: str, message: str, details=None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}
