import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.run_lifecycle import AgentRunState
from app.models.repository_analysis import RepositoryAnalysisStatus
from app.orchestration.contracts import OrchestrationCheckpointView
from app.repository_intelligence.context_contracts import ContextRetrievalArtifact
from app.repository_intelligence.contracts import RepositoryIndex


class AnalysisRunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preparation_id: uuid.UUID


class AnalysisRepositorySummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: uuid.UUID
    owner: str
    name: str
    is_private: bool


class AnalysisIssueSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    preparation_id: uuid.UUID
    github_issue_id: int
    number: int
    title: str
    base_branch: str
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")


class AnalysisRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: uuid.UUID
    state: AgentRunState
    run_version: int = Field(gt=0)
    orchestration_generation: int = Field(ge=0)
    orchestration_checkpoint: OrchestrationCheckpointView | None
    current_step: str | None
    analysis_status: RepositoryAnalysisStatus
    analysis_stage: str
    analysis_version: int = Field(gt=0)
    attempt: int = Field(gt=0)
    max_attempts: int = Field(gt=0)
    repository: AnalysisRepositorySummary
    issue: AnalysisIssueSummary
    index: RepositoryIndex | None
    context: ContextRetrievalArtifact | None
    failure_code: str | None
    failure_summary: str | None
    cancel_requested: bool
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    @model_validator(mode="after")
    def validate_artifact_bindings(self) -> "AnalysisRunResponse":
        for artifact in (self.index, self.context):
            if artifact is not None and (
                artifact.preparation_id != self.issue.preparation_id
                or artifact.repository_id != self.repository.id
                or artifact.base_sha != self.issue.base_sha
            ):
                raise ValueError("analysis artifact binding mismatch")
        return self


class AnalysisMutationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: uuid.UUID
    analysis_status: RepositoryAnalysisStatus
    attempt: int = Field(gt=0)
    accepted: Literal[True] = True
