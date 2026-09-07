import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ReviewArtifactRecord(Base):
    __tablename__ = "review_artifacts"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_review_artifacts_run_id"),
        UniqueConstraint("artifact_digest", name="uq_review_artifacts_digest"),
        CheckConstraint("artifact_digest ~ '^[0-9a-f]{64}$'", name="review_digest"),
        CheckConstraint("artifact_version = 1 AND generation > 0", name="review_version"),
        CheckConstraint("octet_length(artifact_json::text) <= 16777216", name="review_size"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="RESTRICT"))
    checkpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orchestration_checkpoints.id", ondelete="RESTRICT")
    )
    verification_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("verification_attempts.id", ondelete="RESTRICT")
    )
    artifact_version: Mapped[int] = mapped_column(Integer, default=1)
    generation: Mapped[int] = mapped_column(Integer)
    artifact_digest: Mapped[str] = mapped_column(String(64))
    artifact_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    frozen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("review_artifact_id", name="uq_approvals_artifact"),
        UniqueConstraint("actor_user_id", "idempotency_key_hash", name="uq_approvals_actor_key"),
        CheckConstraint("decision IN ('APPROVE','REJECT')", name="approval_decision"),
        CheckConstraint("expected_run_version > 0 AND generation > 0", name="approval_version"),
        CheckConstraint(
            "artifact_digest ~ '^[0-9a-f]{64}$' AND idempotency_key_hash ~ '^[0-9a-f]{64}$' "
            "AND request_fingerprint ~ '^[0-9a-f]{64}$'",
            name="approval_digests",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="RESTRICT"))
    review_artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("review_artifacts.id", ondelete="RESTRICT")
    )
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decision: Mapped[str] = mapped_column(String(8))
    artifact_digest: Mapped[str] = mapped_column(String(64))
    expected_run_version: Mapped[int] = mapped_column(Integer)
    generation: Mapped[int] = mapped_column(Integer)
    idempotency_key_hash: Mapped[str] = mapped_column(String(64))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
