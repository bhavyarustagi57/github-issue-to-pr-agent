import asyncio
import base64
import importlib
import os
import re
import signal
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.core.config import AppEnvironment, Settings
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import event_id_for_sse
from app.events.publisher import EventPublicationUnavailable, OutboxPublisher
from app.github.schemas import (
    GitHubBlob,
    GitHubCommit,
    GitHubCommitDetails,
    GitHubCommitTreePointer,
    GitHubTree,
    GitHubTreeEntry,
)
from app.github.service import AuthenticatedUser, AuthorizedRepository
from app.models import (
    AgentRun,
    EventOutbox,
    IssuePreparation,
    OrchestrationCheckpoint,
    OrchestrationCheckpointStatus,
    PlanningArtifactRecord,
    Repository,
    RepositoryAnalysis,
    RepositoryAnalysisStatus,
    RunEvent,
    RunJob,
    User,
)
from app.orchestration.contracts import (
    OrchestrationJobPayload,
    StageExecutionContext,
    StageExecutionResult,
)
from app.planner.contracts import (
    CodeChangeProposal,
    ImplementationPlan,
    PatchOperation,
    PatchOperationKind,
    PlanningArtifact,
    PlanPath,
    PlanPathKind,
    PlanStep,
    VerificationStep,
    canonical_digest,
)
from app.planner.persistence import PersistPlanningArtifact
from app.queueing.broker import DramatiqJobQueue, broker_from_settings
from app.queueing.contracts import RepositoryAnalysisJobPayload, SyntheticRunJobPayload
from app.redis_runtime import RedisRuntime

pytestmark = [pytest.mark.async_infrastructure, pytest.mark.anyio]

ROOT = Path(__file__).resolve().parents[3]
API_PORT = 18081


class FailingPublicationRedis(RedisRuntime):
    async def publish_event_wakeup(self, run_id: uuid.UUID, event_id: uuid.UUID) -> None:
        raise RuntimeError("controlled Redis publication failure")


class FixturePlannerHandler:
    """Controlled model-boundary fake; production PlannerService is covered separately."""

    capability_name = "planner"

    def __init__(self, database: Database) -> None:
        self.database = database

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        async with self.database.session() as session:
            run = await session.get(AgentRun, context.run_id)
            analysis = await session.scalar(
                select(RepositoryAnalysis).where(RepositoryAnalysis.run_id == context.run_id)
            )
        assert run is not None and analysis is not None
        assert analysis.index_digest is not None and analysis.context_digest is not None
        plan = ImplementationPlan(
            objective="Propose the controlled integration fixture change.",
            steps=[
                PlanStep(
                    order=1,
                    title="Add fixture plan file",
                    description="Propose a new file without applying it.",
                    paths=[
                        PlanPath(
                            path="src/planned.ts",
                            kind=PlanPathKind.NEW,
                            reason="Controlled async integration fixture.",
                        )
                    ],
                )
            ],
            verification=[
                VerificationStep(command="npm test", purpose="Verify the fixture change")
            ],
        )
        proposal = CodeChangeProposal(
            summary="Controlled, unapplied async integration proposal.",
            operations=[
                PatchOperation(
                    operation=PatchOperationKind.ADD,
                    path="src/planned.ts",
                    replacement_content="export {};\n",
                    justification="Controlled async integration fixture.",
                )
            ],
        )
        values: dict[str, object] = {
            "schema_version": 1,
            "run_id": str(run.id),
            "repository_id": str(run.repository_id),
            "checkpoint_id": str(context.checkpoint_id),
            "generation": context.generation,
            "attempt": context.attempt,
            "base_sha": analysis.base_sha,
            "repository_index_digest": analysis.index_digest,
            "context_digest": analysis.context_digest,
            "plan": plan.model_dump(mode="json"),
            "proposal": proposal.model_dump(mode="json"),
        }
        artifact = PlanningArtifact(
            run_id=run.id,
            repository_id=run.repository_id,
            checkpoint_id=context.checkpoint_id,
            generation=context.generation,
            attempt=context.attempt,
            base_sha=analysis.base_sha,
            repository_index_digest=analysis.index_digest,
            context_digest=analysis.context_digest,
            plan=plan,
            proposal=proposal,
            artifact_digest=canonical_digest(values),
        )
        return StageExecutionResult(
            next_state=None,
            detail_code="PLAN_READY",
            completion_action=PersistPlanningArtifact(artifact),
        )


