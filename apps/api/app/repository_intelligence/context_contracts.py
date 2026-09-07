from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.repository_intelligence.contracts import FileClassification, RepositoryIndexStatus

if TYPE_CHECKING:
    from app.models import IssuePreparation


class ContextSelectionStatus(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"


class ConfidenceLevel(StrEnum):
    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class RetrievalSignalKind(StrEnum):
    EXACT_PATH = "EXACT_PATH"
    EXACT_FILENAME = "EXACT_FILENAME"
    SYMBOL = "SYMBOL"
    PATH_TERMS = "PATH_TERMS"
    MODULE_TERMS = "MODULE_TERMS"
    EXTENSION = "EXTENSION"
    FRAMEWORK = "FRAMEWORK"
    FILE_ROLE = "FILE_ROLE"
    REFERENCE_NEIGHBOR = "REFERENCE_NEIGHBOR"
    DEPENDENT_NEIGHBOR = "DEPENDENT_NEIGHBOR"
    TEST_PROXIMITY = "TEST_PROXIMITY"
    PACKAGE_PROXIMITY = "PACKAGE_PROXIMITY"
    STRUCTURAL_FALLBACK = "STRUCTURAL_FALLBACK"


class PreparedIssueContext(BaseModel):
    """Canonical issue/preparation identity supplied by the trusted application layer."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    preparation_id: UUID
    repository_id: UUID
    github_issue_id: int = Field(gt=0)
    issue_number: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=1_024)
    body: str | None = Field(default=None, max_length=65_536)
    labels: list[Annotated[str, Field(min_length=1, max_length=255)]] = Field(
        default_factory=list, max_length=100
    )
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")

    @classmethod
    def from_record(cls, preparation: IssuePreparation) -> PreparedIssueContext:
        return cls(
            preparation_id=preparation.id,
            repository_id=preparation.repository_id,
            github_issue_id=preparation.github_issue_id,
            issue_number=preparation.issue_number,
            title=preparation.issue_title,
            body=preparation.issue_body,
            labels=preparation.issue_labels,
            base_sha=preparation.base_sha,
        )


class RetrievalWeights(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    exact_path: int = Field(default=1_000, ge=0, le=10_000)
    exact_filename: int = Field(default=700, ge=0, le=10_000)
    symbol_match: int = Field(default=500, ge=0, le=10_000)
    path_term: int = Field(default=80, ge=0, le=10_000)
    module_term: int = Field(default=70, ge=0, le=10_000)
    extension_match: int = Field(default=40, ge=0, le=10_000)
    framework_match: int = Field(default=220, ge=0, le=10_000)
    role_match: int = Field(default=160, ge=0, le=10_000)
    reference_neighbor: int = Field(default=180, ge=0, le=10_000)
    reverse_reference_neighbor: int = Field(default=120, ge=0, le=10_000)
    test_proximity: int = Field(default=240, ge=0, le=10_000)
    package_proximity: int = Field(default=80, ge=0, le=10_000)


class ContextRetrievalConfig(BaseModel):
    """Central deterministic ranking, selection, and expansion policy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_issue_terms: int = Field(default=64, ge=1, le=512)
    max_candidates: int = Field(default=100, ge=1, le=1_000)
    max_selected_files: int = Field(default=12, ge=1, le=100)
    max_selected_bytes: int = Field(default=524_288, ge=1_024, le=20_971_520)
    max_estimated_tokens: int = Field(default=131_072, ge=256, le=5_242_880)
    bytes_per_estimated_token: int = Field(default=4, ge=1, le=16)
    max_expansion_seeds: int = Field(default=6, ge=1, le=50)
    max_neighbors_per_seed: int = Field(default=4, ge=1, le=50)
    max_expansion_edges: int = Field(default=24, ge=1, le=500)
    max_relationship_files: int = Field(default=1_000, ge=1, le=10_000)
    max_signals_per_candidate: int = Field(default=8, ge=1, le=50)
    max_weak_fallback_files: int = Field(default=3, ge=1, le=20)
    medium_confidence_score: int = Field(default=300, ge=1, le=100_000)
    high_confidence_score: int = Field(default=700, ge=1, le=100_000)
    weights: RetrievalWeights = Field(default_factory=RetrievalWeights)

    @model_validator(mode="after")
    def validate_confidence_thresholds(self) -> ContextRetrievalConfig:
        if self.high_confidence_score <= self.medium_confidence_score:
            raise ValueError("high confidence threshold must exceed medium threshold")
        return self


class IssueRetrievalSignals(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    terms: list[str]
    identifiers: list[str]
    explicit_paths: list[str]
    explicit_filenames: list[str]
    extensions: list[str]
    test_intent: bool
    config_intent: bool
    manifest_intent: bool


class RankingSignal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: RetrievalSignalKind
    value: str = Field(max_length=1_024)
    contribution: int = Field(ge=0)


class RankedContextCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str
    blob_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    classification: FileClassification
    package_root: str | None
    rank: int = Field(ge=1)
    relevance_score: int = Field(ge=0)
    confidence: ConfidenceLevel
    confidence_score: float = Field(ge=0.0, le=1.0)
    relevance_reason: str = Field(min_length=1, max_length=512)
    principal_signals: list[RankingSignal]
    expanded: bool
    expansion_sources: list[str]
    estimated_bytes: int = Field(ge=0)
    estimated_tokens: int = Field(ge=1)
    selected: bool


class SelectedContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    selection_order: int = Field(ge=1)
    path: str
    blob_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    rank: int = Field(ge=1)
    relevance_score: int = Field(ge=0)
    confidence: ConfidenceLevel
    relevance_reason: str = Field(min_length=1, max_length=512)
    principal_signals: list[RankingSignal]
    estimated_bytes: int = Field(ge=0)
    estimated_tokens: int = Field(ge=1)


class ContextBudgetUsage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_files: int = Field(ge=1)
    max_bytes: int = Field(ge=1)
    max_estimated_tokens: int = Field(ge=1)
    files_considered: int = Field(ge=0)
    candidates_ranked: int = Field(ge=0)
    files_selected: int = Field(ge=0)
    files_excluded_by_budget: int = Field(ge=0)
    selected_bytes: int = Field(ge=0)
    selected_estimated_tokens: int = Field(ge=0)
    remaining_files: int = Field(ge=0)
    remaining_bytes: int = Field(ge=0)
    remaining_estimated_tokens: int = Field(ge=0)
    truncated: bool


class ExpansionStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seed_count: int = Field(ge=0)
    relationships_considered: int = Field(ge=0)
    candidates_added: int = Field(ge=0)
    expanded_paths: list[str]
    limit_reached: bool


class ContextRetrievalStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    direct_candidates: int = Field(ge=0)
    candidates_before_limit: int = Field(ge=0)
    duration_ms: int = Field(ge=0)


class ContextRetrievalArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    strategy_version: Literal["issue-context-v1"] = "issue-context-v1"
    preparation_id: UUID
    repository_id: UUID
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    github_issue_id: int = Field(gt=0)
    issue_number: int = Field(gt=0)
    issue_content_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    repository_index_schema_version: Literal[1]
    repository_index_analyzer_version: Literal["repository-index-v1"]
    repository_index_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_index_status: RepositoryIndexStatus
    config: ContextRetrievalConfig
    issue_signals: IssueRetrievalSignals
    status: ContextSelectionStatus
    partial_reasons: list[str]
    weak_evidence: bool
    ranked_candidates: list[RankedContextCandidate]
    selected_context: list[SelectedContextItem]
    budget: ContextBudgetUsage
    expansion: ExpansionStatistics
    statistics: ContextRetrievalStatistics
    result_digest: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_rank_and_selection_consistency(self) -> ContextRetrievalArtifact:
        if [item.rank for item in self.ranked_candidates] != list(
            range(1, len(self.ranked_candidates) + 1)
        ):
            raise ValueError("candidate ranks must be contiguous")
        selected_candidates = [item.path for item in self.ranked_candidates if item.selected]
        selected_items = [item.path for item in self.selected_context]
        if selected_candidates != selected_items:
            raise ValueError("selected context does not match ranked candidates")
        if self.budget.files_selected != len(self.selected_context):
            raise ValueError("selected context count does not match budget")
        return self
