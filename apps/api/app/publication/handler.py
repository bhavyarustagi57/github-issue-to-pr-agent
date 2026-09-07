from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.client import GitHubClientError
from app.github.publication import PublicationAdapter
from app.github.service import GitHubConnectionService
from app.models import AgentRun, OrchestrationCheckpoint
from app.models.pull_request import PullRequestRecord
from app.orchestration.contracts import (
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.orchestration.state import StaleOrchestrationWork
from app.publication.contracts import ObjectID, PublicationFailure, PullRequest, Reference
from app.publication.service import write_authorization
from app.publication.state import approved, owned_work

STEPS = ("BRANCH", "TREE", "COMMIT", "PUSH", "PR")
READY = ("PENDING", "BRANCH_READY", "TREE_READY", "COMMIT_READY", "COMMIT_PUSHED", "PR_CREATED")


@dataclass(frozen=True)
class CompletePublication:
    async def apply(
        self, session: AsyncSession, run: AgentRun, checkpoint: OrchestrationCheckpoint
    ) -> None:
        record = await session.scalar(
            select(PullRequestRecord).where(PullRequestRecord.run_id == run.id)
        )
        if record is None or record.status not in {"PR_CREATED", "BLOCKED_STALE_BASE"}:
            raise ValueError("publication has no durable final result")
        await approved(session, run, record.approval_id, record)


class PublicationStageHandler:
    capability_name = "publication"

    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings, self.database = settings, database

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        github = GitHubConnectionService(self.settings, self.database)
        try:
            for _ in range(6):
                async with self.database.session() as session:
                    run, record = await owned_work(session, context)
                    if record.status == "PR_CREATED":
                        return StageExecutionResult(
                            AgentRunState.COMPLETED, "PR_CREATED", CompletePublication()
                        )
                    if record.status == "BLOCKED_STALE_BASE":
                        return StageExecutionResult(
                            AgentRunState.BLOCKED_STALE_BASE,
                            "GITHUB_BASE_STALE",
                            CompletePublication(),
                        )
                    uncertain = record.status.endswith("_ATTEMPTING")
                    index = (
                        STEPS.index(record.status.removesuffix("_ATTEMPTING"))
                        if uncertain
                        else READY.index(record.status)
                    )
                    step = STEPS[index]
                    authorization = await write_authorization(
                        github, run.user_id, run.repository_id
                    )
                    adapter = PublicationAdapter(github.client, authorization)
                    if record.status == "PR_ATTEMPTING":
                        existing_pr = await adapter.find_pr(record)
                        if existing_pr is not None:
                            record.github_pr_id, record.pr_number = (
                                existing_pr.id,
                                existing_pr.number,
                            )
                            record.pr_node_id, record.pr_url = (
                                existing_pr.node_id,
                                existing_pr.html_url,
                            )
                            record.status = "PR_CREATED"
                            record.confirmed_step = "PR_CREATED"
                            record.last_error_code = None
                            record.last_reconciled_at = datetime.now(UTC)
                            await session.commit()
                            continue
                    decision, _, artifact, preparation = await approved(
                        session, run, record.approval_id, record
                    )
                    head = await adapter.base(record)
                    if (
                        head != record.base_sha
                        or authorization.repository.default_branch != record.base_branch
                    ):
                        record.status = "BLOCKED_STALE_BASE"
                        record.observed_base_sha = head
                        record.last_error_code = "GITHUB_BASE_STALE"
                        await session.commit()
                        continue
                    # Reject unsupported paths/invalid before bytes before even a branch write.
                    tree = await adapter.tree_payload(artifact)
                    existing_ref = await adapter.ref(record.head_branch)
                    if existing_ref and existing_ref.object.sha not in {
                        record.base_sha,
                        record.commit_sha,
                    }:
                        raise PublicationFailure("GITHUB_BRANCH_CONFLICT")
                    if step == "BRANCH" and existing_ref and not uncertain:
                        raise PublicationFailure("GITHUB_BRANCH_CONFLICT")
                    record.status = step + "_ATTEMPTING"
                    record.last_error_code = None
                    await session.commit()
                # The intent above survives a crash. Lock again before each external mutation.
                # Locks prevent a newer lease/cancellation from passing this atomic boundary.
                async with self.database.session() as session:
                    run, record = await owned_work(session, context)
                    authorization = await write_authorization(
                        github, run.user_id, run.repository_id
                    )

                    async def fence() -> None:
                        await owned_work(session, context)

                    adapter = PublicationAdapter(github.client, authorization, fence)
                    if (
                        await adapter.base(record) != record.base_sha
                        or authorization.repository.default_branch != record.base_branch
                    ):
                        record.observed_base_sha = await adapter.base(record)
                        record.status = "BLOCKED_STALE_BASE"
                        record.last_error_code = "GITHUB_BASE_STALE"
                        await session.commit()
                        continue
                    if step == "BRANCH":
                        ref = await adapter.ref(record.head_branch)
                        if ref is None:
                            ref = await adapter.parsed(
                                Reference,
                                "POST",
                                "/git/refs",
                                {"ref": "refs/heads/" + record.head_branch, "sha": record.base_sha},
                            )
                        if (
                            ref.ref != "refs/heads/" + record.head_branch
                            or ref.object.sha != record.base_sha
                        ):
                            raise PublicationFailure("GITHUB_BRANCH_CONFLICT")
                    elif step == "TREE":
                        result = await adapter.parsed(ObjectID, "POST", "/git/trees", tree)
                        await adapter.validate_tree(artifact, result.sha, tree["base_tree"])
                        record.tree_sha = result.sha
                    elif step == "COMMIT":
                        result = await adapter.parsed(
                            ObjectID,
                            "POST",
                            "/git/commits",
                            adapter.commit_payload(record, decision),
                        )
                        record.commit_sha = result.sha
                        await adapter.validate_commit(record, decision)
                    elif step == "PUSH":
                        await adapter.validate_tree(
                            artifact, str(record.tree_sha), tree["base_tree"]
                        )
                        await adapter.validate_commit(record, decision)
                        ref = await adapter.ref(record.head_branch)
                        if ref is None or ref.object.sha not in {
                            record.base_sha,
                            record.commit_sha,
                        }:
                            raise PublicationFailure("GITHUB_REF_CONFLICT")
                        if ref.object.sha != record.commit_sha:
                            from urllib.parse import quote

                            ref = await adapter.parsed(
                                Reference,
                                "PATCH",
                                "/git/refs/heads/" + quote(record.head_branch, safe=""),
                                {"sha": record.commit_sha, "force": False},
                            )
                        if (
                            ref.object.sha != record.commit_sha
                            or ref.ref != "refs/heads/" + record.head_branch
                        ):
                            raise PublicationFailure("GITHUB_REF_CONFLICT")
                    elif step == "PR":
                        ref = await adapter.ref(record.head_branch)
                        if ref is None or ref.object.sha != record.commit_sha:
                            raise PublicationFailure("GITHUB_REF_CONFLICT")
                        pr = await adapter.find_pr(record)
                        if pr is None:
                            if uncertain:
                                # No reliable provider idempotency key: absence after an ambiguous
                                # create cannot prove non-creation. Retry reads only, never POST.
                                raise PublicationFailure(
                                    "GITHUB_PR_OUTCOME_UNRESOLVED", retryable=True
                                )
                            pr = await adapter.parsed(
                                PullRequest,
                                "POST",
                                "/pulls",
                                {
                                    "title": (
                                        "Approved implementation for issue "
                                        f"#{preparation.issue_number}"
                                    ),
                                    "head": record.head_branch,
                                    "base": record.base_branch,
                                    "body": (
                                        f"Implements issue #{preparation.issue_number}.\n\n"
                                        f"Approved artifact: `{record.artifact_digest}`\n"
                                        f"Verification: `{artifact.verification_attempt_id}` "
                                        "(full suite PASS).\n"
                                        f"Accepted repairs: {len(artifact.repair_ids)}.\n\n"
                                    )
                                    + adapter.marker(record),
                                    "maintainer_can_modify": False,
                                },
                            )
                            adapter.validate_pr(record, pr)
                        record.github_pr_id, record.pr_number = pr.id, pr.number
                        record.pr_node_id, record.pr_url = pr.node_id, pr.html_url
                    record.status = READY[index + 1]
                    record.confirmed_step = record.status
                    record.last_error_code = None
                    record.last_reconciled_at = datetime.now(UTC)
                    await session.commit()
            raise PublicationFailure("PUBLICATION_STEP_BOUND")
        except PublicationFailure as exc:
            await self.record_failure(context, exc.code)
            raise StageExecutionFailure(exc.code, retryable=exc.retryable) from None
        except APIError as exc:
            await self.record_failure(context, exc.code)
            raise StageExecutionFailure(exc.code, retryable=exc.retryable) from None
        except GitHubClientError as exc:
            code = "GITHUB_" + exc.failure.value
            await self.record_failure(context, code)
            raise StageExecutionFailure(
                code, retryable=exc.failure.value in {"TIMEOUT", "UNAVAILABLE", "RATE_LIMITED"}
            ) from None
        finally:
            await github.close()

    async def record_failure(self, context: StageExecutionContext, code: str) -> None:
        try:
            async with self.database.session() as session:
                _, record = await owned_work(session, context)
                record.last_error_code = code
                await session.commit()
        except StaleOrchestrationWork:
            pass
