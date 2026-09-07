import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.domain.run_lifecycle import AgentRunState

__all__ = ["AgentRun", "AgentRunState"]

if TYPE_CHECKING:
    from app.models.execution import ImplementationAttempt
    from app.models.issue_preparation import IssuePreparation
    from app.models.orchestration_checkpoint import OrchestrationCheckpoint
    from app.models.planning import PlanningArtifactRecord
    from app.models.repository import Repository
    from app.models.repository_analysis import RepositoryAnalysis
    from app.models.run_issue_snapshot import RunIssueSnapshot
    from app.models.user import User


_STATE_VALUES = ", ".join(f"'{state.value}'" for state in AgentRunState)


class AgentRun(TimestampMixin, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(f"state IN ({_STATE_VALUES})", name="agent_run_state"),
        CheckConstraint("version > 0", name="agent_run_version_positive"),
        CheckConstraint("event_sequence >= 0", name="agent_run_event_sequence_nonnegative"),
        CheckConstraint(
            "orchestration_generation >= 0",
            name="agent_run_orchestration_generation_nonnegative",
        ),
        CheckConstraint(
            "current_attempt IS NULL OR current_attempt > 0",
            name="agent_run_current_attempt_positive",
        ),
        Index("ix_agent_runs_user_id_created_at", "user_id", "created_at"),
        Index("ix_agent_runs_repository_id_created_at", "repository_id", "created_at"),
        Index("ix_agent_runs_state_updated_at", "state", "updated_at"),
        Index("ix_agent_runs_preparation_created_at", "issue_preparation_id", "created_at"),
        Index(
            "uq_agent_runs_user_idempotency_key",
            "user_id",
            "idempotency_key_hash",
            unique=True,
            postgresql_where=text("idempotency_key_hash IS NOT NULL"),
        ),
        CheckConstraint(
            "idempotency_key_hash IS NULL OR idempotency_key_hash ~ '^[0-9a-f]{64}$'",
            name="agent_run_idempotency_key_hash",
        ),
        Index(
            "ix_agent_runs_cancel_requested_at",
            "cancel_requested_at",
            postgresql_where=text("cancel_requested_at IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), nullable=False
    )
    issue_preparation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("issue_preparations.id", ondelete="RESTRICT")
    )
    idempotency_key_hash: Mapped[str | None] = mapped_column(String(64))
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(32), default=AgentRunState.CREATED, nullable=False)
    state_reason_code: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    event_sequence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    orchestration_generation: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(100))
    current_attempt: Mapped[int | None] = mapped_column(Integer)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_category: Mapped[str | None] = mapped_column(String(100))
    failure_summary: Mapped[str | None] = mapped_column(String(1000))

    user: Mapped["User"] = relationship(
        back_populates="agent_runs",
        foreign_keys=[user_id],
    )
    cancel_requested_by: Mapped["User | None"] = relationship(
        back_populates="cancelled_runs",
        foreign_keys=[cancel_requested_by_user_id],
    )
    repository: Mapped["Repository"] = relationship(back_populates="agent_runs")
    issue_preparation: Mapped["IssuePreparation | None"] = relationship()
    repository_analysis: Mapped["RepositoryAnalysis | None"] = relationship(
        back_populates="run", uselist=False
    )
    issue_snapshot: Mapped["RunIssueSnapshot | None"] = relationship(
        back_populates="run", uselist=False
    )
    orchestration_checkpoints: Mapped[list["OrchestrationCheckpoint"]] = relationship(
        back_populates="run"
    )
    planning_artifacts: Mapped[list["PlanningArtifactRecord"]] = relationship(back_populates="run")
    implementation_attempts: Mapped[list["ImplementationAttempt"]] = relationship(
        back_populates="run"
    )
