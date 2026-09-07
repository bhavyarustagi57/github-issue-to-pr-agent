from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import Database
from app.model_provider.contracts import ProviderTelemetry
from app.models import (
    AgentRun,
    OrchestrationCheckpoint,
    PlannerModelCall,
    PlannerToolCall,
    PlanningArtifactRecord,
)
from app.planner.contracts import PlanningArtifact, canonical_digest


class PlannerAuditSink(Protocol):
    async def record_model_call(self, round_number: int, telemetry: ProviderTelemetry) -> None: ...

    async def record_tool_call(
        self,
        *,
        sequence: int,
        round_number: int,
        call_id: str,
        tool_name: str,
        status: str,
        error_code: str | None,
        latency_ms: int,
        arguments: dict[str, Any],
        result: dict[str, Any] | None,
        activity: dict[str, Any],
    ) -> None: ...


class DatabasePlannerAuditSink:
    def __init__(
        self,
        database: Database,
        *,
        run_id: uuid.UUID,
        checkpoint_id: uuid.UUID,
        execution_id: uuid.UUID,
    ) -> None:
        self.database = database
        self.run_id = run_id
        self.checkpoint_id = checkpoint_id
        self.execution_id = execution_id

    async def record_model_call(self, round_number: int, telemetry: ProviderTelemetry) -> None:
        async with self.database.session() as session:
            session.add(
                PlannerModelCall(
                    id=uuid.uuid4(),
                    run_id=self.run_id,
                    checkpoint_id=self.checkpoint_id,
                    execution_id=self.execution_id,
                    round_number=round_number,
                    telemetry_json=telemetry.model_dump(mode="json"),
                    recorded_at=datetime.now(UTC),
                )
            )
            await session.commit()

    async def record_tool_call(
        self,
        *,
        sequence: int,
        round_number: int,
        call_id: str,
        tool_name: str,
        status: str,
        error_code: str | None,
        latency_ms: int,
        arguments: dict[str, Any],
        result: dict[str, Any] | None,
        activity: dict[str, Any],
    ) -> None:
        async with self.database.session() as session:
            session.add(
                PlannerToolCall(
                    id=uuid.uuid4(),
                    run_id=self.run_id,
                    checkpoint_id=self.checkpoint_id,
                    execution_id=self.execution_id,
                    sequence=sequence,
                    round_number=round_number,
                    call_id=call_id[:255],
                    tool_name=tool_name,
                    status=status,
                    error_code=error_code,
                    latency_ms=latency_ms,
                    arguments_digest=canonical_digest(arguments),
                    result_digest=None if result is None else canonical_digest(result),
                    activity_json=activity,
                )
            )
            await session.commit()


@dataclass(frozen=True)
class PersistPlanningArtifact:
    artifact: PlanningArtifact

    async def apply(
        self,
        session: AsyncSession,
        run: AgentRun,
        checkpoint: OrchestrationCheckpoint,
    ) -> None:
        if (
            self.artifact.run_id != run.id
            or self.artifact.repository_id != run.repository_id
            or self.artifact.checkpoint_id != checkpoint.id
            or self.artifact.generation != checkpoint.generation
            or self.artifact.attempt != checkpoint.attempt
        ):
            raise ValueError("planning artifact does not match the active checkpoint")
        session.add(
            PlanningArtifactRecord(
                id=uuid.uuid4(),
                run_id=run.id,
                checkpoint_id=checkpoint.id,
                repository_id=run.repository_id,
                generation=checkpoint.generation,
                attempt=checkpoint.attempt,
                base_sha=self.artifact.base_sha,
                repository_index_digest=self.artifact.repository_index_digest,
                context_digest=self.artifact.context_digest,
                artifact_digest=self.artifact.artifact_digest,
                artifact_json=self.artifact.model_dump(mode="json"),
            )
        )
