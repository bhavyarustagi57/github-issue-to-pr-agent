from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import AgentRunState, transition_rule
from app.events.contracts import (
    AnalysisEventPayload,
    RunStateChangedPayload,
    validate_event_payload,
)
from app.models import (
    AgentRun,
    EventOutbox,
    RepositoryAnalysis,
    RepositoryAnalysisStatus,
    RunEvent,
    RunJob,
    RunJobStatus,
)
from app.queueing.contracts import RepositoryAnalysisJobPayload
from app.repository_intelligence.context_contracts import ContextRetrievalArtifact
from app.repository_intelligence.contracts import RepositoryIndex, RepositoryIndexStatus


class AnalysisJobMismatch(ValueError):
    pass


class StaleAnalysisWork(RuntimeError):
    pass


@dataclass(frozen=True)
class AnalysisClaim:
    applied: bool
    lease_owner: uuid.UUID | None
    analysis_version: int


async def _append_event_once(
    session: AsyncSession,
    run: AgentRun,
    job: RunJob | None,
    *,
    event_name: str,
    payload: AnalysisEventPayload | RunStateChangedPayload,
    max_bytes: int,
    now: datetime,
) -> uuid.UUID | None:
    if job is not None:
        existing = await session.scalar(
            select(RunEvent.id).where(
                RunEvent.logical_job_id == job.id,
                RunEvent.event_name == event_name,
            )
        )
        if existing is not None:
            return None
    event_id = uuid.uuid4()
    run.event_sequence += 1
    session.add_all(
        [
            RunEvent(
                id=event_id,
                run_id=run.id,
                logical_job_id=None if job is None else job.id,
                sequence=run.event_sequence,
                event_name=event_name,
                stage=run.state,
                payload=validate_event_payload(event_name, payload, max_bytes=max_bytes),
                occurred_at=now,
            ),
            EventOutbox(event_id=event_id, available_at=now),
        ]
    )
    return event_id


