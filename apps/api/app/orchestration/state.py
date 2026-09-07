from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import (
    TERMINAL_STATES,
    AgentRunState,
    TransitionOwner,
    is_cancellable,
    transition_rule,
)
from app.events.contracts import (
    OrchestrationEventPayload,
    RunStateChangedPayload,
    validate_event_payload,
)
from app.models import (
    AgentRun,
    EventOutbox,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    OrchestrationCheckpointStatus,
    PlanningArtifactRecord,
    RepositoryAnalysis,
    RepositoryAnalysisStatus,
    RunEvent,
    RunJob,
    RunJobStatus,
    VerificationAttempt,
)
from app.orchestration.contracts import (
    OrchestrationCheckpointMetadata,
    OrchestrationCheckpointView,
    OrchestrationJobPayload,
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.orchestration.policy import RetryDecision, RetryPolicy
from app.planner.contracts import PlanningArtifact, canonical_digest


class OrchestrationContractMismatch(ValueError):
    pass


class OrchestrationPrerequisiteMissing(RuntimeError):
    pass


class OrchestrationStateCorrupt(RuntimeError):
    pass


class StaleOrchestrationWork(RuntimeError):
    pass


@dataclass(frozen=True)
class OrchestrationDispatch:
    payload: OrchestrationJobPayload | None
    created: bool = False


@dataclass(frozen=True)
class OrchestrationClaim:
    applied: bool
    lease_owner: uuid.UUID | None
    context: StageExecutionContext | None
    capability_name: str | None


@dataclass(frozen=True)
class OrchestrationFailureResult:
    retry_payload: OrchestrationJobPayload | None
    terminal: bool


async def prepare_planning_job(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    request_id: str,
    event_payload_max_bytes: int,
) -> OrchestrationDispatch:
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    analysis = await session.scalar(
        select(RepositoryAnalysis).where(RepositoryAnalysis.run_id == run_id).with_for_update()
    )
    if run is None or analysis is None:
        raise OrchestrationPrerequisiteMissing("run analysis binding is missing")
    state = AgentRunState(run.state)
    if state in TERMINAL_STATES or run.cancel_requested_at is not None:
        return OrchestrationDispatch(None)

    latest = await _latest_checkpoint(session, run_id, for_update=True)
    if latest is not None:
        job = await session.scalar(
            select(RunJob).where(RunJob.id == latest.job_id).with_for_update()
        )
        if job is None:
            raise OrchestrationStateCorrupt("checkpoint job is missing")
        if latest.status == OrchestrationCheckpointStatus.PENDING:
            return OrchestrationDispatch(_payload(job, latest))
        if latest.status == OrchestrationCheckpointStatus.RUNNING:
            return OrchestrationDispatch(None)
        if state is AgentRunState.PLANNING:
            return OrchestrationDispatch(None)

    if state is not AgentRunState.ANALYZING or run.current_step != "ANALYSIS_READY":
        raise OrchestrationPrerequisiteMissing("analysis is not ready for planning")
    if analysis.status not in {
        RepositoryAnalysisStatus.READY,
        RepositoryAnalysisStatus.PARTIAL,
    } or any(
        value is None
        for value in (
            analysis.index_artifact,
            analysis.context_artifact,
            analysis.index_digest,
            analysis.context_digest,
        )
    ):
        raise OrchestrationPrerequisiteMissing("canonical analysis artifacts are incomplete")
    transition_rule(AgentRunState.ANALYZING, AgentRunState.PLANNING)

    generation = run.orchestration_generation + 1
    job = RunJob(
        id=uuid.uuid4(),
        run_id=run.id,
        stage=AgentRunState.PLANNING,
        generation=generation,
        attempt=1,
        expected_version=run.version,
        request_id=request_id,
    )
    metadata = OrchestrationCheckpointMetadata(
        capability="planner",
        detail_code="CAPABILITY_PENDING",
    )
    checkpoint = OrchestrationCheckpoint(
        id=uuid.uuid4(),
        run_id=run.id,
        job_id=job.id,
        stage=AgentRunState.PLANNING,
        generation=generation,
        attempt=1,
        run_version=run.version,
        status=OrchestrationCheckpointStatus.PENDING,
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


async def prepare_implementation_job(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    request_id: str,
    event_payload_max_bytes: int,
) -> OrchestrationDispatch:
    """Persist the initial implementation identity before any worker/sandbox dispatch."""
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None:
        raise OrchestrationPrerequisiteMissing("run does not exist")
    state = AgentRunState(run.state)
    if state in TERMINAL_STATES or run.cancel_requested_at is not None:
        return OrchestrationDispatch(None)
    latest = await _latest_checkpoint(session, run_id, for_update=True)
    if latest is not None and latest.stage == AgentRunState.IMPLEMENTING:
        job = await session.scalar(
            select(RunJob).where(RunJob.id == latest.job_id).with_for_update()
        )
        if job is None:
            raise OrchestrationStateCorrupt("implementation checkpoint job is missing")
        if latest.status == OrchestrationCheckpointStatus.PENDING:
            return OrchestrationDispatch(_payload(job, latest))
        return OrchestrationDispatch(None)
    if (
        state is not AgentRunState.PLANNING
        or run.current_step != "PLAN_READY"
        or latest is None
        or latest.stage != AgentRunState.PLANNING
        or latest.status != OrchestrationCheckpointStatus.COMPLETED
    ):
        raise OrchestrationPrerequisiteMissing("a completed canonical plan is required")
    artifact = await session.scalar(
        select(PlanningArtifactRecord)
        .where(
            PlanningArtifactRecord.run_id == run.id,
            PlanningArtifactRecord.checkpoint_id == latest.id,
        )
        .with_for_update()
    )
    if artifact is None or run.issue_preparation_id is None:
        raise OrchestrationPrerequisiteMissing("canonical planning binding is incomplete")
    parsed_artifact = PlanningArtifact.model_validate(artifact.artifact_json)
    if (
        artifact.repository_id != run.repository_id
        or parsed_artifact.run_id != run.id
        or parsed_artifact.repository_id != run.repository_id
        or parsed_artifact.checkpoint_id != latest.id
        or parsed_artifact.base_sha != artifact.base_sha
        or parsed_artifact.artifact_digest != artifact.artifact_digest
        or canonical_digest(parsed_artifact.model_dump(mode="json", exclude={"artifact_digest"}))
        != artifact.artifact_digest
    ):
        raise OrchestrationStateCorrupt("planning artifact identity or digest is invalid")
    proposal_digest = canonical_digest(parsed_artifact.proposal)
    generation = run.orchestration_generation + 1
    job = RunJob(
        id=uuid.uuid4(),
        run_id=run.id,
        stage=AgentRunState.IMPLEMENTING,
        generation=generation,
        attempt=1,
        expected_version=run.version,
        request_id=request_id,
    )
    metadata = OrchestrationCheckpointMetadata(
        capability="implementation",
        detail_code="CAPABILITY_PENDING",
    )
    checkpoint = OrchestrationCheckpoint(
        id=uuid.uuid4(),
        run_id=run.id,
        job_id=job.id,
        stage=AgentRunState.IMPLEMENTING,
        generation=generation,
        attempt=1,
        run_version=run.version,
        status=OrchestrationCheckpointStatus.PENDING,
        work_completed=False,
        retryable=False,
        metadata_json=metadata.model_dump(mode="json"),
    )
    attempt_id = uuid.uuid4()
    attempt = ImplementationAttempt(
        id=attempt_id,
        run_id=run.id,
        repository_id=run.repository_id,
        preparation_id=run.issue_preparation_id,
        planning_artifact_id=artifact.id,
        checkpoint_id=checkpoint.id,
        sandbox_session_id=uuid.uuid5(attempt_id, "initial-implementation-sandbox"),
        generation=generation,
        attempt=1,
        run_version=run.version,
        base_sha=artifact.base_sha,
        proposal_digest=proposal_digest,
        source_archive_digest=None,
        status="PENDING",
    )
    session.add_all([job, checkpoint, attempt])
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.queued",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    return OrchestrationDispatch(_payload(job, checkpoint), created=True)


async def claim_orchestration_job(
    session: AsyncSession,
    payload: OrchestrationJobPayload,
    *,
    lease_seconds: int,
    event_payload_max_bytes: int,
) -> OrchestrationClaim:
    job, checkpoint, run = await _locked_binding(session, payload)
    if job.status in {RunJobStatus.COMPLETED, RunJobStatus.FAILED, RunJobStatus.CANCELLED}:
        return OrchestrationClaim(False, None, None, None)
    if checkpoint.status not in {
        OrchestrationCheckpointStatus.PENDING,
        OrchestrationCheckpointStatus.RUNNING,
    }:
        return OrchestrationClaim(False, None, None, None)
    now = datetime.now(UTC)
    if (
        job.status == RunJobStatus.RUNNING
        and job.lease_expires_at is not None
        and job.lease_expires_at > now
    ):
        return OrchestrationClaim(False, None, None, None)
    if run.cancel_requested_at is not None or AgentRunState(run.state) in TERMINAL_STATES:
        return OrchestrationClaim(False, None, None, None)
    if job.expected_version != payload.expected_run_version or run.version != job.expected_version:
        raise StaleOrchestrationWork("run version changed before job claim")

    current = AgentRunState(run.state)
    previous: AgentRunState = current
    if current is AgentRunState.ANALYZING:
        if (
            payload.stage is not AgentRunState.PLANNING
            or payload.generation != run.orchestration_generation + 1
        ):
            raise StaleOrchestrationWork("job cannot activate its requested stage")
        rule = transition_rule(current, payload.stage)
        if rule.owner is not TransitionOwner.SYSTEM:
            raise OrchestrationContractMismatch("worker cannot apply a user-owned transition")
        run.state = payload.stage
        run.version += 1
        run.orchestration_generation = payload.generation
        run.started_at = run.started_at or now
        job.expected_version = run.version
        checkpoint.run_version = run.version
        await _append_event_once(
            session,
            run,
            None,
            event_name="run.state_changed",
            payload=RunStateChangedPayload(
                previous_state=previous,
                current_state=payload.stage,
                version=run.version,
                logical_job_id=job.id,
                attempt=payload.attempt,
            ),
            max_bytes=event_payload_max_bytes,
        )
    elif current is AgentRunState.PLANNING and payload.stage is AgentRunState.IMPLEMENTING:
        if payload.generation != run.orchestration_generation + 1:
            raise StaleOrchestrationWork("job cannot activate its requested stage")
        rule = transition_rule(current, payload.stage)
        if rule.owner is not TransitionOwner.SYSTEM:
            raise OrchestrationContractMismatch("worker cannot apply a user-owned transition")
        run.state = payload.stage
        run.version += 1
        run.orchestration_generation = payload.generation
        job.expected_version = run.version
        checkpoint.run_version = run.version
        implementation_attempt = await session.scalar(
            select(ImplementationAttempt)
            .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
            .with_for_update()
        )
        if implementation_attempt is None:
            raise OrchestrationStateCorrupt("implementation attempt is missing")
        implementation_attempt.run_version = run.version
        await _append_event_once(
            session,
            run,
            None,
            event_name="run.state_changed",
            payload=RunStateChangedPayload(
                previous_state=previous,
                current_state=payload.stage,
                version=run.version,
                logical_job_id=job.id,
                attempt=payload.attempt,
            ),
            max_bytes=event_payload_max_bytes,
        )
    elif (
        payload.stage
        in {AgentRunState.VERIFYING, AgentRunState.REPAIRING, AgentRunState.PREPARING_REVIEW}
        and payload.generation == run.orchestration_generation + 1
    ):
        if current is not payload.stage:
            transition_rule(current, payload.stage)
            run.state = payload.stage
        run.version += 1
        run.orchestration_generation = payload.generation
        job.expected_version = run.version
        checkpoint.run_version = run.version
        await _append_event_once(
            session,
            run,
            None,
            event_name="run.state_changed",
            payload=RunStateChangedPayload(
                previous_state=previous,
                current_state=payload.stage,
                version=run.version,
                logical_job_id=job.id,
                attempt=payload.attempt,
            ),
            max_bytes=event_payload_max_bytes,
        )
    elif current is not payload.stage or payload.generation != run.orchestration_generation:
        raise StaleOrchestrationWork("run no longer accepts this stage generation")

    lease_owner = uuid.uuid4()
    job.status = RunJobStatus.RUNNING
    job.delivery_count += 1
    job.lease_owner = lease_owner
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.last_error_code = None
    checkpoint.status = OrchestrationCheckpointStatus.RUNNING
    checkpoint.run_version = run.version
    checkpoint.started_at = checkpoint.started_at or now
    checkpoint.completed_at = None
    checkpoint.retryable = False
    checkpoint.error_code = None
    run.current_step = payload.stage.value
    run.current_attempt = payload.attempt
    metadata = OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json)
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.started",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    return OrchestrationClaim(
        True,
        lease_owner,
        StageExecutionContext(
            run_id=run.id,
            checkpoint_id=checkpoint.id,
            stage=payload.stage,
            generation=payload.generation,
            attempt=payload.attempt,
            run_version=run.version,
            execution_id=lease_owner,
        ),
        metadata.capability,
    )


