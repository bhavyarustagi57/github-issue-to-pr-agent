import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.analysis.contracts import AnalysisRunResponse
from app.analysis.service import AnalysisCreation, RepositoryAnalysisService
from app.core.config import AppEnvironment, Settings
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.service import GitHubConnectionService
from app.main import create_app
from app.models import RepositoryAnalysisStatus
from app.redis_runtime import RedisRuntime


class NoopDatabase(Database):
    def __init__(self) -> None:
        super().__init__(None, 0.1)


class NoopRedis(RedisRuntime):
    def __init__(self) -> None:
        super().__init__(None, namespace="analysis_api_test", timeout_seconds=0.1)


class FakeGitHub:
    async def close(self) -> None:
        return None


class FakeQueue:
    def enqueue_analysis(self, payload: object) -> None:
        return None

    def enqueue_orchestration(self, payload: object) -> None:
        return None


def response() -> AnalysisRunResponse:
    now = datetime(2026, 9, 1, tzinfo=UTC)
    return AnalysisRunResponse.model_validate(
        {
            "run_id": "10000000-0000-4000-8000-000000000001",
            "state": "CREATED",
            "run_version": 1,
            "orchestration_generation": 0,
            "orchestration_checkpoint": None,
            "current_step": "ANALYSIS_QUEUED",
            "analysis_status": "PENDING",
            "analysis_stage": "QUEUED",
            "analysis_version": 1,
            "attempt": 1,
            "max_attempts": 3,
            "repository": {
                "id": "20000000-0000-4000-8000-000000000002",
                "owner": "private-owner",
                "name": "private-repository",
                "is_private": True,
            },
            "issue": {
                "preparation_id": "30000000-0000-4000-8000-000000000003",
                "github_issue_id": 7001,
                "number": 1,
                "title": "Safe issue data",
                "base_branch": "main",
                "base_sha": "a" * 40,
            },
            "index": None,
            "context": None,
            "failure_code": None,
            "failure_summary": None,
            "cancel_requested": False,
            "created_at": now,
            "updated_at": now,
            "started_at": None,
            "completed_at": None,
        }
    )


def test_terminal_planning_failure_takes_precedence_over_completed_analysis_status() -> None:
    now = datetime(2026, 9, 3, tzinfo=UTC)
    service = cast(
        Any,
        SimpleNamespace(
            settings=Settings.model_validate(
                {"app_env": AppEnvironment.TEST, "web_origin": "http://localhost:3000"}
            )
        ),
    )
    result = RepositoryAnalysisService._response_from_records(
        service,
        cast(
            Any,
            SimpleNamespace(
                id=uuid.uuid4(),
                state=AgentRunState.FAILED,
                version=5,
                orchestration_generation=1,
                current_step="PLANNING_FAILED",
                failure_category="PROVIDER_STRUCTURED_OUTPUT_INVALID",
                failure_summary="Planning failed safely.",
                cancel_requested_at=None,
            ),
        ),
        cast(
            Any,
            SimpleNamespace(
                status=RepositoryAnalysisStatus.READY,
                current_stage="ANALYSIS_READY",
                version=4,
                attempt=1,
                index_artifact=None,
                context_artifact=None,
                failure_code=None,
                failure_summary=None,
                created_at=now,
                updated_at=now,
                started_at=now,
                completed_at=now,
            ),
        ),
        cast(
            Any,
            SimpleNamespace(
                id=uuid.uuid4(),
                github_issue_id=7,
                issue_number=7,
                issue_title="Safe issue",
                base_branch="main",
                base_sha="a" * 40,
            ),
        ),
        cast(
            Any,
            SimpleNamespace(
                id=uuid.uuid4(), owner="fixture-owner", name="fixture", is_private=True
            ),
        ),
        None,
    )
    assert result.analysis_status == RepositoryAnalysisStatus.READY
    assert result.state == AgentRunState.FAILED
    assert result.failure_code == "PROVIDER_STRUCTURED_OUTPUT_INVALID"
    assert result.failure_summary == "Planning failed safely."


def client() -> TestClient:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "web_origin": "http://localhost:3000"}
    )
    application = create_app(
        settings=settings,
        database=NoopDatabase(),
        redis=NoopRedis(),
        job_queue=cast(Any, FakeQueue()),
        github_service=cast(GitHubConnectionService, FakeGitHub()),
    )
    return TestClient(application)


