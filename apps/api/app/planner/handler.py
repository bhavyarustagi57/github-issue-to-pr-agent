from __future__ import annotations

from sqlalchemy import select

from app.core.config import Settings
from app.db.session import Database
from app.github.service import GitHubConnectionService
from app.model_provider.errors import ProviderError
from app.model_provider.openai_adapter import OpenAIModelProvider
from app.models import AgentRun, RepositoryAnalysis, RunIssueSnapshot
from app.orchestration.contracts import (
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.planner.persistence import DatabasePlannerAuditSink
from app.planner.service import PlannerService
from app.planner.tools import PlannerRepositoryTools
from app.repository_intelligence.context_contracts import ContextRetrievalArtifact
from app.repository_intelligence.contracts import PreparedRepositoryTarget, RepositoryIndex
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource


class PlannerStageHandler:
    capability_name = "planner"

    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        github: GitHubConnectionService | None = None
        provider: OpenAIModelProvider | None = None
        try:
            async with self.database.session() as session:
                row = (
                    await session.execute(
                        select(AgentRun, RepositoryAnalysis, RunIssueSnapshot)
                        .join(RepositoryAnalysis, RepositoryAnalysis.run_id == AgentRun.id)
                        .join(RunIssueSnapshot, RunIssueSnapshot.run_id == AgentRun.id)
                        .where(AgentRun.id == context.run_id)
                    )
                ).one_or_none()
            if row is None:
                raise StageExecutionFailure("PLANNER_PREREQUISITE_MISSING", retryable=False)
            run, analysis, issue = row._tuple()
            if analysis.index_artifact is None or analysis.context_artifact is None:
                raise StageExecutionFailure("PLANNER_PREREQUISITE_MISSING", retryable=False)
            repository_index = RepositoryIndex.model_validate(analysis.index_artifact)
            context_artifact = ContextRetrievalArtifact.model_validate(analysis.context_artifact)
            if (
                run.repository_id != repository_index.repository_id
                or issue.repository_id != repository_index.repository_id
                or analysis.preparation_id != issue.preparation_id
                or issue.preparation_id != repository_index.preparation_id
                or context_artifact.preparation_id != issue.preparation_id
                or context_artifact.repository_id != repository_index.repository_id
                or context_artifact.base_sha != repository_index.base_sha
                or context_artifact.github_issue_id != issue.github_issue_id
                or context_artifact.issue_number != issue.issue_number
                or issue.base_sha != repository_index.base_sha
                or analysis.base_sha != repository_index.base_sha
                or analysis.index_digest != repository_index.content_digest
                or analysis.context_digest != context_artifact.result_digest
                or context_artifact.repository_index_digest != repository_index.content_digest
            ):
                raise StageExecutionFailure("PLANNER_CANONICAL_BINDING_MISMATCH", retryable=False)

            github = GitHubConnectionService(self.settings, self.database)
            authorized = await github.authorize_repository_for_user(run.user_id, run.repository_id)
            target = PreparedRepositoryTarget(
                preparation_id=issue.preparation_id,
                repository_id=issue.repository_id,
                owner=authorized.repository.owner,
                repository=authorized.repository.name,
                base_sha=issue.base_sha,
            )
            source = GitHubRepositorySnapshotSource(github.client, authorized.access_token, target)
            provider = OpenAIModelProvider(self.settings)
            planner = PlannerService(
                provider,
                PlannerRepositoryTools(
                    repository_index,
                    source,
                    max_files_read=self.settings.planner_max_files_read,
                    max_total_read_characters=self.settings.planner_max_total_read_characters,
                    max_proposal_characters=self.settings.planner_max_proposal_characters,
                ),
                DatabasePlannerAuditSink(
                    self.database,
                    run_id=context.run_id,
                    checkpoint_id=context.checkpoint_id,
                    execution_id=context.execution_id,
                ),
                repository_index=repository_index,
                context_artifact=context_artifact,
                issue_snapshot=issue,
                max_rounds=self.settings.planner_max_rounds,
                max_tool_calls=self.settings.planner_max_tool_calls,
            )
            return await planner.execute(context)
        except ProviderError as exc:
            raise StageExecutionFailure(exc.code.value, retryable=exc.retryable) from exc
        finally:
            if provider is not None:
                await provider.close()
            if github is not None:
                await github.close()
