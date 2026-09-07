import asyncio
import os
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from sqlalchemy import func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.analysis.service import RepositoryAnalysisService
from app.analysis.state import (
    StaleAnalysisWork,
    checkpoint_index,
    claim_analysis_job,
    complete_analysis,
    fail_analysis,
)
from app.core.config import AppEnvironment, Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_transitions import StaleRunVersion, apply_synthetic_transition
from app.events.publisher import OutboxPublisher
from app.github.client import (
    GitHubClient,
    GitHubClientError,
    GitHubFailure,
    GitHubIssuePage,
    GitHubRepositoryPage,
)
from app.github.schemas import (
    GitHubAccount,
    GitHubCommit,
    GitHubIssue,
    GitHubIssueLabel,
    GitHubIssueUser,
    GitHubOAuthToken,
    GitHubPullRequestMarker,
    GitHubRepositoriesResponse,
    GitHubRepository,
    GitHubRepositoryOwner,
    GitHubUser,
    RateLimitMetadata,
)
from app.github.schemas import (
    GitHubInstallation as GitHubInstallationPayload,
)
from app.github.service import AuthenticatedUser, GitHubConnectionService
from app.implementation.persistence import (
    CompleteImplementationAttempt,
    DatabaseExecutionSink,
    StaleImplementationWork,
)
from app.models import (
    AgentRun,
    AgentRunState,
    EventOutbox,
    GitHubInstallation,
    GitHubUserCredential,
    ImplementationAttempt,
    InstallationAccessStatus,
    IssuePreparation,
    OrchestrationCheckpoint,
    OrchestrationCheckpointStatus,
    PlannerModelCall,
    PlannerToolCall,
    PlanningArtifactRecord,
    Repository,
    RepositoryAnalysis,
    RepositoryAnalysisStatus,
    RunEvent,
    RunIssueSnapshot,
    RunJob,
    RunJobStatus,
    User,
    UserInstallationAccess,
    UserSession,
)
from app.orchestration.contracts import (
    OrchestrationCheckpointMetadata,
    OrchestrationJobPayload,
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.orchestration.policy import RetryPolicy
from app.orchestration.state import (
    OrchestrationDispatch,
    OrchestrationStateCorrupt,
    StaleOrchestrationWork,
    cancel_orchestration,
    claim_orchestration_job,
    complete_orchestration_stage,
    fail_orchestration_stage,
    latest_checkpoint_view,
    prepare_implementation_job,
    prepare_planning_job,
    recover_orchestration,
    wait_for_capability,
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
from app.planner.query import PlanningArtifactService
from app.queueing.contracts import RepositoryAnalysisJobPayload, SyntheticRunJobPayload
from app.redis_runtime import RedisRuntime
from app.repository_intelligence.context_contracts import PreparedIssueContext
from app.repository_intelligence.context_engine import IssueContextRetriever
from app.repository_intelligence.contracts import (
    PreparedRepositoryTarget,
    RepositorySnapshotEntry,
    RepositorySnapshotTree,
)
from app.repository_intelligence.indexer import RepositoryIndexer
from tests.review_db_cases import verify_review_history
from tests.verification_db_cases import verify_repair_history

pytestmark = pytest.mark.database

EXPECTED_TABLES = {
    "review_artifacts",
    "pull_request_records",
    "approvals",
    "alembic_version",
    "users",
    "repositories",
    "agent_runs",
    "run_jobs",
    "run_events",
    "event_outbox",
    "github_installations",
    "github_user_credentials",
    "user_installation_access",
    "user_sessions",
    "issue_preparations",
    "repository_analyses",
    "run_issue_snapshots",
    "orchestration_checkpoints",
    "planning_artifacts",
    "planner_tool_calls",
    "planner_model_calls",
    "implementation_attempts",
    "execution_commands",
    "execution_output_chunks",
    "verification_attempts",
}
EXPECTED_INDEXES = {
    "users": {"ix_users_status"},
    "repositories": {
        "ix_repositories_is_archived",
        "ix_repositories_owner_name",
        "ix_repositories_installation_id_is_archived",
    },
    "agent_runs": {
        "ix_agent_runs_cancel_requested_at",
        "ix_agent_runs_repository_id_created_at",
        "ix_agent_runs_state_updated_at",
        "ix_agent_runs_user_id_created_at",
        "ix_agent_runs_preparation_created_at",
        "uq_agent_runs_user_idempotency_key",
    },
    "run_jobs": {"ix_run_jobs_status_created_at"},
    "run_events": {"ix_run_events_run_id_occurred_at"},
    "event_outbox": {"ix_event_outbox_pending"},
    "github_installations": {"ix_github_installations_account_id_status"},
    "user_installation_access": {"ix_user_installation_access_status_verified"},
    "user_sessions": {
        "ix_user_sessions_active_expires_at",
        "ix_user_sessions_user_id_expires_at",
    },
    "issue_preparations": {
        "ix_issue_preparations_repository_issue",
        "ix_issue_preparations_user_created",
    },
    "repository_analyses": {
        "ix_repository_analyses_repository_created",
        "ix_repository_analyses_status_updated",
    },
    "orchestration_checkpoints": {
        "ix_orchestration_checkpoints_run_generation",
        "ix_orchestration_checkpoints_status_updated",
    },
    "planning_artifacts": {"ix_planning_artifacts_run_created"},
    "planner_tool_calls": {"ix_planner_tool_calls_run_sequence"},
    "planner_model_calls": {"ix_planner_model_calls_run_round"},
    "implementation_attempts": {"ix_implementation_attempts_run_created"},
    "execution_commands": {
        "ix_execution_commands_attempt_sequence",
        "uq_execution_commands_sequence",
        "uq_execution_commands_kind",
    },
    "verification_attempts": {"ix_verification_run_generation"},
    "execution_output_chunks": {"ix_execution_output_chunks_command_sequence"},
}


def guarded_test_database_url() -> str:
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.fail("TEST_DATABASE_URL is required for the explicit database test command")
    if os.environ.get("ALLOW_DATABASE_RESET_FOR_TESTS") != "1":
        pytest.fail("ALLOW_DATABASE_RESET_FOR_TESTS=1 is required for migration downgrade testing")

    url = make_url(value)
    if url.drivername != "postgresql+asyncpg":
        pytest.fail("TEST_DATABASE_URL must use the postgresql+asyncpg driver")
    database_name = url.database or ""
    if re.fullmatch(r"issue_to_pr_[a-z0-9_]*_test", database_name) is None:
        pytest.fail("test database name must match issue_to_pr_*_test")
    return value


def alembic_config(database_url: str) -> Config:
    api_root = Path(__file__).resolve().parents[1]
    config = Config(str(api_root / "alembic.ini"))
    os.environ["DATABASE_URL"] = database_url
    return config


async def inspect_database(
    database_url: str,
    callback: Callable[[Any], Any],
) -> Any:
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            return await connection.run_sync(callback)
    finally:
        await engine.dispose()


def table_names(database_url: str) -> set[str]:
    return set(
        asyncio.run(
            inspect_database(database_url, lambda connection: inspect(connection).get_table_names())
        )
    )


def assert_schema(database_url: str) -> None:
    def inspect_schema(connection: Any) -> None:
        inspector = inspect(connection)
        assert set(inspector.get_table_names()) == EXPECTED_TABLES
        assert {item["name"] for item in inspector.get_unique_constraints("users")} == {
            "uq_users_github_user_id"
        }
        assert {item["name"] for item in inspector.get_unique_constraints("repositories")} == {
            "uq_repositories_github_node_id",
            "uq_repositories_github_repository_id",
        }
        assert {item["name"] for item in inspector.get_foreign_keys("repositories")} == {
            "fk_repositories_installation_id_github_installations"
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("github_installations")
        } == {"uq_github_installations_github_installation_id"}
        assert {item["name"] for item in inspector.get_unique_constraints("user_sessions")} == {
            "uq_user_sessions_token_hash"
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("issue_preparations")
        } == {"uq_issue_preparations_user_key"}
        assert {item["name"] for item in inspector.get_foreign_keys("issue_preparations")} == {
            "fk_issue_preparations_repository_id_repositories",
            "fk_issue_preparations_user_id_users",
        }
        assert {item["name"] for item in inspector.get_foreign_keys("agent_runs")} == {
            "fk_agent_runs_cancel_requested_by_user_id_users",
            "fk_agent_runs_repository_id_repositories",
            "fk_agent_runs_user_id_users",
            "fk_agent_runs_issue_preparation_id_issue_preparations",
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("repository_analyses")
        } == {"uq_repository_analyses_run_id"}
        assert {item["name"] for item in inspector.get_foreign_keys("repository_analyses")} == {
            "fk_repository_analyses_preparation_id_issue_preparations",
            "fk_repository_analyses_repository_id_repositories",
            "fk_repository_analyses_run_id_agent_runs",
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("run_issue_snapshots")
        } == {"uq_run_issue_snapshots_run_id"}
        assert {item["name"] for item in inspector.get_foreign_keys("run_issue_snapshots")} == {
            "fk_run_issue_snapshots_preparation_id_issue_preparations",
            "fk_run_issue_snapshots_repository_id_repositories",
            "fk_run_issue_snapshots_run_id_agent_runs",
        }
        assert {item["name"] for item in inspector.get_unique_constraints("run_jobs")} == {
            "uq_run_jobs_identity"
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("orchestration_checkpoints")
        } == {
            "uq_orchestration_checkpoints_identity",
            "uq_orchestration_checkpoints_job_id",
        }
        assert {
            item["name"] for item in inspector.get_foreign_keys("orchestration_checkpoints")
        } == {
            "fk_orchestration_checkpoints_job_id_run_jobs",
            "fk_orchestration_checkpoints_run_id_agent_runs",
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("planning_artifacts")
        } == {"uq_planning_artifacts_checkpoint_id", "uq_planning_artifacts_identity"}
        assert {item["name"] for item in inspector.get_foreign_keys("planning_artifacts")} == {
            "fk_planning_artifacts_checkpoint_id_orchestration_checkpoints",
            "fk_planning_artifacts_repository_id_repositories",
            "fk_planning_artifacts_run_id_agent_runs",
        }
        assert {
            item["name"] for item in inspector.get_unique_constraints("planner_tool_calls")
        } == {"uq_planner_tool_calls_sequence"}
        assert {
            item["name"] for item in inspector.get_unique_constraints("planner_model_calls")
        } == {"uq_planner_model_calls_round"}
        assert {item["name"] for item in inspector.get_unique_constraints("run_events")} == {
            "uq_run_events_job_event_name",
            "uq_run_events_run_sequence",
        }
        for table_name, expected in EXPECTED_INDEXES.items():
            assert {item["name"] for item in inspector.get_indexes(table_name)} >= expected

    asyncio.run(inspect_database(database_url, inspect_schema))


async def verify_orm_and_rollback(database_url: str) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)
    user_id = uuid.uuid4()
    repository_id = uuid.uuid4()
    run_id = uuid.uuid4()

    class RollbackProbe(Exception):
        pass

    try:
        async with database.session() as session:
            user = User(id=user_id, github_user_id=1001, github_login="migration-test")
            repository = Repository(
                id=repository_id,
                github_repository_id=2001,
                github_node_id="R_migration_test",
                owner="fixture-owner",
                name="fixture-repository",
                is_private=True,
                default_branch="main",
            )
            run = AgentRun(
                id=run_id,
                user=user,
                repository=repository,
                state=AgentRunState.CREATED,
            )
            session.add_all([user, repository, run])
            await session.flush()
            assert await session.scalar(select(AgentRun.id).where(AgentRun.id == run_id)) == run_id
            raise RollbackProbe
    except RollbackProbe:
        pass

    async with database.session() as session:
        assert await session.scalar(select(AgentRun.id).where(AgentRun.id == run_id)) is None
    await database.dispose()


async def verify_transition_idempotency_and_atomicity(database_url: str) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)
    user_id, repository_id = uuid.uuid4(), uuid.uuid4()
    run_id, job_id, initial_event_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(id=user_id, github_user_id=3001, github_login="transition-test"),
                    Repository(
                        id=repository_id,
                        github_repository_id=4001,
                        github_node_id="R_transition_test",
                        owner="fixture-owner",
                        name="transition-repository",
                        is_private=True,
                        default_branch="main",
                    ),
                    AgentRun(
                        id=run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        state=AgentRunState.CREATED,
                        version=1,
                        event_sequence=1,
                    ),
                    RunJob(
                        id=job_id,
                        run_id=run_id,
                        stage=AgentRunState.ANALYZING,
                        attempt=1,
                        expected_version=1,
                        request_id="db-transition-test",
                    ),
                    RunEvent(
                        id=initial_event_id,
                        run_id=run_id,
                        logical_job_id=job_id,
                        sequence=1,
                        event_name="run.created",
                        stage=AgentRunState.CREATED,
                        payload={
                            "kind": "synthetic_infrastructure",
                            "state": "CREATED",
                            "version": 1,
                        },
                    ),
                    EventOutbox(event_id=initial_event_id),
                ]
            )
            await session.commit()

        payload = SyntheticRunJobPayload(
            job_id=job_id,
            run_id=run_id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_version=1,
            request_id="db-transition-test",
        )
        async with database.session() as session:
            first = await apply_synthetic_transition(
                session, payload, event_payload_max_bytes=16_384
            )
            await session.commit()
        async with database.session() as session:
            duplicate = await apply_synthetic_transition(
                session, payload, event_payload_max_bytes=16_384
            )
            await session.commit()
            run = await session.get(AgentRun, run_id)
            job = await session.get(RunJob, job_id)
            event_count = await session.scalar(
                select(func.count()).select_from(RunEvent).where(RunEvent.run_id == run_id)
            )
        assert first.applied is True
        assert duplicate.applied is False
        assert run is not None and run.state == AgentRunState.ANALYZING and run.version == 2
        assert job is not None and job.status == RunJobStatus.COMPLETED
        assert event_count == 2

        stale_run_id, stale_job_id = uuid.uuid4(), uuid.uuid4()
        async with database.session() as session:
            session.add_all(
                [
                    AgentRun(
                        id=stale_run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        state=AgentRunState.CREATED,
                        version=2,
                        event_sequence=0,
                    ),
                    RunJob(
                        id=stale_job_id,
                        run_id=stale_run_id,
                        stage=AgentRunState.ANALYZING,
                        attempt=1,
                        expected_version=1,
                        request_id="stale-test",
                    ),
                ]
            )
            await session.commit()
        stale_payload = SyntheticRunJobPayload(
            job_id=stale_job_id,
            run_id=stale_run_id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_version=1,
            request_id="stale-test",
        )
        async with database.session() as session:
            with pytest.raises(StaleRunVersion):
                await apply_synthetic_transition(
                    session, stale_payload, event_payload_max_bytes=16_384
                )
            await session.rollback()
        async with database.session() as session:
            stale_run = await session.get(AgentRun, stale_run_id)
        assert stale_run is not None and stale_run.version == 2
        assert stale_run.state == AgentRunState.CREATED

        rollback_run_id, rollback_job_id, rollback_event_id = (
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
        )
        async with database.session() as session:
            session.add_all(
                [
                    AgentRun(
                        id=rollback_run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        state=AgentRunState.CREATED,
                        version=1,
                        event_sequence=1,
                    ),
                    RunJob(
                        id=rollback_job_id,
                        run_id=rollback_run_id,
                        stage=AgentRunState.ANALYZING,
                        attempt=1,
                        expected_version=1,
                        request_id="rollback-test",
                    ),
                    RunEvent(
                        id=rollback_event_id,
                        run_id=rollback_run_id,
                        logical_job_id=rollback_job_id,
                        sequence=1,
                        event_name="run.created",
                        stage=AgentRunState.CREATED,
                        payload={
                            "kind": "synthetic_infrastructure",
                            "state": "CREATED",
                            "version": 1,
                        },
                    ),
                    EventOutbox(event_id=rollback_event_id),
                ]
            )
            await session.commit()
        rollback_payload = SyntheticRunJobPayload(
            job_id=rollback_job_id,
            run_id=rollback_run_id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_version=1,
            request_id="rollback-test",
        )
        async with database.session() as session:
            await apply_synthetic_transition(
                session, rollback_payload, event_payload_max_bytes=16_384
            )
            await session.rollback()
        async with database.session() as session:
            rolled_back_run = await session.get(AgentRun, rollback_run_id)
            rolled_back_events = await session.scalar(
                select(func.count()).select_from(RunEvent).where(RunEvent.run_id == rollback_run_id)
            )
        assert rolled_back_run is not None
        assert rolled_back_run.state == AgentRunState.CREATED
        assert rolled_back_run.version == 1
        assert rolled_back_events == 1
    finally:
        await database.dispose()


