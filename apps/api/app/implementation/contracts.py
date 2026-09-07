from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PackageManager(StrEnum):
    NPM = "npm"
    PNPM = "pnpm"


class CommandKind(StrEnum):
    INSTALL = "INSTALL"
    BUILD = "BUILD"
    LINT = "LINT"
    TEST = "TEST"


class CommandClassification(StrEnum):
    SAFE_DEFAULT = "SAFE_DEFAULT"
    ELEVATED = "ELEVATED"


class DiscoveredCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: CommandKind
    argv: tuple[str, ...] = Field(min_length=1, max_length=3)
    cwd: Literal["."] = "."
    classification: CommandClassification

    @model_validator(mode="after")
    def require_fixed_command_policy(self) -> DiscoveredCommand:
        expected = (
            {("npm", "ci"), ("pnpm", "install", "--frozen-lockfile")}
            if self.kind is CommandKind.INSTALL
            else {("npm", "test"), ("pnpm", "run", "test")}
            if self.kind is CommandKind.TEST
            else {(manager, "run", self.kind.value.lower()) for manager in ("npm", "pnpm")}
        )
        classification = (
            CommandClassification.ELEVATED
            if self.kind is CommandKind.INSTALL
            else CommandClassification.SAFE_DEFAULT
        )
        if self.argv not in expected or self.classification is not classification:
            raise ValueError("command does not match the fixed execution policy")
        return self


class DiscoveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    package_manager: PackageManager
    evidence: tuple[str, ...] = Field(min_length=1, max_length=2)
    commands: tuple[DiscoveredCommand, ...] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def require_consistent_commands(self) -> DiscoveryResult:
        if len({command.kind for command in self.commands}) != len(self.commands):
            raise ValueError("duplicate discovered command kind")
        if any(command.argv[0] != self.package_manager.value for command in self.commands):
            raise ValueError("commands disagree with discovered package manager")
        return self


class SandboxExecutionIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: uuid.UUID
    run_id: uuid.UUID
    repository_id: uuid.UUID
    preparation_id: uuid.UUID
    base_branch: str = Field(min_length=1, max_length=255)
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    source_archive_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SandboxCommandFinal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["final"]
    exit_code: int | None
    duration_ms: int = Field(ge=0)
    output_truncated: bool
    timed_out: bool
    stdout_bytes: int = Field(ge=0)
    stderr_bytes: int = Field(ge=0)
    failure_code: str | None = Field(default=None, max_length=100)


class SandboxOutputChunk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["output"]
    sequence: int = Field(gt=0)
    stream: Literal["stdout", "stderr"]
    content_base64: str = Field(min_length=1, max_length=24_000)
