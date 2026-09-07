import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.core.config import AppEnvironment, Settings
from app.core.request_id import get_request_id, normalize_request_id
from app.db.session import Database
from app.main import create_app
from app.redis_runtime import RedisRuntime


class AvailableDatabase(Database):
    def __init__(self) -> None:
        super().__init__(None, 0.1)

    async def ping(self) -> None:
        return None

    async def dispose(self) -> None:
        return None


class UnavailableDatabase(Database):
    def __init__(self) -> None:
        super().__init__(None, 0.1)

    async def ping(self) -> None:
        raise RuntimeError("internal database host and password marker")

    async def dispose(self) -> None:
        return None


class AvailableRedis(RedisRuntime):
    def __init__(self) -> None:
        super().__init__(None, namespace="test", timeout_seconds=0.1)

    async def ping(self) -> None:
        return None

    async def dispose(self) -> None:
        return None


class UnavailableRedis(AvailableRedis):
    async def ping(self) -> None:
        raise RuntimeError("internal redis credential marker")


def foundation_settings() -> Settings:
    return Settings(app_env=AppEnvironment.TEST)


def client_for(
    database: AvailableDatabase | UnavailableDatabase,
    redis: AvailableRedis | UnavailableRedis | None = None,
) -> TestClient:
    app = create_app(
        settings=foundation_settings(), database=database, redis=redis or AvailableRedis()
    )
    return TestClient(app, raise_server_exceptions=False)


def assert_error_shape(response_body: dict[str, object], code: str) -> None:
    assert set(response_body) == {"error"}
    error = response_body["error"]
    assert isinstance(error, dict)
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert isinstance(error["request_id"], str)
    assert isinstance(error["details"], list)
    assert isinstance(error["retryable"], bool)


