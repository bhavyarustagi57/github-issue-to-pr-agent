"""Add durable initial implementation attempts and bounded execution evidence.

Revision ID: 20260903_0008
Revises: 20260901_0007
Create Date: 2026-09-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260903_0008"
down_revision: str | None = "20260901_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "implementation_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("preparation_id", sa.Uuid(), nullable=False),
        sa.Column("planning_artifact_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_id", sa.Uuid(), nullable=False),
        sa.Column("sandbox_session_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("run_version", sa.Integer(), nullable=False),
        sa.Column("base_sha", sa.String(40), nullable=False),
        sa.Column("proposal_digest", sa.String(64), nullable=False),
        sa.Column("source_archive_digest", sa.String(64)),
        sa.Column("status", sa.String(16), server_default="PENDING", nullable=False),
        sa.Column("discovery_json", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("error_code", sa.String(100)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.CheckConstraint("generation > 0", name="impl_attempt_generation_positive"),
        sa.CheckConstraint("attempt > 0", name="impl_attempt_number_positive"),
        sa.CheckConstraint("run_version > 0", name="impl_attempt_run_version_positive"),
        sa.CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="implementation_attempt_base_sha"),
        sa.CheckConstraint(
            "proposal_digest ~ '^[0-9a-f]{64}$'", name="impl_attempt_proposal_digest"
        ),
        sa.CheckConstraint(
            "source_archive_digest IS NULL OR source_archive_digest ~ '^[0-9a-f]{64}$'",
            name="implementation_attempt_source_digest",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'APPLIED', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="implementation_attempt_status",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["preparation_id"], ["issue_preparations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["planning_artifact_id"], ["planning_artifacts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["checkpoint_id"], ["orchestration_checkpoints.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sandbox_session_id", name="uq_implementation_attempt_sandbox_session"),
        sa.UniqueConstraint("checkpoint_id", name="uq_implementation_attempt_checkpoint"),
        sa.UniqueConstraint(
            "run_id", "generation", "attempt", name="uq_implementation_attempt_identity"
        ),
    )
    op.create_index(
        "ix_implementation_attempts_run_created",
        "implementation_attempts",
        ["run_id", "created_at"],
    )

    op.create_table(
        "execution_commands",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("implementation_attempt_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("package_manager", sa.String(16), nullable=False),
        sa.Column("argv_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("cwd", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), server_default="PENDING", nullable=False),
        sa.Column("exit_code", sa.Integer()),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("stdout_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("stderr_bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("timed_out", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("output_truncated", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("failure_code", sa.String(100)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        *_timestamps(),
        sa.CheckConstraint(
            "sequence > 0 AND sequence <= 4", name="execution_command_sequence_positive"
        ),
        sa.CheckConstraint("cwd = '.'", name="execution_command_root_cwd"),
        sa.CheckConstraint(
            "package_manager IN ('npm', 'pnpm')", name="execution_command_package_manager"
        ),
        sa.CheckConstraint(
            "kind IN ('INSTALL', 'BUILD', 'LINT', 'TEST')", name="execution_command_kind"
        ),
        sa.CheckConstraint(
            "classification IN ('SAFE_DEFAULT', 'ELEVATED')",
            name="execution_command_classification",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'COMPLETED')", name="execution_command_status"
        ),
        sa.CheckConstraint(
            "stdout_bytes >= 0 AND stderr_bytes >= 0 AND stdout_bytes + stderr_bytes <= 4194304",
            name="execution_command_output_nonnegative",
        ),
        sa.ForeignKeyConstraint(
            ["implementation_attempt_id"], ["implementation_attempts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "implementation_attempt_id", "sequence", name="uq_execution_commands_sequence"
        ),
        sa.UniqueConstraint("implementation_attempt_id", "kind", name="uq_execution_commands_kind"),
    )
    op.create_index(
        "ix_execution_commands_attempt_sequence",
        "execution_commands",
        ["implementation_attempt_id", "sequence"],
    )

    op.create_table(
        "execution_output_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("command_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("stream", sa.String(8), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("byte_count", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "sequence > 0 AND sequence <= 4096", name="exec_output_sequence_positive"
        ),
        sa.CheckConstraint("stream IN ('stdout', 'stderr')", name="execution_output_chunk_stream"),
        sa.CheckConstraint(
            "byte_count > 0 AND byte_count <= 1024", name="execution_output_chunk_bytes"
        ),
        sa.ForeignKeyConstraint(["command_id"], ["execution_commands.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("command_id", "sequence", name="uq_execution_output_chunks_sequence"),
    )
    op.create_index(
        "ix_execution_output_chunks_command_sequence",
        "execution_output_chunks",
        ["command_id", "sequence"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_execution_output_chunks_command_sequence", table_name="execution_output_chunks"
    )
    op.drop_table("execution_output_chunks")
    op.drop_index("ix_execution_commands_attempt_sequence", table_name="execution_commands")
    op.drop_table("execution_commands")
    op.drop_index("ix_implementation_attempts_run_created", table_name="implementation_attempts")
    op.drop_table("implementation_attempts")
