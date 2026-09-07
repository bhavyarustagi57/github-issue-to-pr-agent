from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import AgentRunState
from app.models import (
    AgentRun,
    ImplementationAttempt,
    OrchestrationCheckpoint,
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


async def prepare_verification_job(
    session: AsyncSession, run_id: uuid.UUID, *, request_id: str, event_payload_max_bytes: int
) -> OrchestrationDispatch:
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None or run.cancel_requested_at is not None:
        return OrchestrationDispatch(None)
    if run.state not in {"IMPLEMENTING", "VERIFYING", "REPAIRING"}:
        return OrchestrationDispatch(None)
    latest = await _latest_checkpoint(session, run_id, for_update=True)
    if latest is None:
        raise OrchestrationPrerequisiteMissing("verification handoff checkpoint missing")
    if latest.status == "PENDING":
        job = await session.get(RunJob, latest.job_id)
        assert job is not None
        return OrchestrationDispatch(_payload(job, latest))
    if latest.status != "COMPLETED":
        return OrchestrationDispatch(None)
    parent = await session.scalar(
        select(VerificationAttempt).where(VerificationAttempt.checkpoint_id == latest.id)
    )
    if run.state == "IMPLEMENTING":
        if run.current_step != "IMPLEMENTATION_EXECUTED":
            return OrchestrationDispatch(None)
        impl = await session.scalar(
            select(ImplementationAttempt).where(ImplementationAttempt.checkpoint_id == latest.id)
        )
        if impl is None or impl.status != "COMPLETED":
            raise OrchestrationPrerequisiteMissing("accepted implementation is missing")
        repair_number = 0
        stage = AgentRunState.VERIFYING
    else:
        if parent is None or parent.status != "COMPLETED":
            raise OrchestrationPrerequisiteMissing("verification lineage is missing")
        impl = await session.get(ImplementationAttempt, parent.implementation_attempt_id)
        assert impl is not None
        stage = AgentRunState(run.state)
        repair_number = parent.repair_number + (1 if stage is AgentRunState.REPAIRING else 0)
    generation = run.orchestration_generation + 1
    job = RunJob(
        id=uuid.uuid4(),
        run_id=run_id,
        stage=stage,
        generation=generation,
        attempt=1,
        expected_version=run.version,
        request_id=request_id,
    )
    metadata = OrchestrationCheckpointMetadata(
        capability="verification", detail_code="CAPABILITY_PENDING"
    )
    checkpoint = OrchestrationCheckpoint(
        id=uuid.uuid4(),
        run_id=run_id,
        job_id=job.id,
        stage=stage,
        generation=generation,
        attempt=1,
        run_version=run.version,
        status="PENDING",
        work_completed=False,
        retryable=False,
        metadata_json=metadata.model_dump(mode="json"),
    )
    row = VerificationAttempt(
        id=uuid.uuid4(),
        run_id=run_id,
        implementation_attempt_id=impl.id,
        checkpoint_id=checkpoint.id,
        parent_id=None if parent is None else parent.id,
        generation=generation,
        attempt=1,
        stage=stage,
        repair_number=repair_number,
    )
    session.add_all([job, checkpoint, row])
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.queued",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    return OrchestrationDispatch(_payload(job, checkpoint), created=True)


async def clone_retry(
    session: AsyncSession,
    prior_checkpoint: OrchestrationCheckpoint,
    checkpoint: OrchestrationCheckpoint,
) -> None:
    prior = await session.scalar(
        select(VerificationAttempt).where(VerificationAttempt.checkpoint_id == prior_checkpoint.id)
    )
    if prior is None:
        raise OrchestrationPrerequisiteMissing("verification retry lineage missing")
    prior.status = "FAILED"
    prior.result = "BLOCKED"
    prior.stop_code = prior_checkpoint.error_code
    prior.completed_at = prior_checkpoint.completed_at
    session.add(
        VerificationAttempt(
            id=uuid.uuid4(),
            run_id=prior.run_id,
            implementation_attempt_id=prior.implementation_attempt_id,
            checkpoint_id=checkpoint.id,
            parent_id=prior.parent_id,
            generation=checkpoint.generation,
            attempt=checkpoint.attempt,
            stage=prior.stage,
            repair_number=prior.repair_number,
        )
    )
