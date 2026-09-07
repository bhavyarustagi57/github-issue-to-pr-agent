"""Adversarial HTTP ingress regressions; fake network/storage boundaries are explicit."""

import io
import logging
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.auth.security import SignedPayloadCodec, SignedPayloadInvalid
from app.core.config import Settings
from app.core.errors import APIError
from app.core.http_security import BODY_LIMIT, RateLimiter, charge_authenticated_user
from app.core.log_redaction import install_log_redaction
from app.db.session import Database
from app.github.service import GitHubConnectionService
from app.main import create_app


def client() -> TestClient:
    app = create_app(settings=Settings.model_validate({"web_origin": "http://localhost:3000"}))

    @app.post("/bounded")
    async def bounded(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}

    @app.post("/api/v1/runs/security-probe")
    async def budget_probe() -> dict[str, bool]:
        # Exercise the request-context deduplication used by authenticated domain calls.
        charge_authenticated_user("controlled-user")
        charge_authenticated_user("controlled-user")
        return {"ok": True}

    return TestClient(app)


def test_payload_exact_boundary_and_streamed_overflow() -> None:
    with client() as http:
        assert http.post("/bounded", content=b"x" * BODY_LIMIT).json() == {"bytes": BODY_LIMIT}
        for body in (b"x" * (BODY_LIMIT + 1), iter([b"x" * BODY_LIMIT, b"x"])):
            result = http.post("/bounded", content=body)
            assert result.status_code == 413
            assert result.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
            assert result.headers["x-request-id"] == result.json()["error"]["request_id"]


@pytest.mark.parametrize("body", ["[" * 1000 + "]" * 1000, '{"bad":', "[" * 34 + "0" + "]" * 34])
def test_invalid_and_deep_json_rejected(body: str) -> None:
    with client() as http:
        result = http.post("/bounded", content=body, headers={"Content-Type": "application/json"})
        assert result.status_code == 422
        assert body not in result.text


def test_user_quota_is_shared_by_requests_and_resets() -> None:
    with client() as http:
        now = [0.0]
        cast(Any, http.app).state.rate_limiter.clock = lambda: now[0]
        for _ in range(30):
            assert http.post("/api/v1/runs/security-probe").status_code == 200
        result = http.post("/api/v1/runs/security-probe")
        assert result.status_code == 429
        assert result.headers["retry-after"] == "60"
        now[0] = 60
        assert http.post("/api/v1/runs/security-probe").status_code == 200


def test_oauth_get_post_share_budget_and_ignore_forwarded_header() -> None:
    with client() as http:
        for n in range(20):
            result = http.request(
                "GET" if n % 2 else "POST",
                "/api/v1/github/connect",
                headers={"X-Forwarded-For": f"203.0.113.{n}"},
            )
            assert result.status_code == 503  # Deliberately unconfigured integration.
        assert http.get("/api/v1/github/connect").status_code == 429
        assert http.get("/health").status_code == 200


def test_limiter_capacity_fails_closed_without_evicting_active_budget() -> None:
    limiter = RateLimiter(clock=lambda: 0)
    limiter.buckets = {("read", str(i)): (60, 1) for i in range(10_000)}
    with pytest.raises(APIError) as error:
        limiter.consume("read", "new-attacker", 120)
    assert error.value.status_code == 429
    assert len(limiter.buckets) == 10_000


def test_headers_and_credentialed_cors_on_errors() -> None:
    with client() as http:
        for origin, allowed in [
            ("http://localhost:3000", True),
            ("https://attacker.invalid", False),
        ]:
            result = http.post(
                "/bounded", content=b"x" * (BODY_LIMIT + 1), headers={"Origin": origin}
            )
            assert result.status_code == 413
            assert (result.headers.get("access-control-allow-origin") == origin) is allowed
            assert result.headers["x-content-type-options"] == "nosniff"
            assert result.headers["x-frame-options"] == "DENY"
            assert result.headers["cache-control"] == "no-store"
            assert "frame-ancestors 'none'" in result.headers["content-security-policy"]
            preflight = http.options(
                "/bounded", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
            )
            assert preflight.status_code == (200 if allowed else 400)


@pytest.mark.parametrize(
    "field",
    [
        "web_origin",
        "api_origin",
        "github_callback_url",
        "github_authorize_url",
        "github_token_url",
        "github_api_base_url",
        "sandbox_control_url",
    ],
)
@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "https://user:password@example.com", "https://example.com/#secret"],
)
def test_configuration_urls_reject_unsafe_components(field: str, url: str) -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({field: url})


@pytest.mark.parametrize("token", ["é.signature", "body.é", "a" * 8193])
def test_malformed_signed_tokens_fail_closed(token: str) -> None:
    with pytest.raises(SignedPayloadInvalid):
        SignedPayloadCodec("s" * 32).open(token, "cursor")


