"""Add durable Prompt 5.3 plan, tool, and provider evidence.

Revision ID: 20260901_0007
Revises: 20260901_0006
Create Date: 2026-09-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260901_0007"
down_revision: str | None = "20260901_0006"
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
        "planning_artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("base_sha", sa.String(40), nullable=False),
        sa.Column("repository_index_digest", sa.String(64), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("artifact_digest", sa.String(64), nullable=False),
        sa.Column("artifact_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("generation > 0", name="planning_artifact_generation_positive"),
        sa.CheckConstraint("attempt > 0", name="planning_artifact_attempt_positive"),
        sa.CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="planning_artifact_base_sha"),
        sa.CheckConstraint(
            "repository_index_digest ~ '^[0-9a-f]{64}$'", name="planning_artifact_index_digest"
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name="planning_artifact_context_digest"
        ),
        sa.CheckConstraint("artifact_digest ~ '^[0-9a-f]{64}$'", name="planning_artifact_digest"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["checkpoint_id"], ["orchestration_checkpoints.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("checkpoint_id", name="uq_planning_artifacts_checkpoint_id"),
        sa.UniqueConstraint(
            "run_id", "generation", "attempt", name="uq_planning_artifacts_identity"
        ),
    )
    op.create_index(
        "ix_planning_artifacts_run_created", "planning_artifacts", ["run_id", "created_at"]
    )

    op.create_table(
        "planner_tool_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(255), nullable=False),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(100)),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("arguments_digest", sa.String(64), nullable=False),
        sa.Column("result_digest", sa.String(64)),
        sa.Column("activity_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("sequence > 0", name="planner_tool_call_sequence_positive"),
        sa.CheckConstraint("round_number > 0", name="planner_tool_call_round_positive"),
        sa.CheckConstraint("latency_ms >= 0", name="planner_tool_call_latency_nonnegative"),
        sa.CheckConstraint(
            "status IN ('COMPLETED', 'REJECTED', 'FAILED')", name="planner_tool_call_status"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["checkpoint_id"], ["orchestration_checkpoints.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "checkpoint_id",
            "execution_id",
            "sequence",
            name="uq_planner_tool_calls_sequence",
        ),
    )
    op.create_index(
        "ix_planner_tool_calls_run_sequence", "planner_tool_calls", ["run_id", "sequence"]
    )

    op.create_table(
        "planner_model_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("checkpoint_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("telemetry_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.CheckConstraint("round_number > 0", name="planner_model_call_round_positive"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["checkpoint_id"], ["orchestration_checkpoints.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "checkpoint_id",
            "execution_id",
            "round_number",
            name="uq_planner_model_calls_round",
        ),
    )
    op.create_index(
        "ix_planner_model_calls_run_round", "planner_model_calls", ["run_id", "round_number"]
    )


def downgrade() -> None:
    op.drop_index("ix_planner_model_calls_run_round", table_name="planner_model_calls")
    op.drop_table("planner_model_calls")
    op.drop_index("ix_planner_tool_calls_run_sequence", table_name="planner_tool_calls")
    op.drop_table("planner_tool_calls")
    op.drop_index("ix_planning_artifacts_run_created", table_name="planning_artifacts")
    op.drop_table("planning_artifacts")
