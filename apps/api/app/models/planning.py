import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.orchestration_checkpoint import OrchestrationCheckpoint


class PlanningArtifactRecord(TimestampMixin, Base):
    __tablename__ = "planning_artifacts"
    __table_args__ = (
        UniqueConstraint("checkpoint_id", name="uq_planning_artifacts_checkpoint_id"),
        UniqueConstraint("run_id", "generation", "attempt", name="uq_planning_artifacts_identity"),
        CheckConstraint("generation > 0", name="planning_artifact_generation_positive"),
        CheckConstraint("attempt > 0", name="planning_artifact_attempt_positive"),
        CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="planning_artifact_base_sha"),
        CheckConstraint(
            "repository_index_digest ~ '^[0-9a-f]{64}$'",
            name="planning_artifact_index_digest",
        ),
        CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name="planning_artifact_context_digest"
        ),
        CheckConstraint("artifact_digest ~ '^[0-9a-f]{64}$'", name="planning_artifact_digest"),
        Index("ix_planning_artifacts_run_created", "run_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), nullable=False
    )
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    base_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    repository_index_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    context_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    run: Mapped["AgentRun"] = relationship(back_populates="planning_artifacts")
    checkpoint: Mapped["OrchestrationCheckpoint"] = relationship()


class PlannerToolCall(TimestampMixin, Base):
    __tablename__ = "planner_tool_calls"
    __table_args__ = (
        UniqueConstraint(
            "checkpoint_id",
            "execution_id",
            "sequence",
            name="uq_planner_tool_calls_sequence",
        ),
        CheckConstraint("sequence > 0", name="planner_tool_call_sequence_positive"),
        CheckConstraint("round_number > 0", name="planner_tool_call_round_positive"),
        CheckConstraint("latency_ms >= 0", name="planner_tool_call_latency_nonnegative"),
        CheckConstraint(
            "status IN ('COMPLETED', 'REJECTED', 'FAILED')",
            name="planner_tool_call_status",
        ),
        Index("ix_planner_tool_calls_run_sequence", "run_id", "sequence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="CASCADE"), nullable=False
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    call_id: Mapped[str] = mapped_column(String(255), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    arguments_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_digest: Mapped[str | None] = mapped_column(String(64))
    activity_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class PlannerModelCall(TimestampMixin, Base):
    __tablename__ = "planner_model_calls"
    __table_args__ = (
        UniqueConstraint(
            "checkpoint_id",
            "execution_id",
            "round_number",
            name="uq_planner_model_calls_round",
        ),
        CheckConstraint("round_number > 0", name="planner_model_call_round_positive"),
        Index("ix_planner_model_calls_run_round", "run_id", "round_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="CASCADE"), nullable=False
    )
    execution_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    round_number: Mapped[int] = mapped_column(Integer, nullable=False)
    telemetry_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
