"""Create the Prompt 2.1 backend foundation tables.

Revision ID: 20260829_0001
Revises: None
Create Date: 2026-08-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260829_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("github_user_id", sa.BigInteger(), nullable=True),
        sa.Column("github_login", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="user_status"),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("github_user_id", name="uq_users_github_user_id"),
    )
    op.create_index("ix_users_status", "users", ["status"], unique=False)

    op.create_table(
        "repositories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("github_repository_id", sa.BigInteger(), nullable=False),
        sa.Column("github_node_id", sa.String(length=255), nullable=False),
        sa.Column("owner", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("is_private", sa.Boolean(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("default_branch", sa.String(length=255), nullable=False),
        sa.Column(
            "permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_repositories"),
        sa.UniqueConstraint("github_node_id", name="uq_repositories_github_node_id"),
        sa.UniqueConstraint("github_repository_id", name="uq_repositories_github_repository_id"),
    )
    op.create_index("ix_repositories_is_archived", "repositories", ["is_archived"], unique=False)
    op.create_index("ix_repositories_owner_name", "repositories", ["owner", "name"], unique=False)

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.Column("state_reason_code", sa.String(length=100), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("current_step", sa.String(length=100), nullable=True),
        sa.Column("current_attempt", sa.Integer(), nullable=True),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_category", sa.String(length=100), nullable=True),
        sa.Column("failure_summary", sa.String(length=1000), nullable=True),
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
            "state IN ('CREATED', 'ANALYZING', 'PLANNING', 'IMPLEMENTING', "
            "'VERIFYING', 'REPAIRING', 'PREPARING_REVIEW', 'WAITING_APPROVAL', "
            "'PR_CREATING', 'COMPLETED', 'FAILED', 'CANCELLED', 'REJECTED', "
            "'BLOCKED_STALE_BASE')",
            name="agent_run_state",
        ),
        sa.CheckConstraint("version > 0", name="agent_run_version_positive"),
        sa.CheckConstraint(
            "current_attempt IS NULL OR current_attempt > 0",
            name="agent_run_current_attempt_positive",
        ),
        sa.ForeignKeyConstraint(
            ["cancel_requested_by_user_id"],
            ["users.id"],
            name="fk_agent_runs_cancel_requested_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_agent_runs_repository_id_repositories",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_agent_runs_user_id_users", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_runs"),
    )
    op.create_index(
        "ix_agent_runs_cancel_requested_at",
        "agent_runs",
        ["cancel_requested_at"],
        unique=False,
        postgresql_where=sa.text("cancel_requested_at IS NOT NULL"),
    )
    op.create_index(
        "ix_agent_runs_repository_id_created_at",
        "agent_runs",
        ["repository_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_agent_runs_state_updated_at", "agent_runs", ["state", "updated_at"], unique=False
    )
    op.create_index(
        "ix_agent_runs_user_id_created_at", "agent_runs", ["user_id", "created_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_agent_runs_user_id_created_at", table_name="agent_runs")
    op.drop_index("ix_agent_runs_state_updated_at", table_name="agent_runs")
    op.drop_index("ix_agent_runs_repository_id_created_at", table_name="agent_runs")
    op.drop_index(
        "ix_agent_runs_cancel_requested_at",
        table_name="agent_runs",
        postgresql_where=sa.text("cancel_requested_at IS NOT NULL"),
    )
    op.drop_table("agent_runs")
    op.drop_index("ix_repositories_owner_name", table_name="repositories")
    op.drop_index("ix_repositories_is_archived", table_name="repositories")
    op.drop_table("repositories")
    op.drop_index("ix_users_status", table_name="users")
    op.drop_table("users")
