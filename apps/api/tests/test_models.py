from typing import cast

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql.schema import Table

from app.db.base import Base
from app.models import (
    AgentRun,
    EventOutbox,
    ExecutionCommand,
    ExecutionOutputChunk,
    GitHubInstallation,
    GitHubUserCredential,
    ImplementationAttempt,
    IssuePreparation,
    OrchestrationCheckpoint,
    PlannerModelCall,
    PlannerToolCall,
    PlanningArtifactRecord,
    Repository,
    RepositoryAnalysis,
    RunEvent,
    RunIssueSnapshot,
    RunJob,
    User,
    UserInstallationAccess,
    UserSession,
    VerificationAttempt,
)


def test_prompt_7_1_tables_are_registered() -> None:
    assert set(Base.metadata.tables) == {
        "review_artifacts",
        "pull_request_records",
        "approvals",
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


def test_models_compile_for_postgresql_without_sqlite_fallback() -> None:
    dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
    for model in (
        User,
        GitHubInstallation,
        GitHubUserCredential,
        UserInstallationAccess,
        UserSession,
        Repository,
        IssuePreparation,
        AgentRun,
        RepositoryAnalysis,
        OrchestrationCheckpoint,
        PlanningArtifactRecord,
        PlannerToolCall,
        PlannerModelCall,
        ImplementationAttempt,
        ExecutionCommand,
        ExecutionOutputChunk,
        VerificationAttempt,
        RunIssueSnapshot,
        RunJob,
        RunEvent,
        EventOutbox,
    ):
        table = cast(Table, model.__table__)
        statement = str(CreateTable(table).compile(dialect=dialect))
        assert "CREATE TABLE" in statement


def test_agent_run_relationships_and_invariants_are_in_metadata() -> None:
    table = cast(Table, AgentRun.__table__)
    assert {foreign_key.target_fullname for foreign_key in table.foreign_keys} == {
        "users.id",
        "repositories.id",
        "issue_preparations.id",
    }
    check_sql = " ".join(
        str(constraint.sqltext)
        for constraint in table.constraints
        if hasattr(constraint, "sqltext")
    )
    assert "CREATED" in check_sql
    assert "version > 0" in check_sql
