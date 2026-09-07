from __future__ import annotations

import re
import uuid
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.implementation.contracts import DiscoveredCommand, DiscoveryResult, SandboxCommandFinal
from app.planner.contracts import CodeChangeProposal, canonical_digest, normalize_repository_path

MAX_REPAIRS = 3
MIN_CONFIDENCE = 0.7


class VerificationOutcome(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"
    STALE = "STALE"


class WorkspaceFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    path: str = Field(min_length=1, max_length=1024)
    blob_sha: str | None = Field(pattern=r"^[0-9a-f]{40}$")
    content: str | None = Field(max_length=16384)
    _path = field_validator("path")(normalize_repository_path)


class WorkspaceView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    files: tuple[WorkspaceFile, ...] = Field(max_length=12)

    @model_validator(mode="after")
    def bounded_files(self) -> WorkspaceView:
        if len({file.path for file in self.files}) != len(self.files):
            raise ValueError("duplicate workspace path")
        if sum(len((file.content or "").encode()) for file in self.files) > 65536:
            raise ValueError("workspace read budget exceeded")
        return self


class RepairDiagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    summary: str = Field(min_length=1, max_length=2048)
    repairable: bool
    confidence: float = Field(ge=0, le=1)
    evidence: tuple[str, ...] = Field(max_length=8)
    proposal: CodeChangeProposal | None
    stop_reason: str | None = Field(max_length=256)

    @model_validator(mode="after")
    def bound_proposal(self) -> RepairDiagnosis:
        if any(len(item) > 1024 for item in self.evidence):
            raise ValueError("diagnosis evidence is too large")
        if self.repairable and self.proposal is None:
            raise ValueError("repairable diagnosis requires a proposal")
        if not self.repairable and self.proposal is not None:
            raise ValueError("stopped diagnosis cannot include a proposal")
        if self.proposal is not None:
            if len(self.proposal.operations) > 12:
                raise ValueError("repair file count exceeds current-read limit")
            if (
                sum(len((op.replacement_content or "").encode()) for op in self.proposal.operations)
                > 65536
            ):
                raise ValueError("repair byte budget exceeded")
        return self


class RepairArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    run_id: uuid.UUID
    implementation_attempt_id: uuid.UUID
    repair_attempt_id: uuid.UUID
    repair_number: int = Field(ge=1, le=MAX_REPAIRS)
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    parent_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    workspace_before: str = Field(pattern=r"^[0-9a-f]{64}$")
    diagnosis: RepairDiagnosis
    artifact_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def valid_digest(self) -> RepairArtifact:
        if (
            canonical_digest(self.model_dump(mode="json", exclude={"artifact_digest"}))
            != self.artifact_digest
        ):
            raise ValueError("repair artifact digest mismatch")
        return self


def validate_current_proposal(diagnosis: RepairDiagnosis, workspace: WorkspaceView) -> None:
    if diagnosis.proposal is None:
        raise ValueError("repair proposal missing")
    files = {file.path: file for file in workspace.files}
    for operation in diagnosis.proposal.operations:
        file = files.get(operation.path)
        if file is None or file.blob_sha != operation.base_blob_sha:
            raise ValueError("repair target was not read at the expected current identity")
        if operation.operation.value == "ADD" and file.content is not None:
            raise ValueError("repair addition already exists")
        if operation.operation.value != "ADD" and file.content is None:
            raise ValueError("repair target is missing")


def diagnosis_stop_reason(diagnosis: RepairDiagnosis) -> str | None:
    if not diagnosis.repairable:
        return "NON_REPAIRABLE_FAILURE"
    if diagnosis.confidence < MIN_CONFIDENCE:
        return "LOW_REPAIR_CONFIDENCE"
    return None


def full_suite(discovery: DiscoveryResult) -> tuple[DiscoveredCommand, ...]:
    return tuple(command for command in discovery.commands if command.kind.value != "INSTALL")


def targeted_command(
    discovery: DiscoveryResult, prior_kind: str | None
) -> DiscoveredCommand | None:
    # No framework/path CLI guesses. After repair the exact previously failing discovered check
    # is safely identifiable; otherwise record NOT_IDENTIFIABLE and run the full suite.
    return next(
        (command for command in full_suite(discovery) if command.kind.value == prior_kind), None
    )


def normalize_result(result: SandboxCommandFinal, *, kind: str) -> VerificationOutcome:
    if result.timed_out or result.output_truncated or result.exit_code is None:
        return VerificationOutcome.BLOCKED
    if result.failure_code is not None and result.failure_code not in {
        "SANDBOX_COMMAND_NONZERO",
        "SANDBOX_EXECUTION_FAILED",
    }:
        return VerificationOutcome.BLOCKED
    if result.exit_code == 0 and result.failure_code is None:
        return VerificationOutcome.PASS
    if kind not in {"BUILD", "LINT", "TEST"} or result.exit_code in {126, 127, 137, 143}:
        return VerificationOutcome.BLOCKED
    return VerificationOutcome.FAIL


def failure_fingerprint(kind: str, result: SandboxCommandFinal, output: str) -> str:
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output[:8192])
    text = re.sub(r"(?m)^.*(?:duration_ms|duration:|Start at|Duration).*$", "", text)
    text = re.sub(r"\b\d+(?:\.\d+)?\s*(?:ms|milliseconds|seconds)\b", "<time>", text)
    return canonical_digest(
        {
            "kind": kind,
            "exit_code": result.exit_code,
            "failure_code": result.failure_code,
            "output": text.strip(),
        }
    )


def stop_reason(
    *, repairs: int, maximum: int, fingerprint: str, previous: tuple[str, ...]
) -> str | None:
    if not 1 <= maximum <= MAX_REPAIRS or repairs < 0:
        raise ValueError("invalid repair policy")
    if repairs >= maximum:
        return "MAX_REPAIR_ATTEMPTS_REACHED"
    if fingerprint in previous:
        return "REPEATED_FAILURE"
    return None
