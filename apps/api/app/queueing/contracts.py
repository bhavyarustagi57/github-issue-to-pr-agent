import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.run_lifecycle import AgentRunState
from app.orchestration.contracts import OrchestrationJobPayload

__all__ = [
    "OrchestrationJobPayload",
    "RepositoryAnalysisJobPayload",
    "SyntheticRunJobPayload",
]


class SyntheticRunJobPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    job_id: uuid.UUID
    run_id: uuid.UUID
    stage: Literal[AgentRunState.ANALYZING]
    attempt: Literal[1]
    expected_version: int = Field(gt=0)
    request_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


class RepositoryAnalysisJobPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    job_id: uuid.UUID
    run_id: uuid.UUID
    analysis_id: uuid.UUID
    stage: Literal[AgentRunState.ANALYZING]
    attempt: int = Field(gt=0, le=3)
    expected_analysis_version: int = Field(gt=0)
    request_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
