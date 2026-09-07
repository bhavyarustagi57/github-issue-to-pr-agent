from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.planner.contracts import canonical_digest, normalize_repository_path


class ReviewFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str = Field(max_length=1024)
    before: str | None = Field(max_length=262144)
    after: str | None = Field(max_length=262144)
    mode: Literal["100644", "100755"]
    diff: str = Field(max_length=524288)
    _path = field_validator("path")(normalize_repository_path)

    @model_validator(mode="after")
    def require_change(self) -> ReviewFile:
        if self.before == self.after:
            raise ValueError("review file must contain a change")
        return self


class ReviewArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    run_id: uuid.UUID
    repository_id: uuid.UUID
    preparation_id: uuid.UUID
    planning_artifact_id: uuid.UUID
    implementation_attempt_id: uuid.UUID
    verification_attempt_id: uuid.UUID
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    workspace_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    repair_ids: tuple[uuid.UUID, ...] = Field(max_length=3)
    command_ids: tuple[uuid.UUID, ...] = Field(min_length=1, max_length=5)
    files: tuple[ReviewFile, ...] = Field(min_length=1, max_length=30)
    artifact_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_content(self) -> ReviewArtifact:
        if len(set(self.command_ids)) != len(self.command_ids) or len(set(self.repair_ids)) != len(
            self.repair_ids
        ):
            raise ValueError("duplicate evidence identity")
        if len({f.path for f in self.files}) != len(self.files):
            raise ValueError("duplicate review path")
        if (
            sum(
                len((f.before or "").encode())
                + len((f.after or "").encode())
                + len(f.diff.encode())
                for f in self.files
            )
            > 2097152
        ):
            raise ValueError("review exceeds byte bound")
        if (
            canonical_digest(self.model_dump(mode="json", exclude={"artifact_digest"}))
            != self.artifact_digest
        ):
            raise ValueError("review digest mismatch")
        return self


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_artifact_id: uuid.UUID
    artifact_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["APPROVE", "REJECT"]


class DecisionView(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: uuid.UUID
    actor_user_id: uuid.UUID
    review_artifact_id: uuid.UUID
    artifact_digest: str
    decision: Literal["APPROVE", "REJECT"]
    expected_run_version: int
    created_at: datetime


class ReviewView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID
    state: str
    run_version: int
    event_sequence: int
    artifact_id: uuid.UUID | None
    artifact: ReviewArtifact | None
    frozen_at: datetime | None
    decisions: list[DecisionView]
    decision_eligible: bool
