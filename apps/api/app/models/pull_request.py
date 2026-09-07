import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class PullRequestRecord(TimestampMixin, Base):
    __tablename__ = "pull_request_records"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_pull_request_run"),
        UniqueConstraint("repository_id", "head_branch", name="uq_pull_request_branch"),
        UniqueConstraint("repository_id", "github_pr_id", name="uq_pull_request_external"),
        UniqueConstraint("actor_user_id", "idempotency_key_hash", name="uq_pull_request_key"),
        CheckConstraint("generation > 0 AND approved_version > 0", name="publication_version"),
        CheckConstraint(
            "artifact_digest ~ '^[0-9a-f]{64}$' AND base_sha ~ '^[0-9a-f]{40}$'",
            name="publication_digest",
        ),
        CheckConstraint(
            "idempotency_key_hash ~ '^[0-9a-f]{64}$' AND request_fingerprint ~ '^[0-9a-f]{64}$'",
            name="publication_keys",
        ),
        CheckConstraint(
            "(tree_sha IS NULL OR tree_sha ~ '^[0-9a-f]{40}$') AND (commit_sha IS NULL OR "
            "commit_sha ~ '^[0-9a-f]{40}$') AND (observed_base_sha IS NULL OR "
            "observed_base_sha ~ '^[0-9a-f]{40}$')",
            name="publication_object_ids",
        ),
        CheckConstraint(
            "head_branch ~ '^issue-to-pr/[0-9]+-[0-9a-f]{32}$' AND head_branch != base_branch",
            name="publication_branch",
        ),
        CheckConstraint(
            "status IN "
            "('PENDING','BRANCH_ATTEMPTING','BRANCH_READY','TREE_ATTEMPTING','TREE_READY',"
            "'COMMIT_ATTEMPTING','COMMIT_READY','PUSH_ATTEMPTING','COMMIT_PUSHED',"
            "'PR_ATTEMPTING','PR_CREATED','BLOCKED_STALE_BASE')",
            name="publication_status",
        ),
        CheckConstraint(
            "status != 'PR_CREATED' OR (github_pr_id IS NOT NULL AND pr_number IS NOT NULL "
            "AND pr_url IS NOT NULL AND commit_sha IS NOT NULL)",
            name="publication_result",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="RESTRICT"))
    approval_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approvals.id", ondelete="RESTRICT"))
    review_artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("review_artifacts.id", ondelete="RESTRICT")
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT")
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    artifact_digest: Mapped[str] = mapped_column(String(64))
    approved_version: Mapped[int] = mapped_column(Integer)
    generation: Mapped[int] = mapped_column(Integer)
    base_branch: Mapped[str] = mapped_column(String(255))
    base_sha: Mapped[str] = mapped_column(String(40))
    head_branch: Mapped[str] = mapped_column(String(128))
    idempotency_key_hash: Mapped[str] = mapped_column(String(64))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="PENDING")
    confirmed_step: Mapped[str] = mapped_column(String(32), default="PENDING")
    tree_sha: Mapped[str | None] = mapped_column(String(40))
    commit_sha: Mapped[str | None] = mapped_column(String(40))
    observed_base_sha: Mapped[str | None] = mapped_column(String(40))
    github_pr_id: Mapped[int | None] = mapped_column(BigInteger)
    pr_number: Mapped[int | None] = mapped_column(Integer)
    pr_node_id: Mapped[str | None] = mapped_column(String(255))
    pr_url: Mapped[str | None] = mapped_column(String(2048))
    last_error_code: Mapped[str | None] = mapped_column(String(100))
    last_reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