async def wait_for_capability(
    session: AsyncSession,
    payload: OrchestrationJobPayload,
    lease_owner: uuid.UUID,
    active_run_version: int,
    *,
    event_payload_max_bytes: int,
) -> None:
    job, checkpoint, run = await _locked_owned_work(
        session, payload, lease_owner, active_run_version
    )
    now = datetime.now(UTC)
    capability = OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json).capability
    metadata = OrchestrationCheckpointMetadata(
        capability=capability,
        detail_code="CAPABILITY_NOT_IMPLEMENTED",
    )
    checkpoint.status = OrchestrationCheckpointStatus.WAITING_CAPABILITY
    checkpoint.work_completed = False
    checkpoint.retryable = False
    checkpoint.error_code = None
    checkpoint.metadata_json = metadata.model_dump(mode="json")
    checkpoint.completed_at = now
    job.status = RunJobStatus.COMPLETED
    job.completed_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    run.current_step = f"{capability.upper()}_CAPABILITY_PENDING"
    run.state_reason_code = f"{capability.upper()}_NOT_IMPLEMENTED"
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.checkpointed",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )


async def complete_orchestration_stage(
    session: AsyncSession,
    payload: OrchestrationJobPayload,
    lease_owner: uuid.UUID,
    active_run_version: int,
    result: StageExecutionResult,
    *,
    event_payload_max_bytes: int,
) -> None:
    job, checkpoint, run = await _locked_owned_work(
        session, payload, lease_owner, active_run_version
    )
    current = AgentRunState(run.state)
    if result.next_state is not None:
        rule = transition_rule(current, result.next_state)
        if rule.owner is not TransitionOwner.SYSTEM:
            raise OrchestrationContractMismatch("worker cannot apply a user-owned transition")
    elif (
        current not in {AgentRunState.PLANNING, AgentRunState.IMPLEMENTING}
        or result.completion_action is None
    ):
        raise OrchestrationContractMismatch("checkpoint-only completion is not valid here")
    now = datetime.now(UTC)
    metadata = OrchestrationCheckpointMetadata(
        capability=OrchestrationCheckpointMetadata.model_validate(
            checkpoint.metadata_json
        ).capability,
        detail_code=result.detail_code,
    )
    if result.completion_action is not None:
        await result.completion_action.apply(session, run, checkpoint)
    checkpoint.status = OrchestrationCheckpointStatus.COMPLETED
    checkpoint.work_completed = True
    checkpoint.retryable = False
    checkpoint.error_code = None
    checkpoint.completed_at = now
    checkpoint.metadata_json = metadata.model_dump(mode="json")
    job.status = RunJobStatus.COMPLETED
    job.completed_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    previous = current
    if result.next_state is not None:
        run.state = result.next_state
    run.version += 1
    if result.next_state is None:
        run.current_step = (
            "PLAN_READY" if current is AgentRunState.PLANNING else "IMPLEMENTATION_EXECUTED"
        )
    else:
        run.current_step = result.next_state.value
    run.state_reason_code = None
    run.failure_category = None
    run.failure_summary = None
    if result.next_state is AgentRunState.FAILED:
        run.state_reason_code = result.detail_code
        run.failure_category = "VERIFICATION"
        run.failure_summary = "Verification or repair stopped within the bounded safety policy."
    checkpoint.run_version = run.version
    if result.next_state in TERMINAL_STATES:
        run.completed_at = now
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.checkpointed",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    if result.next_state is not None:
        await _append_event_once(
            session,
            run,
            job,
            event_name="run.state_changed",
            payload=RunStateChangedPayload(
                previous_state=previous,
                current_state=result.next_state,
                version=run.version,
                logical_job_id=job.id,
                attempt=payload.attempt,
            ),
            max_bytes=event_payload_max_bytes,
        )
        if current in {AgentRunState.VERIFYING, AgentRunState.REPAIRING}:
            await _append_event_once(
                session,
                run,
                job,
                event_name=(
                    "repair.applied"
                    if current is AgentRunState.REPAIRING
                    and result.next_state is AgentRunState.VERIFYING
                    else "verification.passed"
                    if result.next_state is AgentRunState.PREPARING_REVIEW
                    else "verification.failed"
                ),
                payload=_event_payload(checkpoint, metadata),
                max_bytes=event_payload_max_bytes,
            )
    else:
        await _append_event_once(
            session,
            run,
            job,
            event_name=(
                "plan.ready" if current is AgentRunState.PLANNING else "implementation.executed"
            ),
            payload=_event_payload(checkpoint, metadata),
            max_bytes=event_payload_max_bytes,
        )


