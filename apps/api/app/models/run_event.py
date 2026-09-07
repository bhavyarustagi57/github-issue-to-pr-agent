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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.run_job import RunJob


class RunEvent(Base):
    __tablename__ = "run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "sequence", name="uq_run_events_run_sequence"),
        UniqueConstraint("logical_job_id", "event_name", name="uq_run_events_job_event_name"),
        CheckConstraint("sequence > 0", name="run_events_sequence_positive"),
        CheckConstraint("schema_version > 0", name="run_events_schema_version_positive"),
        Index("ix_run_events_run_id_occurred_at", "run_id", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    logical_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run_jobs.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    event_name: Mapped[str] = mapped_column(String(100), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )

    run: Mapped["AgentRun"] = relationship()
    logical_job: Mapped["RunJob | None"] = relationship(back_populates="events")
    outbox: Mapped["EventOutbox"] = relationship(back_populates="event", uselist=False)


class EventOutbox(Base):
    __tablename__ = "event_outbox"
    __table_args__ = (
        CheckConstraint("publish_attempts >= 0", name="event_outbox_attempts_nonnegative"),
        Index(
            "ix_event_outbox_pending",
            "available_at",
            postgresql_where=text("published_at IS NULL"),
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run_events.id", ondelete="CASCADE"), primary_key=True
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    publish_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error_code: Mapped[str | None] = mapped_column(String(100))

    event: Mapped[RunEvent] = relationship(back_populates="outbox")
