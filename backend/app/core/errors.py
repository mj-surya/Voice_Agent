"""Uniform error envelope: {"error": {"code", "message", "details"}, "correlation_id"}."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("auralink.errors")


class AppError(Exception):
    def __init__(self, message: str, code: str = "bad_request", status: int = 400, details: dict | None = None):
        super().__init__(message)
        self.message, self.code, self.status, self.details = message, code, status, details or {}


class NotFound(AppError):
    def __init__(self, what: str = "Resource"):
        super().__init__(f"{what} not found.", "not_found", 404)


class Forbidden(AppError):
    def __init__(self, message: str = "You don't have permission to do that."):
        super().__init__(message, "forbidden", 403)


class Unauthorized(AppError):
    def __init__(self, message: str = "Please sign in to continue."):
        super().__init__(message, "unauthorized", 401)


class Conflict(AppError):
    def __init__(self, message: str):
        super().__init__(message, "conflict", 409)


class LimitReached(AppError):
    def __init__(self, message: str):
        super().__init__(message, "plan_limit_reached", 402)


def _body(request: Request, code: str, message: str, details=None):
    return {"error": {"code": code, "message": message, "details": details or {}},
            "correlation_id": getattr(request.state, "correlation_id", None)}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        return JSONResponse(_body(request, exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        fields = {}
        for err in exc.errors():
            loc = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path"))
            fields[loc or "_"] = err["msg"].removeprefix("Value error, ")
        return JSONResponse(_body(request, "validation_error", "Please check the highlighted fields.", {"fields": fields}),
                            status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        msg = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(_body(request, "http_error", msg), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error", extra={"correlation_id": getattr(request.state, "correlation_id", None)})
        return JSONResponse(_body(request, "internal_error", "Something went wrong on our side. Please try again."),
                            status_code=500)
