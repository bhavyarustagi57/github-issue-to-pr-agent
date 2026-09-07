import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import AgentRunState, transition_rule
from app.events.contracts import RunStateChangedPayload
from app.models import (
    AgentRun,
    Approval,
    IssuePreparation,
    OrchestrationCheckpoint,
    ReviewArtifactRecord,
    RunJob,
)
from app.models.pull_request import PullRequestRecord
from app.orchestration.contracts import OrchestrationCheckpointMetadata, StageExecutionContext
from app.orchestration.state import StaleOrchestrationWork, _append_event_once
from app.publication.contracts import PublicationFailure
from app.review.contracts import ReviewArtifact
from app.review.service import read_artifact
from app.review.state import verified_input


async def approved(
    session: AsyncSession,
    run: AgentRun,
    approval_id: uuid.UUID,
    operation: PullRequestRecord | None = None,
) -> tuple[Approval, ReviewArtifactRecord, ReviewArtifact, IssuePreparation]:
    decision = await session.get(Approval, approval_id)
    record = await session.scalar(
        select(ReviewArtifactRecord).where(ReviewArtifactRecord.run_id == run.id)
    )
    preparation = await session.get(IssuePreparation, run.issue_preparation_id)
    if decision is None or record is None or preparation is None:
        raise PublicationFailure("PUBLICATION_APPROVAL_REQUIRED")
    if (
        decision.decision != "APPROVE"
        or decision.run_id != run.id
        or decision.actor_user_id != run.user_id
        or decision.review_artifact_id != record.id
        or decision.artifact_digest != record.artifact_digest
        or decision.generation != record.generation
        or preparation.user_id != run.user_id
        or preparation.repository_id != run.repository_id
        or run.cancel_requested_at is not None
    ):
        raise PublicationFailure("PUBLICATION_APPROVAL_INVALID")
    if operation is None:
        if (
            run.state != "WAITING_APPROVAL"
            or run.version != decision.expected_run_version + 1
            or run.orchestration_generation != decision.generation
        ):
            raise PublicationFailure("PUBLICATION_APPROVAL_STALE")
    elif (
        run.state != "PR_CREATING"
        or run.orchestration_generation != operation.generation
        or operation.generation != decision.generation + 1
        or operation.approved_version != decision.expected_run_version + 1
        or operation.review_artifact_id != record.id
        or operation.artifact_digest != record.artifact_digest
        or operation.repository_id != run.repository_id
        or operation.actor_user_id != run.user_id
    ):
        raise PublicationFailure("PUBLICATION_APPROVAL_STALE")
    artifact = read_artifact(record, run)
    if operation is not None and (
        operation.base_sha != artifact.base_sha
        or operation.base_branch != preparation.base_branch
        or operation.head_branch != f"issue-to-pr/{preparation.issue_number}-{run.id.hex}"
        or operation.approval_id != decision.id
    ):
        raise PublicationFailure("PUBLICATION_TARGET_INVALID")
    final, implementation, commands = await verified_input(session, run)
    checkpoint = await session.get(OrchestrationCheckpoint, record.checkpoint_id)
    if (
        artifact.base_sha != preparation.base_sha
        or artifact.verification_attempt_id != final.id
        or artifact.implementation_attempt_id != implementation.id
        or artifact.workspace_digest != final.workspace_after
        or tuple(c.id for c in commands) != artifact.command_ids
        or checkpoint is None
        or checkpoint.status != "COMPLETED"
        or not checkpoint.work_completed
        or checkpoint.generation != decision.generation
    ):
        raise PublicationFailure("PUBLICATION_ARTIFACT_INVALID")
    return decision, record, artifact, preparation


async def owned_work(
    session: AsyncSession, context: StageExecutionContext
) -> tuple[AgentRun, PullRequestRecord]:
    # Serialize each bounded external step against claim/recovery before loading the aggregate.
    checkpoint = await session.get(OrchestrationCheckpoint, context.checkpoint_id)
    if checkpoint is None:
        raise StaleOrchestrationWork("publication checkpoint missing")
    job = await session.scalar(
        select(RunJob).where(RunJob.id == checkpoint.job_id).with_for_update()
    )
    checkpoint = await session.scalar(
        select(OrchestrationCheckpoint)
        .where(OrchestrationCheckpoint.id == context.checkpoint_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    run = await session.scalar(
        select(AgentRun).where(AgentRun.id == context.run_id).with_for_update()
    )
    if (
        run is None
        or job is None
        or checkpoint is None
        or job.run_id != run.id
        or checkpoint.run_id != run.id
        or job.stage != "PR_CREATING"
        or checkpoint.stage != "PR_CREATING"
        or run.state != "PR_CREATING"
        or run.version != context.run_version
        or run.orchestration_generation != context.generation
        or job.generation != context.generation
        or job.attempt != context.attempt
        or checkpoint.run_version != context.run_version
        or job.status != "RUNNING"
        or checkpoint.status != "RUNNING"
        or job.lease_owner != context.execution_id
        or job.lease_expires_at is None
        or job.lease_expires_at <= datetime.now(UTC)
        or run.cancel_requested_at
    ):
        raise StaleOrchestrationWork("publication worker lost its lease")
    record = await session.scalar(
        select(PullRequestRecord).where(PullRequestRecord.run_id == run.id)
    )
    if record is None:
        raise PublicationFailure("PUBLICATION_RECORD_MISSING")
    await approved(session, run, record.approval_id, record)
    return run, record


async def transition(
    session: AsyncSession, run: AgentRun, target: AgentRunState, code: str, max_bytes: int
) -> None:
    latest = await session.scalar(
        select(RunJob).where(RunJob.run_id == run.id).order_by(RunJob.created_at.desc()).limit(1)
    )
    if latest is None:
        raise PublicationFailure("PUBLICATION_JOB_MISSING")
    previous = AgentRunState(run.state)
    transition_rule(previous, target)
    run.state = target
    run.version += 1
    run.current_step = code
    run.state_reason_code = code
    if target in {AgentRunState.BLOCKED_STALE_BASE, AgentRunState.CANCELLED}:
        run.completed_at = datetime.now(UTC)
    await _append_event_once(
        session,
        run,
        None,
        event_name="run.state_changed",
        payload=RunStateChangedPayload(
            previous_state=previous,
            current_state=target,
            reason_code=code,
            version=run.version,
            logical_job_id=latest.id,
            attempt=latest.attempt,
        ),
        max_bytes=max_bytes,
    )


async def queue_publication(
    session: AsyncSession, run: AgentRun, request_id: str, max_bytes: int
) -> tuple[RunJob, OrchestrationCheckpoint]:
    await transition(session, run, AgentRunState.PR_CREATING, "PUBLICATION_QUEUED", max_bytes)
    run.orchestration_generation += 1
    job = RunJob(
        id=uuid.uuid4(),
        run_id=run.id,
        stage="PR_CREATING",
        generation=run.orchestration_generation,
        attempt=1,
        expected_version=run.version,
        request_id=request_id,
    )
    checkpoint = OrchestrationCheckpoint(
        id=uuid.uuid4(),
        run_id=run.id,
        job_id=job.id,
        stage="PR_CREATING",
        generation=run.orchestration_generation,
        attempt=1,
        run_version=run.version,
        status="PENDING",
        work_completed=False,
        retryable=False,
        metadata_json=OrchestrationCheckpointMetadata(
            capability="publication", detail_code="CAPABILITY_PENDING"
        ).model_dump(mode="json"),
    )
    session.add_all([job, checkpoint])
    return job, checkpoint