async def fail_orchestration_stage(
    session: AsyncSession,
    payload: OrchestrationJobPayload,
    lease_owner: uuid.UUID,
    active_run_version: int,
    failure: StageExecutionFailure,
    *,
    retry_policy: RetryPolicy,
    request_id: str,
    event_payload_max_bytes: int,
) -> OrchestrationFailureResult:
    job, checkpoint, run = await _locked_owned_work(
        session, payload, lease_owner, active_run_version
    )
    now = datetime.now(UTC)
    capability = OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json).capability
    metadata = OrchestrationCheckpointMetadata(
        capability=capability,
        detail_code=failure.code,
    )
    decision = retry_policy.decide(attempt=payload.attempt, retryable=failure.retryable)
    checkpoint.work_completed = False
    checkpoint.retryable = decision is RetryDecision.RETRY
    checkpoint.error_code = failure.code
    checkpoint.metadata_json = metadata.model_dump(mode="json")
    checkpoint.completed_at = now
    job.status = RunJobStatus.FAILED
    job.completed_at = now
    job.last_error_code = failure.code
    job.lease_owner = None
    job.lease_expires_at = None

    if decision is RetryDecision.RETRY:
        checkpoint.status = OrchestrationCheckpointStatus.RETRYABLE_FAILED
        run.version += 1
        run.current_attempt = payload.attempt + 1
        run.current_step = f"{payload.stage.value}_RETRY_QUEUED"
        run.state_reason_code = failure.code
        retry_job = RunJob(
            id=uuid.uuid4(),
            run_id=run.id,
            stage=payload.stage,
            generation=payload.generation,
            attempt=payload.attempt + 1,
            expected_version=run.version,
            request_id=request_id,
        )
        retry_metadata = OrchestrationCheckpointMetadata(
            capability=capability,
            detail_code="RETRY_SCHEDULED",
        )
        retry_checkpoint = OrchestrationCheckpoint(
            id=uuid.uuid4(),
            run_id=run.id,
            job_id=retry_job.id,
            stage=payload.stage,
            generation=payload.generation,
            attempt=payload.attempt + 1,
            run_version=run.version,
            status=OrchestrationCheckpointStatus.PENDING,
            work_completed=False,
            retryable=False,
            metadata_json=retry_metadata.model_dump(mode="json"),
        )
        session.add_all([retry_job, retry_checkpoint])
        if payload.stage in {AgentRunState.VERIFYING, AgentRunState.REPAIRING}:
            from app.verification.state import clone_retry

            await clone_retry(session, checkpoint, retry_checkpoint)
        if payload.stage is AgentRunState.IMPLEMENTING:
            prior_attempt = await session.scalar(
                select(ImplementationAttempt)
                .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
                .with_for_update()
            )
            if prior_attempt is None:
                raise OrchestrationStateCorrupt("implementation retry binding is missing")
            prior_attempt.status = "FAILED"
            prior_attempt.error_code = failure.code
            prior_attempt.completed_at = now
            retry_attempt_id = uuid.uuid4()
            session.add(
                ImplementationAttempt(
                    id=retry_attempt_id,
                    run_id=prior_attempt.run_id,
                    repository_id=prior_attempt.repository_id,
                    preparation_id=prior_attempt.preparation_id,
                    planning_artifact_id=prior_attempt.planning_artifact_id,
                    checkpoint_id=retry_checkpoint.id,
                    sandbox_session_id=uuid.uuid5(
                        retry_attempt_id, "initial-implementation-sandbox"
                    ),
                    generation=retry_checkpoint.generation,
                    attempt=retry_checkpoint.attempt,
                    run_version=run.version,
                    base_sha=prior_attempt.base_sha,
                    proposal_digest=prior_attempt.proposal_digest,
                    source_archive_digest=None,
                    status="PENDING",
                )
            )
        await _append_event_once(
            session,
            run,
            job,
            event_name="orchestration.checkpointed",
            payload=_event_payload(checkpoint, metadata),
            max_bytes=event_payload_max_bytes,
        )
        await _append_event_once(
            session,
            run,
            retry_job,
            event_name="orchestration.retry_scheduled",
            payload=_event_payload(retry_checkpoint, retry_metadata),
            max_bytes=event_payload_max_bytes,
        )
        return OrchestrationFailureResult(_payload(retry_job, retry_checkpoint), False)

    checkpoint.status = OrchestrationCheckpointStatus.FAILED
    if payload.stage in {AgentRunState.VERIFYING, AgentRunState.REPAIRING}:
        verification = await session.scalar(
            select(VerificationAttempt).where(VerificationAttempt.checkpoint_id == checkpoint.id)
        )
        if verification is not None:
            verification.status = "FAILED"
            verification.result = "BLOCKED"
            verification.stop_code = failure.code
            verification.completed_at = now
    if payload.stage is AgentRunState.IMPLEMENTING:
        failed_attempt = await session.scalar(
            select(ImplementationAttempt)
            .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
            .with_for_update()
        )
        if failed_attempt is not None:
            failed_attempt.status = "FAILED"
            failed_attempt.error_code = failure.code
            failed_attempt.completed_at = now
    previous = AgentRunState(run.state)
    rule = transition_rule(previous, AgentRunState.FAILED)
    if rule.owner is not TransitionOwner.SYSTEM:
        raise OrchestrationContractMismatch("worker cannot terminate this stage")
    run.state = AgentRunState.FAILED
    run.version += 1
    run.current_step = f"{payload.stage.value}_FAILED"
    run.state_reason_code = failure.code
    run.failure_category = "AGENT_ORCHESTRATION"
    run.failure_summary = "The agent stage failed safely within its bounded attempt policy."
    run.completed_at = now
    checkpoint.run_version = run.version
    await _append_event_once(
        session,
        run,
        job,
        event_name="orchestration.failed",
        payload=_event_payload(checkpoint, metadata),
        max_bytes=event_payload_max_bytes,
    )
    await _append_event_once(
        session,
        run,
        job,
        event_name="run.state_changed",
        payload=RunStateChangedPayload(
            previous_state=previous,
            current_state=AgentRunState.FAILED,
            reason_code=failure.code,
            version=run.version,
            logical_job_id=job.id,
            attempt=payload.attempt,
        ),
        max_bytes=event_payload_max_bytes,
    )
    return OrchestrationFailureResult(None, True)


