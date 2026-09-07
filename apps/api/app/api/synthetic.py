import uuid
from datetime import UTC, datetime
from typing import Annotated, Protocol, cast

from anyio import to_thread
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import APIError
from app.core.request_id import request_id_from_scope
from app.db.session import get_db_session
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import RunCreatedPayload, validate_event_payload
from app.events.publisher import EventPublicationUnavailable, OutboxPublisher
from app.models import AgentRun, EventOutbox, Repository, RunEvent, RunJob, User
from app.queueing.contracts import SyntheticRunJobPayload


class JobQueue(Protocol):
    def enqueue_synthetic(self, payload: SyntheticRunJobPayload) -> None: ...


class SyntheticRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    repository_id: uuid.UUID


class SyntheticRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: uuid.UUID
    job_id: uuid.UUID
    state: AgentRunState
    version: int


router = APIRouter(prefix="/api/v1/_infrastructure", tags=["infrastructure-diagnostic"])


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_queue(request: Request) -> JobQueue:
    return cast(JobQueue, request.app.state.job_queue)


def get_publisher(request: Request) -> OutboxPublisher:
    return cast(OutboxPublisher, request.app.state.outbox_publisher)


@router.post(
    "/synthetic-runs",
    response_model=SyntheticRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_synthetic_run(
    payload: SyntheticRunRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    queue: Annotated[JobQueue, Depends(get_queue)],
    publisher: Annotated[OutboxPublisher, Depends(get_publisher)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> SyntheticRunResponse:
    if not settings.enable_synthetic_pipeline:
        raise APIError(status_code=404, code="NOT_FOUND", message="Resource not found.")

    user_exists = await session.scalar(select(User.id).where(User.id == payload.user_id))
    repository_exists = await session.scalar(
        select(Repository.id).where(Repository.id == payload.repository_id)
    )
    if user_exists is None or repository_exists is None:
        raise APIError(
            status_code=404,
            code="SYNTHETIC_FIXTURE_NOT_FOUND",
            message="The controlled infrastructure fixture was not found.",
        )

    now = datetime.now(UTC)
    run_id = uuid.uuid4()
    job_id = uuid.uuid4()
    event_id = uuid.uuid4()
    request_id = request_id_from_scope(request.scope)
    run = AgentRun(
        id=run_id,
        user_id=payload.user_id,
        repository_id=payload.repository_id,
        state=AgentRunState.CREATED,
        version=1,
        event_sequence=1,
    )
    job = RunJob(
        id=job_id,
        run_id=run_id,
        stage=AgentRunState.ANALYZING,
        attempt=1,
        expected_version=1,
        request_id=request_id,
    )
    event_payload = validate_event_payload(
        "run.created",
        RunCreatedPayload(
            kind="synthetic_infrastructure",
            state=AgentRunState.CREATED,
            version=1,
        ),
        max_bytes=settings.event_payload_max_bytes,
    )
    session.add_all(
        [
            run,
            job,
            RunEvent(
                id=event_id,
                run_id=run_id,
                logical_job_id=job_id,
                sequence=1,
                event_name="run.created",
                stage=AgentRunState.CREATED,
                payload=event_payload,
                occurred_at=now,
            ),
            EventOutbox(event_id=event_id, available_at=now),
        ]
    )
    await session.commit()

    job_payload = SyntheticRunJobPayload(
        job_id=job_id,
        run_id=run_id,
        stage=AgentRunState.ANALYZING,
        attempt=1,
        expected_version=1,
        request_id=request_id,
    )
    try:
        await to_thread.run_sync(
            queue.enqueue_synthetic,
            job_payload,
        )
    except Exception:
        raise APIError(
            status_code=503,
            code="JOB_QUEUE_UNAVAILABLE",
            message="The background job queue is temporarily unavailable.",
            retryable=True,
        ) from None
    try:
        await publisher.publish_pending_for_run(run_id)
    except EventPublicationUnavailable:
        # The queued worker reconciles the pending durable outbox; notification is acceleration.
        pass

    return SyntheticRunResponse(
        run_id=run_id,
        job_id=job_id,
        state=AgentRunState.CREATED,
        version=1,
    )
