import json
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.domain.run_lifecycle import AgentRunState


class RunCreatedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["synthetic_infrastructure", "repository_analysis"]
    state: Literal[AgentRunState.CREATED]
    version: int = Field(gt=0)
    preparation_id: uuid.UUID | None = None
    base_sha: str | None = Field(default=None, pattern=r"^[0-9a-f]{40}$")

    @model_validator(mode="after")
    def require_analysis_binding(self) -> "RunCreatedPayload":
        if self.kind == "repository_analysis" and (
            self.preparation_id is None or self.base_sha is None
        ):
            raise ValueError("repository analysis runs require immutable preparation binding")
        if self.kind == "synthetic_infrastructure" and (
            self.preparation_id is not None or self.base_sha is not None
        ):
            raise ValueError("synthetic runs cannot carry repository bindings")
        return self


class RunStateChangedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_state: AgentRunState
    current_state: AgentRunState
    reason_code: str | None = Field(default=None, max_length=100)
    version: int = Field(gt=0)
    logical_job_id: uuid.UUID
    attempt: int = Field(gt=0)


class AnalysisEventPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    milestone: Literal[
        "QUEUED",
        "SCANNING",
        "INDEX_READY",
        "CONTEXT_READY",
        "ANALYSIS_READY",
        "FAILED",
        "CANCELLED",
    ]
    status: Literal["PENDING", "RUNNING", "READY", "PARTIAL", "FAILED", "CANCELLED"]
    analysis_version: int = Field(gt=0)
    attempt: int = Field(gt=0, le=3)
    index_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    context_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    partial: bool = False
    weak_evidence: bool = False
    error_code: str | None = Field(default=None, max_length=100)


class OrchestrationEventPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: AgentRunState
    status: Literal[
        "PENDING",
        "RUNNING",
        "COMPLETED",
        "RETRYABLE_FAILED",
        "FAILED",
        "CANCELLED",
        "WAITING_CAPABILITY",
    ]
    generation: int = Field(gt=0)
    attempt: int = Field(gt=0, le=5)
    run_version: int = Field(gt=0)
    work_completed: bool = False
    retryable: bool = False
    error_code: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[A-Z][A-Z0-9_]{1,99}$",
    )
    capability: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    detail_code: str | None = Field(
        default=None,
        max_length=100,
        pattern=r"^[A-Z][A-Z0-9_]{1,99}$",
    )


class ExecutionCommandEventPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    implementation_attempt_id: uuid.UUID
    command_id: uuid.UUID
    sequence: int = Field(gt=0, le=5)
    kind: Literal["INSTALL", "BUILD", "LINT", "TEST"]
    status: Literal["STARTED", "COMPLETED"]
    exit_code: int | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    timed_out: bool = False
    output_truncated: bool = False
    failure_code: str | None = Field(default=None, max_length=100)


class ExecutionOutputEventPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    implementation_attempt_id: uuid.UUID
    command_id: uuid.UUID
    command_sequence: int = Field(gt=0, le=5)
    chunk_sequence: int = Field(gt=0)
    stream: Literal["stdout", "stderr"]
    content: str = Field(min_length=1, max_length=16_384)
    byte_count: int = Field(gt=0, le=16_384)


EventPayload = Annotated[
    RunCreatedPayload
    | RunStateChangedPayload
    | AnalysisEventPayload
    | OrchestrationEventPayload
    | ExecutionCommandEventPayload
    | ExecutionOutputEventPayload,
    Field(union_mode="left_to_right"),
]


class RunEventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    event_id: str = Field(pattern=r"^evt_[0-9a-f]{32}$")
    run_id: uuid.UUID
    sequence: int = Field(gt=0)
    occurred_at: datetime
    stage: AgentRunState | None
    payload: dict[str, object]


_PAYLOAD_ADAPTERS: dict[
    str,
    TypeAdapter[
        RunCreatedPayload
        | RunStateChangedPayload
        | AnalysisEventPayload
        | OrchestrationEventPayload
        | ExecutionCommandEventPayload
        | ExecutionOutputEventPayload
    ],
] = {
    "run.created": TypeAdapter(RunCreatedPayload),
    "run.state_changed": TypeAdapter(RunStateChangedPayload),
    "analysis.queued": TypeAdapter(AnalysisEventPayload),
    "analysis.started": TypeAdapter(AnalysisEventPayload),
    "analysis.indexed": TypeAdapter(AnalysisEventPayload),
    "analysis.context_selected": TypeAdapter(AnalysisEventPayload),
    "analysis.completed": TypeAdapter(AnalysisEventPayload),
    "analysis.failed": TypeAdapter(AnalysisEventPayload),
    "analysis.cancelled": TypeAdapter(AnalysisEventPayload),
    "orchestration.queued": TypeAdapter(OrchestrationEventPayload),
    "orchestration.started": TypeAdapter(OrchestrationEventPayload),
    "orchestration.checkpointed": TypeAdapter(OrchestrationEventPayload),
    "orchestration.retry_scheduled": TypeAdapter(OrchestrationEventPayload),
    "orchestration.recovered": TypeAdapter(OrchestrationEventPayload),
    "orchestration.failed": TypeAdapter(OrchestrationEventPayload),
    "orchestration.cancelled": TypeAdapter(OrchestrationEventPayload),
    "plan.ready": TypeAdapter(OrchestrationEventPayload),
    "implementation.executed": TypeAdapter(OrchestrationEventPayload),
    "verification.passed": TypeAdapter(OrchestrationEventPayload),
    "verification.failed": TypeAdapter(OrchestrationEventPayload),
    "repair.applied": TypeAdapter(OrchestrationEventPayload),
    "execution.command_started": TypeAdapter(ExecutionCommandEventPayload),
    "execution.command_completed": TypeAdapter(ExecutionCommandEventPayload),
    "execution.output": TypeAdapter(ExecutionOutputEventPayload),
}


def event_id_for_sse(event_id: uuid.UUID) -> str:
    return f"evt_{event_id.hex}"


def event_id_from_sse(value: str) -> uuid.UUID:
    if not value.startswith("evt_") or len(value) != 36:
        raise ValueError("invalid event cursor")
    return uuid.UUID(hex=value[4:])


def validate_event_payload(
    event_name: str,
    payload: BaseModel | dict[str, object],
    *,
    max_bytes: int,
) -> dict[str, object]:
    try:
        adapter = _PAYLOAD_ADAPTERS[event_name]
    except KeyError as exc:
        raise ValueError("unsupported event name") from exc
    value = payload.model_dump(mode="json") if isinstance(payload, BaseModel) else payload
    validated = adapter.validate_python(value).model_dump(
        mode="json", exclude_none=event_name == "run.created"
    )
    encoded = json.dumps(validated, separators=(",", ":"), ensure_ascii=True).encode()
    if len(encoded) > max_bytes:
        raise ValueError("event payload exceeds configured byte limit")
    return validated
