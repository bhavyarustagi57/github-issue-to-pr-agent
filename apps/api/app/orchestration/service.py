from __future__ import annotations

import uuid
from typing import Protocol

from anyio import to_thread
from sqlalchemy import select

from app.analysis.state import cancel_analysis
from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import TERMINAL_STATES, AgentRunState
from app.events.publisher import EventPublicationUnavailable, OutboxPublisher
from app.github.service import AuthenticatedUser, GitHubConnectionService
from app.models import AgentRun, RepositoryAnalysis, RepositoryAnalysisStatus, RunJob
from app.orchestration.contracts import OrchestrationJobPayload
from app.orchestration.state import (
    OrchestrationContractMismatch,
    OrchestrationPrerequisiteMissing,
    OrchestrationStateCorrupt,
    StaleOrchestrationWork,
    cancel_orchestration,
    recover_orchestration,
)


class OrchestrationQueue(Protocol):
    def enqueue_orchestration(self, payload: OrchestrationJobPayload) -> None: ...


class AgentOrchestratorService:
    """Authenticated control plane for durable resume and cancellation decisions."""

    def __init__(
        self,
        settings: Settings,
        database: Database,
        github: GitHubConnectionService,
        queue: OrchestrationQueue,
        publisher: OutboxPublisher,
    ) -> None:
        self.settings = settings
        self.database = database
        self.github = github
        self.queue = queue
        self.publisher = publisher

    async def resume(
        self,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        expected_run_version: int,
        request_id: str,
    ) -> None:
        identity, repository_id = await self._authorize(session_token, run_id)
        del identity
        await self.github.authorize_repository(session_token, repository_id)
        try:
            async with self.database.session() as session:
                dispatch = await recover_orchestration(
                    session,
                    run_id,
                    expected_run_version=expected_run_version,
                    request_id=request_id,
                    event_payload_max_bytes=self.settings.event_payload_max_bytes,
                )
                await session.commit()
        except StaleOrchestrationWork:
            raise APIError(
                status_code=409,
                code="RUN_VERSION_STALE",
                message="The run changed; refetch canonical state before resuming.",
            ) from None
        except OrchestrationPrerequisiteMissing:
            raise APIError(
                status_code=409,
                code="ORCHESTRATION_NOT_READY",
                message="The run has not reached a resumable orchestration boundary.",
            ) from None
        except OrchestrationStateCorrupt:
            raise APIError(
                status_code=409,
                code="ORCHESTRATION_STATE_INCONSISTENT",
                message="Canonical orchestration state is inconsistent and cannot resume safely.",
            ) from None
        if dispatch.payload is not None:
            try:
                await to_thread.run_sync(self.queue.enqueue_orchestration, dispatch.payload)
            except Exception:
                raise APIError(
                    status_code=503,
                    code="JOB_QUEUE_UNAVAILABLE",
                    message="The orchestration job remains durable but dispatch is unavailable.",
                    retryable=True,
                ) from None
        await self._publish(run_id)

    async def cancel(
        self,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        expected_run_version: int,
        idempotency_key: str,
    ) -> None:
        if not idempotency_key:
            raise ValueError("idempotency key must be present")
        identity, repository_id = await self._authorize(session_token, run_id)
        await self.github.authorize_repository(session_token, repository_id)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id).with_for_update()
            )
            analysis = await session.scalar(
                select(RepositoryAnalysis)
                .where(RepositoryAnalysis.run_id == run_id)
                .with_for_update()
            )
            if run is None or analysis is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            current = AgentRunState(run.state)
            if current is AgentRunState.CANCELLED:
                await session.rollback()
                return
            if current in TERMINAL_STATES:
                raise APIError(
                    status_code=409,
                    code="ALREADY_TERMINAL",
                    message="The run is already terminal and cannot be cancelled.",
                )
            if run.version != expected_run_version:
                raise APIError(
                    status_code=409,
                    code="RUN_VERSION_STALE",
                    message="The run changed; refetch canonical state before cancelling.",
                )
            if current in {
                AgentRunState.CREATED,
                AgentRunState.ANALYZING,
            } and analysis.status not in {
                RepositoryAnalysisStatus.READY,
                RepositoryAnalysisStatus.PARTIAL,
            }:
                job = await session.scalar(
                    select(RunJob)
                    .where(
                        RunJob.run_id == run_id,
                        RunJob.stage == AgentRunState.ANALYZING,
                        RunJob.attempt == analysis.attempt,
                    )
                    .with_for_update()
                )
                if job is None:
                    raise APIError(
                        status_code=409,
                        code="ORCHESTRATION_STATE_INCONSISTENT",
                        message="Canonical run state is inconsistent and cannot cancel safely.",
                    )
                changed = await cancel_analysis(
                    session,
                    run,
                    analysis,
                    job,
                    user_id=identity.user_id,
                    event_payload_max_bytes=self.settings.event_payload_max_bytes,
                )
            else:
                try:
                    changed = await cancel_orchestration(
                        session,
                        run,
                        user_id=identity.user_id,
                        event_payload_max_bytes=self.settings.event_payload_max_bytes,
                    )
                except (OrchestrationContractMismatch, OrchestrationStateCorrupt):
                    raise APIError(
                        status_code=409,
                        code="RUN_NOT_CANCELLABLE",
                        message="The run cannot be cancelled from its current canonical state.",
                    ) from None
            if not changed:
                await session.rollback()
                return
            await session.commit()
        await self._publish(run_id)

    async def _authorize(
        self, session_token: str | None, run_id: uuid.UUID
    ) -> tuple[AuthenticatedUser, uuid.UUID]:
        identity = await self.github.require_session(session_token)
        async with self.database.session() as session:
            repository_id = await session.scalar(
                select(AgentRun.repository_id).where(
                    AgentRun.id == run_id,
                    AgentRun.user_id == identity.user_id,
                )
            )
        if repository_id is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        return identity, repository_id

    async def _publish(self, run_id: uuid.UUID) -> None:
        try:
            await self.publisher.publish_pending_for_run(run_id)
        except EventPublicationUnavailable:
            pass
