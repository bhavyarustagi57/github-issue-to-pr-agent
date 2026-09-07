from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, cast

from anyio import to_thread
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.analysis.contracts import (
    AnalysisIssueSummary,
    AnalysisRepositorySummary,
    AnalysisRunResponse,
)
from app.auth.security import sha256_hex
from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import AnalysisEventPayload, RunCreatedPayload, validate_event_payload
from app.events.publisher import EventPublicationUnavailable, OutboxPublisher
from app.github.service import GitHubConnectionService
from app.models import (
    AgentRun,
    EventOutbox,
    IssuePreparation,
    Repository,
    RepositoryAnalysis,
    RepositoryAnalysisStatus,
    RunEvent,
    RunIssueSnapshot,
    RunJob,
    RunJobStatus,
)
from app.orchestration.contracts import OrchestrationCheckpointView
from app.orchestration.service import AgentOrchestratorService, OrchestrationQueue
from app.orchestration.state import latest_checkpoint_view
from app.queueing.contracts import RepositoryAnalysisJobPayload
from app.repository_intelligence.context_contracts import ContextRetrievalArtifact
from app.repository_intelligence.contracts import RepositoryIndex


class AnalysisQueue(Protocol):
    def enqueue_analysis(self, payload: RepositoryAnalysisJobPayload) -> None: ...


@dataclass(frozen=True)
class AnalysisCreation:
    response: AnalysisRunResponse
    created: bool


