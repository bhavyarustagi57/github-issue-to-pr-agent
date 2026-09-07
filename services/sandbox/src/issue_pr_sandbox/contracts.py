from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from enum import StrEnum

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CONTAINER_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")


class SandboxNetworkPolicy(StrEnum):
    DISABLED = "DISABLED"


class SandboxStatus(StrEnum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    DESTROYED = "DESTROYED"
    ABSENT = "ABSENT"


class SandboxFailureCode(StrEnum):
    UNAVAILABLE = "SANDBOX_UNAVAILABLE"
    STARTUP_FAILED = "SANDBOX_STARTUP_FAILED"
    TIMEOUT = "SANDBOX_TIMEOUT"
    RESOURCE_LIMIT = "SANDBOX_RESOURCE_LIMIT"
    INVALID_WORKSPACE = "SANDBOX_INVALID_WORKSPACE"
    EXECUTION_FAILED = "SANDBOX_EXECUTION_FAILED"
    CLEANUP_FAILED = "SANDBOX_CLEANUP_FAILED"
    OWNERSHIP_INVALID = "SANDBOX_OWNERSHIP_INVALID"
    CONFIGURATION_INVALID = "SANDBOX_CONFIGURATION_INVALID"
    COMMAND_BLOCKED = "SANDBOX_COMMAND_BLOCKED"
    COMMAND_POLICY_DENIED = "SANDBOX_COMMAND_POLICY_DENIED"
    DEPENDENCY_INSTALL_FAILED = "SANDBOX_DEPENDENCY_INSTALL_FAILED"
    COMMAND_NONZERO = "SANDBOX_COMMAND_NONZERO"


class ProbeKind(StrEnum):
    IDENTITY = "identity"
    FAILURE = "failure"
    TIMEOUT = "timeout"
    OUTPUT_LIMIT = "output-limit"


@dataclass(frozen=True, slots=True)
class SandboxPolicy:
    operation_timeout_seconds: float = 30.0
    cleanup_timeout_seconds: float = 10.0
    lifetime_seconds: int = 900
    cpu_count: float = 1.0
    memory_bytes: int = 536_870_912
    process_limit: int = 64
    output_limit_bytes: int = 1_048_576
    workspace_bytes: int = 268_435_456
    source_archive_bytes: int = 134_217_728
    source_file_bytes: int = 8_388_608
    source_file_count: int = 20_000
    network: SandboxNetworkPolicy = SandboxNetworkPolicy.DISABLED

    def __post_init__(self) -> None:
        checks = (
            (1 <= self.operation_timeout_seconds <= 300, "operation timeout"),
            (1 <= self.cleanup_timeout_seconds <= 30, "cleanup timeout"),
            (30 <= self.lifetime_seconds <= 3_600, "lifetime"),
            (0.25 <= self.cpu_count <= 2.0, "CPU"),
            (134_217_728 <= self.memory_bytes <= 2_147_483_648, "memory"),
            (8 <= self.process_limit <= 256, "process limit"),
            (4_096 <= self.output_limit_bytes <= 4_194_304, "output limit"),
            (16_777_216 <= self.workspace_bytes <= 2_147_483_648, "workspace"),
            (1_048_576 <= self.source_archive_bytes <= 536_870_912, "source archive"),
            (1_024 <= self.source_file_bytes <= 33_554_432, "source file"),
            (1 <= self.source_file_count <= 100_000, "source file count"),
            (self.network is SandboxNetworkPolicy.DISABLED, "network policy"),
        )
        failed = next((name for valid, name in checks if not valid), None)
        if failed is not None:
            raise ValueError(f"invalid sandbox {failed} policy")


@dataclass(frozen=True, slots=True)
class SandboxIdentity:
    session_id: uuid.UUID
    run_id: uuid.UUID
    repository_id: uuid.UUID
    preparation_id: uuid.UUID
    base_branch: str
    base_sha: str
    source_archive_sha256: str

    def __post_init__(self) -> None:
        for field_name in ("session_id", "run_id", "repository_id", "preparation_id"):
            if not isinstance(getattr(self, field_name), uuid.UUID):
                raise ValueError(f"{field_name} must be a UUID")
        if not (1 <= len(self.base_branch) <= 255) or any(
            ord(character) < 32 for character in self.base_branch
        ):
            raise ValueError("base branch is invalid")
        if _SHA40.fullmatch(self.base_sha) is None:
            raise ValueError("base SHA must be a full lowercase commit SHA")
        if _SHA256.fullmatch(self.source_archive_sha256) is None:
            raise ValueError("source archive digest must be SHA-256")

    @property
    def container_name(self) -> str:
        return f"issue-to-pr-{self.session_id.hex}"

    def labels(self) -> dict[str, str]:
        return {
            "com.issue-to-pr.managed": "true",
            "com.issue-to-pr.schema": "1",
            "com.issue-to-pr.session-id": str(self.session_id),
            "com.issue-to-pr.run-id": str(self.run_id),
            "com.issue-to-pr.repository-id": str(self.repository_id),
            "com.issue-to-pr.preparation-id": str(self.preparation_id),
            "com.issue-to-pr.base-sha": self.base_sha,
            "com.issue-to-pr.source-archive-sha256": self.source_archive_sha256,
        }


@dataclass(frozen=True, slots=True)
class SandboxSession:
    identity: SandboxIdentity
    backend_id: str
    workspace_digest: str

    def __post_init__(self) -> None:
        if _CONTAINER_ID.fullmatch(self.backend_id) is None:
            raise ValueError("sandbox backend identity is invalid")
        if _SHA256.fullmatch(self.workspace_digest) is None:
            raise ValueError("workspace digest must be SHA-256")


@dataclass(frozen=True, slots=True)
class SandboxInspection:
    identity: SandboxIdentity
    backend_id: str
    status: SandboxStatus
    network_disabled: bool
    read_only_root: bool
    workspace_digest: str | None


@dataclass(frozen=True, slots=True)
class SandboxLifecycleResult:
    session_id: uuid.UUID
    run_id: uuid.UUID
    status: SandboxStatus
    cleanup_performed: bool
    detail_code: str


@dataclass(frozen=True, slots=True)
class SandboxExecutionResult:
    session_id: uuid.UUID
    run_id: uuid.UUID
    probe: ProbeKind
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    output_truncated: bool
    timed_out: bool
    workload_terminated: bool
    failure_code: SandboxFailureCode | None