async def claim_analysis_job(
    session: AsyncSession,
    payload: RepositoryAnalysisJobPayload,
    *,
    lease_seconds: int,
    event_payload_max_bytes: int,
) -> AnalysisClaim:
    job = await session.scalar(select(RunJob).where(RunJob.id == payload.job_id).with_for_update())
    analysis = await session.scalar(
        select(RepositoryAnalysis)
        .where(RepositoryAnalysis.id == payload.analysis_id)
        .with_for_update()
    )
    run = await session.scalar(
        select(AgentRun).where(AgentRun.id == payload.run_id).with_for_update()
    )
    if job is None or analysis is None or run is None:
        raise AnalysisJobMismatch("analysis job binding does not exist")
    if (
        job.run_id != run.id
        or analysis.run_id != run.id
        or job.stage != payload.stage.value
        or job.attempt != payload.attempt
        or job.expected_version != payload.expected_analysis_version
        or job.request_id != payload.request_id
        or analysis.attempt != payload.attempt
    ):
        raise AnalysisJobMismatch("queue payload does not match durable analysis job")
    if job.status in {RunJobStatus.COMPLETED, RunJobStatus.CANCELLED, RunJobStatus.FAILED}:
        return AnalysisClaim(False, None, analysis.version)
    now = datetime.now(UTC)
    if (
        job.status == RunJobStatus.RUNNING
        and job.lease_expires_at is not None
        and job.lease_expires_at > now
    ):
        return AnalysisClaim(False, None, analysis.version)
    if analysis.version != payload.expected_analysis_version and job.status == RunJobStatus.PENDING:
        raise StaleAnalysisWork("analysis version changed before job claim")
    if analysis.status in {
        RepositoryAnalysisStatus.READY,
        RepositoryAnalysisStatus.PARTIAL,
        RepositoryAnalysisStatus.CANCELLED,
    }:
        return AnalysisClaim(False, None, analysis.version)

    lease_owner = uuid.uuid4()
    job.status = RunJobStatus.RUNNING
    job.delivery_count += 1
    job.lease_owner = lease_owner
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.last_error_code = None
    analysis.status = RepositoryAnalysisStatus.RUNNING
    analysis.current_stage = "SCANNING"
    analysis.version += 1
    analysis.started_at = analysis.started_at or now
    analysis.completed_at = None
    analysis.failure_code = None
    analysis.failure_summary = None

    if AgentRunState(run.state) is AgentRunState.CREATED:
        transition_rule(AgentRunState.CREATED, AgentRunState.ANALYZING)
        previous = AgentRunState.CREATED
        run.state = AgentRunState.ANALYZING
        run.version += 1
        run.started_at = run.started_at or now
        run.current_attempt = analysis.attempt
        await _append_event_once(
            session,
            run,
            job,
            event_name="run.state_changed",
            payload=RunStateChangedPayload(
                previous_state=previous,
                current_state=AgentRunState.ANALYZING,
                version=run.version,
                logical_job_id=job.id,
                attempt=analysis.attempt,
            ),
            max_bytes=event_payload_max_bytes,
            now=now,
        )
    elif AgentRunState(run.state) is not AgentRunState.ANALYZING:
        raise StaleAnalysisWork("run no longer accepts analysis work")
    run.current_step = "SCANNING"
    run.current_attempt = analysis.attempt
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.started",
        payload=AnalysisEventPayload(
            milestone="SCANNING",
            status="RUNNING",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    return AnalysisClaim(True, lease_owner, analysis.version)


async def checkpoint_index(
    session: AsyncSession,
    payload: RepositoryAnalysisJobPayload,
    lease_owner: uuid.UUID,
    expected_version: int,
    artifact: RepositoryIndex,
    *,
    event_payload_max_bytes: int,
) -> int:
    job, analysis, run = await _locked_work(session, payload, lease_owner, expected_version)
    _require_artifact_binding(analysis, artifact)
    now = datetime.now(UTC)
    analysis.index_artifact = artifact.model_dump(mode="json")
    analysis.index_digest = artifact.content_digest
    analysis.current_stage = "INDEX_READY"
    analysis.version += 1
    run.current_step = "INDEX_READY"
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.indexed",
        payload=AnalysisEventPayload(
            milestone="INDEX_READY",
            status="RUNNING",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            index_digest=artifact.content_digest,
            partial=artifact.status is RepositoryIndexStatus.PARTIAL,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    return analysis.version


async def complete_analysis(
    session: AsyncSession,
    payload: RepositoryAnalysisJobPayload,
    lease_owner: uuid.UUID,
    expected_version: int,
    index: RepositoryIndex,
    context: ContextRetrievalArtifact,
    *,
    event_payload_max_bytes: int,
) -> int:
    job, analysis, run = await _locked_work(session, payload, lease_owner, expected_version)
    _require_artifact_binding(analysis, index)
    _require_artifact_binding(analysis, context)
    if context.repository_index_digest != index.content_digest:
        raise AnalysisJobMismatch("context does not derive from the persisted repository index")
    now = datetime.now(UTC)
    partial = index.status.value == "PARTIAL" or context.status.value == "PARTIAL"
    analysis.context_artifact = context.model_dump(mode="json")
    analysis.context_digest = context.result_digest
    analysis.status = (
        RepositoryAnalysisStatus.PARTIAL if partial else RepositoryAnalysisStatus.READY
    )
    analysis.current_stage = "ANALYSIS_READY"
    analysis.version += 1
    analysis.completed_at = now
    job.status = RunJobStatus.COMPLETED
    job.completed_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    run.current_step = "ANALYSIS_READY"
    run.state_reason_code = "ANALYSIS_PARTIAL" if partial else None
    run.failure_category = None
    run.failure_summary = None
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.context_selected",
        payload=AnalysisEventPayload(
            milestone="CONTEXT_READY",
            status="RUNNING",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            index_digest=index.content_digest,
            context_digest=context.result_digest,
            partial=partial,
            weak_evidence=context.weak_evidence,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.completed",
        payload=AnalysisEventPayload(
            milestone="ANALYSIS_READY",
            status="PARTIAL" if partial else "READY",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            index_digest=index.content_digest,
            context_digest=context.result_digest,
            partial=partial,
            weak_evidence=context.weak_evidence,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    return analysis.version


async def fail_analysis(
    session: AsyncSession,
    payload: RepositoryAnalysisJobPayload,
    lease_owner: uuid.UUID,
    expected_version: int,
    *,
    error_code: str,
    event_payload_max_bytes: int,
) -> bool:
    try:
        job, analysis, run = await _locked_work(session, payload, lease_owner, expected_version)
    except StaleAnalysisWork:
        return False
    now = datetime.now(UTC)
    analysis.status = RepositoryAnalysisStatus.FAILED
    analysis.current_stage = "FAILED"
    analysis.version += 1
    analysis.failure_code = error_code[:100]
    analysis.failure_summary = "Repository analysis failed safely and can be retried."
    analysis.completed_at = now
    job.status = RunJobStatus.FAILED
    job.last_error_code = error_code[:100]
    job.completed_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    run.current_step = "ANALYSIS_FAILED"
    run.state_reason_code = error_code[:100]
    run.failure_category = "REPOSITORY_ANALYSIS"
    run.failure_summary = "Repository analysis failed safely and can be retried."
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.failed",
        payload=AnalysisEventPayload(
            milestone="FAILED",
            status="FAILED",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            index_digest=analysis.index_digest,
            error_code=error_code[:100],
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    return True


async def _locked_work(
    session: AsyncSession,
    payload: RepositoryAnalysisJobPayload,
    lease_owner: uuid.UUID,
    expected_version: int,
) -> tuple[RunJob, RepositoryAnalysis, AgentRun]:
    job = await session.scalar(select(RunJob).where(RunJob.id == payload.job_id).with_for_update())
    analysis = await session.scalar(
        select(RepositoryAnalysis)
        .where(RepositoryAnalysis.id == payload.analysis_id)
        .with_for_update()
    )
    run = await session.scalar(
        select(AgentRun).where(AgentRun.id == payload.run_id).with_for_update()
    )
    if job is None or analysis is None or run is None:
        raise StaleAnalysisWork("analysis work no longer exists")
    if (
        job.lease_owner != lease_owner
        or job.status != RunJobStatus.RUNNING
        or analysis.version != expected_version
        or analysis.attempt != payload.attempt
        or analysis.status != RepositoryAnalysisStatus.RUNNING
        or run.state != AgentRunState.ANALYZING
        or run.cancel_requested_at is not None
    ):
        raise StaleAnalysisWork("stale analysis result rejected")
    return job, analysis, run


def _require_artifact_binding(
    analysis: RepositoryAnalysis,
    artifact: RepositoryIndex | ContextRetrievalArtifact,
) -> None:
    if (
        artifact.preparation_id != analysis.preparation_id
        or artifact.repository_id != analysis.repository_id
        or artifact.base_sha != analysis.base_sha
    ):
        raise AnalysisJobMismatch("repository intelligence artifact binding mismatch")


async def cancel_analysis(
    session: AsyncSession,
    run: AgentRun,
    analysis: RepositoryAnalysis,
    job: RunJob,
    *,
    user_id: uuid.UUID,
    event_payload_max_bytes: int,
) -> bool:
    if analysis.status in {
        RepositoryAnalysisStatus.READY,
        RepositoryAnalysisStatus.PARTIAL,
        RepositoryAnalysisStatus.CANCELLED,
    }:
        return False
    now = datetime.now(UTC)
    previous = AgentRunState(run.state)
    transition_rule(previous, AgentRunState.CANCELLED)
    run.state = AgentRunState.CANCELLED
    run.version += 1
    run.current_step = "ANALYSIS_CANCELLED"
    run.cancel_requested_at = now
    run.cancel_requested_by_user_id = user_id
    run.completed_at = now
    analysis.status = RepositoryAnalysisStatus.CANCELLED
    analysis.current_stage = "CANCELLED"
    analysis.version += 1
    analysis.completed_at = now
    job.status = RunJobStatus.CANCELLED
    job.completed_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    await _append_event_once(
        session,
        run,
        job,
        event_name="analysis.cancelled",
        payload=AnalysisEventPayload(
            milestone="CANCELLED",
            status="CANCELLED",
            analysis_version=analysis.version,
            attempt=analysis.attempt,
            index_digest=analysis.index_digest,
            context_digest=analysis.context_digest,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    # A state transition is separately projected for existing run consumers.
    await _append_event_once(
        session,
        run,
        None,
        event_name="run.state_changed",
        payload=RunStateChangedPayload(
            previous_state=previous,
            current_state=AgentRunState.CANCELLED,
            reason_code="USER_CANCELLED",
            version=run.version,
            logical_job_id=job.id,
            attempt=analysis.attempt,
        ),
        max_bytes=event_payload_max_bytes,
        now=now,
    )
    return True
