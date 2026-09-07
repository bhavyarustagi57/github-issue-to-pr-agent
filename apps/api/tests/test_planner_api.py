import uuid
from typing import Any, cast

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.core.config import AppEnvironment, Settings
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.service import GitHubConnectionService
from app.main import create_app
from app.planner.contracts import PlanningWorkspaceResponse
from app.planner.query import PlanningArtifactService
from app.redis_runtime import RedisRuntime


class NoopDatabase(Database):
    def __init__(self) -> None:
        super().__init__(None, 0.1)


class NoopRedis(RedisRuntime):
    def __init__(self) -> None:
        super().__init__(None, namespace="planner_api_test", timeout_seconds=0.1)


class FakeGitHub:
    async def close(self) -> None:
        return None


class FakeQueue:
    def enqueue_analysis(self, payload: object) -> None:
        return None

    def enqueue_orchestration(self, payload: object) -> None:
        return None


def test_planning_workspace_route_uses_authenticated_canonical_projection(
    monkeypatch: MonkeyPatch,
) -> None:
    run_id = uuid.uuid4()
    repository_id = uuid.uuid4()
    calls: list[tuple[str | None, uuid.UUID]] = []
    expected = PlanningWorkspaceResponse(
        run_id=run_id,
        repository_id=repository_id,
        state=AgentRunState.PLANNING,
        run_version=3,
        current_step="PLANNING",
        cancel_requested=False,
        failure_code=None,
        failure_summary=None,
        checkpoints=[],
        artifact=None,
        artifact_created_at=None,
        tool_activity=[],
        model_activity=[],
        timeline=[],
        history_truncated=False,
    )

    async def fake_get_workspace(
        self: PlanningArtifactService,
        session_token: str | None,
        requested_run_id: uuid.UUID,
    ) -> PlanningWorkspaceResponse:
        calls.append((session_token, requested_run_id))
        return expected

    monkeypatch.setattr(PlanningArtifactService, "get_workspace", fake_get_workspace)
    application = create_app(
        settings=Settings.model_validate(
            {"app_env": AppEnvironment.TEST, "web_origin": "http://localhost:3000"}
        ),
        database=NoopDatabase(),
        redis=NoopRedis(),
        job_queue=cast(Any, FakeQueue()),
        github_service=cast(GitHubConnectionService, FakeGitHub()),
    )
    with TestClient(application) as client:
        client.cookies.set("issue_to_pr_session", "opaque-session")
        response = client.get(f"/api/v1/runs/{run_id}/planning-workspace")
    assert response.status_code == 200
    assert response.json()["current_step"] == "PLANNING"
    assert calls == [("opaque-session", run_id)]
