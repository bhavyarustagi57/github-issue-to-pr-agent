"""Add Prompt 3.2 immutable issue preparation state.

Revision ID: 20260831_0004
Revises: 20260830_0003
Create Date: 2026-08-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260831_0004"
down_revision: str | None = "20260830_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "issue_preparations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("github_issue_id", sa.BigInteger(), nullable=False),
        sa.Column("github_issue_node_id", sa.String(length=255), nullable=False),
        sa.Column("issue_number", sa.Integer(), nullable=False),
        sa.Column("issue_title", sa.String(length=1024), nullable=False),
        sa.Column("issue_body", sa.Text(), nullable=True),
        sa.Column("issue_state", sa.String(length=16), nullable=False),
        sa.Column("issue_state_reason", sa.String(length=32), nullable=True),
        sa.Column("issue_author_login", sa.String(length=255), nullable=True),
        sa.Column(
            "issue_labels",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("issue_created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issue_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("issue_closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("base_branch", sa.String(length=255), nullable=False),
        sa.Column("base_sha", sa.String(length=40), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(length=64), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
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
        sa.CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="issue_preparation_base_sha"),
        sa.CheckConstraint("issue_number > 0", name="issue_preparation_issue_number_positive"),
        sa.CheckConstraint("issue_state IN ('OPEN', 'CLOSED')", name="issue_preparation_state"),
        sa.CheckConstraint("version > 0", name="issue_preparation_version_positive"),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_issue_preparations_repository_id_repositories",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_issue_preparations_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_issue_preparations"),
        sa.UniqueConstraint(
            "user_id",
            "idempotency_key_hash",
            name="uq_issue_preparations_user_key",
        ),
    )
    op.create_index(
        "ix_issue_preparations_repository_issue",
        "issue_preparations",
        ["repository_id", "issue_number"],
        unique=False,
    )
    op.create_index(
        "ix_issue_preparations_user_created",
        "issue_preparations",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_issue_preparations_user_created", table_name="issue_preparations")
    op.drop_index("ix_issue_preparations_repository_issue", table_name="issue_preparations")
    op.drop_table("issue_preparations")
