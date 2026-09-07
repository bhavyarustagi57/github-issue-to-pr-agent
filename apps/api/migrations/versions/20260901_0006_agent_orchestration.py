"""Add durable Prompt 5.2 orchestration generations and checkpoints.

Revision ID: 20260901_0006
Revises: 20260901_0005
Create Date: 2026-09-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260901_0006"
down_revision: str | None = "20260901_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column(
            "orchestration_generation",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "agent_run_orchestration_generation_nonnegative",
        "agent_runs",
        "orchestration_generation >= 0",
    )

    op.drop_constraint("uq_run_jobs_identity", "run_jobs", type_="unique")
    op.add_column(
        "run_jobs",
        sa.Column("generation", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        "run_jobs_generation_nonnegative",
        "run_jobs",
        "generation >= 0",
    )
    op.create_unique_constraint(
        "uq_run_jobs_identity",
        "run_jobs",
        ["run_id", "stage", "generation", "attempt"],
    )

    op.create_table(
        "orchestration_checkpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(32), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("run_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("work_completed", sa.Boolean(), nullable=False),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(100)),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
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
        sa.CheckConstraint("generation > 0", name="orchestration_generation_positive"),
        sa.CheckConstraint("attempt > 0", name="orchestration_attempt_positive"),
        sa.CheckConstraint("run_version > 0", name="orchestration_run_version_positive"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'COMPLETED', 'RETRYABLE_FAILED', "
            "'FAILED', 'CANCELLED', 'WAITING_CAPABILITY')",
            name="orchestration_checkpoint_status",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["run_jobs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "run_id",
            "stage",
            "generation",
            "attempt",
            name="uq_orchestration_checkpoints_identity",
        ),
        sa.UniqueConstraint("job_id", name="uq_orchestration_checkpoints_job_id"),
    )
    op.create_index(
        "ix_orchestration_checkpoints_run_generation",
        "orchestration_checkpoints",
        ["run_id", "generation", "attempt"],
    )
    op.create_index(
        "ix_orchestration_checkpoints_status_updated",
        "orchestration_checkpoints",
        ["status", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_orchestration_checkpoints_status_updated",
        table_name="orchestration_checkpoints",
    )
    op.drop_index(
        "ix_orchestration_checkpoints_run_generation",
        table_name="orchestration_checkpoints",
    )
    op.drop_table("orchestration_checkpoints")

    op.drop_constraint("uq_run_jobs_identity", "run_jobs", type_="unique")
    op.drop_constraint(
        op.f("ck_run_jobs_run_jobs_generation_nonnegative"),
        "run_jobs",
        type_="check",
    )
    op.drop_column("run_jobs", "generation")
    op.create_unique_constraint(
        "uq_run_jobs_identity",
        "run_jobs",
        ["run_id", "stage", "attempt"],
    )

    op.drop_constraint(
        op.f("ck_agent_runs_agent_run_orchestration_generation_nonnegative"),
        "agent_runs",
        type_="check",
    )
    op.drop_column("agent_runs", "orchestration_generation")
