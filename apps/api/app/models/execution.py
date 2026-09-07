from __future__ import annotations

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
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.orchestration_checkpoint import OrchestrationCheckpoint
    from app.models.planning import PlanningArtifactRecord


class ImplementationAttempt(TimestampMixin, Base):
    __tablename__ = "implementation_attempts"
    __table_args__ = (
        UniqueConstraint("checkpoint_id", name="uq_implementation_attempt_checkpoint"),
        UniqueConstraint("sandbox_session_id", name="uq_implementation_attempt_sandbox_session"),
        UniqueConstraint(
            "run_id", "generation", "attempt", name="uq_implementation_attempt_identity"
        ),
        CheckConstraint("generation > 0", name="impl_attempt_generation_positive"),
        CheckConstraint("attempt > 0", name="impl_attempt_number_positive"),
        CheckConstraint("run_version > 0", name="impl_attempt_run_version_positive"),
        CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="implementation_attempt_base_sha"),
        CheckConstraint("proposal_digest ~ '^[0-9a-f]{64}$'", name="impl_attempt_proposal_digest"),
        CheckConstraint(
            "source_archive_digest IS NULL OR source_archive_digest ~ '^[0-9a-f]{64}$'",
            name="implementation_attempt_source_digest",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'APPLIED', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="implementation_attempt_status",
        ),
        Index("ix_implementation_attempts_run_created", "run_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), nullable=False
    )
    preparation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("issue_preparations.id", ondelete="RESTRICT"), nullable=False
    )
    planning_artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("planning_artifacts.id", ondelete="RESTRICT"), nullable=False
    )
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT"), nullable=False
    )
    sandbox_session_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    run_version: Mapped[int] = mapped_column(Integer, nullable=False)
    base_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    proposal_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    source_archive_digest: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    discovery_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped[AgentRun] = relationship(back_populates="implementation_attempts")
    planning_artifact: Mapped[PlanningArtifactRecord] = relationship()
    checkpoint: Mapped[OrchestrationCheckpoint] = relationship()
    commands: Mapped[list[ExecutionCommand]] = relationship(back_populates="implementation_attempt")


class ExecutionCommand(TimestampMixin, Base):
    __tablename__ = "execution_commands"
    __table_args__ = (
        Index(
            "uq_execution_commands_sequence",
            "implementation_attempt_id",
            "sequence",
            unique=True,
            postgresql_where=text("verification_attempt_id IS NULL"),
        ),
        Index(
            "uq_execution_commands_kind",
            "implementation_attempt_id",
            "kind",
            unique=True,
            postgresql_where=text("verification_attempt_id IS NULL"),
        ),
        UniqueConstraint(
            "verification_attempt_id", "sequence", name="uq_verification_command_sequence"
        ),
        CheckConstraint(
            "sequence > 0 AND ((verification_attempt_id IS NULL AND sequence <= 4) OR "
            "(verification_attempt_id IS NOT NULL AND sequence <= 5))",
            name="execution_command_sequence_positive",
        ),
        CheckConstraint(
            "verification_scope IN ('INITIAL','INSTALL','TARGETED','FULL')", name="execution_scope"
        ),
        CheckConstraint("cwd = '.'", name="execution_command_root_cwd"),
        CheckConstraint(
            "package_manager IN ('npm', 'pnpm')", name="execution_command_package_manager"
        ),
        CheckConstraint(
            "kind IN ('INSTALL', 'BUILD', 'LINT', 'TEST')", name="execution_command_kind"
        ),
        CheckConstraint(
            "classification IN ('SAFE_DEFAULT', 'ELEVATED')",
            name="execution_command_classification",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'COMPLETED')", name="execution_command_status"
        ),
        CheckConstraint(
            "stdout_bytes >= 0 AND stderr_bytes >= 0 AND stdout_bytes + stderr_bytes <= 4194304",
            name="execution_command_output_nonnegative",
        ),
        Index("ix_execution_commands_attempt_sequence", "implementation_attempt_id", "sequence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    implementation_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("implementation_attempts.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    verification_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("verification_attempts.id", ondelete="CASCADE")
    )
    verification_scope: Mapped[str] = mapped_column(
        String(16), default="INITIAL", server_default="INITIAL"
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    classification: Mapped[str] = mapped_column(String(16), nullable=False)
    package_manager: Mapped[str] = mapped_column(String(16), nullable=False)
    argv_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    cwd: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    stdout_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stderr_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    timed_out: Mapped[bool] = mapped_column(nullable=False, default=False)
    output_truncated: Mapped[bool] = mapped_column(nullable=False, default=False)
    failure_code: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    implementation_attempt: Mapped[ImplementationAttempt] = relationship(back_populates="commands")
    output_chunks: Mapped[list[ExecutionOutputChunk]] = relationship(back_populates="command")


class ExecutionOutputChunk(TimestampMixin, Base):
    __tablename__ = "execution_output_chunks"
    __table_args__ = (
        UniqueConstraint("command_id", "sequence", name="uq_execution_output_chunks_sequence"),
        CheckConstraint("sequence > 0 AND sequence <= 4096", name="exec_output_sequence_positive"),
        CheckConstraint("stream IN ('stdout', 'stderr')", name="execution_output_chunk_stream"),
        CheckConstraint(
            "byte_count > 0 AND byte_count <= 1024", name="execution_output_chunk_bytes"
        ),
        Index("ix_execution_output_chunks_command_sequence", "command_id", "sequence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    command_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("execution_commands.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    stream: Mapped[str] = mapped_column(String(8), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    byte_count: Mapped[int] = mapped_column(Integer, nullable=False)

    command: Mapped[ExecutionCommand] = relationship(back_populates="output_chunks")
