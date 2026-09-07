import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PublicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_id: uuid.UUID


class PublicationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    approval_id: uuid.UUID
    review_artifact_id: uuid.UUID
    artifact_digest: str
    base_branch: str
    base_sha: str
    head_branch: str
    status: str
    confirmed_step: str
    commit_sha: str | None
    observed_base_sha: str | None
    github_pr_id: int | None
    pr_number: int | None
    pr_url: str | None
    last_error_code: str | None
    last_reconciled_at: datetime | None


class PublicationSnapshot(BaseModel):
    run_id: uuid.UUID
    state: str
    run_version: int
    event_sequence: int
    operation: PublicationView | None


class ObjectID(BaseModel):
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")


class Reference(BaseModel):
    ref: str = Field(max_length=300)
    object: ObjectID


class PRRepository(BaseModel):
    id: int = Field(gt=0)


class PRBranch(BaseModel):
    ref: str = Field(max_length=255)
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    repo: PRRepository


class PullRequest(BaseModel):
    id: int = Field(gt=0)
    number: int = Field(gt=0)
    node_id: str = Field(max_length=255)
    html_url: str = Field(max_length=2048)
    body: str | None = Field(default=None, max_length=65536)
    head: PRBranch
    base: PRBranch


class PublicationFailure(Exception):
    def __init__(self, code: str, *, retryable: bool = False) -> None:
        self.code, self.retryable = code, retryable
        super().__init__(code)
