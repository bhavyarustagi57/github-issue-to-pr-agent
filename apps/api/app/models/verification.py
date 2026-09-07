from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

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
from app.models.orchestration_checkpoint import OrchestrationCheckpoint


class VerificationAttempt(TimestampMixin, Base):
    """One fenced verification or diagnosis delivery; accepted repairs remain immutable history."""

    __tablename__ = "verification_attempts"
    __table_args__ = (
        UniqueConstraint("checkpoint_id", name="uq_verification_checkpoint"),
        UniqueConstraint("run_id", "generation", "attempt", name="uq_verification_identity"),
        CheckConstraint("stage IN ('VERIFYING', 'REPAIRING')", name="verification_stage"),
        CheckConstraint(
            "repair_number >= 0 AND repair_number <= 3", name="verification_repair_bound"
        ),
        CheckConstraint(
            "generation > 0 AND attempt > 0 AND attempt <= 5", name="verification_delivery_bound"
        ),
        CheckConstraint(
            "status IN ('PENDING','RUNNING','COMPLETED','FAILED','CANCELLED','STALE')",
            name="verification_status",
        ),
        CheckConstraint(
            "result IS NULL OR result IN ('PASS','FAIL','BLOCKED','CANCELLED','STALE')",
            name="verification_result",
        ),
        Index("ix_verification_run_generation", "run_id", "generation", "attempt"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    implementation_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("implementation_attempts.id", ondelete="CASCADE")
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT")
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("verification_attempts.id", ondelete="RESTRICT")
    )
    generation: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer)
    stage: Mapped[str] = mapped_column(String(16))
    repair_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    result: Mapped[str | None] = mapped_column(String(16))
    execution_id: Mapped[uuid.UUID | None] = mapped_column()
    sandbox_session_id: Mapped[uuid.UUID | None] = mapped_column()
    target_status: Mapped[str] = mapped_column(String(24), default="NOT_IDENTIFIABLE")
    workspace_before: Mapped[str | None] = mapped_column(String(64))
    workspace_after: Mapped[str | None] = mapped_column(String(64))
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    stop_code: Mapped[str | None] = mapped_column(String(100))
    discovery_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    repair_artifact: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    telemetry_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checkpoint: Mapped[OrchestrationCheckpoint] = relationship()