async def cancel_orchestration(
    session: AsyncSession,
    run: AgentRun,
    *,
    user_id: uuid.UUID,
    event_payload_max_bytes: int,
) -> bool:
    state = AgentRunState(run.state)
    if state is AgentRunState.CANCELLED:
        return False
    if state is AgentRunState.PR_CREATING:
        from app.models.pull_request import PullRequestRecord

        publication = await session.scalar(
            select(PullRequestRecord).where(PullRequestRecord.run_id == run.id)
        )
        if (
            publication is None
            or publication.status.endswith("_ATTEMPTING")
            or publication.status == "PR_CREATED"
        ):
            raise OrchestrationContractMismatch(
                "publication requires reconciliation before cancellation"
            )
    if not is_cancellable(state):
        raise OrchestrationContractMismatch("run is not cancellable")
    rule = transition_rule(state, AgentRunState.CANCELLED)
    if rule.owner is not TransitionOwner.USER:
        raise OrchestrationContractMismatch("cancellation is not user-owned")
    checkpoint = await _latest_checkpoint(session, run.id, for_update=True)
    job = None
    if checkpoint is not None:
        job = await session.scalar(
            select(RunJob).where(RunJob.id == checkpoint.job_id).with_for_update()
        )
        if job is None:
            raise OrchestrationStateCorrupt("checkpoint job is missing")
    now = datetime.now(UTC)
    previous = state
    run.state = AgentRunState.CANCELLED
    run.version += 1
    run.orchestration_generation += 1
    run.current_step = "ORCHESTRATION_CANCELLED"
    run.state_reason_code = "USER_CANCELLED"
    run.cancel_requested_at = now
    run.cancel_requested_by_user_id = user_id
    run.completed_at = now
    if checkpoint is not None and job is not None:
        metadata = OrchestrationCheckpointMetadata(
            capability=OrchestrationCheckpointMetadata.model_validate(
                checkpoint.metadata_json
            ).capability,
            detail_code="USER_CANCELLED",
        )
        checkpoint.status = OrchestrationCheckpointStatus.CANCELLED
        checkpoint.work_completed = False
        checkpoint.retryable = False
        checkpoint.error_code = "USER_CANCELLED"
        checkpoint.metadata_json = metadata.model_dump(mode="json")
        checkpoint.run_version = run.version
        checkpoint.completed_at = now
        if checkpoint.stage in {AgentRunState.VERIFYING, AgentRunState.REPAIRING}:
            verification = await session.scalar(
                select(VerificationAttempt).where(
                    VerificationAttempt.checkpoint_id == checkpoint.id
                )
            )
            if verification is not None and verification.status in {"PENDING", "RUNNING"}:
                verification.status = "CANCELLED"
                verification.result = "CANCELLED"
                verification.stop_code = "USER_CANCELLED"
                verification.completed_at = now
        if job.status in {RunJobStatus.PENDING, RunJobStatus.RUNNING}:
            job.status = RunJobStatus.CANCELLED
            job.completed_at = now
            job.lease_owner = None
            job.lease_expires_at = None
        if checkpoint.stage == AgentRunState.IMPLEMENTING:
            implementation_attempt = await session.scalar(
                select(ImplementationAttempt)
                .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
                .with_for_update()
            )
            if implementation_attempt is not None and implementation_attempt.status in {
                "PENDING",
                "RUNNING",
                "APPLIED",
            }:
                implementation_attempt.status = "CANCELLED"
                implementation_attempt.error_code = "USER_CANCELLED"
                implementation_attempt.completed_at = now
        await _append_event_once(
            session,
            run,
            job,
            event_name="orchestration.cancelled",
            payload=_event_payload(checkpoint, metadata),
            max_bytes=event_payload_max_bytes,
        )
        logical_job_id = job.id
        attempt = checkpoint.attempt
    else:
        last_job = await session.scalar(
            select(RunJob)
            .where(RunJob.run_id == run.id)
            .order_by(RunJob.created_at.desc())
            .limit(1)
        )
        if last_job is None:
            raise OrchestrationStateCorrupt("run has no durable logical job")
        logical_job_id = last_job.id
        attempt = last_job.attempt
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
            logical_job_id=logical_job_id,
            attempt=attempt,
        ),
        max_bytes=event_payload_max_bytes,
    )
    return True


