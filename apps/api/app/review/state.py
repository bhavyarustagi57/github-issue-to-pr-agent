from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import AgentRunState
from app.implementation.contracts import DiscoveryResult
from app.models import (
    AgentRun,
    ExecutionCommand,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    ReviewArtifactRecord,
    RunJob,
    VerificationAttempt,
)
from app.orchestration.contracts import OrchestrationCheckpointMetadata
from app.orchestration.state import (
    OrchestrationDispatch,
    OrchestrationPrerequisiteMissing,
    _append_event_once,
    _event_payload,
    _latest_checkpoint,
    _payload,
)
from app.review.contracts import ReviewArtifact
from app.verification.contracts import full_suite


async def verified_input(
    session: AsyncSession, run: AgentRun
) -> tuple[VerificationAttempt, ImplementationAttempt, list[ExecutionCommand]]:
    final = await session.scalar(
        select(VerificationAttempt)
        .where(VerificationAttempt.run_id == run.id)
        .order_by(VerificationAttempt.generation.desc(), VerificationAttempt.attempt.desc())
        .limit(1)
    )
    if (
        final is None
        or final.stage != "VERIFYING"
        or final.status != "COMPLETED"
        or final.result != "PASS"
        or final.workspace_before != final.workspace_after
        or final.workspace_after is None
    ):
        raise ValueError("verified handoff missing")
    impl = await session.get(ImplementationAttempt, final.implementation_attempt_id)
    checkpoint = await session.get(OrchestrationCheckpoint, final.checkpoint_id)
    if (
        impl is None
        or impl.status != "COMPLETED"
        or impl.run_id != run.id
        or impl.repository_id != run.repository_id
        or impl.preparation_id != run.issue_preparation_id
        or checkpoint is None
        or checkpoint.status != "COMPLETED"
        or checkpoint.run_id != run.id
        or checkpoint.stage != "VERIFYING"
        or checkpoint.generation != final.generation
        or checkpoint.attempt != final.attempt
        or not checkpoint.work_completed
    ):
        raise ValueError("verified handoff binding invalid")
    commands = list(
        (
            await session.scalars(
                select(ExecutionCommand)
                .where(ExecutionCommand.verification_attempt_id == final.id)
                .order_by(ExecutionCommand.sequence)
                .limit(6)
            )
        ).all()
    )
    required = full_suite(DiscoveryResult.model_validate(final.discovery_json))
    baseline = full_suite(DiscoveryResult.model_validate(impl.discovery_json))
    full = [c for c in commands if c.verification_scope == "FULL"]
    if (
        not required
        or required != baseline
        or len(commands) > 5
        or len(full) != len(required)
        or any(
            c.implementation_attempt_id != impl.id
            or c.status != "COMPLETED"
            or c.exit_code != 0
            or c.timed_out
            or c.output_truncated
            or c.failure_code
            for c in commands
        )
        or any(
            c.kind != e.kind.value or c.argv_json != list(e.argv) or c.cwd != e.cwd
            for c, e in zip(full, required, strict=True)
        )
    ):
        raise ValueError("full suite evidence invalid")
    return final, impl, commands


async def prepare_review_job(
    session: AsyncSession, run_id: uuid.UUID, *, request_id: str, event_payload_max_bytes: int
) -> OrchestrationDispatch:
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None or run.state != "PREPARING_REVIEW" or run.cancel_requested_at is not None:
        return OrchestrationDispatch(None)
    latest = await _latest_checkpoint(session, run_id, for_update=True)
    if latest is None:
        raise OrchestrationPrerequisiteMissing("review handoff missing")
    if latest.stage == "PREPARING_REVIEW":
        job = await session.get(RunJob, latest.job_id)
        return OrchestrationDispatch(
            _payload(job, latest) if job and latest.status == "PENDING" else None
        )
    try:
        await verified_input(session, run)
    except ValueError as exc:
        raise OrchestrationPrerequisiteMissing("review verification missing") from exc
    generation = run.orchestration_generation + 1
    job = RunJob(
        id=uuid.uuid4(),
        run_id=run.id,
        stage="PREPARING_REVIEW",
        generation=generation,
        attempt=1,
        expected_version=run.version,
        request_id=request_id,
    )
    metadata = OrchestrationCheckpointMetadata(
        capability="review", detail_code="CAPABILITY_PENDING"
    )
    checkpoint = OrchestrationCheckpoint(
        id=uuid.uuid4(),
        run_id=run.id,
        job_id=job.id,
        stage="PREPARING_REVIEW",
        generation=generation,
        attempt=1,
        run_version=run.version,
        status="PENDING",
        work_completed=False,
        retryable=False,
        metadata_json=metadata.model_dump(mode="json"),
    )
    session.add_all([job, checkpoint])
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.queued",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    return OrchestrationDispatch(_payload(job, checkpoint), created=True)


@dataclass(frozen=True)
class FreezeReview:
    artifact: ReviewArtifact

    async def apply(
        self, session: AsyncSession, run: AgentRun, checkpoint: OrchestrationCheckpoint
    ) -> None:
        artifact = ReviewArtifact.model_validate(self.artifact.model_dump())
        final, impl, commands = await verified_input(session, run)
        if (
            run.state != AgentRunState.PREPARING_REVIEW
            or artifact.run_id != run.id
            or artifact.repository_id != run.repository_id
            or artifact.preparation_id != run.issue_preparation_id
            or artifact.verification_attempt_id != final.id
            or artifact.implementation_attempt_id != impl.id
            or artifact.planning_artifact_id != impl.planning_artifact_id
            or artifact.base_sha != impl.base_sha
            or artifact.workspace_digest != final.workspace_after
            or tuple(c.id for c in commands) != artifact.command_ids
        ):
            raise ValueError("review completion binding changed")
        session.add(
            ReviewArtifactRecord(
                id=uuid.uuid5(run.id, artifact.artifact_digest),
                run_id=run.id,
                checkpoint_id=checkpoint.id,
                verification_attempt_id=final.id,
                generation=checkpoint.generation,
                artifact_version=1,
                artifact_digest=artifact.artifact_digest,
                artifact_json=artifact.model_dump(mode="json"),
            )
        )
