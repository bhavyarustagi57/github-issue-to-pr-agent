import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.run_lifecycle import AgentRunState, IllegalRunTransition, transition_rule
from app.events.contracts import RunStateChangedPayload, validate_event_payload
from app.models import AgentRun, EventOutbox, RunEvent, RunJob, RunJobStatus
from app.queueing.contracts import SyntheticRunJobPayload


class RunNotFound(LookupError):
    pass


class JobContractMismatch(ValueError):
    pass


class StaleRunVersion(RuntimeError):
    pass


@dataclass(frozen=True)
class TransitionResult:
    event_id: uuid.UUID | None
    version: int
    applied: bool


async def apply_synthetic_transition(
    session: AsyncSession,
    payload: SyntheticRunJobPayload,
    *,
    event_payload_max_bytes: int,
) -> TransitionResult:
    job = await session.get(RunJob, payload.job_id)
    if job is None:
        raise JobContractMismatch("logical job does not exist")
    if (
        job.run_id != payload.run_id
        or job.stage != payload.stage.value
        or job.attempt != payload.attempt
        or job.expected_version != payload.expected_version
        or job.request_id != payload.request_id
    ):
        raise JobContractMismatch("queue payload does not match durable logical job")

    if job.status == RunJobStatus.COMPLETED:
        event_id = await session.scalar(
            select(RunEvent.id).where(
                RunEvent.logical_job_id == job.id,
                RunEvent.event_name == "run.state_changed",
            )
        )
        run_version = await session.scalar(
            select(AgentRun.version).where(AgentRun.id == payload.run_id)
        )
        if run_version is None:
            raise RunNotFound("run does not exist")
        return TransitionResult(event_id=event_id, version=run_version, applied=False)

    run_row = (
        await session.execute(
            select(AgentRun.state, AgentRun.version).where(AgentRun.id == payload.run_id)
        )
    ).one_or_none()
    if run_row is None:
        raise RunNotFound("run does not exist")

    current_state = AgentRunState(run_row.state)
    if run_row.version != payload.expected_version:
        raise StaleRunVersion("expected run version is stale")
    transition_rule(current_state, payload.stage)

    now = datetime.now(UTC)
    mutation = await session.execute(
        update(AgentRun)
        .where(
            AgentRun.id == payload.run_id,
            AgentRun.version == payload.expected_version,
            AgentRun.state == current_state.value,
        )
        .values(
            state=payload.stage.value,
            version=AgentRun.version + 1,
            event_sequence=AgentRun.event_sequence + 1,
            current_step=payload.stage.value,
            current_attempt=payload.attempt,
            started_at=now,
            updated_at=now,
        )
        .returning(AgentRun.version, AgentRun.event_sequence)
    )
    changed = mutation.one_or_none()
    if changed is None:
        raise StaleRunVersion("compare-and-set rejected a concurrent transition")

    event_id = uuid.uuid4()
    event_payload = validate_event_payload(
        "run.state_changed",
        RunStateChangedPayload(
            previous_state=current_state,
            current_state=payload.stage,
            version=changed.version,
            logical_job_id=job.id,
            attempt=payload.attempt,
        ),
        max_bytes=event_payload_max_bytes,
    )
    session.add_all(
        [
            RunEvent(
                id=event_id,
                run_id=payload.run_id,
                logical_job_id=job.id,
                sequence=changed.event_sequence,
                event_name="run.state_changed",
                stage=payload.stage.value,
                payload=event_payload,
                occurred_at=now,
            ),
            EventOutbox(event_id=event_id, available_at=now),
        ]
    )
    job.status = RunJobStatus.COMPLETED
    job.delivery_count += 1
    job.completed_at = now
    job.last_error_code = None
    return TransitionResult(event_id=event_id, version=changed.version, applied=True)


__all__ = [
    "IllegalRunTransition",
    "JobContractMismatch",
    "RunNotFound",
    "StaleRunVersion",
    "TransitionResult",
    "apply_synthetic_transition",
]
