"""Real PostgreSQL and production publication protocol, controlled GitHub HTTP boundary."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx2 as httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.github.client import GitHubClient
from app.github.service import AuthenticatedUser, AuthorizedRepository
from app.main import create_app
from app.models import AgentRun, Approval, GitHubInstallation, Repository, RunJob
from app.models.pull_request import PullRequestRecord
from app.orchestration.contracts import OrchestrationJobPayload, StageExecutionFailure
from app.orchestration.policy import RetryPolicy
from app.orchestration.state import (
    OrchestrationContractMismatch,
    StaleOrchestrationWork,
    cancel_orchestration,
    claim_orchestration_job,
    complete_orchestration_stage,
    fail_orchestration_stage,
    recover_orchestration,
)
from app.publication import handler as handler_module
from app.publication.contracts import PublicationFailure
from app.publication.service import PublicationService
from app.publication.state import approved, owned_work
from app.review.build import blob_sha


class Remote:
    """Persistent fake external Git database; applies a write before injected response loss."""

    def __init__(self, repository: Repository, case: int) -> None:
        self.repository, self.case = repository, case
        self.refs: dict[str, str] = {"main": "a" * 40}
        self.commit: dict[str, Any] | None = None
        self.pr: dict[str, Any] | None = None
        self.writes: list[str] = []
        self.lost = False
        self.tree_payload: dict[str, Any] | None = None

    def request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.split(self.repository.name, 1)[-1]
        payload = json.loads(request.content) if request.content else {}
        result: Any
        if request.method == "GET":
            if self.case == 12 and self.writes and not self.lost:
                self.lost = True
                raise httpx.ReadTimeout("controlled interruption between steps", request=request)
            if path.startswith("/git/ref/heads/"):
                name = path.removeprefix("/git/ref/heads/")
                if name not in self.refs:
                    return httpx.Response(404)
                result = {"ref": "refs/heads/" + name, "object": {"sha": self.refs[name]}}
            elif path.startswith("/commits/"):
                result = {"sha": "a" * 40, "commit": {"tree": {"sha": "b" * 40}}}
            elif path.startswith("/git/trees/"):
                final = path.endswith("c" * 40)
                result = {
                    "sha": "c" * 40 if final else "b" * 40,
                    "truncated": False,
                    "tree": [
                        {
                            "path": "src/new.ts",
                            "mode": "100644",
                            "type": "blob",
                            "sha": blob_sha(b"export {};\n"),
                        }
                    ]
                    if final
                    else [],
                }
                if final and self.case == 17:
                    result["tree"].append(
                        {
                            "path": "unapproved.txt",
                            "mode": "100644",
                            "type": "blob",
                            "sha": "f" * 40,
                        }
                    )
            elif path.startswith("/git/commits/"):
                result = self.commit
            elif path == "/pulls":
                result = [self.pr] if self.pr else []
            else:
                raise AssertionError(path)
            return httpx.Response(200, json=result)
        self.writes.append(path)
        if path == "/git/refs":
            name = payload["ref"].removeprefix("refs/heads/")
            if name in self.refs:
                return httpx.Response(422)
            self.refs[name] = payload["sha"]
            result = {"ref": payload["ref"], "object": {"sha": payload["sha"]}}
        elif path == "/git/trees":
            if self.tree_payload:
                assert self.tree_payload == payload
            self.tree_payload = payload
            result = {"sha": "c" * 40}
        elif path == "/git/commits":
            result = {
                **payload,
                "sha": "d" * 40,
                "tree": {"sha": payload["tree"]},
                "parents": [{"sha": sha} for sha in payload["parents"]],
            }
            if self.commit:
                assert self.commit == result
            self.commit = result
        elif path.startswith("/git/refs/heads/"):
            assert payload["force"] is False
            name = path.removeprefix("/git/refs/heads/")
            self.refs[name] = payload["sha"]
            result = {"ref": "refs/heads/" + name, "object": {"sha": payload["sha"]}}
        elif path == "/pulls":
            assert self.pr is None, "duplicate PR create"
            repo = {"id": self.repository.github_repository_id}
            self.pr = {
                "id": 12345,
                "number": 17,
                "node_id": "PR_controlled",
                "body": payload["body"],
                "html_url": f"https://github.com/{self.repository.owner}/{self.repository.name}/pull/17",
                "head": {"ref": payload["head"], "sha": "d" * 40, "repo": repo},
                "base": {"ref": payload["base"], "sha": "a" * 40, "repo": repo},
            }
            result = self.pr
        else:
            raise AssertionError(path)
        lost_path = {
            2: "/git/refs",
            3: "/git/commits",
            4: "/git/refs/heads/",
            5: "/pulls",
            13: "/pulls",
        }.get(self.case)
        if not self.lost and lost_path and path.startswith(lost_path):
            self.lost = True
            if self.case == 13:
                self.pr = None
            raise httpx.ReadTimeout("controlled response loss", request=request)
        if self.case == 7:
            self.refs["main"] = "e" * 40
        return httpx.Response(201, json=result)


async def verify_publication(database: Database, run_id: uuid.UUID, case: int) -> None:
    async with database.session() as session:
        run = await session.get(AgentRun, run_id)
        assert run
        repo = await session.get(Repository, run.repository_id)
        approval = await session.scalar(select(Approval).where(Approval.run_id == run_id))
        assert repo and approval
        installation = GitHubInstallation(
            id=uuid.uuid4(),
            github_installation_id=100000 + case,
            account_id=100000 + case,
            account_login="controlled",
            account_type="User",
            status="ACTIVE",
            repository_selection="selected",
            permissions={"contents": "write", "pull_requests": "write"},
            last_synced_at=datetime.now(UTC),
        )
        session.add(installation)
        repo.installation_id = installation.id
        repo.permissions = {"push": True}
        await session.commit()
    remote = Remote(repo, case)
    transport = httpx.AsyncClient(transport=httpx.MockTransport(remote.request))
    client = GitHubClient(Settings(), transport)
    identity = AuthenticatedUser(
        session_id=uuid.uuid4(),
        user_id=run.user_id,
        github_user_id=100000 + case,
        github_login="controlled",
        display_name=None,
    )
    owner_id = run.user_id
    canonical_repo: Repository = repo

    class Authorization:
        revoked = False
        foreign = False

        async def require_session(self, token: str | None) -> Any:
            if token is None:
                raise APIError(status_code=401, code="SESSION_EXPIRED", message="Session required.")
            if self.foreign:
                return type(identity)(
                    session_id=uuid.uuid4(),
                    user_id=uuid.uuid4(),
                    github_user_id=999,
                    github_login="foreign",
                    display_name=None,
                )
            return identity

        async def authorize_repository(
            self, token: str | None, repository_id: uuid.UUID
        ) -> AuthorizedRepository:
            return await self.authorize_repository_for_user(owner_id, repository_id)

        async def authorize_repository_for_user(
            self, user_id: uuid.UUID, repository_id: uuid.UUID
        ) -> AuthorizedRepository:
            assert user_id == owner_id and repository_id == canonical_repo.id
            if self.revoked:
                raise APIError(
                    status_code=403, code="REPOSITORY_NOT_AUTHORIZED", message="Access revoked."
                )
            return AuthorizedRepository(
                identity=identity, access_token="controlled-token", repository=canonical_repo
            )

        async def close(self) -> None:
            pass

    github = Authorization()
    github.database, github.client = database, client  # type: ignore[attr-defined]
    service = PublicationService(database, cast(Any, github))
    try:
        for token, foreign, requested in [
            (None, False, approval.id),
            ("session", True, approval.id),
            ("session", False, uuid.uuid4()),
        ]:
            github.foreign = foreign
            with pytest.raises(APIError):
                await service.start(
                    token, run.id, requested, run.version, "publication-denied", "publication"
                )
        github.foreign = False
        assert not remote.writes
        if case == 6:
            remote.refs["main"] = "e" * 40
        if case == 15:
            repo.default_branch = "renamed"
            remote.refs["renamed"] = "a" * 40
        if case == 9:
            async with database.session() as session:
                await session.execute(
                    update(GitHubInstallation)
                    .where(GitHubInstallation.id == installation.id)
                    .values(permissions={"contents": "read"})
                )
                await session.commit()
        if case in {6, 9, 14, 15}:
            with pytest.raises(APIError):
                await service.start(
                    "session", run.id, approval.id, run.version, "publication-one", "publication"
                )
            assert not remote.writes
            if case in {6, 15}:
                assert (await service.get("session", run.id)).state == "BLOCKED_STALE_BASE"
            return
        payload: OrchestrationJobPayload | None
        if case == 1:
            async with database.session() as session:
                current = await session.get(AgentRun, run.id)
                assert current
                with session.no_autoflush:
                    for field in ("version", "orchestration_generation"):
                        original = getattr(current, field)
                        setattr(current, field, original + 1)
                        with pytest.raises(PublicationFailure):
                            await approved(session, current, approval.id)
                        setattr(current, field, original)
                    saved = await session.get(Approval, approval.id)
                    assert saved
                    saved.artifact_digest = "f" * 64
                    with pytest.raises(PublicationFailure):
                        await approved(session, current, approval.id)
            results = await asyncio.gather(
                *[
                    service.start(
                        "session",
                        run.id,
                        approval.id,
                        run.version,
                        "publication-one",
                        "publication",
                    )
                    for _ in range(2)
                ]
            )
            assert sum(result is not None for result in results) == 1
            payload = next(result for result in results if result is not None)
        else:
            payload = await service.start(
                "session", run.id, approval.id, run.version, "publication-one", "publication"
            )
        assert payload
        assert (
            await service.start(
                "session", run.id, approval.id, run.version, "publication-one", "publication"
            )
            is None
        )
        with pytest.raises(APIError):
            await service.start(
                "session", run.id, approval.id, run.version + 1, "publication-one", "publication"
            )
        snapshot = await service.get("session", run.id)
        assert snapshot.operation and snapshot.state == "PR_CREATING"
        assert snapshot.operation.head_branch.endswith(run.id.hex)
        if case == 8:
            remote.refs[snapshot.operation.head_branch] = "f" * 40
        if case == 16:
            github.revoked = True
        if case == 11:
            async with database.session() as session:
                current = await session.get(AgentRun, run.id)
                assert current
                await cancel_orchestration(
                    session, current, user_id=run.user_id, event_payload_max_bytes=16384
                )
                await session.commit()
            async with database.session() as session:
                assert not (
                    await claim_orchestration_job(
                        session, payload, lease_seconds=120, event_payload_max_bytes=16384
                    )
                ).applied
            assert not remote.writes
            return
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(handler_module, "GitHubConnectionService", lambda *_: github)
            for attempt in range(1, 4):
                async with database.session() as session:
                    claim = await claim_orchestration_job(
                        session, payload, lease_seconds=120, event_payload_max_bytes=16384
                    )
                    await session.commit()
                assert claim.context and claim.lease_owner
                if case == 10 and attempt == 1:
                    async with database.session() as session:
                        await session.execute(
                            update(RunJob)
                            .where(RunJob.id == payload.job_id)
                            .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
                        )
                        await session.commit()
                    async with database.session() as session:
                        with pytest.raises(StaleOrchestrationWork):
                            await owned_work(session, claim.context)
                    async with database.session() as session:
                        dispatch = await recover_orchestration(
                            session,
                            run.id,
                            expected_run_version=claim.context.run_version,
                            request_id="recovery",
                            event_payload_max_bytes=16384,
                        )
                        await session.commit()
                    assert dispatch.payload
                    payload = dispatch.payload
                    continue
                try:
                    result = await handler_module.PublicationStageHandler(
                        Settings(), database
                    ).execute(claim.context)
                except StageExecutionFailure as failure:
                    if case in {2, 5} and attempt == 1:
                        async with database.session() as session:
                            current = await session.get(AgentRun, run.id)
                            assert current
                            with pytest.raises(OrchestrationContractMismatch):
                                await cancel_orchestration(
                                    session,
                                    current,
                                    user_id=run.user_id,
                                    event_payload_max_bytes=16384,
                                )
                    if case == 12:
                        async with database.session() as session:
                            current = await session.get(AgentRun, run.id)
                            assert current
                            await cancel_orchestration(
                                session, current, user_id=run.user_id, event_payload_max_bytes=16384
                            )
                            await session.commit()
                        assert remote.writes == ["/git/refs"] and remote.pr is None
                        assert (await service.get("session", run.id)).state == "CANCELLED"
                        return
                    async with database.session() as session:
                        outcome = await fail_orchestration_stage(
                            session,
                            payload,
                            claim.lease_owner,
                            claim.context.run_version,
                            failure,
                            retry_policy=RetryPolicy(3),
                            request_id=f"retry:{attempt}",
                            event_payload_max_bytes=16384,
                        )
                        await session.commit()
                    if outcome.retry_payload:
                        payload = outcome.retry_payload
                        continue
                    assert case in {8, 13, 16, 17}, failure.code
                    break
                async with database.session() as session:
                    await complete_orchestration_stage(
                        session,
                        payload,
                        claim.lease_owner,
                        claim.context.run_version,
                        result,
                        event_payload_max_bytes=16384,
                    )
                    await session.commit()
                break
        github.revoked = False
        final = await service.get("session", run.id)
        assert final.operation
        if case in {7, 8, 13, 16, 17}:
            assert final.state == ("BLOCKED_STALE_BASE" if case == 7 else "FAILED")
            assert remote.pr is None
        else:
            assert final.state == "COMPLETED" and final.operation.pr_number == 17
            assert final.operation.commit_sha == "d" * 40
            assert remote.writes.count("/pulls") == 1
            assert remote.writes.count("/git/refs") == 1
            assert final == await PublicationService(database, cast(Any, github)).get(
                "session", run.id
            )
            if case == 1:
                from types import SimpleNamespace

                application = create_app(
                    settings=Settings.model_validate({"web_origin": "http://localhost:3000"}),
                    database=database,
                    github_service=cast(Any, github),
                    job_queue=cast(Any, SimpleNamespace()),
                )
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=application),
                    base_url="http://localhost",
                    cookies={"issue_to_pr_session": "session"},
                ) as api:
                    response = await api.get(f"/api/v1/runs/{run.id}/pull-request")
                    assert (
                        response.status_code == 200
                        and response.headers["Cache-Control"] == "no-store"
                    )
                    assert response.json()["operation"]["pr_number"] == 17
                    replay = await api.post(
                        f"/api/v1/runs/{run.id}/pull-request",
                        json={"approval_id": str(approval.id)},
                        headers={
                            "Origin": "http://localhost:3000",
                            "If-Match": str(run.version),
                            "Idempotency-Key": "publication-one",
                        },
                    )
                    assert replay.status_code == 202 and replay.json()["operation"]["id"] == str(
                        final.operation.id
                    )
                assert remote.writes.count("/pulls") == 1
            async with database.session() as session:
                with pytest.raises(DBAPIError):
                    async with session.begin_nested():
                        await session.execute(
                            update(PullRequestRecord)
                            .where(PullRequestRecord.run_id == run.id)
                            .values(commit_sha="f" * 40)
                        )
    finally:
        await transport.aclose()
