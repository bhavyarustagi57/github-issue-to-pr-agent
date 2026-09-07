import contextvars
import logging
import re
import time
import uuid
from typing import Any

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.observability import OperationalResult, emit_event

REQUEST_ID_MAX_LENGTH = 128
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_request_id_context: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
logger = logging.getLogger(__name__)


def new_request_id() -> str:
    return f"req_{uuid.uuid4().hex}"


def normalize_request_id(value: str | None) -> str:
    if value is None or len(value) > REQUEST_ID_MAX_LENGTH:
        return new_request_id()
    if not value.isascii() or _SAFE_REQUEST_ID.fullmatch(value) is None:
        return new_request_id()
    return value


def get_request_id() -> str | None:
    return _request_id_context.get()


def request_id_from_scope(scope: Scope) -> str:
    state: dict[str, Any] = scope.setdefault("state", {})
    value = state.get("request_id")
    return value if isinstance(value, str) else new_request_id()


class RequestIDMiddleware:
    """Validate/establish correlation IDs and attach them to every HTTP response."""

    def __init__(self, app: ASGIApp, header_name: str = "X-Request-ID") -> None:
        self.app = app
        self.header_name = header_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(self.header_name)
        request_id = normalize_request_id(incoming)
        state: dict[str, Any] = scope.setdefault("state", {})
        state["request_id"] = request_id
        token = _request_id_context.set(request_id)
        response_started = False
        status_code = 500
        started = time.monotonic()

        emit_event(
            logger,
            logging.INFO,
            "http.request.started",
            "api.http",
            request_id=request_id,
            method=scope.get("method"),
            result=OperationalResult.STARTED,
        )

        async def send_with_request_id(message: Message) -> None:
            nonlocal response_started, status_code
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers[self.header_name] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                headers["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            if response_started:
                raise
            emit_event(
                logger,
                logging.ERROR,
                "http.request.failed",
                "api.http",
                request_id=request_id,
                method=scope.get("method"),
                result=OperationalResult.FAILED,
                error_code="INTERNAL_ERROR",
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "INTERNAL_ERROR",
                        "message": "An internal error occurred.",
                        "request_id": request_id,
                        "details": [],
                        "retryable": False,
                    }
                },
            )
            await response(scope, receive, send_with_request_id)
        finally:
            route = scope.get("route")
            route_path = getattr(route, "path", "UNMATCHED")
            emit_event(
                logger,
                logging.INFO if status_code < 500 else logging.ERROR,
                "http.request.completed",
                "api.http",
                request_id=request_id,
                method=scope.get("method"),
                route=route_path,
                status=status_code,
                result=(
                    OperationalResult.SUCCEEDED if status_code < 400 else OperationalResult.FAILED
                ),
                duration_ms=max(0, int((time.monotonic() - started) * 1000)),
            )
            _request_id_context.reset(token)