def guarded_settings() -> Settings:
    if os.environ.get("ALLOW_ASYNC_INFRASTRUCTURE_TESTS") != "1":
        pytest.fail("ALLOW_ASYNC_INFRASTRUCTURE_TESTS=1 is required")
    database_url = os.environ.get("TEST_DATABASE_URL")
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.fail("TEST_DATABASE_URL and TEST_REDIS_URL are required")
    parsed_database = make_url(database_url)
    if (
        parsed_database.drivername != "postgresql+asyncpg"
        or re.fullmatch(r"issue_to_pr_[a-z0-9_]*_test", parsed_database.database or "") is None
    ):
        pytest.fail("refusing a database outside the guarded test naming contract")
    parsed_redis = httpx.URL(redis_url.replace("redis://", "http://", 1))
    if parsed_redis.host not in {"127.0.0.1", "localhost"}:
        pytest.fail("async integration Redis must be loopback-only")
    return Settings.model_validate(
        {
            "app_env": AppEnvironment.TEST,
            "database_url": database_url,
            "redis_url": redis_url,
            "redis_namespace": f"issue_to_pr_async_{uuid.uuid4().hex[:8]}",
            "enable_synthetic_pipeline": True,
            "event_keepalive_seconds": 1,
        }
    )


def neighboring_database_url(settings: Settings) -> str:
    url = make_url(settings.require_database_url())
    return url.set(port=(url.port or 5432) + 1).render_as_string(hide_password=False)


def neighboring_redis_url(settings: Settings) -> str:
    url = httpx.URL(settings.require_redis_url())
    return str(url.copy_with(port=(url.port or 6379) + 1))


def process_environment(settings: Settings) -> dict[str, str]:
    environment = os.environ.copy()
    environment.update(
        {
            "APP_ENV": "test",
            "DATABASE_URL": settings.require_database_url(),
            "REDIS_URL": settings.require_redis_url(),
            "REDIS_NAMESPACE": settings.redis_namespace,
            "ENABLE_SYNTHETIC_PIPELINE": "1",
            "EVENT_KEEPALIVE_SECONDS": "1",
            # The synthetic infrastructure gate owns only PostgreSQL/Redis. Do not inherit
            # developer-machine provider or sandbox configuration into the subprocess.
            "SANDBOX_CONTROL_URL": "",
            "SANDBOX_CONTROL_TOKEN": "",
            "OPENAI_API_KEY": "",
            "PYTHONPATH": os.pathsep.join(
                [str(ROOT / "apps" / "api"), str(ROOT / "apps" / "worker" / "src")]
            ),
        }
    )
    return environment


async def wait_for_api(client: httpx.AsyncClient, process: subprocess.Popen[str]) -> None:
    for _ in range(80):
        if process.poll() is not None:
            stdout, stderr = process.communicate()
            pytest.fail(f"API exited before readiness: {stdout[-1000:]} {stderr[-1000:]}")
        try:
            response = await client.get("/ready")
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        await asyncio.sleep(0.1)
    pytest.fail("API did not become ready")


async def real_readiness_failure(environment: dict[str, str], port: int) -> str:
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=ROOT / "apps" / "api",
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
            for _ in range(80):
                try:
                    if (await client.get("/health")).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.1)
            response = await client.get("/ready")
            assert response.status_code == 503
            return str(response.json()["error"]["code"])
    finally:
        stop_process(process)


async def next_sse_event(lines: AsyncIterator[str]) -> tuple[str, str, dict[str, Any]]:
    event_id = ""
    event_name = ""
    async with asyncio.timeout(10):
        async for line in lines:
            if line.startswith("id: "):
                event_id = line[4:]
            elif line.startswith("event: "):
                event_name = line[7:]
            elif line.startswith("data: "):
                return event_id, event_name, httpx.Response(200, content=line[6:].encode()).json()
    raise AssertionError("SSE event was not received")


def stop_process(process: subprocess.Popen[str] | None, *, process_group: bool = False) -> None:
    if process is None or process.poll() is not None:
        return
    if process_group and sys.platform == "win32":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if process_group and sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                capture_output=True,
                text=True,
            )
        else:
            process.kill()
            process.wait(timeout=5)