class RepositoryAnalysisService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        github: GitHubConnectionService,
        queue: AnalysisQueue,
        publisher: OutboxPublisher,
    ) -> None:
        self.settings = settings
        self.database = database
        self.github = github
        self.queue = queue
        self.publisher = publisher

    async def create(
        self,
        session_token: str | None,
        preparation_id: uuid.UUID,
        *,
        idempotency_key: str,
        request_id: str,
    ) -> AnalysisCreation:
        identity = await self.github.require_session(session_token)
        async with self.database.session() as session:
            preparation = await session.scalar(
                select(IssuePreparation).where(
                    IssuePreparation.id == preparation_id,
                    IssuePreparation.user_id == identity.user_id,
                )
            )
        if preparation is None:
            raise APIError(
                status_code=404, code="PREPARATION_NOT_FOUND", message="Preparation not found."
            )
        await self.github.authorize_repository(session_token, preparation.repository_id)

        key_hash = sha256_hex(idempotency_key)
        fingerprint = sha256_hex(f"repository-analysis:v1:{preparation_id}")
        existing = await self._existing(identity.user_id, key_hash, fingerprint)
        created = existing is None
        if existing is None:
            try:
                existing = await self._insert_run(
                    preparation, key_hash, fingerprint, request_id=request_id
                )
            except IntegrityError:
                existing = await self._existing(identity.user_id, key_hash, fingerprint)
                if existing is None:
                    raise
                created = False
        payload = await self._pending_payload(existing.id)
        if payload is not None:
            try:
                await to_thread.run_sync(self.queue.enqueue_analysis, payload)
            except Exception:
                raise APIError(
                    status_code=503,
                    code="JOB_QUEUE_UNAVAILABLE",
                    message="The background job queue is temporarily unavailable.",
                    retryable=True,
                ) from None
        await self._publish(existing.id)
        return AnalysisCreation(await self._response(existing.id), created)

    async def get(self, session_token: str | None, run_id: uuid.UUID) -> AnalysisRunResponse:
        identity = await self.github.require_session(session_token)
        records = await self._owned_records(identity.user_id, run_id)
        await self.github.authorize_repository(session_token, records[0].repository_id)
        return await self._response(run_id)

    async def retry(
        self,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        request_id: str,
        expected_run_version: int,
    ) -> AnalysisRunResponse:
        identity = await self.github.require_session(session_token)
        records = await self._owned_records(identity.user_id, run_id)
        await self.github.authorize_repository(session_token, records[0].repository_id)
        async with self.database.session() as session:
            analysis = await session.scalar(
                select(RepositoryAnalysis)
                .where(RepositoryAnalysis.run_id == run_id)
                .with_for_update()
            )
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id).with_for_update()
            )
            if run is None or analysis is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            if run.version != expected_run_version:
                raise APIError(
                    status_code=409,
                    code="RUN_VERSION_STALE",
                    message="The run changed; refetch canonical state before retrying.",
                )
            if analysis.status != RepositoryAnalysisStatus.FAILED:
                raise APIError(
                    status_code=409,
                    code="ANALYSIS_NOT_RETRYABLE",
                    message="Only a failed repository analysis can be retried.",
                )
            if analysis.attempt >= self.settings.analysis_max_attempts:
                raise APIError(
                    status_code=409,
                    code="ANALYSIS_RETRY_LIMIT",
                    message="The repository analysis retry limit has been reached.",
                )
            analysis.attempt += 1
            analysis.version += 1
            analysis.status = RepositoryAnalysisStatus.PENDING
            analysis.current_stage = "QUEUED"
            analysis.failure_code = None
            analysis.failure_summary = None
            analysis.completed_at = None
            run.current_step = "ANALYSIS_QUEUED"
            run.current_attempt = analysis.attempt
            run.state_reason_code = None
            run.failure_category = None
            run.failure_summary = None
            job = RunJob(
                id=uuid.uuid4(),
                run_id=run.id,
                stage=AgentRunState.ANALYZING,
                attempt=analysis.attempt,
                expected_version=analysis.version,
                request_id=request_id,
            )
            run.event_sequence += 1
            event_id = uuid.uuid4()
            now = datetime.now(UTC)
            session.add_all(
                [
                    job,
                    RunEvent(
                        id=event_id,
                        run_id=run.id,
                        logical_job_id=job.id,
                        sequence=run.event_sequence,
                        event_name="analysis.queued",
                        stage=AgentRunState.ANALYZING,
                        payload=validate_event_payload(
                            "analysis.queued",
                            AnalysisEventPayload(
                                milestone="QUEUED",
                                status="PENDING",
                                analysis_version=analysis.version,
                                attempt=analysis.attempt,
                                index_digest=analysis.index_digest,
                            ),
                            max_bytes=self.settings.event_payload_max_bytes,
                        ),
                        occurred_at=now,
                    ),
                    EventOutbox(event_id=event_id, available_at=now),
                ]
            )
            await session.commit()
            payload = self._job_payload(job, analysis)
        try:
            await to_thread.run_sync(self.queue.enqueue_analysis, payload)
        except Exception:
            raise APIError(
                status_code=503,
                code="JOB_QUEUE_UNAVAILABLE",
                message="The background job queue is temporarily unavailable.",
                retryable=True,
            ) from None
        await self._publish(run_id)
        return await self._response(run_id)

    async def cancel(
        self,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        expected_run_version: int,
        idempotency_key: str,
    ) -> AnalysisRunResponse:
        await self._orchestrator().cancel(
            session_token,
            run_id,
            expected_run_version=expected_run_version,
            idempotency_key=idempotency_key,
        )
        return await self._response(run_id)

    async def resume(
        self,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        request_id: str,
        expected_run_version: int,
    ) -> AnalysisRunResponse:
        await self._orchestrator().resume(
            session_token,
            run_id,
            expected_run_version=expected_run_version,
            request_id=request_id,
        )
        return await self._response(run_id)

    def _orchestrator(self) -> AgentOrchestratorService:
        return AgentOrchestratorService(
            self.settings,
            self.database,
            self.github,
            cast(OrchestrationQueue, self.queue),
            self.publisher,
        )

    async def _insert_run(
        self,
        preparation: IssuePreparation,
        key_hash: str,
        fingerprint: str,
        *,
        request_id: str,
    ) -> AgentRun:
        now = datetime.now(UTC)
        run = AgentRun(
            id=uuid.uuid4(),
            user_id=preparation.user_id,
            repository_id=preparation.repository_id,
            issue_preparation_id=preparation.id,
            idempotency_key_hash=key_hash,
            request_fingerprint=fingerprint,
            state=AgentRunState.CREATED,
            version=1,
            event_sequence=2,
            current_step="ANALYSIS_QUEUED",
            current_attempt=1,
        )
        analysis = RepositoryAnalysis(
            id=uuid.uuid4(),
            run_id=run.id,
            preparation_id=preparation.id,
            repository_id=preparation.repository_id,
            base_sha=preparation.base_sha,
            status=RepositoryAnalysisStatus.PENDING,
            current_stage="QUEUED",
            version=1,
            attempt=1,
        )
        job = RunJob(
            id=uuid.uuid4(),
            run_id=run.id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_version=1,
            request_id=request_id,
        )
        created_id, queued_id = uuid.uuid4(), uuid.uuid4()
        async with self.database.session() as session:
            session.add_all(
                [
                    run,
                    RunIssueSnapshot(
                        id=uuid.uuid4(),
                        run_id=run.id,
                        preparation_id=preparation.id,
                        repository_id=preparation.repository_id,
                        github_issue_id=preparation.github_issue_id,
                        github_issue_node_id=preparation.github_issue_node_id,
                        issue_number=preparation.issue_number,
                        issue_title=preparation.issue_title,
                        issue_body=preparation.issue_body,
                        issue_labels=preparation.issue_labels,
                        base_branch=preparation.base_branch,
                        base_sha=preparation.base_sha,
                        issue_updated_at=preparation.issue_updated_at,
                        captured_at=preparation.captured_at,
                    ),
                    analysis,
                    job,
                    RunEvent(
                        id=created_id,
                        run_id=run.id,
                        logical_job_id=job.id,
                        sequence=1,
                        event_name="run.created",
                        stage=AgentRunState.CREATED,
                        payload=validate_event_payload(
                            "run.created",
                            RunCreatedPayload(
                                kind="repository_analysis",
                                state=AgentRunState.CREATED,
                                version=1,
                                preparation_id=preparation.id,
                                base_sha=preparation.base_sha,
                            ),
                            max_bytes=self.settings.event_payload_max_bytes,
                        ),
                        occurred_at=now,
                    ),
                    RunEvent(
                        id=queued_id,
                        run_id=run.id,
                        logical_job_id=job.id,
                        sequence=2,
                        event_name="analysis.queued",
                        stage=AgentRunState.CREATED,
                        payload=validate_event_payload(
                            "analysis.queued",
                            AnalysisEventPayload(
                                milestone="QUEUED",
                                status="PENDING",
                                analysis_version=1,
                                attempt=1,
                            ),
                            max_bytes=self.settings.event_payload_max_bytes,
                        ),
                        occurred_at=now,
                    ),
                    EventOutbox(event_id=created_id, available_at=now),
                    EventOutbox(event_id=queued_id, available_at=now),
                ]
            )
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                raise
        return run

    async def _existing(
        self, user_id: uuid.UUID, key_hash: str, fingerprint: str
    ) -> AgentRun | None:
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(
                    AgentRun.user_id == user_id,
                    AgentRun.idempotency_key_hash == key_hash,
                )
            )
        if run is not None and run.request_fingerprint != fingerprint:
            raise APIError(
                status_code=409,
                code="IDEMPOTENCY_KEY_REUSED",
                message="The idempotency key was already used for a different request.",
            )
        return run

    async def _pending_payload(self, run_id: uuid.UUID) -> RepositoryAnalysisJobPayload | None:
        async with self.database.session() as session:
            analysis = await session.scalar(
                select(RepositoryAnalysis).where(RepositoryAnalysis.run_id == run_id)
            )
            if analysis is None or analysis.status != RepositoryAnalysisStatus.PENDING:
                return None
            job = await session.scalar(
                select(RunJob).where(
                    RunJob.run_id == run_id,
                    RunJob.attempt == analysis.attempt,
                    RunJob.status == RunJobStatus.PENDING,
                )
            )
        return None if job is None else self._job_payload(job, analysis)

    @staticmethod
    def _job_payload(job: RunJob, analysis: RepositoryAnalysis) -> RepositoryAnalysisJobPayload:
        return RepositoryAnalysisJobPayload(
            job_id=job.id,
            run_id=job.run_id,
            analysis_id=analysis.id,
            stage=AgentRunState.ANALYZING,
            attempt=job.attempt,
            expected_analysis_version=job.expected_version,
            request_id=job.request_id,
        )

    async def _owned_records(
        self, user_id: uuid.UUID, run_id: uuid.UUID
    ) -> tuple[AgentRun, RepositoryAnalysis, IssuePreparation, Repository]:
        async with self.database.session() as session:
            row = (
                await session.execute(
                    select(AgentRun, RepositoryAnalysis, IssuePreparation, Repository)
                    .join(RepositoryAnalysis, RepositoryAnalysis.run_id == AgentRun.id)
                    .join(
                        IssuePreparation, IssuePreparation.id == RepositoryAnalysis.preparation_id
                    )
                    .join(Repository, Repository.id == AgentRun.repository_id)
                    .where(AgentRun.id == run_id, AgentRun.user_id == user_id)
                )
            ).one_or_none()
        if row is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        return row._tuple()

    async def _response(self, run_id: uuid.UUID) -> AnalysisRunResponse:
        async with self.database.session() as session:
            row = (
                await session.execute(
                    select(AgentRun, RepositoryAnalysis, IssuePreparation, Repository)
                    .join(RepositoryAnalysis, RepositoryAnalysis.run_id == AgentRun.id)
                    .join(
                        IssuePreparation, IssuePreparation.id == RepositoryAnalysis.preparation_id
                    )
                    .join(Repository, Repository.id == AgentRun.repository_id)
                    .where(AgentRun.id == run_id)
                )
            ).one()
            checkpoint = await latest_checkpoint_view(session, run_id)
        return self._response_from_records(*row._tuple(), checkpoint)

    def _response_from_records(
        self,
        run: AgentRun,
        analysis: RepositoryAnalysis,
        preparation: IssuePreparation,
        repository: Repository,
        checkpoint: OrchestrationCheckpointView | None,
    ) -> AnalysisRunResponse:
        return AnalysisRunResponse(
            run_id=run.id,
            state=AgentRunState(run.state),
            run_version=run.version,
            orchestration_generation=run.orchestration_generation,
            orchestration_checkpoint=checkpoint,
            current_step=run.current_step,
            analysis_status=RepositoryAnalysisStatus(analysis.status),
            analysis_stage=analysis.current_stage,
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            max_attempts=self.settings.analysis_max_attempts,
            repository=AnalysisRepositorySummary(
                id=repository.id,
                owner=repository.owner,
                name=repository.name,
                is_private=repository.is_private,
            ),
            issue=AnalysisIssueSummary(
                preparation_id=preparation.id,
                github_issue_id=preparation.github_issue_id,
                number=preparation.issue_number,
                title=preparation.issue_title,
                base_branch=preparation.base_branch,
                base_sha=preparation.base_sha,
            ),
            index=(
                None
                if analysis.index_artifact is None
                else RepositoryIndex.model_validate(analysis.index_artifact)
            ),
            context=(
                None
                if analysis.context_artifact is None
                else ContextRetrievalArtifact.model_validate(analysis.context_artifact)
            ),
            failure_code=(
                run.failure_category if run.state == AgentRunState.FAILED else analysis.failure_code
            ),
            failure_summary=(
                run.failure_summary
                if run.state == AgentRunState.FAILED
                else analysis.failure_summary
            ),
            cancel_requested=run.cancel_requested_at is not None,
            created_at=analysis.created_at,
            updated_at=analysis.updated_at,
            started_at=analysis.started_at,
            completed_at=analysis.completed_at,
        )

    async def _publish(self, run_id: uuid.UUID) -> None:
        try:
            await self.publisher.publish_pending_for_run(run_id)
        except EventPublicationUnavailable:
            pass
