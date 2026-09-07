from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import (
    ExecutionCommandEventPayload,
    ExecutionOutputEventPayload,
    validate_event_payload,
)
from app.events.publisher import EventPublicationUnavailable, OutboxPublisher
from app.implementation.contracts import DiscoveredCommand, DiscoveryResult
from app.implementation.redaction import safe_output
from app.models import (
    AgentRun,
    EventOutbox,
    ExecutionCommand,
    ExecutionOutputChunk,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    OrchestrationCheckpointStatus,
    RunEvent,
    RunJob,
    RunJobStatus,
    VerificationAttempt,
)


class StaleImplementationWork(RuntimeError):
    pass


class DatabaseExecutionSink:
    """Persists bounded real command/output evidence behind the active lease fence."""

    def __init__(
        self,
        database: Database,
        *,
        run_id: uuid.UUID,
        checkpoint_id: uuid.UUID,
        execution_id: uuid.UUID,
        run_version: int,
        event_payload_max_bytes: int,
        publisher: OutboxPublisher | None = None,
        verification_id: uuid.UUID | None = None,
    ) -> None:
        self.database = database
        self.run_id = run_id
        self.checkpoint_id = checkpoint_id
        self.execution_id = execution_id
        self.run_version = run_version
        self.event_payload_max_bytes = event_payload_max_bytes
        self.publisher = publisher
        self.verification_id = verification_id

    async def bind_source(self, *, source_archive_digest: str) -> uuid.UUID:
        async with self.database.session() as session:
            attempt, _, _, _ = await self._locked(session)
            if attempt.status == "PENDING":
                attempt.status = "RUNNING"
                attempt.source_archive_digest = source_archive_digest
                attempt.started_at = datetime.now(UTC)
            elif (
                attempt.status not in {"RUNNING", "APPLIED"}
                or attempt.source_archive_digest != source_archive_digest
            ):
                raise StaleImplementationWork("implementation attempt identity changed")
            await session.commit()
            return attempt.id

    async def record_discovery(self, discovery: dict[str, Any]) -> None:
        DiscoveryResult.model_validate(discovery)
        async with self.database.session() as session:
            attempt, _, _, _ = await self._locked(session)
            if attempt.discovery_json is not None and attempt.discovery_json != discovery:
                raise StaleImplementationWork("execution discovery changed")
            attempt.discovery_json = discovery
            await session.commit()

    async def mark_proposal_applied(self) -> None:
        async with self.database.session() as session:
            attempt, _, _, _ = await self._locked(session)
            if attempt.status not in {"RUNNING", "APPLIED"}:
                raise StaleImplementationWork("proposal cannot be applied to this attempt")
            attempt.status = "APPLIED"
            await session.commit()

    async def start_command(
        self,
        *,
        sequence: int,
        kind: str,
        classification: str,
        package_manager: str,
        argv: list[str],
        cwd: str,
        verification_scope: str = "INITIAL",
    ) -> uuid.UUID:
        async with self.database.session() as session:
            attempt, run, _, job = await self._locked(session)
            active = (
                attempt
                if self.verification_id is None
                else await session.get(VerificationAttempt, self.verification_id)
            )
            if (
                active is None
                or active.discovery_json is None
                or (self.verification_id is None and attempt.status != "APPLIED")
            ):
                raise StaleImplementationWork("command requires an applied proposal and discovery")
            discovered = DiscoveryResult.model_validate(active.discovery_json)
            requested = DiscoveredCommand.model_validate(
                {"kind": kind, "classification": classification, "argv": argv, "cwd": cwd}
            )
            if (
                requested not in discovered.commands
                or package_manager != discovered.package_manager.value
            ):
                raise StaleImplementationWork("command was not canonically discovered")
            if self.verification_id is None and (
                not 1 <= sequence <= len(discovered.commands)
                or requested != discovered.commands[sequence - 1]
                or verification_scope != "INITIAL"
            ):
                raise StaleImplementationWork("initial command order changed")
            if self.verification_id is not None and verification_scope not in {
                "INSTALL",
                "TARGETED",
                "FULL",
            }:
                raise StaleImplementationWork("verification command scope is invalid")
            existing = await session.scalar(
                select(ExecutionCommand).where(
                    ExecutionCommand.implementation_attempt_id == attempt.id,
                    ExecutionCommand.sequence == sequence,
                    ExecutionCommand.verification_attempt_id == self.verification_id,
                )
            )
            if existing is not None:
                if (
                    existing.argv_json != argv
                    or existing.kind != kind
                    or existing.verification_scope != verification_scope
                ):
                    raise StaleImplementationWork("command sequence was rebound")
                return existing.id
            command = ExecutionCommand(
                id=uuid.uuid4(),
                implementation_attempt_id=attempt.id,
                verification_attempt_id=self.verification_id,
                verification_scope=verification_scope,
                sequence=sequence,
                kind=kind,
                classification=classification,
                package_manager=package_manager,
                argv_json=argv,
                cwd=cwd,
                status="RUNNING",
                started_at=datetime.now(UTC),
            )
            session.add(command)
            event_id = await self._append_event(
                session,
                run,
                job,
                "execution.command_started",
                ExecutionCommandEventPayload(
                    implementation_attempt_id=attempt.id,
                    command_id=command.id,
                    sequence=sequence,
                    kind=cast(Literal["INSTALL", "BUILD", "LINT", "TEST"], kind),
                    status="STARTED",
                ),
            )
            await session.commit()
            await self._publish(event_id)
            return command.id

    async def record_output(
        self,
        *,
        command_id: uuid.UUID,
        command_sequence: int,
        chunk_sequence: int,
        stream: Literal["stdout", "stderr"],
        content: bytes,
    ) -> None:
        if not content or len(content) > 1_024 or not 1 <= chunk_sequence <= 4_096:
            raise ValueError("output exceeds the bounded chunk contract")
        decoded = content.decode("utf-8", errors="replace").replace("\x00", "�")
        chunk_id = uuid.uuid5(command_id, f"{chunk_sequence}:{stream}:{content.hex()}")
        async with self.database.session() as session:
            attempt, run, _, _ = await self._locked(session)
            command = await session.scalar(
                select(ExecutionCommand)
                .where(
                    ExecutionCommand.id == command_id,
                    ExecutionCommand.implementation_attempt_id == attempt.id,
                    ExecutionCommand.sequence == command_sequence,
                    ExecutionCommand.status == "RUNNING",
                    ExecutionCommand.verification_attempt_id == self.verification_id,
                )
                .with_for_update()
            )
            if command is None:
                raise StaleImplementationWork("output command is no longer active")
            previous_stream = await session.scalar(
                select(ExecutionOutputChunk.content)
                .where(
                    ExecutionOutputChunk.command_id == command.id,
                    ExecutionOutputChunk.stream == stream,
                    ExecutionOutputChunk.sequence < chunk_sequence,
                )
                .order_by(ExecutionOutputChunk.sequence.desc())
                .limit(1)
            )
            decoded = safe_output(
                decoded,
                continuation=previous_stream is not None and not previous_stream.endswith("\n"),
            )
            existing = await session.scalar(
                select(ExecutionOutputChunk).where(
                    ExecutionOutputChunk.command_id == command.id,
                    ExecutionOutputChunk.sequence == chunk_sequence,
                )
            )
            if existing is not None:
                if (
                    existing.id != chunk_id
                    or existing.content != decoded
                    or existing.byte_count != len(content)
                    or existing.stream != stream
                ):
                    raise StaleImplementationWork("output sequence was rebound")
                return
            previous_sequence = await session.scalar(
                select(func.max(ExecutionOutputChunk.sequence)).where(
                    ExecutionOutputChunk.command_id == command.id
                )
            )
            if chunk_sequence != (previous_sequence or 0) + 1:
                raise StaleImplementationWork("output sequence is not contiguous")
            if command.stdout_bytes + command.stderr_bytes + len(content) > 4_194_304:
                raise ValueError("durable command output exceeds the hard byte limit")
            if stream == "stdout":
                command.stdout_bytes += len(content)
            else:
                command.stderr_bytes += len(content)
            session.add(
                ExecutionOutputChunk(
                    id=chunk_id,
                    command_id=command.id,
                    sequence=chunk_sequence,
                    stream=stream,
                    content=decoded,
                    byte_count=len(content),
                )
            )
            event_id = await self._append_event(
                session,
                run,
                None,
                "execution.output",
                ExecutionOutputEventPayload(
                    implementation_attempt_id=attempt.id,
                    command_id=command.id,
                    command_sequence=command_sequence,
                    chunk_sequence=chunk_sequence,
                    stream=stream,
                    content=decoded,
                    byte_count=len(content),
                ),
            )
            await session.commit()
            await self._publish(event_id)

    async def complete_command(
        self,
        *,
        command_id: uuid.UUID,
        exit_code: int | None,
        duration_ms: int,
        stdout_bytes: int,
        stderr_bytes: int,
        timed_out: bool,
        output_truncated: bool,
        failure_code: str | None,
    ) -> None:
        async with self.database.session() as session:
            attempt, run, _, job = await self._locked(session)
            command = await session.scalar(
                select(ExecutionCommand)
                .where(
                    ExecutionCommand.id == command_id,
                    ExecutionCommand.implementation_attempt_id == attempt.id,
                    ExecutionCommand.verification_attempt_id == self.verification_id,
                )
                .with_for_update()
            )
            if command is None:
                raise StaleImplementationWork("command identity is invalid")
            if command.stdout_bytes != stdout_bytes or command.stderr_bytes != stderr_bytes:
                raise StaleImplementationWork("command result does not match persisted output")
            if command.status == "COMPLETED":
                if (
                    command.exit_code != exit_code
                    or command.duration_ms != duration_ms
                    or command.timed_out != timed_out
                    or command.output_truncated != output_truncated
                    or command.failure_code != failure_code
                ):
                    raise StaleImplementationWork("completed command result was rebound")
                return
            command.status = "COMPLETED"
            command.exit_code = exit_code
            command.duration_ms = duration_ms
            command.stdout_bytes = stdout_bytes
            command.stderr_bytes = stderr_bytes
            command.timed_out = timed_out
            command.output_truncated = output_truncated
            command.failure_code = failure_code
            command.completed_at = datetime.now(UTC)
            event_id = await self._append_event(
                session,
                run,
                job,
                "execution.command_completed",
                ExecutionCommandEventPayload(
                    implementation_attempt_id=attempt.id,
                    command_id=command.id,
                    sequence=command.sequence,
                    kind=cast(Literal["INSTALL", "BUILD", "LINT", "TEST"], command.kind),
                    status="COMPLETED",
                    exit_code=exit_code,
                    duration_ms=duration_ms,
                    timed_out=timed_out,
                    output_truncated=output_truncated,
                    failure_code=failure_code,
                ),
            )
            await session.commit()
            await self._publish(event_id)

    async def _locked(
        self, session: AsyncSession
    ) -> tuple[ImplementationAttempt, AgentRun, OrchestrationCheckpoint, RunJob]:
        if self.verification_id is not None:
            from app.verification.persistence import locked_verification

            return await locked_verification(session, self)
        run = await session.scalar(
            select(AgentRun).where(AgentRun.id == self.run_id).with_for_update()
        )
        attempt = await session.scalar(
            select(ImplementationAttempt)
            .where(ImplementationAttempt.checkpoint_id == self.checkpoint_id)
            .with_for_update()
        )
        # The run lock serializes canonical writes. Read lease/checkpoint snapshots without
        # acquiring inverse-order locks against the orchestrator's job/checkpoint/run locks.
        checkpoint = await session.scalar(
            select(OrchestrationCheckpoint).where(OrchestrationCheckpoint.id == self.checkpoint_id)
        )
        job = (
            None
            if checkpoint is None
            else await session.scalar(select(RunJob).where(RunJob.id == checkpoint.job_id))
        )
        if (
            attempt is None
            or run is None
            or checkpoint is None
            or job is None
            or attempt.run_id != run.id
            or attempt.repository_id != run.repository_id
            or attempt.preparation_id != run.issue_preparation_id
            or attempt.generation != run.orchestration_generation
            or checkpoint.run_id != run.id
            or checkpoint.generation != attempt.generation
            or checkpoint.attempt != attempt.attempt
            or checkpoint.run_version != self.run_version
            or job.run_id != run.id
            or AgentRunState(run.state) is not AgentRunState.IMPLEMENTING
            or run.version != self.run_version
            or run.cancel_requested_at is not None
            or checkpoint.status != OrchestrationCheckpointStatus.RUNNING
            or job.status != RunJobStatus.RUNNING
            or job.lease_owner != self.execution_id
        ):
            raise StaleImplementationWork("implementation lease fence is stale")
        return attempt, run, checkpoint, job

    async def _append_event(
        self,
        session: AsyncSession,
        run: AgentRun,
        job: RunJob | None,
        event_name: str,
        payload: ExecutionCommandEventPayload | ExecutionOutputEventPayload,
    ) -> uuid.UUID:
        run.event_sequence += 1
        event = RunEvent(
            id=uuid.uuid4(),
            run_id=run.id,
            # Execution events repeat by command/chunk; their typed payload identities provide
            # idempotency while NULL avoids the one-event-name-per-logical-job constraint.
            logical_job_id=None,
            sequence=run.event_sequence,
            schema_version=1,
            event_name=event_name,
            stage=AgentRunState(run.state),
            payload=validate_event_payload(
                event_name, payload, max_bytes=self.event_payload_max_bytes
            ),
            occurred_at=datetime.now(UTC),
        )
        session.add(event)
        session.add(EventOutbox(event_id=event.id))
        return event.id

    async def _publish(self, event_id: uuid.UUID) -> None:
        if self.publisher is not None:
            try:
                await self.publisher.publish_event(event_id)
            except EventPublicationUnavailable:
                # The committed row/outbox remains replayable when transient Redis fails.
                pass


@dataclass(frozen=True)
class CompleteImplementationAttempt:
    implementation_attempt_id: uuid.UUID

    async def apply(
        self,
        session: AsyncSession,
        run: AgentRun,
        checkpoint: OrchestrationCheckpoint,
    ) -> None:
        attempt = await session.scalar(
            select(ImplementationAttempt)
            .where(ImplementationAttempt.id == self.implementation_attempt_id)
            .with_for_update()
        )
        if (
            attempt is None
            or attempt.run_id != run.id
            or attempt.checkpoint_id != checkpoint.id
            or attempt.status != "APPLIED"
        ):
            raise StaleImplementationWork("implementation completion is not bound")
        commands = list(
            (
                await session.scalars(
                    select(ExecutionCommand).where(
                        ExecutionCommand.implementation_attempt_id == attempt.id
                    )
                )
            ).all()
        )
        if (
            attempt.discovery_json is None
            or not commands
            or any(command.status != "COMPLETED" for command in commands)
        ):
            raise StaleImplementationWork("implementation command evidence is incomplete")
        attempt.status = "COMPLETED"
        attempt.completed_at = datetime.now(UTC)