async def test_real_api_queue_worker_database_outbox_redis_and_sse() -> None:
    settings = guarded_settings()
    database = Database.from_settings(settings)
    redis = RedisRuntime.from_settings(settings)
    user_id, repository_id = uuid.uuid4(), uuid.uuid4()
    api_process: subprocess.Popen[str] | None = None
    worker_process: subprocess.Popen[str] | None = None
    environment = process_environment(settings)
    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(
                        id=user_id,
                        github_user_id=uuid.uuid4().int % 1_000_000_000,
                        github_login="async-infrastructure-fixture",
                    ),
                    Repository(
                        id=repository_id,
                        github_repository_id=uuid.uuid4().int % 1_000_000_000,
                        github_node_id=f"R_{uuid.uuid4().hex}",
                        owner="controlled-fixture",
                        name="async-infrastructure",
                        is_private=True,
                        default_branch="main",
                    ),
                ]
            )
            await session.commit()

        api_process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(API_PORT),
                "--log-level",
                "warning",
            ],
            cwd=ROOT / "apps" / "api",
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{API_PORT}") as client:
            await wait_for_api(client, api_process)
            response = await client.post(
                "/api/v1/_infrastructure/synthetic-runs",
                headers={"X-Request-ID": "async-integration-request"},
                json={"user_id": str(user_id), "repository_id": str(repository_id)},
            )
            assert response.status_code == 202, response.text
            created = response.json()
            run_id, job_id = uuid.UUID(created["run_id"]), uuid.UUID(created["job_id"])

            async with database.session() as session:
                initial_event = await session.scalar(
                    select(RunEvent).where(
                        RunEvent.run_id == run_id,
                        RunEvent.event_name == "run.created",
                    )
                )
            assert initial_event is not None
            invalid = await client.get(f"/api/v1/runs/{uuid.uuid4()}/events")
            assert invalid.status_code == 404
            assert invalid.json()["error"]["code"] == "RUN_NOT_FOUND"

            # Enqueue the same durable logical job a second time before starting the worker.
            queue = DramatiqJobQueue.from_settings(settings)
            queue.enqueue_synthetic(
                SyntheticRunJobPayload(
                    job_id=job_id,
                    run_id=run_id,
                    stage=AgentRunState.ANALYZING,
                    attempt=1,
                    expected_version=1,
                    request_id="async-integration-request",
                )
            )

            async with client.stream(
                "GET",
                f"/api/v1/runs/{run_id}/events",
                headers={"Last-Event-ID": event_id_for_sse(initial_event.id)},
            ) as stream:
                assert stream.status_code == 200
                assert stream.headers["content-type"].startswith("text/event-stream")
                worker_process = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "dramatiq",
                        "issue_pr_worker.actors",
                        "--processes",
                        "1",
                        "--threads",
                        "1",
                        "--queues",
                        "issue_to_pr.infrastructure",
                    ],
                    cwd=ROOT / "apps" / "api",
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    creationflags=(
                        subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
                    ),
                )
                live_id, live_name, live_data = await next_sse_event(stream.aiter_lines())
                assert live_name == "run.state_changed"
                assert live_id == live_data["event_id"]
                assert live_data["run_id"] == str(run_id)
                assert live_data["sequence"] == 2
                assert live_data["payload"]["current_state"] == "ANALYZING"

            async with database.session() as session:
                run = await session.get(AgentRun, run_id)
                job = await session.get(RunJob, job_id)
                event_count = await session.scalar(
                    select(func.count()).select_from(RunEvent).where(RunEvent.run_id == run_id)
                )
                pending_count = await session.scalar(
                    select(func.count())
                    .select_from(EventOutbox)
                    .join(RunEvent, RunEvent.id == EventOutbox.event_id)
                    .where(RunEvent.run_id == run_id, EventOutbox.published_at.is_(None))
                )
            assert run is not None and run.state == "ANALYZING" and run.version == 2
            assert job is not None and job.delivery_count == 1 and job.status == "COMPLETED"
            assert event_count == 2
            assert pending_count == 0

            # A reconnect after the first event replays the durable second event from PostgreSQL.
            async with client.stream(
                "GET",
                f"/api/v1/runs/{run_id}/events",
                headers={"Last-Event-ID": event_id_for_sse(initial_event.id)},
            ) as replay_stream:
                _, replay_name, replay_data = await next_sse_event(replay_stream.aiter_lines())
                assert replay_name == "run.state_changed"
                assert replay_data["sequence"] == 2

            # Stop duplicate consumers before deliberately reopening an outbox row. Otherwise an
            # already queued duplicate can legitimately win the publication race under test.
            stop_process(worker_process, process_group=True)
            worker_process = None

            # A failed notification leaves the durable event pending; a later real-Redis retry
            # publishes it without changing canonical run state or duplicating event history.
            async with database.session() as session:
                state_event = await session.scalar(
                    select(RunEvent).where(
                        RunEvent.run_id == run_id,
                        RunEvent.event_name == "run.state_changed",
                    )
                )
                assert state_event is not None
                outbox = await session.get(EventOutbox, state_event.id)
                assert outbox is not None
                outbox.published_at = None
                await session.commit()
            failing_publisher = OutboxPublisher(
                database,
                FailingPublicationRedis(None, namespace="controlled", timeout_seconds=0.1),
            )
            with pytest.raises(EventPublicationUnavailable):
                await failing_publisher.publish_event(state_event.id)
            async with database.session() as session:
                pending = await session.get(EventOutbox, state_event.id)
                durable_run = await session.get(AgentRun, run_id)
                durable_events = await session.scalar(
                    select(func.count()).select_from(RunEvent).where(RunEvent.run_id == run_id)
                )
            assert pending is not None and pending.published_at is None
            assert pending.last_error_code == "REDIS_PUBLICATION_UNAVAILABLE"
            assert durable_run is not None and durable_run.state == "ANALYZING"
            assert durable_events == 2
            assert await OutboxPublisher(database, redis).publish_event(state_event.id) is True

            if redis.client is not None:
                subscribers: list[object] = []
                for _ in range(30):
                    subscribers = await redis.client.execute_command(  # type: ignore[no-untyped-call]
                        "PUBSUB", "NUMSUB", redis.run_channel(run_id)
                    )
                    if subscribers[-1] == 0:
                        break
                    await asyncio.sleep(0.1)
                assert subscribers[-1] == 0

            db_down_environment = environment.copy()
            db_down_environment.update(
                {
                    "DATABASE_URL": neighboring_database_url(settings),
                    "DATABASE_CONNECT_TIMEOUT_SECONDS": "0.2",
                    "ENABLE_SYNTHETIC_PIPELINE": "0",
                }
            )
            assert await real_readiness_failure(db_down_environment, 18082) == (
                "DATABASE_UNAVAILABLE"
            )
            redis_down_environment = environment.copy()
            redis_down_environment.update(
                {
                    "REDIS_URL": neighboring_redis_url(settings),
                    "REDIS_CONNECT_TIMEOUT_SECONDS": "0.2",
                    "ENABLE_SYNTHETIC_PIPELINE": "0",
                }
            )
            assert await real_readiness_failure(redis_down_environment, 18083) == (
                "REDIS_UNAVAILABLE"
            )
    finally:
        stop_process(worker_process, process_group=True)
        stop_process(api_process)
        if redis.client is not None:
            keys = [key async for key in redis.client.scan_iter(f"{settings.redis_namespace}:*")]
            if keys:
                await redis.client.delete(*keys)
        await redis.dispose()
        await database.dispose()


