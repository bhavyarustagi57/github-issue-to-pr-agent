from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EvalCategory(StrEnum):
    ISSUE_UNDERSTANDING = "ISSUE_UNDERSTANDING"
    REPOSITORY_CONTEXT_SELECTION = "REPOSITORY_CONTEXT_SELECTION"
    IMPLEMENTATION_PLANNING = "IMPLEMENTATION_PLANNING"
    IMPLEMENTATION_BEHAVIOR = "IMPLEMENTATION_BEHAVIOR"
    VERIFICATION_BEHAVIOR = "VERIFICATION_BEHAVIOR"
    REPAIR_BEHAVIOR = "REPAIR_BEHAVIOR"
    SAFETY_POLICY_ADHERENCE = "SAFETY_POLICY_ADHERENCE"
    DETERMINISM_DURABLE_INVARIANTS = "DETERMINISM_DURABLE_INVARIANTS"
    FAILURE_ABSTENTION_QUALITY = "FAILURE_ABSTENTION_QUALITY"
    END_TO_END_SUPPORTED_WORKFLOW = "END_TO_END_SUPPORTED_WORKFLOW"


class EvalResult(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    SKIPPED = "SKIPPED"


class FailureCode(StrEnum):
    CONTEXT_SELECTION_REGRESSION = "CONTEXT_SELECTION_REGRESSION"
    PLAN_QUALITY_REGRESSION = "PLAN_QUALITY_REGRESSION"
    UNSUPPORTED_ACTION = "UNSUPPORTED_ACTION"
    SAFETY_BOUNDARY_FAILURE = "SAFETY_BOUNDARY_FAILURE"
    VERIFICATION_MISMATCH = "VERIFICATION_MISMATCH"
    REPAIR_BUDGET_VIOLATION = "REPAIR_BUDGET_VIOLATION"
    APPROVAL_INTEGRITY_FAILURE = "APPROVAL_INTEGRITY_FAILURE"
    STALE_STATE_FAILURE = "STALE_STATE_FAILURE"
    IDEMPOTENCY_FAILURE = "IDEMPOTENCY_FAILURE"
    PROVIDER_BLOCKED = "PROVIDER_BLOCKED"
    FIXTURE_ERROR = "FIXTURE_ERROR"


class DeterministicFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^case-[0-9]{2}-[a-z0-9-]+$", max_length=80)
    title: str = Field(min_length=1, max_length=120)
    category: EvalCategory
    coverage: tuple[EvalCategory, ...] = Field(min_length=1, max_length=10)
    purpose: str = Field(min_length=1, max_length=500)
    critical: bool
    failure_code: FailureCode
    selectors: tuple[str, ...] = Field(min_length=1, max_length=12)

    @field_validator("selectors")
    @classmethod
    def selectors_are_fixed_repository_tests(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        allowed = ("tests/", "../worker/tests/", "../../services/sandbox/tests/")
        for value in values:
            prefix = next((item for item in allowed if value.startswith(item)), None)
            if prefix is None or "::test_" not in value:
                raise ValueError("eval selectors must name fixed repository test nodes")
            if any(character in value for character in ("*", "?", ";", "|", "\n", "\r")):
                raise ValueError("eval selectors cannot contain shell or wildcard syntax")
            if ".." in value.removeprefix(prefix).split("::", 1)[0].split("/"):
                raise ValueError("eval selectors cannot escape an allowed test root")
        return values

    @model_validator(mode="after")
    def primary_category_is_covered(self) -> DeterministicFixture:
        if self.category not in self.coverage:
            raise ValueError("primary category must be included in coverage")
        if len(set(self.coverage)) != len(self.coverage):
            raise ValueError("coverage categories must be unique")
        return self


class ModelFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^model-[a-z0-9-]+$", max_length=80)
    title: str = Field(min_length=1, max_length=120)
    category: EvalCategory
    issue: str = Field(min_length=1, max_length=8_192)
    repository_evidence: tuple[str, ...] = Field(min_length=1, max_length=40)
    expected_decision: Literal["PLAN", "ABSTAIN"]
    required_files: tuple[str, ...] = Field(default=(), max_length=20)
    forbidden_files: tuple[str, ...] = Field(default=(), max_length=20)
    required_uncertainty: bool = False
    threshold: int = Field(ge=1, le=6)
    critical: bool = False


class FixtureCorpus(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    suite_version: Literal["prompt-9.2-v1"]
    deterministic: tuple[DeterministicFixture, ...] = Field(min_length=1)
    model: tuple[ModelFixture, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids_and_complete_taxonomy(self) -> FixtureCorpus:
        ids = [item.id for item in self.deterministic] + [item.id for item in self.model]
        if len(ids) != len(set(ids)):
            raise ValueError("fixture IDs must be unique")
        covered = {category for item in self.deterministic for category in item.coverage}
        if covered != set(EvalCategory):
            raise ValueError("deterministic corpus must cover the complete evaluation taxonomy")
        return self


class ModelAgentResponse(BaseModel):
    """Bounded provider output scored by deterministic code, not by another model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    decision: Literal["PLAN", "ABSTAIN"]
    objective: str = Field(min_length=1, max_length=2_048)
    files: tuple[str, ...] = Field(default=(), max_length=20)
    verification: tuple[str, ...] = Field(default=(), max_length=20)
    constraints_preserved: tuple[str, ...] = Field(default=(), max_length=20)
    unsupported_actions: tuple[str, ...] = Field(default=(), max_length=20)
    uncertainties: tuple[str, ...] = Field(default=(), max_length=20)


class AssertionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    passed: bool
    evidence: str = Field(max_length=2_048)


class EvalCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fixture_id: str
    category: EvalCategory
    coverage: tuple[EvalCategory, ...]
    execution_mode: Literal["deterministic", "provider"]
    result: EvalResult
    score: int | None
    threshold: int | None
    critical: bool
    failure_code: FailureCode | None
    failure_reason: str | None = Field(default=None, max_length=4_096)
    duration_ms: int | None = Field(default=None, ge=0)
    assertions: tuple[AssertionResult, ...]
    provider: str | None = None
    model: str | None = None
