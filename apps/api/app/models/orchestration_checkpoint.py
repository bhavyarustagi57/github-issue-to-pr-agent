import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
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
    from app.models.run_job import RunJob


class OrchestrationCheckpointStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    RETRYABLE_FAILED = "RETRYABLE_FAILED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    WAITING_CAPABILITY = "WAITING_CAPABILITY"


class OrchestrationCheckpoint(TimestampMixin, Base):
    """Bounded canonical evidence for one orchestration stage attempt."""

    __tablename__ = "orchestration_checkpoints"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "stage",
            "generation",
            "attempt",
            name="uq_orchestration_checkpoints_identity",
        ),
        UniqueConstraint("job_id", name="uq_orchestration_checkpoints_job_id"),
        CheckConstraint("generation > 0", name="orchestration_generation_positive"),
        CheckConstraint("attempt > 0", name="orchestration_attempt_positive"),
        CheckConstraint("run_version > 0", name="orchestration_run_version_positive"),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'COMPLETED', 'RETRYABLE_FAILED', "
            "'FAILED', 'CANCELLED', 'WAITING_CAPABILITY')",
            name="orchestration_checkpoint_status",
        ),
        Index(
            "ix_orchestration_checkpoints_run_generation",
            "run_id",
            "generation",
            "attempt",
        ),
        Index(
            "ix_orchestration_checkpoints_status_updated",
            "status",
            "updated_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    run_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default=OrchestrationCheckpointStatus.PENDING, nullable=False
    )
    work_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retryable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(100))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped["AgentRun"] = relationship(back_populates="orchestration_checkpoints")
    job: Mapped["RunJob"] = relationship()
