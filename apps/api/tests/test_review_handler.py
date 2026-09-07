"""Real review handler/builder with controlled persistence and GitHub read boundaries."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.core.config import Settings
from app.core.errors import APIError
from app.domain.run_lifecycle import AgentRunState
from app.models import AgentRun, IssuePreparation, PlanningArtifactRecord
from app.orchestration.contracts import StageExecutionContext, StageExecutionFailure
from app.planner.contracts import canonical_digest
from app.repository_intelligence.contracts import RepositorySnapshotReadError
from app.review import handler as module
from app.review.build import workspace_digest
from app.review.state import FreezeReview
from tests.test_review import planning, source_archive


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["pass", "stale", "archive", "workspace", "revoked", "rate_limit"])
async def test_review_handler_exact_binding_and_safe_failures(
    monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    plan = planning()
    archive = source_archive({"src/value.js": b"old\n"})
    preparation_id, record_id, impl_id, final_id = (uuid.uuid4() for _ in range(4))
    run = SimpleNamespace(
        id=plan.run_id,
        user_id=uuid.uuid4(),
        repository_id=plan.repository_id,
        state="PREPARING_REVIEW",
        version=8 if mode == "stale" else 9,
        orchestration_generation=5,
        cancel_requested_at=None,
    )
    preparation = SimpleNamespace(
        id=preparation_id, repository_id=run.repository_id, base_sha=plan.base_sha
    )
    record = SimpleNamespace(
        id=record_id,
        artifact_json=plan.model_dump(mode="json"),
        artifact_digest=plan.artifact_digest,
    )
    impl = SimpleNamespace(
        id=impl_id,
        preparation_id=preparation_id,
        planning_artifact_id=record_id,
        base_sha=plan.base_sha,
        proposal_digest=canonical_digest(plan.proposal),
        source_archive_digest="0" * 64
        if mode == "archive"
        else hashlib.sha256(archive).hexdigest(),
    )
    final = SimpleNamespace(
        id=final_id,
        repair_number=0,
        workspace_after="0" * 64
        if mode == "workspace"
        else workspace_digest({"src/value.js": b"new\n"}, {"src/value.js"}),
    )
    command = SimpleNamespace(id=uuid.uuid4())

    class Session:
        async def get(self, model: Any, key: Any) -> Any:
            return {AgentRun: run, IssuePreparation: preparation, PlanningArtifactRecord: record}[
                model
            ]

        async def scalars(self, statement: Any) -> Any:
            return SimpleNamespace(all=lambda: [])

    class DB:
        @asynccontextmanager
        async def session(self) -> AsyncIterator[Session]:
            yield Session()

    class GitHub:
        client = None
        calls = 0
        closed = False

        async def authorize_repository_for_user(self, user: uuid.UUID, repo: uuid.UUID) -> Any:
            assert user == run.user_id and repo == run.repository_id
            self.calls += 1
            if mode == "revoked":
                raise APIError(status_code=403, code="REPOSITORY_NOT_AUTHORIZED", message="Denied")
            return SimpleNamespace(
                repository=SimpleNamespace(id=repo, owner="fixture", name="repo"),
                access_token="controlled-read-token",
            )

        async def close(self) -> None:
            self.closed = True

    github = GitHub()

    async def verified(session: Any, selected: Any) -> Any:
        return final, impl, [command]

    async def source(source: Any, base_sha: str) -> bytes:
        assert base_sha == plan.base_sha
        if mode == "rate_limit":
            raise RepositorySnapshotReadError("RATE_LIMITED", fatal=True)
        return archive

    monkeypatch.setattr(module, "GitHubConnectionService", lambda *args: github)
    monkeypatch.setattr(module, "verified_input", verified)
    monkeypatch.setattr(module, "_build_source_archive", source)
    context = StageExecutionContext(
        run_id=run.id,
        checkpoint_id=uuid.uuid4(),
        stage=AgentRunState.PREPARING_REVIEW,
        generation=5,
        attempt=1,
        run_version=9,
        execution_id=uuid.uuid4(),
    )
    handler = module.ReviewStageHandler(Settings(), cast(Any, DB()))
    if mode == "pass":
        result = await handler.execute(context)
        assert result.next_state == AgentRunState.WAITING_APPROVAL
        action = cast(FreezeReview, result.completion_action)
        assert action.artifact.files[0].after == "new\n"
        assert action.artifact.command_ids == (command.id,)
        assert action.artifact.implementation_attempt_id == impl_id
        assert github.calls == 2
    else:
        with pytest.raises(StageExecutionFailure) as failed:
            await handler.execute(context)
        assert failed.value.retryable == (mode == "rate_limit")
        assert failed.value.code == (
            {
                "revoked": "REPOSITORY_NOT_AUTHORIZED",
                "rate_limit": "REVIEW_SOURCE_RATE_LIMITED",
            }.get(mode, "REVIEW_EVIDENCE_INVALID")
        )
    assert github.closed
