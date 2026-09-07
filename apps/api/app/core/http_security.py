"""Bounded ingress controls; process-local quotas require a shared production edge budget."""

import contextvars
import json
import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import APIError, error_response

BODY_LIMIT = 65_536


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.buckets: dict[tuple[str, str], tuple[float, int]] = {}
        self.lock = threading.Lock()

    def consume(self, category: str, identity: str, limit: int) -> None:
        now = self.clock()
        key = (category, identity)
        with self.lock:
            self.buckets = {k: v for k, v in self.buckets.items() if v[0] > now}
            expires, count = self.buckets.get(key, (now + 60, 0))
            if count >= limit or (key not in self.buckets and len(self.buckets) >= 10_000):
                raise APIError(
                    status_code=429,
                    code="RATE_LIMIT_EXCEEDED",
                    message="Request limit exceeded; retry later.",
                    retryable=True,
                    headers={"Retry-After": str(max(1, math.ceil(expires - now)))},
                )
            self.buckets[key] = (expires, count + 1)


@dataclass
class RequestBudget:
    limiter: RateLimiter
    category: str
    charged: bool = False


_budget: contextvars.ContextVar[RequestBudget | None] = contextvars.ContextVar(
    "security_request_budget", default=None
)


def charge_authenticated_user(user_id: str) -> None:
    budget = _budget.get()
    if budget is not None and not budget.charged:
        budget.limiter.consume(budget.category, user_id, 30 if budget.category == "write" else 120)
        budget.charged = True


class IngressSecurityMiddleware:
    def __init__(self, app: ASGIApp, limiter: RateLimiter) -> None:
        self.app, self.limiter = app, limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"].rstrip("/")
        protected = path.startswith(("/api/v1/repositories", "/api/v1/runs"))
        oauth = path in {"/api/v1/github/connect", "/api/v1/github/callback"}
        category = "write" if scope["method"] == "POST" else "read"
        token = _budget.set(RequestBudget(self.limiter, category) if protected else None)
        try:
            # Use the ASGI peer, never arbitrary forwarded headers. Trust proxies only at ingress.
            if protected or oauth:
                peer = str((scope.get("client") or ("unknown", 0))[0])
                self.limiter.consume("oauth" if oauth else "ingress", peer, 20 if oauth else 240)
            headers = Headers(scope=scope)
            lengths = headers.getlist("content-length")
            if lengths:
                if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
                    raise APIError(
                        status_code=400,
                        code="INVALID_CONTENT_LENGTH",
                        message="Invalid request length.",
                    )
                if len(lengths[0]) > 10 or int(lengths[0]) > BODY_LIMIT:
                    raise APIError(
                        status_code=413,
                        code="PAYLOAD_TOO_LARGE",
                        message="Request body exceeds 65536 bytes.",
                    )
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > BODY_LIMIT:
                    raise APIError(
                        status_code=413,
                        code="PAYLOAD_TOO_LARGE",
                        message="Request body exceeds 65536 bytes.",
                    )
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            media_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if body and (
                media_type == "application/json"
                or media_type.endswith("+json")
                or (not media_type and protected)
            ):
                try:
                    parsed = json.loads(body)
                    pending = [(parsed, 0)]
                    while pending:
                        value, depth = pending.pop()
                        if depth > 32:
                            raise ValueError
                        children = (
                            value.values()
                            if isinstance(value, dict)
                            else value
                            if isinstance(value, list)
                            else ()
                        )
                        pending.extend((child, depth + 1) for child in children)
                except (ValueError, RecursionError):
                    raise APIError(
                        status_code=422,
                        code="VALIDATION_ERROR",
                        message="Request JSON is invalid or too deeply nested.",
                    ) from None
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, replay, send)
        except APIError as exc:
            response = error_response(
                Request(scope),
                status_code=exc.status_code,
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
                headers=exc.headers,
            )
            await response(scope, receive, send)
        finally:
            _budget.reset(token)