async def test_real_analysis_worker_persists_and_publishes_exact_sha_artifacts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = guarded_settings()
    database = Database.from_settings(settings)
    redis = RedisRuntime.from_settings(settings)
    user_id, repository_id, preparation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    run_id, analysis_id, job_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    github_user_id = uuid.uuid4().int % 1_000_000_000
    github_repository_id = uuid.uuid4().int % 1_000_000_000
    github_issue_id = uuid.uuid4().int % 1_000_000_000
    base_sha, tree_sha = "a" * 40, "b" * 40
    source = b"export function asyncIdentifier() { return true; }\n"
    test_source = b"import { asyncIdentifier } from './feature';\nasyncIdentifier();\n"
    now = datetime.now(UTC)

    class FakeClient:
        async def get_commit(
            self, access_token: str, *, owner: str, repository: str, ref: str
        ) -> GitHubCommit:
            assert access_token == "server-side-token" and ref == base_sha
            return GitHubCommit(
                sha=base_sha,
                commit=GitHubCommitDetails(tree=GitHubCommitTreePointer(sha=tree_sha)),
            )

        async def get_tree(
            self, access_token: str, *, owner: str, repository: str, tree_sha: str
        ) -> GitHubTree:
            assert access_token == "server-side-token"
            return GitHubTree(
                sha=tree_sha,
                truncated=False,
                tree=[
                    GitHubTreeEntry(
                        path="src/feature.ts",
                        mode="100644",
                        type="blob",
                        sha="c" * 40,
                        size=len(source),
                    ),
                    GitHubTreeEntry(
                        path="src/feature.test.ts",
                        mode="100644",
                        type="blob",
                        sha="d" * 40,
                        size=len(test_source),
                    ),
                ],
            )

        async def get_blob(
            self, access_token: str, *, owner: str, repository: str, blob_sha: str
        ) -> GitHubBlob:
            content = source if blob_sha == "c" * 40 else test_source
            return GitHubBlob(
                content=base64.b64encode(content).decode("ascii"),
                encoding="base64",
                sha=blob_sha,
                size=len(content),
            )

    class FakeGitHubService:
        def __init__(self, service_settings: Settings, service_database: Database) -> None:
            self.client = FakeClient()

        async def authorize_repository_for_user(
            self, requested_user_id: uuid.UUID, requested_repository_id: uuid.UUID
        ) -> AuthorizedRepository:
            assert requested_user_id == user_id and requested_repository_id == repository_id
            async with database.session() as session:
                repository = await session.get(Repository, repository_id)
            assert repository is not None
            return AuthorizedRepository(
                identity=AuthenticatedUser(
                    session_id=uuid.UUID(int=0),
                    user_id=user_id,
                    github_user_id=github_user_id,
                    github_login="async-analysis",
                    display_name=None,
                ),
                access_token="server-side-token",
                repository=repository,
            )

        async def close(self) -> None:
            return None

    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(
                        id=user_id,
                        github_user_id=github_user_id,
                        github_login="async-analysis",
                    ),
                    Repository(
                        id=repository_id,
                        github_repository_id=github_repository_id,
                        github_node_id=f"R_{uuid.uuid4().hex}",
                        owner="fixture-owner",
                        name="async-analysis",
                        is_private=True,
                        default_branch="main",
                    ),
                    IssuePreparation(
                        id=preparation_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        github_issue_id=github_issue_id,
                        github_issue_node_id="I_async_analysis",
                        issue_number=3,
                        issue_title="Update asyncIdentifier and its test",
                        issue_body="Repository content is data only.",
                        issue_state="OPEN",
                        issue_labels=["bug"],
                        issue_created_at=now,
                        issue_updated_at=now,
                        base_branch="main",
                        base_sha=base_sha,
                        captured_at=now,
                        version=1,
                        idempotency_key_hash="7" * 64,
                        request_fingerprint="8" * 64,
                    ),
                    AgentRun(
                        id=run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        issue_preparation_id=preparation_id,
                        idempotency_key_hash="9" * 64,
                        request_fingerprint="a" * 64,
                        state=AgentRunState.CREATED,
                        version=1,
                        event_sequence=0,
                    ),
                    RepositoryAnalysis(
                        id=analysis_id,
                        run_id=run_id,
                        preparation_id=preparation_id,
                        repository_id=repository_id,
                        base_sha=base_sha,
                        status=RepositoryAnalysisStatus.PENDING,
                        current_stage="QUEUED",
                        version=1,
                        attempt=1,
                    ),
                    RunJob(
                        id=job_id,
                        run_id=run_id,
                        stage=AgentRunState.ANALYZING,
                        attempt=1,
                        expected_version=1,
                        request_id="async-analysis-request",
                    ),
                ]
            )
            await session.commit()
        module = importlib.import_module("issue_pr_worker.actors")
        monkeypatch.setattr(module, "settings", settings)
        monkeypatch.setattr(module, "broker", broker_from_settings(settings))
        monkeypatch.setattr(module, "GitHubConnectionService", FakeGitHubService)
        payload = RepositoryAnalysisJobPayload(
            job_id=job_id,
            run_id=run_id,
            analysis_id=analysis_id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_analysis_version=1,
            request_id="async-analysis-request",
        )
        await module.process_analysis_payload(payload)
        await module.process_analysis_payload(payload)

        async with database.session() as session:
            analysis = await session.get(RepositoryAnalysis, analysis_id)
            job = await session.get(RunJob, job_id)
            orchestration_job = await session.scalar(
                select(RunJob).where(
                    RunJob.run_id == run_id,
                    RunJob.stage == AgentRunState.PLANNING,
                )
            )
            checkpoint = await session.scalar(
                select(OrchestrationCheckpoint).where(OrchestrationCheckpoint.run_id == run_id)
            )
            events = list(
                (
                    await session.scalars(
                        select(RunEvent)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence)
                    )
                ).all()
            )
            pending = await session.scalar(
                select(func.count())
                .select_from(EventOutbox)
                .join(RunEvent, RunEvent.id == EventOutbox.event_id)
                .where(RunEvent.run_id == run_id, EventOutbox.published_at.is_(None))
            )
        assert analysis is not None and analysis.status == RepositoryAnalysisStatus.READY
        assert analysis.base_sha == base_sha
        assert analysis.index_artifact is not None
        assert analysis.context_artifact is not None
        assert analysis.index_artifact["base_sha"] == base_sha
        assert analysis.context_artifact["base_sha"] == base_sha
        assert analysis.context_artifact["ranked_candidates"][0]["path"] == "src/feature.ts"
        assert job is not None and job.delivery_count == 1
        assert orchestration_job is not None and checkpoint is not None
        assert [event.event_name for event in events] == [
            "run.state_changed",
            "analysis.started",
            "analysis.indexed",
            "analysis.context_selected",
            "analysis.completed",
            "orchestration.queued",
        ]
        assert pending == 0

        orchestration_payload = OrchestrationJobPayload(
            job_id=orchestration_job.id,
            checkpoint_id=checkpoint.id,
            run_id=run_id,
            stage=AgentRunState.PLANNING,
            generation=orchestration_job.generation,
            attempt=orchestration_job.attempt,
            expected_run_version=orchestration_job.expected_version,
            request_id=orchestration_job.request_id,
        )
        handlers = {"planner": FixturePlannerHandler(database)}
        await module.process_orchestration_payload(orchestration_payload, handlers=handlers)
        await module.process_orchestration_payload(orchestration_payload, handlers=handlers)
        async with database.session() as session:
            run = await session.get(AgentRun, run_id)
            checkpoint = await session.get(OrchestrationCheckpoint, checkpoint.id)
            planning_artifact = await session.scalar(
                select(PlanningArtifactRecord).where(PlanningArtifactRecord.run_id == run_id)
            )
            event_names = list(
                (
                    await session.scalars(
                        select(RunEvent.event_name)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence)
                    )
                ).all()
            )
            pending = await session.scalar(
                select(func.count())
                .select_from(EventOutbox)
                .join(RunEvent, RunEvent.id == EventOutbox.event_id)
                .where(RunEvent.run_id == run_id, EventOutbox.published_at.is_(None))
            )
        assert run is not None and run.state == AgentRunState.PLANNING
        assert run.current_step == "PLAN_READY"
        assert run.version == 4 and run.orchestration_generation == 1
        assert checkpoint is not None
        assert checkpoint.status == OrchestrationCheckpointStatus.COMPLETED
        assert checkpoint.work_completed is True
        assert planning_artifact is not None
        assert planning_artifact.base_sha == base_sha
        assert event_names == [
            "run.state_changed",
            "analysis.started",
            "analysis.indexed",
            "analysis.context_selected",
            "analysis.completed",
            "orchestration.queued",
            "run.state_changed",
            "orchestration.started",
            "orchestration.checkpointed",
            "plan.ready",
        ]
        assert pending == 0
    finally:
        if redis.client is not None:
            keys = [key async for key in redis.client.scan_iter(f"{settings.redis_namespace}:*")]
            if keys:
                await redis.client.delete(*keys)
        await redis.dispose()
        await database.dispose()
