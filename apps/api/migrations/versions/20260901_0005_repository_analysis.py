"""Add durable Prompt 4.3 repository analysis state and job leases.

Revision ID: 20260901_0005
Revises: 20260831_0004
Create Date: 2026-09-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260901_0005"
down_revision: str | None = "20260831_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("issue_preparation_id", sa.Uuid(), nullable=True))
    op.add_column("agent_runs", sa.Column("idempotency_key_hash", sa.String(64), nullable=True))
    op.add_column("agent_runs", sa.Column("request_fingerprint", sa.String(64), nullable=True))
    op.create_foreign_key(
        "fk_agent_runs_issue_preparation_id_issue_preparations",
        "agent_runs",
        "issue_preparations",
        ["issue_preparation_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "agent_run_idempotency_key_hash",
        "agent_runs",
        "idempotency_key_hash IS NULL OR idempotency_key_hash ~ '^[0-9a-f]{64}$'",
    )
    op.create_index(
        "ix_agent_runs_preparation_created_at",
        "agent_runs",
        ["issue_preparation_id", "created_at"],
    )
    op.create_index(
        "uq_agent_runs_user_idempotency_key",
        "agent_runs",
        ["user_id", "idempotency_key_hash"],
        unique=True,
        postgresql_where=sa.text("idempotency_key_hash IS NOT NULL"),
    )

    op.drop_constraint(op.f("ck_run_jobs_run_jobs_status"), "run_jobs", type_="check")
    op.create_check_constraint(
        "run_jobs_status",
        "run_jobs",
        "status IN ('PENDING', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
    )
    op.add_column("run_jobs", sa.Column("lease_owner", sa.Uuid(), nullable=True))
    op.add_column("run_jobs", sa.Column("lease_expires_at", sa.DateTime(timezone=True)))

    op.create_table(
        "run_issue_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("preparation_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("github_issue_id", sa.BigInteger(), nullable=False),
        sa.Column("github_issue_node_id", sa.String(255), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("issue_title", sa.String(1024), nullable=False),
        sa.Column("issue_body", sa.Text()),
        sa.Column(
            "issue_labels",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("base_branch", sa.String(255), nullable=False),
        sa.Column("base_sha", sa.String(40), nullable=False),
        sa.Column("issue_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("issue_number > 0", name="run_issue_snapshot_issue_number_positive"),
        sa.CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="run_issue_snapshot_base_sha"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["preparation_id"], ["issue_preparations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )

    op.create_table(
        "repository_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("preparation_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("base_sha", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("current_stage", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("index_artifact", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("context_artifact", postgresql.JSONB(astext_type=sa.Text())),
        sa.Column("index_digest", sa.String(64)),
        sa.Column("context_digest", sa.String(64)),
        sa.Column("failure_code", sa.String(100)),
        sa.Column("failure_summary", sa.String(500)),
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
        sa.CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'READY', 'PARTIAL', 'FAILED', 'CANCELLED')",
            name="repository_analysis_status",
        ),
        sa.CheckConstraint("version > 0", name="repository_analysis_version_positive"),
        sa.CheckConstraint("attempt > 0", name="repository_analysis_attempt_positive"),
        sa.CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="repository_analysis_base_sha"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["preparation_id"], ["issue_preparations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id"),
    )
    op.create_index(
        "ix_repository_analyses_repository_created",
        "repository_analyses",
        ["repository_id", "created_at"],
    )
    op.create_index(
        "ix_repository_analyses_status_updated",
        "repository_analyses",
        ["status", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_repository_analyses_status_updated", table_name="repository_analyses")
    op.drop_index("ix_repository_analyses_repository_created", table_name="repository_analyses")
    op.drop_table("repository_analyses")
    op.drop_table("run_issue_snapshots")
    op.drop_column("run_jobs", "lease_expires_at")
    op.drop_column("run_jobs", "lease_owner")
    op.drop_constraint(op.f("ck_run_jobs_run_jobs_status"), "run_jobs", type_="check")
    op.execute(
        "UPDATE run_jobs SET status = 'PENDING' WHERE status NOT IN ('PENDING', 'COMPLETED')"
    )
    op.create_check_constraint("run_jobs_status", "run_jobs", "status IN ('PENDING', 'COMPLETED')")
    op.drop_index(
        "uq_agent_runs_user_idempotency_key",
        table_name="agent_runs",
        postgresql_where=sa.text("idempotency_key_hash IS NOT NULL"),
    )
    op.drop_index("ix_agent_runs_preparation_created_at", table_name="agent_runs")
    op.drop_constraint(
        op.f("ck_agent_runs_agent_run_idempotency_key_hash"),
        "agent_runs",
        type_="check",
    )
    op.drop_constraint(
        "fk_agent_runs_issue_preparation_id_issue_preparations", "agent_runs", type_="foreignkey"
    )
    op.drop_column("agent_runs", "request_fingerprint")
    op.drop_column("agent_runs", "idempotency_key_hash")
    op.drop_column("agent_runs", "issue_preparation_id")
