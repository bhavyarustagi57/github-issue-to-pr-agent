"""Immutable review artifact and append-only human decisions.

Revision ID: 20260904_0010
Revises: 20260904_0009
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260904_0010"
down_revision: str | None = "20260904_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_artifacts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "checkpoint_id",
            sa.Uuid(),
            sa.ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "verification_attempt_id",
            sa.Uuid(),
            sa.ForeignKey("verification_attempts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("artifact_version", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("artifact_digest", sa.String(64), nullable=False),
        sa.Column("artifact_json", postgresql.JSONB(), nullable=False),
        sa.Column(
            "frozen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("run_id", name="uq_review_artifacts_run_id"),
        sa.UniqueConstraint("artifact_digest", name="uq_review_artifacts_digest"),
        sa.CheckConstraint("artifact_digest ~ '^[0-9a-f]{64}$'", name="review_digest"),
        sa.CheckConstraint("artifact_version = 1 AND generation > 0", name="review_version"),
        sa.CheckConstraint("octet_length(artifact_json::text) <= 16777216", name="review_size"),
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "review_artifact_id",
            sa.Uuid(),
            sa.ForeignKey("review_artifacts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("artifact_digest", sa.String(64), nullable=False),
        sa.Column("expected_run_version", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(64), nullable=False),
        sa.Column("request_fingerprint", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("review_artifact_id", name="uq_approvals_artifact"),
        sa.UniqueConstraint("actor_user_id", "idempotency_key_hash", name="uq_approvals_actor_key"),
        sa.CheckConstraint("decision IN ('APPROVE','REJECT')", name="approval_decision"),
        sa.CheckConstraint("expected_run_version > 0 AND generation > 0", name="approval_version"),
        sa.CheckConstraint(
            "artifact_digest ~ '^[0-9a-f]{64}$' AND idempotency_key_hash ~ '^[0-9a-f]{64}$' "
            "AND request_fingerprint ~ '^[0-9a-f]{64}$'",
            name="approval_digests",
        ),
    )
    op.execute("""CREATE FUNCTION reject_review_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'review records are immutable'; END; $$""")
    for table in ("review_artifacts", "approvals"):
        op.execute(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_review_mutation()"
        )


def downgrade() -> None:
    op.drop_table("approvals")
    op.drop_table("review_artifacts")
    op.execute("DROP FUNCTION reject_review_mutation()")