async def verify_repository_analysis_checkpoints(database_url: str) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)
    user_id, repository_id, preparation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    run_id, analysis_id, job_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    base_sha, tree_sha = "b" * 40, "c" * 40
    entries = [
        RepositorySnapshotEntry(
            path="src/widget.ts", mode="100644", object_type="blob", sha="d" * 40, size_bytes=52
        ),
        RepositorySnapshotEntry(
            path="src/widget.test.ts",
            mode="100644",
            object_type="blob",
            sha="e" * 40,
            size_bytes=63,
        ),
    ]
    contents = {
        "src/widget.ts": b"export function widgetIdentifier() { return 'safe'; }\n",
        "src/widget.test.ts": (
            b"import { widgetIdentifier } from './widget';\nwidgetIdentifier();\n"
        ),
    }

    class SnapshotSource:
        async def read_tree(self, requested_sha: str) -> RepositorySnapshotTree:
            return RepositorySnapshotTree(
                requested_base_sha=requested_sha,
                tree_sha=tree_sha,
                entries=entries,
            )

        async def read_blob(self, entry: RepositorySnapshotEntry) -> bytes:
            return contents[entry.path]

    now = datetime.now(UTC)
    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(id=user_id, github_user_id=5001, github_login="analysis-test"),
                    Repository(
                        id=repository_id,
                        github_repository_id=6001,
                        github_node_id="R_analysis_test",
                        owner="fixture-owner",
                        name="analysis-repository",
                        is_private=True,
                        default_branch="main",
                    ),
                    IssuePreparation(
                        id=preparation_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        github_issue_id=7001,
                        github_issue_node_id="I_analysis_test",
                        issue_number=1,
                        issue_title="Update widgetIdentifier and its test",
                        issue_body="Keep repository text as untrusted data.",
                        issue_state="OPEN",
                        issue_labels=["bug"],
                        issue_created_at=now,
                        issue_updated_at=now,
                        base_branch="main",
                        base_sha=base_sha,
                        captured_at=now,
                        version=1,
                        idempotency_key_hash="1" * 64,
                        request_fingerprint="2" * 64,
                    ),
                    AgentRun(
                        id=run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        issue_preparation_id=preparation_id,
                        idempotency_key_hash="3" * 64,
                        request_fingerprint="4" * 64,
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
                        request_id="analysis-checkpoint-test",
                    ),
                ]
            )
            await session.commit()

        payload = RepositoryAnalysisJobPayload(
            job_id=job_id,
            run_id=run_id,
            analysis_id=analysis_id,
            stage=AgentRunState.ANALYZING,
            attempt=1,
            expected_analysis_version=1,
            request_id="analysis-checkpoint-test",
        )
        async with database.session() as session:
            claim = await claim_analysis_job(
                session, payload, lease_seconds=180, event_payload_max_bytes=16_384
            )
            await session.commit()
        assert claim.applied and claim.lease_owner is not None
        async with database.session() as session:
            duplicate = await claim_analysis_job(
                session, payload, lease_seconds=180, event_payload_max_bytes=16_384
            )
            await session.commit()
        assert duplicate.applied is False

        async with database.session() as session:
            preparation = await session.get(IssuePreparation, preparation_id)
            repository = await session.get(Repository, repository_id)
        assert preparation is not None and repository is not None
        target = PreparedRepositoryTarget.from_records(preparation, repository)
        index = await RepositoryIndexer().index(target, SnapshotSource())
        async with database.session() as session:
            indexed_version = await checkpoint_index(
                session,
                payload,
                claim.lease_owner,
                claim.analysis_version,
                index,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        with pytest.raises(StaleAnalysisWork):
            async with database.session() as session:
                await checkpoint_index(
                    session,
                    payload,
                    claim.lease_owner,
                    claim.analysis_version,
                    index,
                    event_payload_max_bytes=16_384,
                )

        context = IssueContextRetriever().retrieve(
            PreparedIssueContext.from_record(preparation), index
        )
        assert context.ranked_candidates[0].path == "src/widget.ts"
        assert any(item.path == "src/widget.test.ts" for item in context.selected_context)
        async with database.session() as session:
            await complete_analysis(
                session,
                payload,
                claim.lease_owner,
                indexed_version,
                index,
                context,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            analysis = await session.get(RepositoryAnalysis, analysis_id)
            job = await session.get(RunJob, job_id)
            run = await session.get(AgentRun, run_id)
            event_names = list(
                (
                    await session.scalars(
                        select(RunEvent.event_name)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence)
                    )
                ).all()
            )
        assert analysis is not None and analysis.status == RepositoryAnalysisStatus.READY
        assert analysis.base_sha == base_sha
        assert analysis.index_digest == index.content_digest
        assert analysis.context_digest == context.result_digest
        assert job is not None and job.status == RunJobStatus.COMPLETED
        assert run is not None and run.current_step == "ANALYSIS_READY"
        assert event_names == [
            "run.state_changed",
            "analysis.started",
            "analysis.indexed",
            "analysis.context_selected",
            "analysis.completed",
        ]
    finally:
        await database.dispose()


async def verify_durable_orchestration(database_url: str) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)

    async def seed_ready_run(label: str) -> uuid.UUID:
        user_id, repository_id, preparation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        run_id, analysis_id, analysis_job_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        now = datetime.now(UTC)
        numeric = uuid.uuid4().int % 900_000_000 + 1
        async with database.session() as session:
            session.add_all(
                [
                    User(
                        id=user_id,
                        github_user_id=numeric,
                        github_login=f"orch-{label}",
                    ),
                    Repository(
                        id=repository_id,
                        github_repository_id=numeric + 1_000_000_000,
                        github_node_id=f"R_{uuid.uuid4().hex}",
                        owner="fixture-owner",
                        name=f"orchestration-{label}",
                        is_private=True,
                        default_branch="main",
                    ),
                    IssuePreparation(
                        id=preparation_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        github_issue_id=numeric + 2_000_000_000,
                        github_issue_node_id=f"I_{uuid.uuid4().hex}",
                        issue_number=1,
                        issue_title="Bounded orchestration fixture",
                        issue_body="Untrusted repository content is never checkpoint metadata.",
                        issue_state="OPEN",
                        issue_labels=["test"],
                        issue_created_at=now,
                        issue_updated_at=now,
                        base_branch="main",
                        base_sha="f" * 40,
                        captured_at=now,
                        version=1,
                        idempotency_key_hash=uuid.uuid4().hex * 2,
                        request_fingerprint=uuid.uuid4().hex * 2,
                    ),
                    AgentRun(
                        id=run_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        issue_preparation_id=preparation_id,
                        idempotency_key_hash=uuid.uuid4().hex * 2,
                        request_fingerprint=uuid.uuid4().hex * 2,
                        state=AgentRunState.ANALYZING,
                        version=2,
                        event_sequence=0,
                        current_step="ANALYSIS_READY",
                        current_attempt=1,
                    ),
                    RepositoryAnalysis(
                        id=analysis_id,
                        run_id=run_id,
                        preparation_id=preparation_id,
                        repository_id=repository_id,
                        base_sha="f" * 40,
                        status=RepositoryAnalysisStatus.READY,
                        current_stage="ANALYSIS_READY",
                        version=4,
                        attempt=1,
                        index_artifact={"schema_version": 1, "bounded": True},
                        context_artifact={"schema_version": 1, "bounded": True},
                        index_digest="a" * 64,
                        context_digest="b" * 64,
                        started_at=now,
                        completed_at=now,
                    ),
                    RunJob(
                        id=analysis_job_id,
                        run_id=run_id,
                        stage=AgentRunState.ANALYZING,
                        generation=0,
                        attempt=1,
                        expected_version=1,
                        status=RunJobStatus.COMPLETED,
                        request_id=f"analysis-{label}",
                        completed_at=now,
                    ),
                ]
            )
            await session.commit()
        return run_id

    try:
        cancellation_run = await seed_ready_run("cancel")

        async def prepare_cancel_run() -> OrchestrationDispatch:
            async with database.session() as session:
                value = await prepare_planning_job(
                    session,
                    cancellation_run,
                    request_id="orch-cancel-1",
                    event_payload_max_bytes=16_384,
                )
                await session.commit()
                return value

        concurrent_dispatches = await asyncio.gather(*(prepare_cancel_run() for _ in range(4)))
        assert sum(dispatch.created for dispatch in concurrent_dispatches) == 1
        payloads = [dispatch.payload for dispatch in concurrent_dispatches]
        assert all(payload is not None for payload in payloads)
        assert len({payload.job_id for payload in payloads if payload is not None}) == 1
        first_payload = next(payload for payload in payloads if payload is not None)
        async with database.session() as session:
            claim = await claim_orchestration_job(
                session,
                first_payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert claim.applied and claim.lease_owner is not None and claim.context is not None
        async with database.session() as session:
            duplicate = await claim_orchestration_job(
                session,
                first_payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert duplicate.applied is False

        async with database.session() as session:
            failure = await fail_orchestration_stage(
                session,
                first_payload,
                claim.lease_owner,
                claim.context.run_version,
                StageExecutionFailure("PROVIDER_RATE_LIMITED", retryable=True),
                retry_policy=RetryPolicy(3),
                request_id="orch-cancel-2",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert failure.retry_payload is not None and not failure.terminal
        second_payload = failure.retry_payload
        with pytest.raises(StaleOrchestrationWork):
            async with database.session() as session:
                await complete_orchestration_stage(
                    session,
                    first_payload,
                    claim.lease_owner,
                    claim.context.run_version,
                    StageExecutionResult(AgentRunState.IMPLEMENTING),
                    event_payload_max_bytes=16_384,
                )

        async with database.session() as session:
            second_claim = await claim_orchestration_job(
                session,
                second_payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert second_claim.applied and second_claim.lease_owner is not None
        assert second_claim.context is not None
        async with database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == cancellation_run).with_for_update()
            )
            assert run is not None
            assert await cancel_orchestration(
                session,
                run,
                user_id=run.user_id,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        with pytest.raises(StaleOrchestrationWork):
            async with database.session() as session:
                await complete_orchestration_stage(
                    session,
                    second_payload,
                    second_claim.lease_owner,
                    second_claim.context.run_version,
                    StageExecutionResult(AgentRunState.IMPLEMENTING),
                    event_payload_max_bytes=16_384,
                )
        async with database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == cancellation_run).with_for_update()
            )
            assert run is not None
            assert not await cancel_orchestration(
                session,
                run,
                user_id=run.user_id,
                event_payload_max_bytes=16_384,
            )
            checkpoint_count = await session.scalar(
                select(func.count())
                .select_from(OrchestrationCheckpoint)
                .where(OrchestrationCheckpoint.run_id == cancellation_run)
            )
            await session.rollback()
        assert checkpoint_count == 2

        recovery_run = await seed_ready_run("recovery")
        async with database.session() as session:
            recovery_dispatch = await prepare_planning_job(
                session,
                recovery_run,
                request_id="orch-recovery-1",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovery_dispatch.payload is not None
        recovery_payload = recovery_dispatch.payload
        async with database.session() as session:
            recovery_claim = await claim_orchestration_job(
                session,
                recovery_payload,
                lease_seconds=30,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovery_claim.lease_owner is not None and recovery_claim.context is not None
        async with database.session() as session:
            job = await session.get(RunJob, recovery_payload.job_id)
            assert job is not None
            job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
            await session.commit()
        async with database.session() as session:
            recovered = await recover_orchestration(
                session,
                recovery_run,
                expected_run_version=recovery_claim.context.run_version,
                request_id="orch-recovery-2",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovered.payload is not None
        with pytest.raises(StaleOrchestrationWork):
            async with database.session() as session:
                await complete_orchestration_stage(
                    session,
                    recovery_payload,
                    recovery_claim.lease_owner,
                    recovery_claim.context.run_version,
                    StageExecutionResult(AgentRunState.IMPLEMENTING),
                    event_payload_max_bytes=16_384,
                )
        async with database.session() as session:
            reclaimed = await claim_orchestration_job(
                session,
                recovered.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert reclaimed.lease_owner is not None and reclaimed.context is not None
        async with database.session() as session:
            await wait_for_capability(
                session,
                recovered.payload,
                reclaimed.lease_owner,
                reclaimed.context.run_version,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            recovered_run = await session.get(AgentRun, recovery_run)
            recovered_view = await latest_checkpoint_view(session, recovery_run)
        assert recovered_run is not None and recovered_run.state == AgentRunState.PLANNING
        assert recovered_run.current_step == "PLANNER_CAPABILITY_PENDING"
        assert recovered_view is not None
        assert recovered_view.status == OrchestrationCheckpointStatus.WAITING_CAPABILITY
        assert recovered_view.work_completed is False

        class DeterministicPlanningHandler:
            capability_name = "planner"

            async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
                assert context.stage is AgentRunState.PLANNING
                return StageExecutionResult(
                    AgentRunState.IMPLEMENTING,
                    detail_code="TEST_HANDLER_COMPLETED",
                )

        success_run = await seed_ready_run("success")
        async with database.session() as session:
            success_dispatch = await prepare_planning_job(
                session,
                success_run,
                request_id="orch-success-1",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert success_dispatch.payload is not None
        async with database.session() as session:
            success_claim = await claim_orchestration_job(
                session,
                success_dispatch.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert success_claim.context is not None and success_claim.lease_owner is not None
        result = await DeterministicPlanningHandler().execute(success_claim.context)
        async with database.session() as session:
            await complete_orchestration_stage(
                session,
                success_dispatch.payload,
                success_claim.lease_owner,
                success_claim.context.run_version,
                result,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            successful = await session.get(AgentRun, success_run)
            successful_view = await latest_checkpoint_view(session, success_run)
        assert successful is not None and successful.state == AgentRunState.IMPLEMENTING
        assert successful_view is not None and successful_view.work_completed
        assert successful_view.status == OrchestrationCheckpointStatus.COMPLETED

        immediate_failure_run = await seed_ready_run("nonretry")
        async with database.session() as session:
            immediate_dispatch = await prepare_planning_job(
                session,
                immediate_failure_run,
                request_id="orch-nonretry-1",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert immediate_dispatch.payload is not None
        async with database.session() as session:
            immediate_claim = await claim_orchestration_job(
                session,
                immediate_dispatch.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert immediate_claim.lease_owner is not None and immediate_claim.context is not None
        async with database.session() as session:
            immediate_result = await fail_orchestration_stage(
                session,
                immediate_dispatch.payload,
                immediate_claim.lease_owner,
                immediate_claim.context.run_version,
                StageExecutionFailure("PROVIDER_AUTHENTICATION_ERROR", retryable=False),
                retry_policy=RetryPolicy(3),
                request_id="unused",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert immediate_result.terminal and immediate_result.retry_payload is None

        exhausted_run = await seed_ready_run("exhausted")
        async with database.session() as session:
            exhausted_dispatch = await prepare_planning_job(
                session,
                exhausted_run,
                request_id="orch-exhausted-1",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert exhausted_dispatch.payload is not None
        current_payload = exhausted_dispatch.payload
        for expected_attempt in (1, 2):
            async with database.session() as session:
                exhausted_claim = await claim_orchestration_job(
                    session,
                    current_payload,
                    lease_seconds=120,
                    event_payload_max_bytes=16_384,
                )
                await session.commit()
            assert exhausted_claim.context is not None and exhausted_claim.lease_owner is not None
            async with database.session() as session:
                exhausted_result = await fail_orchestration_stage(
                    session,
                    current_payload,
                    exhausted_claim.lease_owner,
                    exhausted_claim.context.run_version,
                    StageExecutionFailure("PROVIDER_TIMEOUT", retryable=True),
                    retry_policy=RetryPolicy(2),
                    request_id=f"orch-exhausted-{expected_attempt + 1}",
                    event_payload_max_bytes=16_384,
                )
                await session.commit()
            assert current_payload.attempt == expected_attempt
            if expected_attempt == 1:
                assert exhausted_result.retry_payload is not None
                current_payload = exhausted_result.retry_payload
            else:
                assert exhausted_result.terminal and exhausted_result.retry_payload is None
        async with database.session() as session:
            terminal_run = await session.get(AgentRun, exhausted_run)
            attempts = await session.scalar(
                select(func.count())
                .select_from(OrchestrationCheckpoint)
                .where(OrchestrationCheckpoint.run_id == exhausted_run)
            )
        assert terminal_run is not None and terminal_run.state == AgentRunState.FAILED
        assert attempts == 2

        malformed_run = await seed_ready_run("malformed")
        async with database.session() as session:
            malformed = await session.get(AgentRun, malformed_run)
            assert malformed is not None
            malformed.state = AgentRunState.PLANNING
            malformed.orchestration_generation = 1
            await session.commit()
        with pytest.raises(OrchestrationStateCorrupt):
            async with database.session() as session:
                await recover_orchestration(
                    session,
                    malformed_run,
                    expected_run_version=2,
                    request_id="orch-malformed",
                    event_payload_max_bytes=16_384,
                )
    finally:
        await database.dispose()


async def verify_analysis_service_idempotency_and_retry(database_url: str) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)
    redis = RedisRuntime(None, namespace="analysis_db_test", timeout_seconds=0.1)
    publisher = OutboxPublisher(database, redis)
    user_id, repository_id, preparation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    queued: list[RepositoryAnalysisJobPayload] = []

    class FakeQueue:
        def enqueue_analysis(self, payload: RepositoryAnalysisJobPayload) -> None:
            queued.append(payload)

    class FakeGitHub:
        async def require_session(self, session_token: str | None) -> AuthenticatedUser:
            assert session_token == "analysis-session"
            return AuthenticatedUser(
                session_id=uuid.uuid4(),
                user_id=user_id,
                github_user_id=8001,
                github_login="analysis-service-test",
                display_name=None,
            )

        async def authorize_repository(
            self, session_token: str | None, requested_repository_id: uuid.UUID
        ) -> None:
            assert session_token == "analysis-session"
            assert requested_repository_id == repository_id

    service = RepositoryAnalysisService(
        settings,
        database,
        cast(GitHubConnectionService, FakeGitHub()),
        FakeQueue(),
        publisher,
    )
    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(id=user_id, github_user_id=8001, github_login="analysis-service-test"),
                    Repository(
                        id=repository_id,
                        github_repository_id=8002,
                        github_node_id="R_analysis_service",
                        owner="fixture-owner",
                        name="analysis-service-repository",
                        is_private=True,
                        default_branch="main",
                    ),
                    IssuePreparation(
                        id=preparation_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        github_issue_id=8003,
                        github_issue_node_id="I_analysis_service",
                        issue_number=2,
                        issue_title="Analyze deterministic context",
                        issue_body=None,
                        issue_state="OPEN",
                        issue_labels=[],
                        issue_created_at=now,
                        issue_updated_at=now,
                        base_branch="main",
                        base_sha="f" * 40,
                        captured_at=now,
                        version=1,
                        idempotency_key_hash="5" * 64,
                        request_fingerprint="6" * 64,
                    ),
                ]
            )
            await session.commit()
        first = await service.create(
            "analysis-session",
            preparation_id,
            idempotency_key="analysis-create-key",
            request_id="analysis-create-first",
        )
        replay = await service.create(
            "analysis-session",
            preparation_id,
            idempotency_key="analysis-create-key",
            request_id="analysis-create-replay",
        )
        assert first.created is True and replay.created is False
        assert first.response.run_id == replay.response.run_id
        assert first.response.issue.base_sha == "f" * 40
        async with database.session() as session:
            run_count = await session.scalar(
                select(func.count())
                .select_from(AgentRun)
                .where(AgentRun.issue_preparation_id == preparation_id)
            )
            analysis = await session.scalar(
                select(RepositoryAnalysis).where(RepositoryAnalysis.run_id == first.response.run_id)
            )
            job = await session.scalar(select(RunJob).where(RunJob.run_id == first.response.run_id))
        assert run_count == 1 and analysis is not None and job is not None
        async with database.session() as session:
            snapshot = await session.scalar(
                select(RunIssueSnapshot).where(RunIssueSnapshot.run_id == first.response.run_id)
            )
        assert snapshot is not None and snapshot.base_sha == "f" * 40
        assert len(queued) == 2  # Duplicate queue delivery is intentionally safe at claim time.

        payload = queued[0]
        async with database.session() as session:
            claim = await claim_analysis_job(
                session, payload, lease_seconds=180, event_payload_max_bytes=16_384
            )
            await session.commit()
        assert claim.applied and claim.lease_owner is not None
        async with database.session() as session:
            changed = await fail_analysis(
                session,
                payload,
                claim.lease_owner,
                claim.analysis_version,
                error_code="CONTROLLED_PROVIDER_FAILURE",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert changed is True
        failed = await service.get("analysis-session", first.response.run_id)
        assert failed.analysis_status == RepositoryAnalysisStatus.FAILED
        retried = await service.retry(
            "analysis-session",
            first.response.run_id,
            request_id="analysis-retry",
            expected_run_version=failed.run_version,
        )
        assert retried.analysis_status == RepositoryAnalysisStatus.PENDING
        assert retried.attempt == 2
        assert queued[-1].attempt == 2
        cancelled = await service.cancel(
            "analysis-session",
            first.response.run_id,
            expected_run_version=retried.run_version,
            idempotency_key="analysis-cancel-key",
        )
        cancel_replay = await service.cancel(
            "analysis-session",
            first.response.run_id,
            expected_run_version=cancelled.run_version,
            idempotency_key="analysis-cancel-key",
        )
        assert cancelled.analysis_status == RepositoryAnalysisStatus.CANCELLED
        assert cancel_replay == cancelled
        async with database.session() as session:
            stale_retry_claim = await claim_analysis_job(
                session,
                queued[-1],
                lease_seconds=180,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert stale_retry_claim.applied is False
        async with database.session() as session:
            jobs = list(
                (
                    await session.scalars(
                        select(RunJob)
                        .where(RunJob.run_id == first.response.run_id)
                        .order_by(RunJob.attempt)
                    )
                ).all()
            )
        assert [item.status for item in jobs] == [RunJobStatus.FAILED, RunJobStatus.CANCELLED]
    finally:
        await redis.dispose()
        await database.dispose()


class FakeGitHubClient:
    def __init__(self) -> None:
        self.repository_failure: GitHubClientError | None = None
        self.installation_failure: GitHubClientError | None = None
        self.issue_failure: GitHubClientError | None = None
        self.head_sha = "a" * 40
        self.commit_calls = 0
        self.installation_calls = 0
        self.repository_detail_calls = 0
        self.block_installation_reads = False

    async def close(self) -> None:
        return None

    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        return f"https://github.com/login/oauth/authorize?state={state}&code_challenge={code_challenge}"

    async def exchange_code(self, *, code: str, code_verifier: str) -> GitHubOAuthToken:
        assert code == "provider-code"
        assert len(code_verifier) >= 43
        return GitHubOAuthToken(
            access_token="ghu_database_test_access",
            token_type="bearer",
            expires_in=28_800,
            refresh_token="ghr_database_test_refresh",
            refresh_token_expires_in=15_897_600,
        )

    async def refresh_user_token(self, refresh_token: str) -> GitHubOAuthToken:
        raise AssertionError(f"unexpected refresh for {refresh_token[:3]}")

    async def get_user(self, access_token: str) -> GitHubUser:
        assert access_token == "ghu_database_test_access"
        return GitHubUser(id=91001, login="database-octocat", name="Database Octocat")

    async def list_installations(
        self, access_token: str
    ) -> tuple[list[GitHubInstallationPayload], RateLimitMetadata]:
        assert access_token == "ghu_database_test_access"
        self.installation_calls += 1
        if self.block_installation_reads:
            await asyncio.Event().wait()
        if self.installation_failure is not None:
            raise self.installation_failure
        return (
            [
                GitHubInstallationPayload(
                    id=92001,
                    account=GitHubAccount(id=93001, login="database-org", type="Organization"),
                    repository_selection="selected",
                    permissions={"metadata": "read", "issues": "read", "contents": "read"},
                )
            ],
            RateLimitMetadata(remaining=4999),
        )

    async def list_repositories(
        self,
        access_token: str,
        *,
        installation_id: int,
        page: int,
        per_page: int,
    ) -> GitHubRepositoryPage:
        assert access_token == "ghu_database_test_access"
        assert installation_id == 92001
        assert per_page == 1
        if self.repository_failure is not None:
            raise self.repository_failure
        repository_number = 1 if page == 1 else 2
        return GitHubRepositoryPage(
            response=GitHubRepositoriesResponse(
                total_count=2,
                repositories=[
                    GitHubRepository(
                        id=94000 + repository_number,
                        node_id=f"R_database_{repository_number}",
                        name=f"authorized-private-{repository_number}",
                        owner=GitHubRepositoryOwner(login="database-org"),
                        private=True,
                        archived=False,
                        default_branch="main",
                        permissions={"pull": True, "push": False},
                    )
                ],
            ),
            rate_limit=RateLimitMetadata(remaining=4998),
        )

    async def get_repository(
        self, access_token: str, *, owner: str, repository: str
    ) -> GitHubRepository:
        assert access_token == "ghu_database_test_access"
        self.repository_detail_calls += 1
        assert owner == "database-org"
        repository_number = int(repository.rsplit("-", 1)[1])
        return GitHubRepository(
            id=94000 + repository_number,
            node_id=f"R_database_{repository_number}",
            name=repository,
            owner=GitHubRepositoryOwner(login=owner),
            private=True,
            archived=False,
            default_branch="main",
            permissions={"pull": True, "push": False},
        )

    async def list_issues(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        page: int,
        per_page: int,
    ) -> GitHubIssuePage:
        assert access_token == "ghu_database_test_access"
        assert owner == "database-org"
        assert repository == "authorized-private-1"
        assert per_page == 2
        if self.issue_failure is not None:
            raise self.issue_failure
        if page == 1:
            issues = [self._issue(7), self._issue(8, pull_request=True)]
        else:
            issues = [self._issue(9)]
        return GitHubIssuePage(
            issues=issues,
            has_next=page == 1,
            rate_limit=RateLimitMetadata(remaining=4997),
        )

    async def get_issue(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        issue_number: int,
    ) -> GitHubIssue:
        assert access_token == "ghu_database_test_access"
        assert owner == "database-org"
        assert repository == "authorized-private-1"
        if self.issue_failure is not None:
            raise self.issue_failure
        return self._issue(issue_number, pull_request=issue_number == 8)

    async def get_commit(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        ref: str,
    ) -> GitHubCommit:
        assert access_token == "ghu_database_test_access"
        assert owner == "database-org"
        assert repository == "authorized-private-1"
        assert ref == "main"
        self.commit_calls += 1
        return GitHubCommit(sha=self.head_sha)

    @staticmethod
    def _issue(number: int, *, pull_request: bool = False) -> GitHubIssue:
        return GitHubIssue(
            id=95000 + number,
            node_id=f"I_database_{number}",
            number=number,
            title=f"Database issue {number}",
            body=f"Immutable issue body {number}",
            state="open",
            state_reason=None,
            user=GitHubIssueUser(login="database-octocat"),
            labels=[GitHubIssueLabel(name="bug")],
            locked=False,
            comments=1,
            created_at=datetime(2026, 8, 30, 10, 0, tzinfo=UTC),
            updated_at=datetime(2026, 8, 31, 10, 0, tzinfo=UTC),
            closed_at=None,
            pull_request=GitHubPullRequestMarker() if pull_request else None,
        )


async def verify_github_auth_and_repository_access(database_url: str) -> None:
    settings = Settings.model_validate(
        {
            "app_env": AppEnvironment.TEST,
            "database_url": database_url,
            "web_origin": "http://localhost:3000",
            "api_origin": "http://127.0.0.1:8000",
            "app_session_secret": "database-session-signing-secret-32-chars",
            "github_client_id": "database-client-id",
            "github_client_secret": "database-client-secret",
            "github_token_encryption_key": Fernet.generate_key().decode("ascii"),
            "github_callback_url": "http://127.0.0.1:8000/api/v1/github/callback",
        }
    )
    database = Database.from_settings(settings)
    fake_client = FakeGitHubClient()
    service = GitHubConnectionService(
        settings,
        database,
        cast(GitHubClient, fake_client),
    )
    try:
        started = service.start_connect()
        state = parse_qs(urlparse(started.authorization_url).query)["state"][0]
        callback = await service.complete_callback(
            code="provider-code",
            state=state,
            transaction_cookie=started.transaction_cookie,
        )
        summary = await service.session_summary(callback.session_token)
        assert summary.user.github_user_id == 91001
        assert summary.github_connected is True
        assert summary.installation_count == 1

        first_page = await service.list_repositories(callback.session_token, limit=1, cursor=None)
        assert first_page.items[0].name == "authorized-private-1"
        assert first_page.items[0].is_private is True
        assert first_page.page.has_more is True
        assert first_page.page.next_cursor is not None
        second_page = await service.list_repositories(
            callback.session_token,
            limit=1,
            cursor=first_page.page.next_cursor,
        )
        assert second_page.items[0].name == "authorized-private-2"
        assert second_page.page.has_more is False

        async with database.session() as session:
            user = await session.scalar(select(User).where(User.github_user_id == 91001))
            assert user is not None
            credential = await session.get(GitHubUserCredential, user.id)
            installation = await session.scalar(
                select(GitHubInstallation).where(GitHubInstallation.github_installation_id == 92001)
            )
            assert installation is not None
            session_count = await session.scalar(
                select(func.count()).select_from(UserSession).where(UserSession.user_id == user.id)
            )
            repositories = list(
                await session.scalars(
                    select(Repository).where(Repository.installation_id == installation.id)
                )
            )
            assert credential is not None
            assert b"ghu_database_test_access" not in credential.access_token_ciphertext
            assert session_count == 1
            assert len(repositories) == 2
            assert all(repository.is_private for repository in repositories)

        repository_id = first_page.items[0].id
        issue_page = await service.list_issues(
            callback.session_token, repository_id, limit=2, cursor=None
        )
        assert [issue.number for issue in issue_page.items] == [7]
        assert issue_page.page.has_more is True
        assert issue_page.page.next_cursor is not None
        second_issue_page = await service.list_issues(
            callback.session_token,
            repository_id,
            limit=2,
            cursor=issue_page.page.next_cursor,
        )
        assert [issue.number for issue in second_issue_page.items] == [9]
        assert second_issue_page.page.has_more is False
        issue_detail = await service.get_issue(callback.session_token, repository_id, 7)
        assert issue_detail.body == "Immutable issue body 7"
        with pytest.raises(APIError) as pull_request_not_issue:
            await service.get_issue(callback.session_token, repository_id, 8)
        assert pull_request_not_issue.value.code == "ISSUE_NOT_FOUND"

        prepared = await service.prepare_issue(
            callback.session_token,
            repository_id,
            7,
            idempotency_key="database-prepare-key",
        )
        assert prepared.created is True
        assert prepared.preparation.base_branch == "main"
        assert prepared.preparation.base_sha == "a" * 40
        fake_client.head_sha = "b" * 40
        authorization_calls_before_replay = (
            fake_client.installation_calls,
            fake_client.repository_detail_calls,
        )
        fake_client.block_installation_reads = True
        replayed = await asyncio.wait_for(
            service.prepare_issue(
                callback.session_token,
                repository_id,
                7,
                idempotency_key="database-prepare-key",
            ),
            timeout=2,
        )
        assert replayed.created is False
        assert replayed.preparation.id == prepared.preparation.id
        assert replayed.preparation.base_sha == "a" * 40
        assert fake_client.commit_calls == 1
        assert (
            fake_client.installation_calls,
            fake_client.repository_detail_calls,
        ) == authorization_calls_before_replay

        async with database.session() as session:
            replay_access = await session.scalar(
                select(UserInstallationAccess).where(
                    UserInstallationAccess.user_id == user.id,
                    UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
                )
            )
            assert replay_access is not None
            replay_access.status = InstallationAccessStatus.REVOKED
            replay_access.revoked_at = datetime.now(UTC)
            await session.commit()
        with pytest.raises(APIError) as unauthorized_replay:
            await asyncio.wait_for(
                service.prepare_issue(
                    callback.session_token,
                    repository_id,
                    7,
                    idempotency_key="database-prepare-key",
                ),
                timeout=2,
            )
        assert unauthorized_replay.value.code == "REPOSITORY_NOT_AUTHORIZED"
        async with database.session() as session:
            replay_access = await session.scalar(
                select(UserInstallationAccess).where(
                    UserInstallationAccess.user_id == user.id,
                )
            )
            assert replay_access is not None
            replay_access.status = InstallationAccessStatus.ACTIVE
            replay_access.revoked_at = None
            await session.commit()
        fake_client.block_installation_reads = False

        concurrent = await asyncio.wait_for(
            asyncio.gather(
                *(
                    service.prepare_issue(
                        callback.session_token,
                        repository_id,
                        10,
                        idempotency_key="database-concurrent-prepare-key",
                    )
                    for _ in range(6)
                )
            ),
            timeout=5,
        )
        assert sum(result.created for result in concurrent) == 1
        assert len({result.preparation.id for result in concurrent}) == 1
        assert {result.preparation.repository_id for result in concurrent} == {repository_id}
        assert {result.preparation.issue_number for result in concurrent} == {10}
        assert {result.preparation.base_branch for result in concurrent} == {"main"}
        assert {result.preparation.base_sha for result in concurrent} == {"b" * 40}

        async with database.session() as session:
            concurrent_count = await session.scalar(
                select(func.count())
                .select_from(IssuePreparation)
                .where(
                    IssuePreparation.user_id == user.id,
                    IssuePreparation.repository_id == repository_id,
                    IssuePreparation.issue_number == 10,
                )
            )
        assert concurrent_count == 1

        with pytest.raises(APIError) as reused_key:
            await service.prepare_issue(
                callback.session_token,
                repository_id,
                9,
                idempotency_key="database-prepare-key",
            )
        assert reused_key.value.code == "IDEMPOTENCY_KEY_REUSED"
        with pytest.raises(APIError) as unauthorized_repository:
            await service.list_issues(
                callback.session_token,
                uuid.uuid4(),
                limit=2,
                cursor=None,
            )
        assert unauthorized_repository.value.code == "REPOSITORY_NOT_AUTHORIZED"
        fake_client.issue_failure = GitHubClientError(GitHubFailure.RESOURCE_NOT_FOUND)
        with pytest.raises(APIError) as missing_issue:
            await service.get_issue(callback.session_token, repository_id, 404)
        assert missing_issue.value.code == "ISSUE_NOT_FOUND"
        fake_client.issue_failure = GitHubClientError(
            GitHubFailure.RATE_LIMITED, retry_after_seconds=11
        )
        with pytest.raises(APIError) as rate_limited:
            await service.list_issues(
                callback.session_token,
                repository_id,
                limit=2,
                cursor=None,
            )
        assert rate_limited.value.code == "GITHUB_RATE_LIMITED"
        assert rate_limited.value.headers == {"Retry-After": "11"}
        fake_client.issue_failure = None

        async with database.session() as session:
            preparation = await session.get(IssuePreparation, prepared.preparation.id)
            assert preparation is not None
            assert preparation.user_id == user.id
            assert preparation.repository_id == repository_id
            assert preparation.github_issue_id == 95007
            assert preparation.issue_number == 7
            assert preparation.base_sha == "a" * 40
            assert preparation.idempotency_key_hash != "database-prepare-key"

        fake_client.repository_failure = GitHubClientError(GitHubFailure.INSTALLATION_INACCESSIBLE)
        with pytest.raises(APIError) as revoked:
            await service.list_repositories(callback.session_token, limit=1, cursor=None)
        assert revoked.value.code == "INSTALLATION_ACCESS_REVOKED"
        async with database.session() as session:
            access = await session.scalar(
                select(UserInstallationAccess).where(UserInstallationAccess.user_id == user.id)
            )
            assert access is not None
            assert access.status == InstallationAccessStatus.REVOKED

        fake_client.repository_failure = None
        fake_client.installation_failure = GitHubClientError(GitHubFailure.CREDENTIAL_INVALID)
        with pytest.raises(APIError) as invalid_credential:
            await service.list_repositories(callback.session_token, limit=1, cursor=None)
        assert invalid_credential.value.code == "GITHUB_AUTHORIZATION_REVOKED"
        async with database.session() as session:
            credential = await session.get(GitHubUserCredential, user.id)
            assert credential is not None
            assert credential.revoked_at is not None
    finally:
        await service.close()
        await database.dispose()


async def verify_atomic_planning_artifact_acceptance(
    database_url: str, decision: str = "APPROVE", publication_case: int = 0
) -> None:
    settings = Settings.model_validate(
        {"app_env": AppEnvironment.TEST, "database_url": database_url}
    )
    database = Database.from_settings(settings)
    user_id, repository_id, preparation_id, run_id = (
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
    )
    job_id, checkpoint_id, lease_owner = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    payload = OrchestrationJobPayload(
        job_id=job_id,
        checkpoint_id=checkpoint_id,
        run_id=run_id,
        stage=AgentRunState.PLANNING,
        generation=1,
        attempt=1,
        expected_run_version=2,
        request_id="planner-db-acceptance",
    )
    plan = ImplementationPlan(
        objective="Add one bounded fixture file.",
        steps=[
            PlanStep(
                order=1,
                title="Add fixture",
                description="Add the explicitly proposed file.",
                paths=[
                    PlanPath(
                        path="src/new.ts",
                        kind=PlanPathKind.NEW,
                        reason="Required by the fixture issue.",
                    )
                ],
            )
        ],
        verification=[VerificationStep(command="npm test", purpose="Verify the fixture")],
    )
    proposal = CodeChangeProposal(
        summary="Add the fixture module.",
        operations=[
            PatchOperation(
                operation=PatchOperationKind.ADD,
                path="src/new.ts",
                replacement_content="export {};\n",
                justification="Implement the bounded fixture.",
            )
        ],
    )
    artifact_payload: dict[str, object] = {
        "schema_version": 1,
        "run_id": str(run_id),
        "repository_id": str(repository_id),
        "checkpoint_id": str(checkpoint_id),
        "generation": 1,
        "attempt": 1,
        "base_sha": "a" * 40,
        "repository_index_digest": "b" * 64,
        "context_digest": "c" * 64,
        "plan": plan.model_dump(mode="json"),
        "proposal": proposal.model_dump(mode="json"),
    }
    artifact = PlanningArtifact(
        run_id=run_id,
        repository_id=repository_id,
        checkpoint_id=checkpoint_id,
        generation=1,
        attempt=1,
        base_sha="a" * 40,
        repository_index_digest="b" * 64,
        context_digest="c" * 64,
        plan=plan,
        proposal=proposal,
        artifact_digest=canonical_digest(artifact_payload),
    )
    try:
        async with database.session() as session:
            session.add_all(
                [
                    User(
                        id=user_id,
                        github_user_id=(99001 if decision == "APPROVE" else 99101)
                        + publication_case * 1000,
                        github_login="planner-db",
                    ),
                    Repository(
                        id=repository_id,
                        github_repository_id=(99002 if decision == "APPROVE" else 99102)
                        + publication_case * 1000,
                        github_node_id=f"R_planner_db_{decision}_{publication_case}",
                        owner="fixture-owner",
                        name="planner-db-repository",
                        is_private=True,
                        default_branch="main",
                    ),
                    IssuePreparation(
                        id=preparation_id,
                        user_id=user_id,
                        repository_id=repository_id,
                        github_issue_id=99003,
                        github_issue_node_id="I_planner_db",
                        issue_number=3,
                        issue_title="Apply one bounded fixture",
                        issue_body=None,
                        issue_state="OPEN",
                        issue_labels=[],
                        issue_created_at=now,
                        issue_updated_at=now,
                        base_branch="main",
                        base_sha="a" * 40,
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
                        state=AgentRunState.PLANNING,
                        version=2,
                        orchestration_generation=1,
                        current_step="PLANNING",
                        current_attempt=1,
                    ),
                    RunJob(
                        id=job_id,
                        run_id=run_id,
                        stage=AgentRunState.PLANNING,
                        generation=1,
                        attempt=1,
                        expected_version=2,
                        status=RunJobStatus.RUNNING,
                        request_id=payload.request_id,
                        lease_owner=lease_owner,
                        lease_expires_at=now + timedelta(minutes=2),
                    ),
                    OrchestrationCheckpoint(
                        id=checkpoint_id,
                        run_id=run_id,
                        job_id=job_id,
                        stage=AgentRunState.PLANNING,
                        generation=1,
                        attempt=1,
                        run_version=2,
                        status=OrchestrationCheckpointStatus.RUNNING,
                        metadata_json=OrchestrationCheckpointMetadata(
                            capability="planner", detail_code="CAPABILITY_PENDING"
                        ).model_dump(mode="json"),
                        started_at=now,
                    ),
                ]
            )
            await session.commit()

        async with database.session() as session:
            session.add_all(
                [
                    PlannerToolCall(
                        id=uuid.uuid4(),
                        run_id=run_id,
                        checkpoint_id=checkpoint_id,
                        execution_id=lease_owner,
                        sequence=1,
                        round_number=1,
                        call_id="planner-db-call",
                        tool_name="list_repository_files",
                        status="COMPLETED",
                        latency_ms=1,
                        arguments_digest="d" * 64,
                        result_digest="e" * 64,
                        activity_json={"result_count": 1},
                    ),
                    PlannerModelCall(
                        id=uuid.uuid4(),
                        run_id=run_id,
                        checkpoint_id=checkpoint_id,
                        execution_id=lease_owner,
                        round_number=1,
                        telemetry_json={
                            "provider": "openai",
                            "model": "fixture-model",
                            "latency_ms": 1,
                            "request_id": "req-db",
                            "response_id": "resp-db",
                            "usage": {
                                "input_tokens": 1,
                                "cached_input_tokens": 0,
                                "cache_write_tokens": 0,
                                "output_tokens": 1,
                                "reasoning_tokens": 0,
                                "total_tokens": 2,
                            },
                            "estimated_cost": None,
                        },
                        recorded_at=now,
                    ),
                ]
            )
            await session.commit()

        async with database.session() as session:
            await complete_orchestration_stage(
                session,
                payload,
                lease_owner,
                2,
                StageExecutionResult(
                    next_state=None,
                    detail_code="PLAN_READY",
                    completion_action=PersistPlanningArtifact(artifact),
                ),
                event_payload_max_bytes=16_384,
            )
            await session.commit()

        async with database.session() as session:
            run = await session.get(AgentRun, run_id)
            checkpoint = await session.get(OrchestrationCheckpoint, checkpoint_id)
            record = await session.scalar(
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
        assert run is not None and run.state == AgentRunState.PLANNING
        assert run.current_step == "PLAN_READY" and run.version == 3
        assert checkpoint is not None and checkpoint.status == "COMPLETED"
        assert record is not None and record.artifact_digest == artifact.artifact_digest
        assert event_names == ["orchestration.checkpointed", "plan.ready"]

        class QueryAuthorizationFixture:
            def __init__(self) -> None:
                self.authorized: list[tuple[str | None, uuid.UUID]] = []

            async def require_session(self, session_token: str | None) -> AuthenticatedUser:
                assert session_token == "planner-session"
                return AuthenticatedUser(
                    session_id=uuid.uuid4(),
                    user_id=user_id,
                    github_user_id=99001,
                    github_login="planner-db",
                    display_name=None,
                )

            async def authorize_repository(
                self, session_token: str | None, requested_repository_id: uuid.UUID
            ) -> None:
                self.authorized.append((session_token, requested_repository_id))

        authorization = QueryAuthorizationFixture()
        reconstructed = await PlanningArtifactService(
            database, cast(GitHubConnectionService, authorization)
        ).get("planner-session", run_id)
        assert reconstructed.artifact == artifact
        assert len(reconstructed.tool_activity) == 1
        assert len(reconstructed.model_activity) == 1
        workspace = await PlanningArtifactService(
            database, cast(GitHubConnectionService, authorization)
        ).get_workspace("planner-session", run_id)
        assert workspace.artifact is not None
        assert workspace.artifact.artifact_digest == artifact.artifact_digest
        assert workspace.artifact.plan == artifact.plan
        assert workspace.artifact.proposal.summary == artifact.proposal.summary
        assert not hasattr(workspace.artifact.proposal.operations[0], "replacement_content")
        assert workspace.state == AgentRunState.PLANNING
        assert workspace.current_step == "PLAN_READY"
        assert len(workspace.checkpoints) == 1
        assert len(workspace.tool_activity) == 1
        assert len(workspace.model_activity) == 1
        assert [item.event_name for item in workspace.timeline] == [
            "orchestration.checkpointed",
            "plan.ready",
        ]
        assert workspace.history_truncated is False
        assert authorization.authorized == [
            ("planner-session", repository_id),
            ("planner-session", repository_id),
        ]

        with pytest.raises(StaleOrchestrationWork):
            async with database.session() as session:
                await complete_orchestration_stage(
                    session,
                    payload,
                    lease_owner,
                    2,
                    StageExecutionResult(
                        next_state=None,
                        detail_code="PLAN_READY",
                        completion_action=PersistPlanningArtifact(artifact),
                    ),
                    event_payload_max_bytes=16_384,
                )

        async with database.session() as session:
            implementation_dispatch = await prepare_implementation_job(
                session,
                run_id,
                request_id="implementation-db-acceptance",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert implementation_dispatch.created is True
        assert implementation_dispatch.payload is not None
        assert implementation_dispatch.payload.stage is AgentRunState.IMPLEMENTING

        async with database.session() as session:
            duplicate = await prepare_implementation_job(
                session,
                run_id,
                request_id="implementation-db-duplicate",
                event_payload_max_bytes=16_384,
            )
            attempt = await session.scalar(
                select(ImplementationAttempt).where(ImplementationAttempt.run_id == run_id)
            )
            await session.commit()
        assert duplicate.created is False and duplicate.payload == implementation_dispatch.payload
        assert attempt is not None
        assert attempt.planning_artifact_id == record.id
        assert attempt.preparation_id == preparation_id
        assert attempt.base_sha == "a" * 40
        assert attempt.status == "PENDING"

        async with database.session() as session:
            claim = await claim_orchestration_job(
                session,
                implementation_dispatch.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert claim.applied is True and claim.context is not None
        async with database.session() as session:
            claimed_run = await session.get(AgentRun, run_id)
            claimed_attempt = await session.get(ImplementationAttempt, attempt.id)
        assert claimed_run is not None and claimed_run.state == AgentRunState.IMPLEMENTING
        assert claimed_attempt is not None
        assert claimed_attempt.run_version == claimed_run.version

        assert claim.lease_owner is not None
        original_payload = implementation_dispatch.payload
        original_lease_owner = claim.lease_owner
        original_run_version = claimed_run.version
        original_attempt_identity = (
            claimed_attempt.id,
            claimed_attempt.checkpoint_id,
            claimed_attempt.sandbox_session_id,
            claimed_attempt.generation,
            claimed_attempt.attempt,
            claimed_attempt.planning_artifact_id,
            claimed_attempt.base_sha,
            claimed_attempt.proposal_digest,
        )
        async with database.session() as session:
            await wait_for_capability(
                session,
                original_payload,
                original_lease_owner,
                original_run_version,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            waiting_job = await session.get(RunJob, original_payload.job_id)
            waiting_checkpoint = await session.get(
                OrchestrationCheckpoint, original_payload.checkpoint_id
            )
        assert waiting_job is not None and waiting_job.status == RunJobStatus.COMPLETED
        assert waiting_job.completed_at is not None
        assert waiting_checkpoint is not None
        assert waiting_checkpoint.status == OrchestrationCheckpointStatus.WAITING_CAPABILITY
        assert waiting_checkpoint.work_completed is False
        assert waiting_checkpoint.retryable is False
        assert waiting_checkpoint.error_code is None

        async with database.session() as session:
            recovered = await recover_orchestration(
                session,
                run_id,
                expected_run_version=original_run_version,
                request_id="implementation-capability-recovery",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovered.payload is not None
        assert recovered.payload.job_id == original_payload.job_id
        assert recovered.payload.checkpoint_id == original_payload.checkpoint_id
        assert recovered.payload.run_id == original_payload.run_id
        assert recovered.payload.stage == original_payload.stage
        assert recovered.payload.generation == original_payload.generation
        assert recovered.payload.attempt == original_payload.attempt
        assert recovered.payload.expected_run_version == original_run_version + 1

        async with database.session() as session:
            recovered_run = await session.get(AgentRun, run_id)
            recovered_job = await session.get(RunJob, original_payload.job_id)
            recovered_checkpoint = await session.get(
                OrchestrationCheckpoint, original_payload.checkpoint_id
            )
            recovered_attempt = await session.get(ImplementationAttempt, claimed_attempt.id)
            implementation_attempt_count = await session.scalar(
                select(func.count())
                .select_from(ImplementationAttempt)
                .where(ImplementationAttempt.run_id == run_id)
            )
        assert recovered_run is not None and recovered_run.version == original_run_version + 1
        assert recovered_job is not None and recovered_job.status == RunJobStatus.PENDING
        assert recovered_job.expected_version == recovered_run.version
        assert recovered_job.completed_at is None
        assert recovered_job.lease_owner is None and recovered_job.lease_expires_at is None
        assert recovered_job.last_error_code is None
        assert recovered_checkpoint is not None
        assert recovered_checkpoint.status == OrchestrationCheckpointStatus.PENDING
        assert recovered_checkpoint.run_version == recovered_run.version
        assert recovered_checkpoint.work_completed is False
        assert recovered_checkpoint.retryable is False
        assert recovered_checkpoint.error_code is None
        assert recovered_checkpoint.completed_at is None
        assert recovered_attempt is not None
        assert (
            recovered_attempt.id,
            recovered_attempt.checkpoint_id,
            recovered_attempt.sandbox_session_id,
            recovered_attempt.generation,
            recovered_attempt.attempt,
            recovered_attempt.planning_artifact_id,
            recovered_attempt.base_sha,
            recovered_attempt.proposal_digest,
        ) == original_attempt_identity
        assert recovered_attempt.run_version == recovered_run.version
        assert implementation_attempt_count == 1

        async with database.session() as session:
            duplicate_recovery = await recover_orchestration(
                session,
                run_id,
                expected_run_version=recovered_run.version,
                request_id="implementation-capability-recovery-duplicate",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert duplicate_recovery.payload == recovered.payload
        async with database.session() as session:
            unchanged_run = await session.get(AgentRun, run_id)
        assert unchanged_run is not None and unchanged_run.version == recovered_run.version

        with pytest.raises(StaleOrchestrationWork):
            async with database.session() as session:
                await complete_orchestration_stage(
                    session,
                    original_payload,
                    original_lease_owner,
                    original_run_version,
                    StageExecutionResult(AgentRunState.IMPLEMENTING),
                    event_payload_max_bytes=16_384,
                )

        async with database.session() as session:
            recovered_claim = await claim_orchestration_job(
                session,
                recovered.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovered_claim.applied
        assert recovered_claim.lease_owner is not None and recovered_claim.context is not None

        # If the worker still cannot resolve the capability, it waits on the same durable work.
        async with database.session() as session:
            await wait_for_capability(
                session,
                recovered.payload,
                recovered_claim.lease_owner,
                recovered_claim.context.run_version,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            waiting_again_checkpoint = await session.get(
                OrchestrationCheckpoint, original_payload.checkpoint_id
            )
            waiting_again_count = await session.scalar(
                select(func.count())
                .select_from(ImplementationAttempt)
                .where(ImplementationAttempt.run_id == run_id)
            )
            waiting_again_run = await session.get(AgentRun, run_id)
        assert waiting_again_checkpoint is not None
        assert waiting_again_checkpoint.status == OrchestrationCheckpointStatus.WAITING_CAPABILITY
        assert waiting_again_count == 1
        assert waiting_again_run is not None
        async with database.session() as session:
            recovered_again = await recover_orchestration(
                session,
                run_id,
                expected_run_version=waiting_again_run.version,
                request_id="implementation-capability-recovery-again",
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert recovered_again.payload is not None
        assert recovered_again.payload.job_id == original_payload.job_id
        assert recovered_again.payload.checkpoint_id == original_payload.checkpoint_id
        assert recovered_again.payload.expected_run_version == waiting_again_run.version + 1
        async with database.session() as session:
            claim = await claim_orchestration_job(
                session,
                recovered_again.payload,
                lease_seconds=120,
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        assert claim.applied and claim.lease_owner is not None and claim.context is not None
        active_payload = recovered_again.payload
        async with database.session() as session:
            claimed_run = await session.get(AgentRun, run_id)
            final_attempt = await session.get(ImplementationAttempt, claimed_attempt.id)
            recovery_events = await session.scalar(
                select(func.count())
                .select_from(RunEvent)
                .where(
                    RunEvent.run_id == run_id,
                    RunEvent.event_name == "orchestration.recovered",
                )
            )
        assert claimed_run is not None and final_attempt is not None
        assert final_attempt.run_version == claimed_run.version
        assert recovery_events == 1

        sink = DatabaseExecutionSink(
            database,
            run_id=run_id,
            checkpoint_id=active_payload.checkpoint_id,
            execution_id=claim.lease_owner,
            run_version=claimed_run.version,
            event_payload_max_bytes=16_384,
        )
        attempt_id = await sink.bind_source(source_archive_digest="9" * 64)
        await sink.mark_proposal_applied()
        stale_sink = DatabaseExecutionSink(
            database,
            run_id=run_id,
            checkpoint_id=implementation_dispatch.payload.checkpoint_id,
            execution_id=uuid.uuid4(),
            run_version=claimed_run.version,
            event_payload_max_bytes=16_384,
        )
        with pytest.raises(StaleImplementationWork):
            await stale_sink.mark_proposal_applied()
        await sink.record_discovery(
            {
                "schema_version": 1,
                "package_manager": "npm",
                "evidence": ["lockfile:package-lock.json"],
                "commands": [
                    {
                        "kind": "TEST",
                        "argv": ["npm", "test"],
                        "cwd": ".",
                        "classification": "SAFE_DEFAULT",
                    }
                ],
            }
        )
        command_id = await sink.start_command(
            sequence=1,
            kind="TEST",
            classification="SAFE_DEFAULT",
            package_manager="npm",
            argv=["npm", "test"],
            cwd=".",
        )
        duplicate_command_id = await sink.start_command(
            sequence=1,
            kind="TEST",
            classification="SAFE_DEFAULT",
            package_manager="npm",
            argv=["npm", "test"],
            cwd=".",
        )
        assert duplicate_command_id == command_id
        with pytest.raises(StaleImplementationWork):
            await sink.record_output(
                command_id=command_id,
                command_sequence=1,
                chunk_sequence=2,
                stream="stdout",
                content=b"out-of-order",
            )
        await sink.record_output(
            command_id=command_id,
            command_sequence=1,
            chunk_sequence=1,
            stream="stdout",
            content=b"controlled test output\n",
        )
        await sink.record_output(
            command_id=command_id,
            command_sequence=1,
            chunk_sequence=1,
            stream="stdout",
            content=b"controlled test output\n",
        )
        with pytest.raises(StaleImplementationWork):
            await sink.record_output(
                command_id=command_id,
                command_sequence=1,
                chunk_sequence=1,
                stream="stderr",
                content=b"rebound output",
            )
        await sink.complete_command(
            command_id=command_id,
            exit_code=0,
            duration_ms=1,
            stdout_bytes=23,
            stderr_bytes=0,
            timed_out=False,
            output_truncated=False,
            failure_code=None,
        )
        async with database.session() as session:
            await complete_orchestration_stage(
                session,
                active_payload,
                claim.lease_owner,
                claimed_run.version,
                StageExecutionResult(
                    next_state=None,
                    detail_code="IMPLEMENTATION_EXECUTED",
                    completion_action=CompleteImplementationAttempt(attempt_id),
                ),
                event_payload_max_bytes=16_384,
            )
            await session.commit()
        async with database.session() as session:
            completed_run = await session.get(AgentRun, run_id)
            completed_attempt = await session.get(ImplementationAttempt, attempt_id)
            execution_events = list(
                (
                    await session.scalars(
                        select(RunEvent.event_name)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence)
                    )
                ).all()
            )
        assert completed_run is not None
        assert completed_run.state == AgentRunState.IMPLEMENTING
        assert completed_run.current_step == "IMPLEMENTATION_EXECUTED"
        assert completed_attempt is not None and completed_attempt.status == "COMPLETED"
        assert execution_events[-5:] == [
            "orchestration.recovered",
            "execution.command_started",
            "execution.output",
            "execution.command_completed",
            "implementation.executed",
        ]
        await verify_repair_history(database, run_id)
        await verify_review_history(
            database, run_id, decision=decision, publication_case=publication_case
        )
    finally:
        await database.dispose()


def test_clean_postgresql_migration_round_trip_and_orm_foundation() -> None:
    database_url = guarded_test_database_url()
    config = alembic_config(database_url)
    existing = table_names(database_url)
    unexpected = existing - EXPECTED_TABLES
    assert not unexpected, f"refusing to alter test database with unexpected tables: {unexpected}"

    if existing & {"users", "repositories", "agent_runs"}:
        command.downgrade(config, "base")
    assert table_names(database_url) <= {"alembic_version"}

    command.upgrade(config, "head")
    assert_schema(database_url)

    command.downgrade(config, "base")
    assert table_names(database_url) <= {"alembic_version"}

    command.upgrade(config, "head")
    assert_schema(database_url)
    command.check(config)
    asyncio.run(verify_orm_and_rollback(database_url))
    asyncio.run(verify_transition_idempotency_and_atomicity(database_url))
    asyncio.run(verify_repository_analysis_checkpoints(database_url))
    asyncio.run(verify_durable_orchestration(database_url))
    asyncio.run(verify_atomic_planning_artifact_acceptance(database_url))
    asyncio.run(verify_atomic_planning_artifact_acceptance(database_url, "REJECT"))
    for publication_case in range(1, 18):
        asyncio.run(
            verify_atomic_planning_artifact_acceptance(
                database_url, "REJECT" if publication_case == 14 else "APPROVE", publication_case
            )
        )
    asyncio.run(verify_analysis_service_idempotency_and_retry(database_url))
    asyncio.run(verify_github_auth_and_repository_access(database_url))
    from tests.security_db_cases import verify_security_http

    asyncio.run(verify_security_http(database_url))
