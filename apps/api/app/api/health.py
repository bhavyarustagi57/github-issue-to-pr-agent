import time
from typing import Annotated, Literal, Protocol, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.errors import APIError
from app.implementation.sandbox_client import SandboxControlClient


class DatabaseHealth(Protocol):
    async def ping(self) -> None: ...


class RedisHealth(Protocol):
    async def ping(self) -> None: ...


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadinessCheck(BaseModel):
    component: Literal["postgresql", "redis", "sandbox"]
    status: Literal["AVAILABLE"]
    required: Literal[True] = True
    latency_ms: int = Field(ge=0)


class CapabilityCheck(BaseModel):
    component: Literal["github", "model_provider", "sandbox"]
    status: Literal["CONFIGURED", "NOT_CONFIGURED"]
    evidence: Literal["CONFIGURATION_ONLY"] = "CONFIGURATION_ONLY"


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    dependencies: list[ReadinessCheck] = Field(max_length=3)
    capabilities: list[CapabilityCheck] = Field(max_length=3)


router = APIRouter()


def get_database(request: Request) -> DatabaseHealth:
    return cast(DatabaseHealth, request.app.state.database)


def get_redis(request: Request) -> RedisHealth:
    return cast(RedisHealth, request.app.state.redis)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Report process liveness without consulting external services."""
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse)
async def readiness(
    request: Request,
    database: Annotated[DatabaseHealth, Depends(get_database)],
    redis: Annotated[RedisHealth, Depends(get_redis)],
) -> ReadinessResponse:
    """Report readiness only after bounded PostgreSQL and Redis checks."""
    database_started = time.monotonic()
    try:
        await database.ping()
    except Exception as exc:
        raise APIError(
            status_code=503,
            code="DATABASE_UNAVAILABLE",
            message="The database is temporarily unavailable.",
            retryable=True,
        ) from exc
    database_ms = max(0, int((time.monotonic() - database_started) * 1000))
    redis_started = time.monotonic()
    try:
        await redis.ping()
    except Exception as exc:
        raise APIError(
            status_code=503,
            code="REDIS_UNAVAILABLE",
            message="The transient coordination service is temporarily unavailable.",
            retryable=True,
        ) from exc
    redis_ms = max(0, int((time.monotonic() - redis_started) * 1000))
    settings = request.app.state.settings
    dependencies = [
        ReadinessCheck(component="postgresql", status="AVAILABLE", latency_ms=database_ms),
        ReadinessCheck(component="redis", status="AVAILABLE", latency_ms=redis_ms),
    ]
    if settings.sandbox_execution_is_configured():
        assert settings.sandbox_control_url is not None
        assert settings.sandbox_control_token is not None
        sandbox = SandboxControlClient(
            str(settings.sandbox_control_url),
            settings.sandbox_control_token.get_secret_value(),
            timeout_seconds=min(3.0, settings.orchestration_stage_timeout_seconds),
        )
        sandbox_started = time.monotonic()
        try:
            await sandbox.ping()
        except Exception as exc:
            raise APIError(
                status_code=503,
                code="SANDBOX_CONTROL_UNAVAILABLE",
                message="The sandbox control service is temporarily unavailable.",
                retryable=True,
            ) from exc
        finally:
            await sandbox.close()
        dependencies.append(
            ReadinessCheck(
                component="sandbox",
                status="AVAILABLE",
                latency_ms=max(0, int((time.monotonic() - sandbox_started) * 1000)),
            )
        )
    return ReadinessResponse(
        status="ready",
        dependencies=dependencies,
        capabilities=[
            CapabilityCheck(
                component="github",
                status="CONFIGURED" if settings.github_is_configured() else "NOT_CONFIGURED",
            ),
            CapabilityCheck(
                component="model_provider",
                status="CONFIGURED" if settings.openai_is_configured() else "NOT_CONFIGURED",
            ),
            CapabilityCheck(
                component="sandbox",
                status=(
                    "CONFIGURED" if settings.sandbox_execution_is_configured() else "NOT_CONFIGURED"
                ),
            ),
        ],
    )
