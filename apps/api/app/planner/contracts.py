from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.run_lifecycle import AgentRunState
from app.model_provider.contracts import ProviderTelemetry
from app.orchestration.contracts import OrchestrationCheckpointView


def canonical_digest(value: BaseModel | dict[str, object]) -> str:
    payload = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def normalize_repository_path(value: str) -> str:
    if (
        value.startswith("/")
        or value.startswith("./")
        or value.startswith("../")
        or "\\" in value
        or "\x00" in value
        or "//" in value
        or value.endswith("/")
        or bool(PureWindowsPath(value).drive)
    ):
        raise ValueError("repository path is not normalized")
    parts = PurePosixPath(value).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ValueError("repository path is not normalized")
    return value


class PlanPathKind(StrEnum):
    EXISTING = "EXISTING"
    NEW = "NEW"


class PatchOperationKind(StrEnum):
    MODIFY = "MODIFY"
    ADD = "ADD"
    DELETE = "DELETE"


class PlanPath(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1, max_length=1_024)
    kind: PlanPathKind
    reason: str = Field(min_length=1, max_length=1_024)

    _normalize_path = field_validator("path")(normalize_repository_path)


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    order: int = Field(ge=1, le=50)
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=2_048)
    paths: list[PlanPath] = Field(min_length=1, max_length=30)
    depends_on: list[int] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_dependencies(self) -> PlanStep:
        if len(self.depends_on) != len(set(self.depends_on)):
            raise ValueError("step dependencies must be unique")
        if any(dependency >= self.order for dependency in self.depends_on):
            raise ValueError("step dependencies must refer to earlier steps")
        return self


class VerificationStep(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    command: str = Field(min_length=1, max_length=1_024)
    purpose: str = Field(min_length=1, max_length=1_024)


class ImplementationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    objective: str = Field(min_length=1, max_length=2_048)
    steps: list[PlanStep] = Field(min_length=1, max_length=50)
    verification: list[VerificationStep] = Field(min_length=1, max_length=30)
    risks: list[str] = Field(default_factory=list, max_length=30)
    assumptions: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("risks", "assumptions")
    @classmethod
    def bound_notes(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 1_024 for value in values):
            raise ValueError("plan notes must be 1-1024 characters")
        return values

    @model_validator(mode="after")
    def require_contiguous_steps(self) -> ImplementationPlan:
        if [step.order for step in self.steps] != list(range(1, len(self.steps) + 1)):
            raise ValueError("plan step order must be contiguous")
        return self


class PatchOperation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operation: PatchOperationKind
    path: str = Field(min_length=1, max_length=1_024)
    base_blob_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    replacement_content: str | None = Field(default=None, max_length=262_144)
    justification: str = Field(min_length=1, max_length=1_024)

    _normalize_path = field_validator("path")(normalize_repository_path)

    @model_validator(mode="after")
    def require_operation_shape(self) -> PatchOperation:
        if self.operation is PatchOperationKind.ADD:
            if self.base_blob_sha is not None or self.replacement_content is None:
                raise ValueError("ADD requires content and no base blob SHA")
        elif self.operation is PatchOperationKind.MODIFY:
            if self.base_blob_sha is None or self.replacement_content is None:
                raise ValueError("MODIFY requires a base blob SHA and content")
        elif self.base_blob_sha is None or self.replacement_content is not None:
            raise ValueError("DELETE requires a base blob SHA and no content")
        return self


class CodeChangeProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    summary: str = Field(min_length=1, max_length=2_048)
    operations: list[PatchOperation] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def require_unique_paths(self) -> CodeChangeProposal:
        paths = [operation.path for operation in self.operations]
        if len(paths) != len(set(paths)):
            raise ValueError("proposal paths must be unique")
        return self


class SubmitProposalArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    plan: ImplementationPlan
    proposal: CodeChangeProposal


class ListFilesArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    prefix: str = Field(default="", max_length=1_024)
    limit: int = Field(default=100, ge=1, le=200)

    @field_validator("prefix")
    @classmethod
    def normalize_prefix(cls, value: str) -> str:
        if not value:
            return value
        return normalize_repository_path(value.rstrip("/"))


class ReadFileArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1, max_length=1_024)
    max_characters: int = Field(default=32_768, ge=1, le=131_072)

    _normalize_path = field_validator("path")(normalize_repository_path)


class SearchCodeArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(min_length=2, max_length=256)
    limit: int = Field(default=30, ge=1, le=100)


class LookupReferencesArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1, max_length=1_024)
    limit: int = Field(default=30, ge=1, le=100)

    _normalize_path = field_validator("path")(normalize_repository_path)


class PlanningArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    run_id: UUID
    repository_id: UUID
    checkpoint_id: UUID
    generation: int = Field(gt=0)
    attempt: int = Field(gt=0)
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    repository_index_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan: ImplementationPlan
    proposal: CodeChangeProposal
    artifact_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class PlannerToolActivityView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int = Field(gt=0)
    execution_id: UUID
    round_number: int = Field(gt=0)
    call_id: str
    tool_name: str
    status: Literal["COMPLETED", "REJECTED", "FAILED"]
    error_code: str | None
    latency_ms: int = Field(ge=0)
    arguments_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    result_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    activity: dict[str, Any]
    created_at: datetime


class PlannerModelActivityView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    round_number: int = Field(gt=0)
    execution_id: UUID
    telemetry: ProviderTelemetry
    recorded_at: datetime


class PlanningArtifactResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    artifact: PlanningArtifact
    tool_activity: list[PlannerToolActivityView]
    model_activity: list[PlannerModelActivityView]
    created_at: datetime


class PlanningOperationView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operation: PatchOperationKind
    path: str = Field(min_length=1, max_length=1_024)
    base_blob_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")
    justification: str = Field(min_length=1, max_length=1_024)

    _normalize_path = field_validator("path")(normalize_repository_path)


class PlanningProposalView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    summary: str = Field(min_length=1, max_length=2_048)
    operations: list[PlanningOperationView] = Field(min_length=1, max_length=30)


class PlanningWorkspaceArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    run_id: UUID
    repository_id: UUID
    checkpoint_id: UUID
    generation: int = Field(gt=0)
    attempt: int = Field(gt=0)
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    repository_index_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    context_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan: ImplementationPlan
    proposal: PlanningProposalView
    artifact_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class PlanningTimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(pattern=r"^evt_[0-9a-f]{32}$")
    event_name: str = Field(min_length=1, max_length=100)
    sequence: int = Field(gt=0)
    occurred_at: datetime
    stage: AgentRunState | None
    payload: dict[str, Any]


class PlanningWorkspaceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: UUID
    repository_id: UUID
    state: AgentRunState
    run_version: int = Field(gt=0)
    current_step: str | None
    cancel_requested: bool
    failure_code: str | None
    failure_summary: str | None
    checkpoints: list[OrchestrationCheckpointView]
    artifact: PlanningWorkspaceArtifact | None
    artifact_created_at: datetime | None
    tool_activity: list[PlannerToolActivityView]
    model_activity: list[PlannerModelActivityView]
    timeline: list[PlanningTimelineEvent]
    history_truncated: bool

    @model_validator(mode="after")
    def validate_artifact_identity(self) -> PlanningWorkspaceResponse:
        if self.artifact is not None and (
            self.artifact.run_id != self.run_id or self.artifact.repository_id != self.repository_id
        ):
            raise ValueError("planning workspace artifact identity mismatch")
        return self


class PlannerFailure(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)
