import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.github_auth import GitHubUserCredential, UserInstallationAccess, UserSession
    from app.models.issue_preparation import IssuePreparation


class UserStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="user_status"),
        Index("ix_users_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    github_user_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    github_login: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default=UserStatus.ACTIVE, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    agent_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="user",
        foreign_keys="AgentRun.user_id",
    )
    cancelled_runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="cancel_requested_by",
        foreign_keys="AgentRun.cancel_requested_by_user_id",
    )
    installation_access: Mapped[list["UserInstallationAccess"]] = relationship(
        back_populates="user"
    )
    github_credential: Mapped["GitHubUserCredential | None"] = relationship(
        back_populates="user", uselist=False
    )
    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user")
    issue_preparations: Mapped[list["IssuePreparation"]] = relationship(back_populates="user")
