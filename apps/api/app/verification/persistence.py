from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.implementation.contracts import DiscoveryResult
from app.implementation.persistence import DatabaseExecutionSink, StaleImplementationWork
from app.models import (
    AgentRun,
    ExecutionCommand,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    RunJob,
    VerificationAttempt,
)
from app.verification.contracts import RepairArtifact, full_suite


async def locked_verification(
    session: AsyncSession, sink: DatabaseExecutionSink
) -> tuple[ImplementationAttempt, AgentRun, OrchestrationCheckpoint, RunJob]:
    run = await session.scalar(select(AgentRun).where(AgentRun.id == sink.run_id).with_for_update())
    row = await session.scalar(
        select(VerificationAttempt)
        .where(VerificationAttempt.id == sink.verification_id)
        .with_for_update()
    )
    checkpoint = await session.get(OrchestrationCheckpoint, sink.checkpoint_id)
    job = None if checkpoint is None else await session.get(RunJob, checkpoint.job_id)
    impl = (
        None
        if row is None
        else await session.get(ImplementationAttempt, row.implementation_attempt_id)
    )
    if (
        run is None
        or row is None
        or checkpoint is None
        or job is None
        or impl is None
        or row.run_id != run.id
        or impl.run_id != run.id
        or impl.repository_id != run.repository_id
        or impl.preparation_id != run.issue_preparation_id
        or impl.status != "COMPLETED"
        or row.checkpoint_id != checkpoint.id
        or row.generation != run.orchestration_generation
        or checkpoint.generation != row.generation
        or checkpoint.attempt != row.attempt
        or checkpoint.run_id != run.id
        or job.run_id != run.id
        or job.stage != row.stage
        or run.state != row.stage
        or row.stage not in {"VERIFYING", "REPAIRING"}
        or run.version != sink.run_version
        or checkpoint.run_version != sink.run_version
        or run.cancel_requested_at is not None
        or job.status != "RUNNING"
        or checkpoint.status != "RUNNING"
        or job.lease_owner != sink.execution_id
        or (row.execution_id is not None and row.execution_id != sink.execution_id)
        or row.status not in {"PENDING", "RUNNING"}
    ):
        raise StaleImplementationWork("verification ownership is stale")
    return impl, run, checkpoint, job


class VerificationSink(DatabaseExecutionSink):
    async def fence(self) -> None:
        async with self.database.session() as session:
            await self._locked(session)

    async def update(self, **values: Any) -> None:
        allowed = {
            "execution_id",
            "sandbox_session_id",
            "status",
            "workspace_before",
            "workspace_after",
            "discovery_json",
            "target_status",
            "result_json",
            "repair_artifact",
            "telemetry_json",
        }
        if not set(values).issubset(allowed):
            raise ValueError("invalid verification mutation")
        async with self.database.session() as session:
            await self._locked(session)
            row = await session.get(VerificationAttempt, self.verification_id)
            assert row is not None
            for name, value in values.items():
                existing = getattr(row, name)
                if (
                    name
                    in {
                        "repair_artifact",
                        "workspace_before",
                        "workspace_after",
                        "execution_id",
                        "sandbox_session_id",
                    }
                    and existing is not None
                    and existing != value
                ):
                    raise StaleImplementationWork("verification artifact cannot be rebound")
                setattr(row, name, value)
            await session.commit()


@dataclass(frozen=True)
class CompleteVerification:
    attempt_id: uuid.UUID
    result: str
    stop_code: str | None = None
    fingerprint: str | None = None

    async def apply(
        self, session: AsyncSession, run: AgentRun, checkpoint: OrchestrationCheckpoint
    ) -> None:
        row = await session.scalar(
            select(VerificationAttempt)
            .where(VerificationAttempt.id == self.attempt_id)
            .with_for_update()
        )
        if (
            row is None
            or row.checkpoint_id != checkpoint.id
            or row.run_id != run.id
            or row.status != "RUNNING"
        ):
            raise StaleImplementationWork("verification completion binding changed")
        if self.result == "PASS" and row.workspace_after is None:
            raise StaleImplementationWork("verification completion has no workspace evidence")
        if self.result == "PASS" and row.stage == "VERIFYING":
            discovery = DiscoveryResult.model_validate(row.discovery_json)
            required = full_suite(discovery)
            commands = list(
                (
                    await session.scalars(
                        select(ExecutionCommand)
                        .where(ExecutionCommand.verification_attempt_id == row.id)
                        .order_by(ExecutionCommand.sequence)
                    )
                ).all()
            )
            full = [command for command in commands if command.verification_scope == "FULL"]
            if (
                not required
                or row.workspace_before != row.workspace_after
                or len(full) != len(required)
                or any(
                    command.status != "COMPLETED"
                    or command.exit_code != 0
                    or command.timed_out
                    or command.output_truncated
                    or command.failure_code
                    for command in commands
                )
                or any(
                    command.kind != expected.kind.value
                    or command.argv_json != list(expected.argv)
                    or command.cwd != expected.cwd
                    for command, expected in zip(full, required, strict=True)
                )
            ):
                raise StaleImplementationWork("full verification evidence is incomplete")
        if self.result == "PASS" and row.stage == "REPAIRING":
            repair = RepairArtifact.model_validate(row.repair_artifact)
            if (
                repair.repair_attempt_id != row.id
                or repair.run_id != row.run_id
                or repair.implementation_attempt_id != row.implementation_attempt_id
                or repair.repair_number != row.repair_number
                or repair.workspace_before != row.workspace_before
            ):
                raise StaleImplementationWork("repair completion lineage changed")
        row.result = self.result
        row.stop_code = self.stop_code
        row.fingerprint = self.fingerprint
        row.status = "COMPLETED"
        row.completed_at = datetime.now(UTC)