async def recover_orchestration(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    expected_run_version: int,
    request_id: str,
    event_payload_max_bytes: int,
) -> OrchestrationDispatch:
    run = await session.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None:
        raise OrchestrationPrerequisiteMissing("run does not exist")
    if run.version != expected_run_version:
        raise StaleOrchestrationWork("run version is stale")
    state = AgentRunState(run.state)
    if state in TERMINAL_STATES or run.cancel_requested_at is not None:
        return OrchestrationDispatch(None)
    if state is AgentRunState.ANALYZING:
        return await prepare_planning_job(
            session,
            run_id,
            request_id=request_id,
            event_payload_max_bytes=event_payload_max_bytes,
        )
    if state is AgentRunState.PLANNING and run.current_step == "PLAN_READY":
        return await prepare_implementation_job(
            session,
            run_id,
            request_id=request_id,
            event_payload_max_bytes=event_payload_max_bytes,
        )
    if state is AgentRunState.PREPARING_REVIEW:
        latest = await _latest_checkpoint(session, run_id)
        if latest is not None and latest.stage != "PREPARING_REVIEW":
            from app.review.state import prepare_review_job

            return await prepare_review_job(
                session,
                run_id,
                request_id=request_id,
                event_payload_max_bytes=event_payload_max_bytes,
            )
    if state in {AgentRunState.IMPLEMENTING, AgentRunState.VERIFYING, AgentRunState.REPAIRING}:
        latest = await _latest_checkpoint(session, run_id)
        if latest is not None and latest.status == OrchestrationCheckpointStatus.COMPLETED:
            from app.verification.state import prepare_verification_job

            return await prepare_verification_job(
                session,
                run_id,
                request_id=request_id,
                event_payload_max_bytes=event_payload_max_bytes,
            )
    checkpoint = await _latest_checkpoint(session, run_id, for_update=True)
    if checkpoint is None:
        raise OrchestrationStateCorrupt("active orchestrated run has no checkpoint")
    job = await session.scalar(
        select(RunJob).where(RunJob.id == checkpoint.job_id).with_for_update()
    )
    if job is None:
        raise OrchestrationStateCorrupt("checkpoint job is missing")
    if checkpoint.status == OrchestrationCheckpointStatus.PENDING:
        return OrchestrationDispatch(_payload(job, checkpoint))
    if checkpoint.status == OrchestrationCheckpointStatus.WAITING_CAPABILITY:
        if job.status != RunJobStatus.COMPLETED:
            raise OrchestrationStateCorrupt("waiting capability job is not completed")
        run.version += 1
        job.status = RunJobStatus.PENDING
        job.expected_version = run.version
        job.completed_at = None
        job.lease_owner = None
        job.lease_expires_at = None
        job.last_error_code = None
        checkpoint.status = OrchestrationCheckpointStatus.PENDING
        checkpoint.run_version = run.version
        checkpoint.work_completed = False
        checkpoint.retryable = False
        checkpoint.error_code = None
        checkpoint.completed_at = None
        if checkpoint.stage == AgentRunState.IMPLEMENTING:
            implementation_attempt = await session.scalar(
                select(ImplementationAttempt)
                .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
                .with_for_update()
            )
            if implementation_attempt is None:
                raise OrchestrationStateCorrupt("implementation recovery binding is missing")
            if (
                implementation_attempt.run_id != run.id
                or implementation_attempt.generation != checkpoint.generation
                or implementation_attempt.attempt != checkpoint.attempt
            ):
                raise OrchestrationStateCorrupt("implementation recovery binding is invalid")
            implementation_attempt.run_version = run.version
        checkpoint.metadata_json = OrchestrationCheckpointMetadata(
            capability=OrchestrationCheckpointMetadata.model_validate(
                checkpoint.metadata_json
            ).capability,
            detail_code="CAPABILITY_RECOVERED",
        ).model_dump(mode="json")
        await _append_event_once(
            session,
            run,
            job,
            event_name="orchestration.recovered",
            payload=_event_payload(
                checkpoint,
                OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json),
            ),
            max_bytes=event_payload_max_bytes,
        )
        return OrchestrationDispatch(_payload(job, checkpoint))
    if checkpoint.status == OrchestrationCheckpointStatus.RUNNING:
        now = datetime.now(UTC)
        if job.lease_expires_at is not None and job.lease_expires_at > now:
            return OrchestrationDispatch(None)
        run.version += 1
        job.status = RunJobStatus.PENDING
        job.expected_version = run.version
        job.lease_owner = None
        job.lease_expires_at = None
        checkpoint.status = OrchestrationCheckpointStatus.PENDING
        checkpoint.run_version = run.version
        if checkpoint.stage == AgentRunState.IMPLEMENTING:
            implementation_attempt = await session.scalar(
                select(ImplementationAttempt)
                .where(ImplementationAttempt.checkpoint_id == checkpoint.id)
                .with_for_update()
            )
            if implementation_attempt is None:
                raise OrchestrationStateCorrupt("implementation recovery binding is missing")
            implementation_attempt.run_version = run.version
        checkpoint.metadata_json = OrchestrationCheckpointMetadata(
            capability=OrchestrationCheckpointMetadata.model_validate(
                checkpoint.metadata_json
            ).capability,
            detail_code="LEASE_RECOVERED",
        ).model_dump(mode="json")
        await _append_event_once(
            session,
            run,
            job,
            event_name="orchestration.recovered",
            payload=_event_payload(
                checkpoint,
                OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json),
            ),
            max_bytes=event_payload_max_bytes,
        )
        return OrchestrationDispatch(_payload(job, checkpoint))
    return OrchestrationDispatch(None)


