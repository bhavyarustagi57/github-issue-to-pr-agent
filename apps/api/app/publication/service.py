import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.client import GitHubClientError
from app.github.publication import PublicationAdapter
from app.github.service import AuthorizedRepository, GitHubConnectionService
from app.models import AgentRun, GitHubInstallation
from app.models.pull_request import PullRequestRecord
from app.orchestration.contracts import OrchestrationJobPayload
from app.orchestration.state import _payload
from app.planner.contracts import canonical_digest
from app.publication.contracts import PublicationFailure, PublicationSnapshot, PublicationView
from app.publication.state import approved, queue_publication, transition
from app.review.service import ReviewService, conflict


async def write_authorization(
    github: GitHubConnectionService, user: uuid.UUID, repository: uuid.UUID
) -> AuthorizedRepository:
    authorization = await github.authorize_repository_for_user(user, repository)
    async with github.database.session() as session:
        installation = await session.get(
            GitHubInstallation, authorization.repository.installation_id
        )
    if (
        installation is None
        or installation.permissions.get("contents") != "write"
        or installation.permissions.get("pull_requests") != "write"
        or authorization.repository.permissions.get("push") is not True
        or authorization.repository.is_archived
    ):
        raise PublicationFailure("GITHUB_WRITE_PERMISSION_REQUIRED")
    return authorization


class PublicationService:
    def __init__(
        self, database: Database, github: GitHubConnectionService, max_bytes: int = 16384
    ) -> None:
        self.database, self.github, self.max_bytes = database, github, max_bytes

    async def get(self, token: str | None, run_id: uuid.UUID) -> PublicationSnapshot:
        actor = await ReviewService(self.database, self.github).authorize(token, run_id)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == actor)
                .with_for_update(read=True)
            )
            if run is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            record = await session.scalar(
                select(PullRequestRecord).where(PullRequestRecord.run_id == run_id)
            )
            return PublicationSnapshot(
                run_id=run.id,
                state=run.state,
                run_version=run.version,
                event_sequence=run.event_sequence,
                operation=PublicationView.model_validate(record) if record else None,
            )

    async def start(
        self,
        token: str | None,
        run_id: uuid.UUID,
        approval_id: uuid.UUID,
        version: int,
        key: str,
        request_id: str,
    ) -> OrchestrationJobPayload | None:
        actor = await ReviewService(self.database, self.github).authorize(token, run_id)
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        fingerprint = canonical_digest(
            {"run": str(run_id), "approval": str(approval_id), "version": version}
        )
        try:
            authorization = await write_authorization(
                self.github, actor, (await self._run(run_id)).repository_id
            )
            adapter = PublicationAdapter(self.github.client, authorization)
            async with self.database.session() as session:
                run = await session.scalar(
                    select(AgentRun)
                    .where(AgentRun.id == run_id, AgentRun.user_id == actor)
                    .with_for_update()
                )
                if run is None:
                    raise conflict("PUBLICATION_RUN_MISSING")
                prior = await session.scalar(
                    select(PullRequestRecord).where(
                        PullRequestRecord.actor_user_id == actor,
                        PullRequestRecord.idempotency_key_hash == key_hash,
                    )
                )
                if prior:
                    if prior.request_fingerprint != fingerprint:
                        raise conflict("IDEMPOTENCY_KEY_REUSED")
                    return None
                existing = await session.scalar(
                    select(PullRequestRecord).where(PullRequestRecord.run_id == run.id)
                )
                if existing:
                    raise conflict("PUBLICATION_ALREADY_REQUESTED")
                if run.version != version:
                    raise conflict("RUN_VERSION_STALE")
                decision, review, artifact, preparation = await approved(session, run, approval_id)
                record = PullRequestRecord(
                    id=uuid.uuid4(),
                    run_id=run.id,
                    approval_id=decision.id,
                    review_artifact_id=review.id,
                    repository_id=run.repository_id,
                    actor_user_id=actor,
                    artifact_digest=artifact.artifact_digest,
                    approved_version=run.version,
                    generation=run.orchestration_generation + 1,
                    base_branch=preparation.base_branch,
                    base_sha=preparation.base_sha,
                    head_branch=f"issue-to-pr/{preparation.issue_number}-{run.id.hex}",
                    idempotency_key_hash=key_hash,
                    request_fingerprint=fingerprint,
                    status="PENDING",
                )
                # All reads before accepting work; no external mutation in this HTTP request.
                head = await adapter.base(record)
                await adapter.tree_payload(artifact)
                session.add(record)
                job, checkpoint = await queue_publication(session, run, request_id, self.max_bytes)
                if (
                    head != record.base_sha
                    or authorization.repository.default_branch != record.base_branch
                ):
                    record.observed_base_sha = head
                    record.status = "BLOCKED_STALE_BASE"
                    record.last_error_code = "GITHUB_BASE_STALE"
                    await transition(
                        session,
                        run,
                        AgentRunState.BLOCKED_STALE_BASE,
                        "GITHUB_BASE_STALE",
                        self.max_bytes,
                    )
                    job.status = "CANCELLED"
                    checkpoint.status = "CANCELLED"
                    await session.commit()
                    raise conflict("GITHUB_BASE_STALE")
                await session.commit()
                return _payload(job, checkpoint)
        except PublicationFailure as exc:
            raise APIError(
                status_code=409,
                code=exc.code,
                message="Publication prerequisites are not satisfied.",
                retryable=exc.retryable,
            ) from None
        except IntegrityError:
            raise conflict("PUBLICATION_CONFLICT") from None
        except GitHubClientError as exc:
            raise self.github._api_error(exc) from None

    async def _run(self, run_id: uuid.UUID) -> AgentRun:
        async with self.database.session() as session:
            run = await session.get(AgentRun, run_id)
            assert run is not None
            return run