def test_analysis_create_requires_trusted_origin_and_replays_idempotently(
    monkeypatch: MonkeyPatch,
) -> None:
    calls: list[tuple[str | None, uuid.UUID, str]] = []

    async def fake_create(
        self: RepositoryAnalysisService,
        session_token: str | None,
        preparation_id: uuid.UUID,
        *,
        idempotency_key: str,
        request_id: str,
    ) -> AnalysisCreation:
        calls.append((session_token, preparation_id, idempotency_key))
        return AnalysisCreation(response(), created=len(calls) == 1)

    monkeypatch.setattr(RepositoryAnalysisService, "create", fake_create)
    with client() as api:
        api.cookies.set("issue_to_pr_session", "opaque-session")
        rejected = api.post(
            "/api/v1/runs",
            headers={"Idempotency-Key": "analysis-key-123"},
            json={"preparation_id": "30000000-0000-4000-8000-000000000003"},
        )
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "CSRF_ORIGIN_INVALID"

        headers = {
            "Origin": "http://localhost:3000",
            "Idempotency-Key": "analysis-key-123",
        }
        created = api.post(
            "/api/v1/runs",
            headers=headers,
            json={"preparation_id": "30000000-0000-4000-8000-000000000003"},
        )
        replay = api.post(
            "/api/v1/runs",
            headers=headers,
            json={"preparation_id": "30000000-0000-4000-8000-000000000003"},
        )
    assert created.status_code == 202
    assert replay.status_code == 200
    assert created.json()["run_id"] == replay.json()["run_id"]
    assert calls == [
        ("opaque-session", uuid.UUID("30000000-0000-4000-8000-000000000003"), "analysis-key-123"),
        ("opaque-session", uuid.UUID("30000000-0000-4000-8000-000000000003"), "analysis-key-123"),
    ]


def test_analysis_read_uses_canonical_contract(monkeypatch: MonkeyPatch) -> None:
    async def fake_get(
        self: RepositoryAnalysisService, session_token: str | None, run_id: uuid.UUID
    ) -> AnalysisRunResponse:
        assert session_token == "opaque-session"
        assert run_id == response().run_id
        return response()

    monkeypatch.setattr(RepositoryAnalysisService, "get", fake_get)
    with client() as api:
        api.cookies.set("issue_to_pr_session", "opaque-session")
        result = api.get(f"/api/v1/runs/{response().run_id}")
    assert result.status_code == 200
    assert result.json()["analysis_status"] == RepositoryAnalysisStatus.PENDING
    assert result.json()["issue"]["base_sha"] == "a" * 40


def test_analysis_retry_and_cancel_require_origin_and_version(monkeypatch: MonkeyPatch) -> None:
    calls: list[tuple[str, int, str | None]] = []

    async def fake_retry(
        self: RepositoryAnalysisService,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        request_id: str,
        expected_run_version: int,
    ) -> AnalysisRunResponse:
        assert session_token == "opaque-session"
        assert run_id == response().run_id
        calls.append(("retry", expected_run_version, None))
        return response()

    async def fake_cancel(
        self: RepositoryAnalysisService,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        expected_run_version: int,
        idempotency_key: str,
    ) -> AnalysisRunResponse:
        assert session_token == "opaque-session"
        assert run_id == response().run_id
        calls.append(("cancel", expected_run_version, idempotency_key))
        return response()

    monkeypatch.setattr(RepositoryAnalysisService, "retry", fake_retry)
    monkeypatch.setattr(RepositoryAnalysisService, "cancel", fake_cancel)
    run_path = f"/api/v1/runs/{response().run_id}"
    with client() as api:
        api.cookies.set("issue_to_pr_session", "opaque-session")
        missing_version = api.post(f"{run_path}/retry", headers={"Origin": "http://localhost:3000"})
        bad_origin = api.post(
            f"{run_path}/retry", headers={"If-Match": "7", "Origin": "http://evil.invalid"}
        )
        retried = api.post(
            f"{run_path}/retry",
            headers={"If-Match": "7", "Origin": "http://localhost:3000"},
        )
        cancelled = api.post(
            f"{run_path}/cancel",
            headers={
                "If-Match": "8",
                "Idempotency-Key": "cancel-key-123",
                "Origin": "http://localhost:3000",
            },
        )
    assert missing_version.status_code == 422
    assert bad_origin.status_code == 403
    assert retried.status_code == 202
    assert cancelled.status_code == 200
    assert calls == [("retry", 7, None), ("cancel", 8, "cancel-key-123")]


def test_orchestration_resume_requires_origin_and_version(monkeypatch: MonkeyPatch) -> None:
    calls: list[int] = []

    async def fake_resume(
        self: RepositoryAnalysisService,
        session_token: str | None,
        run_id: uuid.UUID,
        *,
        request_id: str,
        expected_run_version: int,
    ) -> AnalysisRunResponse:
        assert session_token == "opaque-session"
        assert run_id == response().run_id
        assert request_id
        calls.append(expected_run_version)
        return response()

    monkeypatch.setattr(RepositoryAnalysisService, "resume", fake_resume)
    run_path = f"/api/v1/runs/{response().run_id}/resume"
    with client() as api:
        api.cookies.set("issue_to_pr_session", "opaque-session")
        missing_version = api.post(run_path, headers={"Origin": "http://localhost:3000"})
        bad_origin = api.post(
            run_path,
            headers={"If-Match": "2", "Origin": "http://evil.invalid"},
        )
        resumed = api.post(
            run_path,
            headers={"If-Match": "2", "Origin": "http://localhost:3000"},
        )
    assert missing_version.status_code == 422
    assert bad_origin.status_code == 403
    assert resumed.status_code == 202
    assert calls == [2]