async def latest_checkpoint_view(
    session: AsyncSession, run_id: uuid.UUID
) -> OrchestrationCheckpointView | None:
    checkpoint = await _latest_checkpoint(session, run_id)
    if checkpoint is None:
        return None
    return OrchestrationCheckpointView(
        checkpoint_id=checkpoint.id,
        stage=AgentRunState(checkpoint.stage),
        generation=checkpoint.generation,
        attempt=checkpoint.attempt,
        run_version=checkpoint.run_version,
        status=OrchestrationCheckpointStatus(checkpoint.status),
        work_completed=checkpoint.work_completed,
        retryable=checkpoint.retryable,
        error_code=checkpoint.error_code,
        metadata=OrchestrationCheckpointMetadata.model_validate(checkpoint.metadata_json),
        created_at=checkpoint.created_at,
        updated_at=checkpoint.updated_at,
        started_at=checkpoint.started_at,
        completed_at=checkpoint.completed_at,
    )


async def _locked_binding(
    session: AsyncSession, payload: OrchestrationJobPayload
) -> tuple[RunJob, OrchestrationCheckpoint, AgentRun]:
    job = await session.scalar(select(RunJob).where(RunJob.id == payload.job_id).with_for_update())
    checkpoint = await session.scalar(
        select(OrchestrationCheckpoint)
        .where(OrchestrationCheckpoint.id == payload.checkpoint_id)
        .with_for_update()
    )
    run = await session.scalar(
        select(AgentRun).where(AgentRun.id == payload.run_id).with_for_update()
    )
    if job is None or checkpoint is None or run is None:
        raise OrchestrationContractMismatch("orchestration binding does not exist")
    if (
        job.run_id != run.id
        or checkpoint.run_id != run.id
        or checkpoint.job_id != job.id
        or job.stage != payload.stage.value
        or checkpoint.stage != payload.stage.value
        or job.generation != payload.generation
        or checkpoint.generation != payload.generation
        or job.attempt != payload.attempt
        or checkpoint.attempt != payload.attempt
        or job.request_id != payload.request_id
    ):
        raise OrchestrationContractMismatch("queue payload does not match durable orchestration")
    return job, checkpoint, run