def test_health_is_database_independent_and_preserves_phase_one_contract() -> None:
    with client_for(UnavailableDatabase()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"].startswith("req_")


def test_readiness_succeeds_when_database_ping_succeeds() -> None:
    with client_for(AvailableDatabase()) as client:
        response = client.get("/ready", headers={"X-Request-ID": "client.request-123"})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert [item["component"] for item in body["dependencies"]] == ["postgresql", "redis"]
    assert all(item["status"] == "AVAILABLE" for item in body["dependencies"])
    assert all(item["latency_ms"] >= 0 for item in body["dependencies"])
    assert body["capabilities"] == [
        {"component": "github", "status": "NOT_CONFIGURED", "evidence": "CONFIGURATION_ONLY"},
        {
            "component": "model_provider",
            "status": "NOT_CONFIGURED",
            "evidence": "CONFIGURATION_ONLY",
        },
        {"component": "sandbox", "status": "NOT_CONFIGURED", "evidence": "CONFIGURATION_ONLY"},
    ]
    assert response.headers["X-Request-ID"] == "client.request-123"


def test_readiness_returns_safe_structured_error_when_database_is_unavailable() -> None:
    with client_for(UnavailableDatabase()) as client:
        response = client.get("/ready", headers={"X-Request-ID": "ready-check"})

    assert response.status_code == 503
    assert_error_shape(response.json(), "DATABASE_UNAVAILABLE")
    assert response.json()["error"]["request_id"] == "ready-check"
    assert response.json()["error"]["retryable"] is True
    assert "password marker" not in response.text
    assert "internal database host" not in response.text


def test_readiness_returns_safe_structured_error_when_redis_is_unavailable() -> None:
    with client_for(AvailableDatabase(), UnavailableRedis()) as client:
        response = client.get("/ready", headers={"X-Request-ID": "redis-check"})

    assert response.status_code == 503
    assert_error_shape(response.json(), "REDIS_UNAVAILABLE")
    assert response.json()["error"]["request_id"] == "redis-check"
    assert "credential marker" not in response.text


def test_readiness_reports_configured_sandbox_reachability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class AvailableSandbox:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def ping(self) -> None:
            return None

        async def close(self) -> None:
            return None

    monkeypatch.setattr("app.api.health.SandboxControlClient", AvailableSandbox)
    settings = Settings.model_validate(
        {
            "app_env": "test",
            "sandbox_control_url": "http://127.0.0.1:8081",
            "sandbox_control_token": "sandbox-control-test-token-123456",
        }
    )
    app = create_app(settings=settings, database=AvailableDatabase(), redis=AvailableRedis())
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["dependencies"][-1]["component"] == "sandbox"
    assert response.json()["dependencies"][-1]["status"] == "AVAILABLE"


def test_readiness_returns_safe_error_when_configured_sandbox_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class UnavailableSandbox:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def ping(self) -> None:
            raise RuntimeError("sandbox token and internal endpoint marker")

        async def close(self) -> None:
            return None

    monkeypatch.setattr("app.api.health.SandboxControlClient", UnavailableSandbox)
    settings = Settings.model_validate(
        {
            "app_env": "test",
            "sandbox_control_url": "http://127.0.0.1:8081",
            "sandbox_control_token": "sandbox-control-test-token-123456",
        }
    )
    app = create_app(settings=settings, database=AvailableDatabase(), redis=AvailableRedis())
    with TestClient(app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert_error_shape(response.json(), "SANDBOX_CONTROL_UNAVAILABLE")
    assert "internal endpoint marker" not in response.text
    assert "sandbox-control-test-token" not in response.text


def test_unknown_route_uses_error_contract() -> None:
    with client_for(AvailableDatabase()) as client:
        response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert_error_shape(response.json(), "NOT_FOUND")
    assert response.headers["X-Request-ID"] == response.json()["error"]["request_id"]


def test_malicious_or_oversized_request_ids_are_replaced() -> None:
    unsafe_values = ["log injection value", "x" * 129]

    with client_for(AvailableDatabase()) as client:
        responses = [
            client.get("/health", headers={"X-Request-ID": value}) for value in unsafe_values
        ]

    for unsafe, response in zip(unsafe_values, responses, strict=True):
        effective = response.headers["X-Request-ID"]
        assert effective.startswith("req_")
        assert effective != unsafe
    assert normalize_request_id("unicode-☃").startswith("req_")


class ValidationProbe(BaseModel):
    count: int = Field(gt=0)


def test_validation_errors_use_safe_error_contract() -> None:
    app = create_app(settings=foundation_settings(), database=AvailableDatabase())

    @app.post("/_test/validation")
    async def validation_probe(payload: ValidationProbe) -> ValidationProbe:
        return payload

    with TestClient(app) as client:
        response = client.post("/_test/validation", json={"count": 0, "secret": "not-returned"})

    assert response.status_code == 422
    assert_error_shape(response.json(), "VALIDATION_ERROR")
    assert "not-returned" not in response.text


def test_internal_errors_are_sanitized_and_correlated() -> None:
    app = create_app(settings=foundation_settings(), database=AvailableDatabase())

    @app.get("/_test/failure")
    async def failure_probe() -> None:
        raise RuntimeError("internal-secret-value")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/_test/failure")

    assert response.status_code == 500
    assert_error_shape(response.json(), "INTERNAL_ERROR")
    assert "internal-secret-value" not in response.text
    assert response.headers["X-Request-ID"] == response.json()["error"]["request_id"]


def test_request_id_is_available_in_request_context() -> None:
    app = create_app(settings=foundation_settings(), database=AvailableDatabase())

    @app.get("/_test/context")
    async def context_probe() -> dict[str, str | None]:
        return {"request_id": get_request_id()}

    with TestClient(app) as client:
        response = client.get("/_test/context", headers={"X-Request-ID": "context-123"})

    assert response.json() == {"request_id": "context-123"}


def test_synthetic_pipeline_route_is_absent_in_production() -> None:
    settings = Settings.model_validate(
        {
            "app_env": AppEnvironment.PRODUCTION,
            "database_url": "postgresql+asyncpg://example.invalid/application",
            "redis_url": "redis://example.invalid:6379/0",
            "web_origin": "https://app.example.test",
            "api_origin": "https://api.example.test",
            "app_session_secret": "a" * 32,
            "github_client_id": "client-id",
            "github_client_secret": "client-secret",
            "github_token_encryption_key": Fernet.generate_key().decode("ascii"),
            "github_callback_url": "https://api.example.test/api/v1/github/callback",
        }
    )
    app = create_app(
        settings=settings,
        database=AvailableDatabase(),
        redis=AvailableRedis(),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/_infrastructure/synthetic-runs",
            json={
                "user_id": "00000000-0000-0000-0000-000000000001",
                "repository_id": "00000000-0000-0000-0000-000000000002",
            },
        )
    assert response.status_code == 404


def test_cors_allows_only_the_configured_browser_origin() -> None:
    app = create_app(
        settings=Settings.model_validate(
            {"app_env": AppEnvironment.TEST, "web_origin": "http://localhost:3000"}
        ),
        database=AvailableDatabase(),
        redis=AvailableRedis(),
    )
    with TestClient(app) as client:
        allowed = client.get("/health", headers={"Origin": "http://localhost:3000"})
        untrusted = client.get("/health", headers={"Origin": "https://untrusted.example"})

    assert allowed.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert allowed.headers["Access-Control-Expose-Headers"] == "X-Request-ID, Retry-After"
    assert "Access-Control-Allow-Origin" not in untrusted.headers


def test_cors_preflight_allows_sse_replay_header_and_exposes_request_id() -> None:
    app = create_app(
        settings=Settings.model_validate(
            {"app_env": AppEnvironment.TEST, "web_origin": "http://localhost:3000"}
        ),
        database=AvailableDatabase(),
        redis=AvailableRedis(),
    )
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/runs/00000000-0000-0000-0000-000000000001/events",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Last-Event-ID",
            },
        )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert "last-event-id" in response.headers["Access-Control-Allow-Headers"].lower()
    assert response.headers["X-Request-ID"].startswith("req_")
