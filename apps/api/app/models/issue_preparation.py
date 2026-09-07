import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.repository import Repository
    from app.models.user import User


class IssuePreparation(TimestampMixin, Base):
    """Immutable pre-run binding of one authorized issue to one captured base SHA."""

    __tablename__ = "issue_preparations"
    __table_args__ = (
        CheckConstraint("issue_number > 0", name="issue_preparation_issue_number_positive"),
        CheckConstraint("issue_state IN ('OPEN', 'CLOSED')", name="issue_preparation_state"),
        CheckConstraint("version > 0", name="issue_preparation_version_positive"),
        CheckConstraint("base_sha ~ '^[0-9a-f]{40}$'", name="issue_preparation_base_sha"),
        UniqueConstraint("user_id", "idempotency_key_hash", name="uq_issue_preparations_user_key"),
        Index(
            "ix_issue_preparations_repository_issue",
            "repository_id",
            "issue_number",
        ),
        Index("ix_issue_preparations_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="RESTRICT"), nullable=False
    )
    github_issue_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    github_issue_node_id: Mapped[str] = mapped_column(String(255), nullable=False)
    issue_number: Mapped[int] = mapped_column(Integer, nullable=False)
    issue_title: Mapped[str] = mapped_column(String(1024), nullable=False)
    issue_body: Mapped[str | None] = mapped_column(Text)
    issue_state: Mapped[Literal["OPEN", "CLOSED"]] = mapped_column(String(16), nullable=False)
    issue_state_reason: Mapped[str | None] = mapped_column(String(32))
    issue_author_login: Mapped[str | None] = mapped_column(String(255))
    issue_labels: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )
    issue_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    issue_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    issue_closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    base_branch: Mapped[str] = mapped_column(String(255), nullable=False)
    base_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    idempotency_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    user: Mapped["User"] = relationship(back_populates="issue_preparations")
    repository: Mapped["Repository"] = relationship(back_populates="issue_preparations")
