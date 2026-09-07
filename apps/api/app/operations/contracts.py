from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DiagnosticModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LifecycleDiagnostic(DiagnosticModel):
    state: str
    reason_code: str | None
    run_version: int
    generation: int
    current_step: str | None
    current_attempt: int | None
    event_sequence: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
    duration_ms: int | None
    cancel_requested: bool
    failure_code: str | None


class EventDiagnostic(DiagnosticModel):
    sequence: int
    event: str
    stage: str | None
    occurred_at: datetime


class WorkDiagnostic(DiagnosticModel):
    job_id: uuid.UUID
    checkpoint_id: uuid.UUID | None
    request_id: str
    stage: str
    generation: int
    attempt: int
    run_version: int
    status: str
    delivery_count: int
    retryable: bool
    stale_lease: bool
    error_code: str | None
    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None


class ProviderDiagnostic(DiagnosticModel):
    call_count: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    cached_input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: Decimal | None = Field(default=None, ge=0)
    cost_source: str | None
    error_codes: list[str] = Field(max_length=20)


class ExecutionDiagnostic(DiagnosticModel):
    implementation_attempts: int = Field(ge=0)
    sandbox_sessions: int = Field(ge=0)
    commands: int = Field(ge=0)
    timed_out_commands: int = Field(ge=0)
    truncated_commands: int = Field(ge=0)
    command_failure_codes: list[str] = Field(max_length=20)


class VerificationDiagnostic(DiagnosticModel):
    attempts: int = Field(ge=0)
    repair_attempts: int = Field(ge=0)
    max_repair_attempts: int = Field(ge=1)
    latest_result: str | None
    latest_stop_code: str | None


class PublicationDiagnostic(DiagnosticModel):
    review_ready: bool
    approval_decision: str | None
    operation_id: uuid.UUID | None
    status: str | None
    confirmed_step: str | None
    last_error_code: str | None
    last_reconciled_at: datetime | None
    pr_number: int | None
    pr_url: str | None


class RunDiagnostic(DiagnosticModel):
    run_id: uuid.UUID
    repository_id: uuid.UUID
    generated_at: datetime
    lifecycle: LifecycleDiagnostic
    events: list[EventDiagnostic] = Field(max_length=50)
    events_truncated: bool
    work: list[WorkDiagnostic] = Field(max_length=30)
    work_truncated: bool
    provider: ProviderDiagnostic
    execution: ExecutionDiagnostic
    verification: VerificationDiagnostic
    publication: PublicationDiagnostic