def test_invalid_configuration_does_not_print_secret_input() -> None:
    sentinel = "private-short-secret"
    with pytest.raises(ValidationError) as error:
        Settings.model_validate({"app_session_secret": sentinel})
    assert sentinel not in str(error.value)


def test_vendor_json_and_missing_content_type_cannot_bypass_depth_limit() -> None:
    with client() as http:
        for headers in ({}, {"Content-Type": "application/problem+json"}):
            result = http.post(
                "/api/v1/runs/security-probe", content="[" * 34 + "0" + "]" * 34, headers=headers
            )
            assert result.status_code == 422


def test_formatted_logs_redact_tokens_headers_dsns_and_exceptions() -> None:
    install_log_redaction()
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    logger = logging.getLogger("security.sentinel")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    sentinels = [
        "ghu_private_value",
        "sk-proj-private-value",
        "Authorization: Bearer private",
        "Cookie: session=private",
        "postgresql://user:private@host/db",
        "redis://user:private@host/1",
        "session_id: private",
    ]
    try:
        for sentinel in sentinels:
            logger.info("Received %s", sentinel)
        try:
            raise RuntimeError("private-unrecognized-exception-secret")
        except RuntimeError:
            logger.exception("Operation failed")
        logger.info("Operation finished")
    finally:
        logger.removeHandler(handler)
    text = output.getvalue()
    assert all(sentinel not in text for sentinel in sentinels)
    assert "private-unrecognized-exception-secret" not in text
    assert "Operation finished" in text


class FakeSessionDatabase(Database):
    """Only storage is replaced; run ownership and cursor ordering are production code."""

    def __init__(self, run: Any) -> None:
        super().__init__(None, 0.1)
        self.run = run
        self.reads = 0

    @asynccontextmanager
    async def session(self) -> Any:
        yield self

    async def scalar(self, query: Any) -> Any:
        self.reads += 1
        assert self.reads == 1, "Unauthorized caller reached cursor lookup"
        return self.run


class FakeSessionIdentity:
    def __init__(self, owner: uuid.UUID) -> None:
        self.owner = owner

    async def require_session(self, token: str | None) -> Any:
        if token != "valid":
            raise APIError(status_code=401, code="SESSION_EXPIRED", message="Session required.")
        return SimpleNamespace(user_id=self.owner)

    async def close(self) -> None:
        pass


@pytest.mark.parametrize("authenticated", [False, True])
def test_sse_auth_and_owner_check_precede_cursor_lookup(authenticated: bool) -> None:
    database = FakeSessionDatabase(
        SimpleNamespace(id=uuid.uuid4(), user_id=uuid.uuid4(), issue_preparation_id=uuid.uuid4())
    )
    app = create_app(
        settings=Settings(),
        database=database,
        github_service=cast(GitHubConnectionService, FakeSessionIdentity(uuid.uuid4())),
    )
    with TestClient(app) as http:
        if authenticated:
            http.cookies.set("issue_to_pr_session", "valid")
        result = http.get(
            f"/api/v1/runs/{database.run.id}/events", headers={"Last-Event-ID": "malformed"}
        )
        assert result.status_code == (404 if authenticated else 401)
        assert database.reads == (1 if authenticated else 0)


def test_sse_revocation_stops_before_private_event_replay() -> None:
    owner = uuid.uuid4()
    database = FakeSessionDatabase(
        SimpleNamespace(
            id=uuid.uuid4(),
            user_id=owner,
            repository_id=uuid.uuid4(),
            issue_preparation_id=uuid.uuid4(),
        )
    )

    class RevokedAfterSubscribe(FakeSessionIdentity):
        calls = 0

        async def authorize_repository(self, token: str | None, repository: uuid.UUID) -> None:
            self.calls += 1
            if self.calls > 1:
                raise APIError(
                    status_code=403, code="REPOSITORY_NOT_AUTHORIZED", message="Revoked."
                )

    class NotificationBoundary:
        closed = False

        async def subscribe_to_run(self, run_id: uuid.UUID) -> object:
            return object()

        async def close_subscription(self, subscription: object) -> None:
            self.closed = True

        async def dispose(self) -> None:
            pass

    notifications = NotificationBoundary()
    app = create_app(
        settings=Settings(),
        database=database,
        redis=cast(Any, notifications),
        github_service=cast(Any, RevokedAfterSubscribe(owner)),
    )
    with TestClient(app) as http:
        http.cookies.set("issue_to_pr_session", "valid")
        result = http.get(f"/api/v1/runs/{database.run.id}/events")
        assert result.status_code == 200 and result.content == b""
        assert notifications.closed
        assert database.reads == 1
