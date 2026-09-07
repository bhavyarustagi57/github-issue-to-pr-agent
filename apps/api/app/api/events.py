import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Depends, Header, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import RunEventEnvelope, event_id_for_sse, event_id_from_sse
from app.implementation.redaction import safe_event_payload
from app.models import AgentRun, RunEvent
from app.redis_runtime import RedisRuntime

router = APIRouter(prefix="/api/v1/runs", tags=["run-events"])
SESSION_COOKIE = "issue_to_pr_session"


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


def get_redis(request: Request) -> RedisRuntime:
    return cast(RedisRuntime, request.app.state.redis)


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _sse(event: RunEvent) -> str:
    envelope = RunEventEnvelope(
        event_id=event_id_for_sse(event.id),
        run_id=event.run_id,
        sequence=event.sequence,
        occurred_at=event.occurred_at,
        stage=AgentRunState(event.stage) if event.stage is not None else None,
        payload=safe_event_payload(event.event_name, event.payload),
    )
    data = json.dumps(envelope.model_dump(mode="json"), separators=(",", ":"))
    return f"id: {envelope.event_id}\nevent: {event.event_name}\ndata: {data}\n\n"


async def _events_after(database: Database, run_id: uuid.UUID, sequence: int) -> list[RunEvent]:
    async with database.session() as session:
        return list(
            (
                await session.scalars(
                    select(RunEvent)
                    .where(RunEvent.run_id == run_id, RunEvent.sequence > sequence)
                    .order_by(RunEvent.sequence)
                    .limit(200)
                )
            ).all()
        )


@router.get("/{run_id}/events")
async def run_events(
    run_id: uuid.UUID,
    request: Request,
    database: Annotated[Database, Depends(get_database)],
    redis: Annotated[RedisRuntime, Depends(get_redis)],
    settings: Annotated[Settings, Depends(get_settings)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> StreamingResponse:
    github = request.app.state.github_service
    # Diagnostics are explicitly local/test-only. Every product stream authenticates before
    # looking up either run existence or cursor state.
    identity = None
    if not settings.enable_synthetic_pipeline:
        if github is None:
            raise APIError(
                status_code=503,
                code="GITHUB_CONFIGURATION_ERROR",
                message="GitHub authentication is not configured.",
            )
        identity = await github.require_session(session_token)
    async with database.session() as session:
        run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id))
        if run is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        if run.issue_preparation_id is not None:
            if github is None:
                raise APIError(
                    status_code=503,
                    code="GITHUB_CONFIGURATION_ERROR",
                    message="GitHub authentication is not configured.",
                )
            identity = identity or await github.require_session(session_token)
            if identity.user_id != run.user_id:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            await github.authorize_repository(session_token, run.repository_id)
        elif not settings.enable_synthetic_pipeline:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        cursor_sequence = 0
        if last_event_id is not None:
            try:
                cursor_id = event_id_from_sse(last_event_id)
            except ValueError:
                raise APIError(
                    status_code=409,
                    code="EVENT_CURSOR_INVALID",
                    message="The event cursor is invalid; refetch canonical run state.",
                ) from None
            cursor_sequence_value = await session.scalar(
                select(RunEvent.sequence).where(
                    RunEvent.id == cursor_id,
                    RunEvent.run_id == run_id,
                )
            )
            if cursor_sequence_value is None:
                raise APIError(
                    status_code=409,
                    code="EVENT_CURSOR_UNKNOWN",
                    message="The event cursor is unavailable; refetch canonical run state.",
                )
            cursor_sequence = cursor_sequence_value

    try:
        pubsub = await redis.subscribe_to_run(run_id)
    except Exception:
        raise APIError(
            status_code=503,
            code="REDIS_UNAVAILABLE",
            message="The event notification service is temporarily unavailable.",
            retryable=True,
        ) from None

    async def stream() -> AsyncIterator[str]:
        current_sequence = cursor_sequence
        try:
            while True:
                if run.issue_preparation_id is not None:
                    try:
                        current = await github.require_session(session_token)
                        if current.user_id != run.user_id:
                            break
                        await github.authorize_repository(session_token, run.repository_id)
                    except Exception:
                        # Fail closed on revocation, expiry or unavailable authorization. Reconnect
                        # returns a normal HTTP error; no private events follow this failure.
                        break
                batch = await _events_after(database, run_id, current_sequence)
                for event in batch:
                    current_sequence = event.sequence
                    yield _sse(event)
                if await request.is_disconnected():
                    break
                if len(batch) == 200:
                    await asyncio.sleep(0)
                    continue
                message = await redis.get_message(pubsub, settings.event_keepalive_seconds)
                if message is None:
                    yield ": keepalive\n\n"
                await asyncio.sleep(0)
        finally:
            await redis.close_subscription(pubsub)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
