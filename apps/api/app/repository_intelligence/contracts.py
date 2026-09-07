from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

if TYPE_CHECKING:
    from app.models import IssuePreparation, Repository


class RepositoryIndexStatus(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


class FileClassification(StrEnum):
    SOURCE = "SOURCE"
    TEST = "TEST"
    MANIFEST = "MANIFEST"
    CONFIG = "CONFIG"
    DOCUMENTATION = "DOCUMENTATION"
    OTHER = "OTHER"


class RepositoryIndexLimits(BaseModel):
    """Explicit conservative bounds for the first supported repository profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_tree_entries: int = Field(default=5_000, ge=1, le=100_000)
    max_indexed_files: int = Field(default=500, ge=1, le=10_000)
    max_file_bytes: int = Field(default=262_144, ge=1_024, le=5_242_880)
    max_total_bytes: int = Field(default=10_485_760, ge=1_024, le=104_857_600)
    max_provider_reads: int = Field(default=600, ge=2, le=20_000)
    max_signals_per_file: int = Field(default=200, ge=1, le=2_000)


class PreparedRepositoryTarget(BaseModel):
    """Canonical source coordinates derived from a Phase 3 preparation row."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    preparation_id: UUID
    repository_id: UUID
    owner: str = Field(min_length=1, max_length=255)
    repository: str = Field(min_length=1, max_length=255)
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")

    @classmethod
    def from_records(
        cls,
        preparation: IssuePreparation,
        repository: Repository,
    ) -> PreparedRepositoryTarget:
        if preparation.repository_id != repository.id:
            raise ValueError("preparation and repository records do not match")
        return cls(
            preparation_id=preparation.id,
            repository_id=repository.id,
            owner=repository.owner,
            repository=repository.name,
            base_sha=preparation.base_sha,
        )


class RepositorySnapshotEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1, max_length=1_024)
    mode: str = Field(pattern=r"^[0-7]{6}$")
    object_type: str = Field(pattern=r"^(blob|tree|commit)$")
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    size_bytes: int | None = Field(default=None, ge=0)

    @field_validator("path")
    @classmethod
    def validate_repository_path(cls, value: str) -> str:
        if (
            value.startswith("/")
            or "\\" in value
            or "\x00" in value
            or "//" in value
            or value.endswith("/")
        ):
            raise ValueError("repository path is not normalized")
        parts = PurePosixPath(value).parts
        if not parts or any(part in ("", ".", "..") for part in parts):
            raise ValueError("repository path is not normalized")
        return value


class RepositorySnapshotTree(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requested_base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    tree_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    entries: list[RepositorySnapshotEntry]
    provider_truncated: bool = False
    provider_reads: int = Field(default=1, ge=1)


class RepositorySnapshotReadError(Exception):
    def __init__(self, code: str, *, fatal: bool) -> None:
        self.code = code
        self.fatal = fatal
        super().__init__(code)


class RepositorySnapshotSource(Protocol):
    async def read_tree(self, base_sha: str) -> RepositorySnapshotTree: ...

    async def read_blob(self, entry: RepositorySnapshotEntry) -> bytes: ...


class FileMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    filename: str
    extension: str
    directory: str
    blob_sha: str
    size_bytes: int
    language: str | None
    classification: FileClassification
    package_root: str | None
    symbols: list[str]
    imports: list[str]
    references: list[str]
    signals_truncated: bool = False


class LanguageSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    language: str
    file_count: int = Field(ge=1)
    bytes_indexed: int = Field(ge=0)


class FrameworkEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    framework: str
    evidence_paths: list[str]


class RepositoryStructure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    languages: list[LanguageSummary]
    frameworks: list[FrameworkEvidence]
    manifest_paths: list[str]
    config_paths: list[str]
    source_directories: list[str]
    test_directories: list[str]
    package_roots: list[str]
    workspace_like: bool
    workspace_evidence: list[str]


class RepositoryIndexStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tree_entries_discovered: int = Field(ge=0)
    tree_entries_considered: int = Field(ge=0)
    candidate_files_discovered: int = Field(ge=0)
    files_indexed: int = Field(ge=0)
    bytes_indexed: int = Field(ge=0)
    gitignored_files: int = Field(ge=0)
    noise_files_excluded: int = Field(ge=0)
    binary_files_skipped: int = Field(ge=0)
    oversized_files_skipped: int = Field(ge=0)
    unsupported_entries_skipped: int = Field(ge=0)
    unreadable_files_skipped: int = Field(ge=0)
    parser_failures: int = Field(ge=0)
    signal_limited_files: int = Field(ge=0)
    provider_reads: int = Field(ge=1)
    limit_reasons: list[str]
    duration_ms: int = Field(ge=0)


class RepositoryIndex(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: int = 1
    analyzer_version: str = "repository-index-v1"
    limits: RepositoryIndexLimits
    preparation_id: UUID
    repository_id: UUID
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    tree_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    status: RepositoryIndexStatus
    files: list[FileMetadata]
    structure: RepositoryStructure
    statistics: RepositoryIndexStatistics
    content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def require_consistent_counts(self) -> RepositoryIndex:
        if self.statistics.files_indexed != len(self.files):
            raise ValueError("file count does not match indexed metadata")
        if self.statistics.bytes_indexed != sum(item.size_bytes for item in self.files):
            raise ValueError("byte count does not match indexed metadata")
        return self
