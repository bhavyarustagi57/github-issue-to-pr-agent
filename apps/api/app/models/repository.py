import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.agent_run import AgentRun
    from app.models.github_auth import GitHubInstallation
    from app.models.issue_preparation import IssuePreparation


class Repository(TimestampMixin, Base):
    __tablename__ = "repositories"
    __table_args__ = (
        Index("ix_repositories_owner_name", "owner", "name"),
        Index("ix_repositories_is_archived", "is_archived"),
        Index("ix_repositories_installation_id_is_archived", "installation_id", "is_archived"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    installation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("github_installations.id", ondelete="RESTRICT")
    )
    github_repository_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    github_node_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    owner: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_private: Mapped[bool] = mapped_column(Boolean, nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False)
    permissions: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
        nullable=False,
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    agent_runs: Mapped[list["AgentRun"]] = relationship(back_populates="repository")
    installation: Mapped["GitHubInstallation | None"] = relationship(back_populates="repositories")
    issue_preparations: Mapped[list["IssuePreparation"]] = relationship(back_populates="repository")
