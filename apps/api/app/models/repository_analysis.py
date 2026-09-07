import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.issue_preparation import IssuePreparation
    from app.models.repository import Repository


class RepositoryAnalysisStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    READY = "READY"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RepositoryAnalysis(TimestampMixin, Base):
    """Canonical run-bound Phase 4 artifacts and progress."""

    __tablename__ = "repository_analyses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'READY', 'PARTIAL', 'FAILED', 'CANCELLED')",
            name="repository_analysis_status",
        ),
        CheckConstraint("version > 0", name="repository_analysis_version_positive"),
        CheckConstraint("attempt > 0", name="repository_analysis_attempt_positive"),
        CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="repository_analysis_base_sha"),
        Index("ix_repository_analyses_repository_created", "repository_id", "created_at"),
        Index("ix_repository_analyses_status_updated", "status", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    preparation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("issue_preparations.id", ondelete="RESTRICT"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), nullable=False
    )
    base_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default=RepositoryAnalysisStatus.PENDING, nullable=False
    )
    current_stage: Mapped[str] = mapped_column(String(64), default="QUEUED", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    index_artifact: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    context_artifact: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    index_digest: Mapped[str | None] = mapped_column(String(64))
    context_digest: Mapped[str | None] = mapped_column(String(64))
    failure_code: Mapped[str | None] = mapped_column(String(100))
    failure_summary: Mapped[str | None] = mapped_column(String(500))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped["AgentRun"] = relationship(back_populates="repository_analysis")
    preparation: Mapped["IssuePreparation"] = relationship()
    repository: Mapped["Repository"] = relationship()