async def _locked_owned_work(
    session: AsyncSession,
    payload: OrchestrationJobPayload,
    lease_owner: uuid.UUID,
    active_run_version: int,
) -> tuple[RunJob, OrchestrationCheckpoint, AgentRun]:
    job, checkpoint, run = await _locked_binding(session, payload)
    if (
        job.status != RunJobStatus.RUNNING
        or job.lease_owner != lease_owner
        or checkpoint.status != OrchestrationCheckpointStatus.RUNNING
        or run.version != active_run_version
        or checkpoint.run_version != active_run_version
        or run.state != payload.stage.value
        or run.orchestration_generation != payload.generation
        or run.cancel_requested_at is not None
    ):
        raise StaleOrchestrationWork("stale orchestration result rejected")
    return job, checkpoint, run


async def _latest_checkpoint(
    session: AsyncSession,
    run_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> OrchestrationCheckpoint | None:
    statement = (
        select(OrchestrationCheckpoint)
        .where(OrchestrationCheckpoint.run_id == run_id)
        .order_by(
            OrchestrationCheckpoint.generation.desc(),
            OrchestrationCheckpoint.attempt.desc(),
        )
        .limit(1)
    )
    if for_update:
        statement = statement.with_for_update()
    return cast(OrchestrationCheckpoint | None, await session.scalar(statement))


def _payload(job: RunJob, checkpoint: OrchestrationCheckpoint) -> OrchestrationJobPayload:
    return OrchestrationJobPayload(
        job_id=job.id,
        checkpoint_id=checkpoint.id,
        run_id=job.run_id,
        stage=AgentRunState(job.stage),
        generation=job.generation,
        attempt=job.attempt,
        expected_run_version=job.expected_version,
        request_id=job.request_id,
    )


def _event_payload(
    checkpoint: OrchestrationCheckpoint,
    metadata: OrchestrationCheckpointMetadata,
) -> OrchestrationEventPayload:
    return OrchestrationEventPayload(
        stage=AgentRunState(checkpoint.stage),
        status=OrchestrationCheckpointStatus(checkpoint.status).value,
        generation=checkpoint.generation,
        attempt=checkpoint.attempt,
        run_version=checkpoint.run_version,
        work_completed=checkpoint.work_completed,
        retryable=checkpoint.retryable,
        error_code=checkpoint.error_code,
        capability=metadata.capability,
        detail_code=metadata.detail_code,
    )


async def _append_event_once(
    session: AsyncSession,
    run: AgentRun,
    job: RunJob | None,
    *,
    event_name: str,
    payload: OrchestrationEventPayload | RunStateChangedPayload,
    max_bytes: int,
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
    now = datetime.now(UTC)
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
