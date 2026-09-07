from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.run_lifecycle import AgentRunState
from app.models.orchestration_checkpoint import OrchestrationCheckpointStatus

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import AgentRun, OrchestrationCheckpoint

ORCHESTRATED_STATES = frozenset(
    {
        AgentRunState.PLANNING,
        AgentRunState.IMPLEMENTING,
        AgentRunState.VERIFYING,
        AgentRunState.REPAIRING,
        AgentRunState.PREPARING_REVIEW,
        AgentRunState.PR_CREATING,
    }
)


class OrchestrationJobPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    job_id: uuid.UUID
    checkpoint_id: uuid.UUID
    run_id: uuid.UUID
    stage: AgentRunState
    generation: int = Field(gt=0)
    attempt: int = Field(gt=0, le=5)
    expected_run_version: int = Field(gt=0)
    request_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")

    @field_validator("stage")
    @classmethod
    def require_orchestrated_stage(cls, value: AgentRunState) -> AgentRunState:
        if value not in ORCHESTRATED_STATES:
            raise ValueError("stage is not worker-orchestrated")
        return value


class OrchestrationCheckpointMetadata(BaseModel):
    """Safe bounded metadata; prompts, source, provider bodies, and secrets are excluded."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    capability: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    detail_code: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[A-Z][A-Z0-9_]{1,99}$",
    )


class OrchestrationCheckpointView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checkpoint_id: uuid.UUID
    stage: AgentRunState
    generation: int = Field(gt=0)
    attempt: int = Field(gt=0)
    run_version: int = Field(gt=0)
    status: OrchestrationCheckpointStatus
    work_completed: bool
    retryable: bool
    error_code: str | None
    metadata: OrchestrationCheckpointMetadata
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


@dataclass(frozen=True)
class StageExecutionContext:
    run_id: uuid.UUID
    checkpoint_id: uuid.UUID
    stage: AgentRunState
    generation: int
    attempt: int
    run_version: int
    execution_id: uuid.UUID = uuid.UUID(int=0)


@dataclass(frozen=True)
class StageExecutionResult:
    next_state: AgentRunState | None
    detail_code: str = "STAGE_COMPLETED"
    completion_action: StageCompletionAction | None = None

    def __post_init__(self) -> None:
        OrchestrationCheckpointMetadata(
            capability="stage_handler",
            detail_code=self.detail_code,
        )
        if self.next_state is None and self.completion_action is None:
            raise ValueError("a checkpoint-only result requires a completion action")


class StageCompletionAction(Protocol):
    async def apply(
        self,
        session: AsyncSession,
        run: AgentRun,
        checkpoint: OrchestrationCheckpoint,
    ) -> None: ...


class StageHandler(Protocol):
    capability_name: str

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult: ...


class StageExecutionFailure(Exception):
    def __init__(self, code: str, *, retryable: bool) -> None:
        OrchestrationCheckpointMetadata(
            capability="stage_handler",
            detail_code=code,
        )
        self.code = code
        self.retryable = retryable
        super().__init__(code)
