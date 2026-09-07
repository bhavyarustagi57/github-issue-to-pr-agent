"""Add Prompt 2.2 durable jobs, events, and transactional outbox.

Revision ID: 20260829_0002
Revises: 20260829_0001
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260829_0002"
down_revision: str | None = "20260829_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("event_sequence", sa.Integer(), nullable=True))
    op.execute("UPDATE agent_runs SET event_sequence = 0")
    op.alter_column("agent_runs", "event_sequence", nullable=False)
    op.create_check_constraint(
        "agent_run_event_sequence_nonnegative", "agent_runs", "event_sequence >= 0"
    )

    op.create_table(
        "run_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("expected_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("delivery_count", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_code", sa.String(length=100), nullable=True),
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
        sa.CheckConstraint("attempt > 0", name="run_jobs_attempt_positive"),
        sa.CheckConstraint("expected_version > 0", name="run_jobs_expected_version_positive"),
        sa.CheckConstraint("delivery_count >= 0", name="run_jobs_delivery_count_nonnegative"),
        sa.CheckConstraint("status IN ('PENDING', 'COMPLETED')", name="run_jobs_status"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["agent_runs.id"], name="fk_run_jobs_run_id_agent_runs", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_run_jobs"),
        sa.UniqueConstraint("run_id", "stage", "attempt", name="uq_run_jobs_identity"),
    )
    op.create_index(
        "ix_run_jobs_status_created_at", "run_jobs", ["status", "created_at"], unique=False
    )

    op.create_table(
        "run_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("logical_job_id", sa.Uuid(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("event_name", sa.String(length=100), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sequence > 0", name="run_events_sequence_positive"),
        sa.CheckConstraint("schema_version > 0", name="run_events_schema_version_positive"),
        sa.ForeignKeyConstraint(
            ["logical_job_id"],
            ["run_jobs.id"],
            name="fk_run_events_logical_job_id_run_jobs",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["agent_runs.id"],
            name="fk_run_events_run_id_agent_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_run_events"),
        sa.UniqueConstraint("logical_job_id", "event_name", name="uq_run_events_job_event_name"),
        sa.UniqueConstraint("run_id", "sequence", name="uq_run_events_run_sequence"),
    )
    op.create_index(
        "ix_run_events_run_id_occurred_at",
        "run_events",
        ["run_id", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "event_outbox",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publish_attempts", sa.Integer(), nullable=False),
        sa.Column("last_error_code", sa.String(length=100), nullable=True),
        sa.CheckConstraint("publish_attempts >= 0", name="event_outbox_attempts_nonnegative"),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["run_events.id"],
            name="fk_event_outbox_event_id_run_events",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name="pk_event_outbox"),
    )
    op.create_index(
        "ix_event_outbox_pending",
        "event_outbox",
        ["available_at"],
        unique=False,
        postgresql_where=sa.text("published_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_event_outbox_pending",
        table_name="event_outbox",
        postgresql_where=sa.text("published_at IS NULL"),
    )
    op.drop_table("event_outbox")
    op.drop_index("ix_run_events_run_id_occurred_at", table_name="run_events")
    op.drop_table("run_events")
    op.drop_index("ix_run_jobs_status_created_at", table_name="run_jobs")
    op.drop_table("run_jobs")
    op.drop_constraint("agent_run_event_sequence_nonnegative", "agent_runs", type_="check")
    op.drop_column("agent_runs", "event_sequence")
