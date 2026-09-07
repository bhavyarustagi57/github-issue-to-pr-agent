from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GitHubOAuthToken(BaseModel):
    model_config = ConfigDict(extra="ignore")

    access_token: str = Field(min_length=1, max_length=1024)
    token_type: Literal["bearer"]
    expires_in: int | None = Field(default=None, gt=0)
    refresh_token: str | None = Field(default=None, min_length=1, max_length=1024)
    refresh_token_expires_in: int | None = Field(default=None, gt=0)


class GitHubUser(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    login: str = Field(min_length=1, max_length=255)
    name: str | None = Field(default=None, max_length=255)


class GitHubAccount(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    login: str = Field(min_length=1, max_length=255)
    type: str = Field(min_length=1, max_length=32)


class GitHubInstallation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    account: GitHubAccount
    repository_selection: Literal["all", "selected"]
    permissions: dict[str, str] = Field(default_factory=dict)
    suspended_at: datetime | None = None


class GitHubInstallationsResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_count: int = Field(ge=0)
    installations: list[GitHubInstallation]


class GitHubRepositoryOwner(BaseModel):
    model_config = ConfigDict(extra="ignore")

    login: str = Field(min_length=1, max_length=255)


class GitHubRepository(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    node_id: str = Field(min_length=1, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    owner: GitHubRepositoryOwner
    private: bool
    archived: bool
    default_branch: str = Field(min_length=1, max_length=255)
    permissions: dict[str, bool] = Field(default_factory=dict)


class GitHubRepositoriesResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_count: int = Field(ge=0)
    repositories: list[GitHubRepository]


class GitHubIssueUser(BaseModel):
    model_config = ConfigDict(extra="ignore")

    login: str = Field(min_length=1, max_length=255)


class GitHubIssueLabel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=255)


class GitHubPullRequestMarker(BaseModel):
    model_config = ConfigDict(extra="ignore")


class GitHubIssue(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int = Field(gt=0)
    node_id: str = Field(min_length=1, max_length=255)
    number: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=1024)
    body: str | None = Field(default=None, max_length=65_536)
    state: Literal["open", "closed"]
    state_reason: str | None = Field(default=None, max_length=32)
    user: GitHubIssueUser | None = None
    labels: list[GitHubIssueLabel] = Field(default_factory=list, max_length=100)
    locked: bool
    comments: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    pull_request: GitHubPullRequestMarker | None = None


class GitHubCommitTreePointer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sha: str = Field(pattern=r"^[0-9a-fA-F]{40}$")


class GitHubCommitDetails(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tree: GitHubCommitTreePointer


class GitHubCommit(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sha: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    commit: GitHubCommitDetails | None = None


class GitHubTreeEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    path: str = Field(min_length=1, max_length=1_024)
    mode: str = Field(pattern=r"^[0-7]{6}$")
    type: Literal["blob", "tree", "commit"]
    sha: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    size: int | None = Field(default=None, ge=0)


class GitHubTree(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sha: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    tree: list[GitHubTreeEntry] = Field(max_length=100_000)
    truncated: bool


class GitHubBlob(BaseModel):
    model_config = ConfigDict(extra="ignore")

    content: str = Field(max_length=7_100_000)
    encoding: Literal["base64"]
    sha: str = Field(pattern=r"^[0-9a-fA-F]{40}$")
    size: int = Field(ge=0, le=5_242_880)


class RateLimitMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remaining: int | None = None
    reset_at: datetime | None = None


class RepositorySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    installation_id: UUID
    owner: str
    name: str
    is_private: bool
    is_archived: bool
    default_branch: str
    permissions: dict[str, bool]
    last_synced_at: datetime


class PageMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    next_cursor: str | None
    has_more: bool


class RepositoryListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RepositorySummary]
    page: PageMetadata
    rate_limit: RateLimitMetadata


class IssueSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repository_id: UUID
    github_issue_id: int
    number: int
    title: str
    state: Literal["open", "closed"]
    state_reason: str | None
    author_login: str | None
    labels: list[str]
    is_locked: bool
    comments_count: int
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class IssueDetail(IssueSummary):
    body: str | None


class IssueListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[IssueSummary]
    page: PageMetadata
    rate_limit: RateLimitMetadata


class IssuePreparationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    repository_id: UUID
    github_issue_id: int
    github_issue_node_id: str
    issue_number: int
    issue_title: str
    issue_body: str | None
    issue_state: Literal["OPEN", "CLOSED"]
    issue_state_reason: str | None
    issue_author_login: str | None
    issue_labels: list[str]
    issue_created_at: datetime
    issue_updated_at: datetime
    issue_closed_at: datetime | None
    base_branch: str
    base_sha: str
    captured_at: datetime
    version: int
    created_at: datetime


class SessionUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    github_user_id: int
    github_login: str
    display_name: str | None


class SessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: Literal[True]
    user: SessionUser
    github_connected: bool
    installation_count: int


class ConnectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorization_url: str
