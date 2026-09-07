"""Add bounded verification/repair history without changing initial execution identity."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260904_0009"
down_revision: str | None = "20260903_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verification_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "implementation_attempt_id",
            sa.Uuid(),
            sa.ForeignKey("implementation_attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "checkpoint_id",
            sa.Uuid(),
            sa.ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "parent_id", sa.Uuid(), sa.ForeignKey("verification_attempts.id", ondelete="RESTRICT")
        ),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("repair_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("result", sa.String(16)),
        sa.Column("execution_id", sa.Uuid()),
        sa.Column("sandbox_session_id", sa.Uuid()),
        sa.Column("target_status", sa.String(24), nullable=False),
        *[
            sa.Column(name, sa.String(64))
            for name in ("workspace_before", "workspace_after", "fingerprint")
        ],
        sa.Column("stop_code", sa.String(100)),
        *[
            sa.Column(name, postgresql.JSONB())
            for name in ("discovery_json", "result_json", "repair_artifact", "telemetry_json")
        ],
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
        sa.UniqueConstraint("checkpoint_id", name="uq_verification_checkpoint"),
        sa.UniqueConstraint("run_id", "generation", "attempt", name="uq_verification_identity"),
        sa.CheckConstraint("stage IN ('VERIFYING', 'REPAIRING')", name="verification_stage"),
        sa.CheckConstraint(
            "repair_number >= 0 AND repair_number <= 3", name="verification_repair_bound"
        ),
        sa.CheckConstraint(
            "generation > 0 AND attempt > 0 AND attempt <= 5", name="verification_delivery_bound"
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','RUNNING','COMPLETED','FAILED','CANCELLED','STALE')",
            name="verification_status",
        ),
        sa.CheckConstraint(
            "result IS NULL OR result IN ('PASS','FAIL','BLOCKED','CANCELLED','STALE')",
            name="verification_result",
        ),
    )
    op.create_index(
        "ix_verification_run_generation",
        "verification_attempts",
        ["run_id", "generation", "attempt"],
    )
    op.add_column("execution_commands", sa.Column("verification_attempt_id", sa.Uuid()))
    op.add_column(
        "execution_commands",
        sa.Column("verification_scope", sa.String(16), server_default="INITIAL", nullable=False),
    )
    op.create_foreign_key(
        op.f("fk_execution_commands_verification_attempt_id_verification_attempts"),
        "execution_commands",
        "verification_attempts",
        ["verification_attempt_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("uq_execution_commands_sequence", "execution_commands", type_="unique")
    op.drop_constraint("uq_execution_commands_kind", "execution_commands", type_="unique")
    for name, columns in (
        ("uq_execution_commands_sequence", ["implementation_attempt_id", "sequence"]),
        ("uq_execution_commands_kind", ["implementation_attempt_id", "kind"]),
    ):
        op.create_index(
            name,
            "execution_commands",
            columns,
            unique=True,
            postgresql_where=sa.text("verification_attempt_id IS NULL"),
        )
    op.create_unique_constraint(
        "uq_verification_command_sequence",
        "execution_commands",
        ["verification_attempt_id", "sequence"],
    )
    op.drop_constraint(
        op.f("ck_execution_commands_execution_command_sequence_positive"),
        "execution_commands",
        type_="check",
    )
    op.create_check_constraint(
        "execution_command_sequence_positive",
        "execution_commands",
        "sequence > 0 AND ((verification_attempt_id IS NULL AND sequence <= 4) OR "
        "(verification_attempt_id IS NOT NULL AND sequence <= 5))",
    )
    op.create_check_constraint(
        "execution_scope",
        "execution_commands",
        "verification_scope IN ('INITIAL','INSTALL','TARGETED','FULL')",
    )


def downgrade() -> None:
    # Only rows owned by this revision are removed; original implementation evidence is retained.
    op.execute("DELETE FROM execution_commands WHERE verification_attempt_id IS NOT NULL")
    op.drop_constraint(
        op.f("ck_execution_commands_execution_scope"), "execution_commands", type_="check"
    )
    op.drop_constraint(
        op.f("ck_execution_commands_execution_command_sequence_positive"),
        "execution_commands",
        type_="check",
    )
    op.create_check_constraint(
        "execution_command_sequence_positive",
        "execution_commands",
        "sequence > 0 AND sequence <= 4",
    )
    op.drop_constraint("uq_verification_command_sequence", "execution_commands", type_="unique")
    for name, columns in (
        ("uq_execution_commands_sequence", ["implementation_attempt_id", "sequence"]),
        ("uq_execution_commands_kind", ["implementation_attempt_id", "kind"]),
    ):
        op.drop_index(name, table_name="execution_commands")
        op.create_unique_constraint(name, "execution_commands", columns)
    op.drop_column("execution_commands", "verification_attempt_id")
    op.drop_column("execution_commands", "verification_scope")
    op.drop_table("verification_attempts")
    # Pre-6.3 schemas cannot represent repeated verification generations. Remove only this
    # capability's checkpoints/jobs; retain event payloads while detaching their deleted job FK.
    op.execute(
        "UPDATE run_events SET logical_job_id = NULL WHERE logical_job_id IN "
        "(SELECT job_id FROM orchestration_checkpoints "
        "WHERE metadata_json->>'capability' = 'verification')"
    )
    op.execute(
        "WITH removed AS (DELETE FROM orchestration_checkpoints "
        "WHERE metadata_json->>'capability' = 'verification' RETURNING job_id) "
        "DELETE FROM run_jobs WHERE id IN (SELECT job_id FROM removed)"
    )
