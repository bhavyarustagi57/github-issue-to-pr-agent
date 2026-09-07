import uuid
from typing import Literal, cast

from sqlalchemy import select

from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import event_id_for_sse
from app.github.service import GitHubConnectionService
from app.implementation.redaction import safe_event_payload
from app.model_provider.contracts import ProviderTelemetry
from app.models import (
    AgentRun,
    OrchestrationCheckpoint,
    OrchestrationCheckpointStatus,
    PlannerModelCall,
    PlannerToolCall,
    PlanningArtifactRecord,
    RunEvent,
)
from app.orchestration.contracts import (
    OrchestrationCheckpointMetadata,
    OrchestrationCheckpointView,
)
from app.planner.contracts import (
    PlannerModelActivityView,
    PlannerToolActivityView,
    PlanningArtifact,
    PlanningArtifactResponse,
    PlanningOperationView,
    PlanningProposalView,
    PlanningTimelineEvent,
    PlanningWorkspaceArtifact,
    PlanningWorkspaceResponse,
)


class PlanningArtifactService:
    def __init__(self, database: Database, github: GitHubConnectionService) -> None:
        self.database = database
        self.github = github

    async def get(self, session_token: str | None, run_id: uuid.UUID) -> PlanningArtifactResponse:
        identity = await self.github.require_session(session_token)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
            )
            if run is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            record = await session.scalar(
                select(PlanningArtifactRecord)
                .where(PlanningArtifactRecord.run_id == run_id)
                .order_by(
                    PlanningArtifactRecord.generation.desc(),
                    PlanningArtifactRecord.attempt.desc(),
                )
                .limit(1)
            )
            if record is None:
                raise APIError(
                    status_code=404,
                    code="PLAN_NOT_READY",
                    message="The run does not have an accepted planning artifact.",
                )
            tools = list(
                (
                    await session.scalars(
                        select(PlannerToolCall)
                        .where(PlannerToolCall.checkpoint_id == record.checkpoint_id)
                        .order_by(PlannerToolCall.created_at, PlannerToolCall.sequence)
                    )
                ).all()
            )
            models = list(
                (
                    await session.scalars(
                        select(PlannerModelCall)
                        .where(PlannerModelCall.checkpoint_id == record.checkpoint_id)
                        .order_by(PlannerModelCall.created_at, PlannerModelCall.round_number)
                    )
                ).all()
            )
        await self.github.authorize_repository(session_token, run.repository_id)
        return PlanningArtifactResponse(
            artifact=PlanningArtifact.model_validate(record.artifact_json),
            tool_activity=[
                PlannerToolActivityView(
                    sequence=item.sequence,
                    execution_id=item.execution_id,
                    round_number=item.round_number,
                    call_id=item.call_id,
                    tool_name=item.tool_name,
                    status=cast(Literal["COMPLETED", "REJECTED", "FAILED"], item.status),
                    error_code=item.error_code,
                    latency_ms=item.latency_ms,
                    arguments_digest=item.arguments_digest,
                    result_digest=item.result_digest,
                    activity=item.activity_json,
                    created_at=item.created_at,
                )
                for item in tools
            ],
            model_activity=[
                PlannerModelActivityView(
                    round_number=item.round_number,
                    execution_id=item.execution_id,
                    telemetry=ProviderTelemetry.model_validate(item.telemetry_json),
                    recorded_at=item.recorded_at,
                )
                for item in models
            ],
            created_at=record.created_at,
        )

    async def get_workspace(
        self, session_token: str | None, run_id: uuid.UUID
    ) -> PlanningWorkspaceResponse:
        identity = await self.github.require_session(session_token)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
            )
        if run is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        await self.github.authorize_repository(session_token, run.repository_id)

        async with self.database.session() as session:
            record = await session.scalar(
                select(PlanningArtifactRecord)
                .where(PlanningArtifactRecord.run_id == run_id)
                .order_by(
                    PlanningArtifactRecord.generation.desc(),
                    PlanningArtifactRecord.attempt.desc(),
                )
                .limit(1)
            )
            checkpoint_rows = list(
                (
                    await session.scalars(
                        select(OrchestrationCheckpoint)
                        .where(
                            OrchestrationCheckpoint.run_id == run_id,
                            OrchestrationCheckpoint.stage == AgentRunState.PLANNING,
                        )
                        .order_by(
                            OrchestrationCheckpoint.generation.desc(),
                            OrchestrationCheckpoint.attempt.desc(),
                        )
                        .limit(51)
                    )
                ).all()
            )
            activity_checkpoint_ids = [item.id for item in checkpoint_rows[:50]]
            tools = (
                []
                if not activity_checkpoint_ids
                else list(
                    (
                        await session.scalars(
                            select(PlannerToolCall)
                            .where(PlannerToolCall.checkpoint_id.in_(activity_checkpoint_ids))
                            .order_by(
                                PlannerToolCall.created_at.desc(),
                                PlannerToolCall.sequence.desc(),
                                PlannerToolCall.id.desc(),
                            )
                            .limit(65)
                        )
                    ).all()
                )
            )
            models = (
                []
                if not activity_checkpoint_ids
                else list(
                    (
                        await session.scalars(
                            select(PlannerModelCall)
                            .where(PlannerModelCall.checkpoint_id.in_(activity_checkpoint_ids))
                            .order_by(
                                PlannerModelCall.recorded_at.desc(),
                                PlannerModelCall.round_number.desc(),
                                PlannerModelCall.id.desc(),
                            )
                            .limit(13)
                        )
                    ).all()
                )
            )
            events = list(
                (
                    await session.scalars(
                        select(RunEvent)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence.desc())
                        .limit(201)
                    )
                ).all()
            )

        history_truncated = (
            len(checkpoint_rows) > 50 or len(tools) > 64 or len(models) > 12 or len(events) > 200
        )
        checkpoint_rows = list(reversed(checkpoint_rows[:50]))
        events = list(reversed(events[:200]))
        return PlanningWorkspaceResponse(
            run_id=run.id,
            repository_id=run.repository_id,
            state=AgentRunState(run.state),
            run_version=run.version,
            current_step=run.current_step,
            cancel_requested=run.cancel_requested_at is not None,
            failure_code=run.failure_category,
            failure_summary=run.failure_summary,
            checkpoints=[self._checkpoint_view(item) for item in checkpoint_rows],
            artifact=(None if record is None else self._workspace_artifact(record.artifact_json)),
            artifact_created_at=None if record is None else record.created_at,
            tool_activity=[self._tool_view(item) for item in reversed(tools[:64])],
            model_activity=[self._model_view(item) for item in reversed(models[:12])],
            timeline=[
                PlanningTimelineEvent(
                    event_id=event_id_for_sse(item.id),
                    event_name=item.event_name,
                    sequence=item.sequence,
                    occurred_at=item.occurred_at,
                    stage=None if item.stage is None else AgentRunState(item.stage),
                    payload=safe_event_payload(item.event_name, item.payload),
                )
                for item in events
            ],
            history_truncated=history_truncated,
        )

    @staticmethod
    def _checkpoint_view(item: OrchestrationCheckpoint) -> OrchestrationCheckpointView:
        return OrchestrationCheckpointView(
            checkpoint_id=item.id,
            stage=AgentRunState(item.stage),
            generation=item.generation,
            attempt=item.attempt,
            run_version=item.run_version,
            status=OrchestrationCheckpointStatus(item.status),
            work_completed=item.work_completed,
            retryable=item.retryable,
            error_code=item.error_code,
            metadata=OrchestrationCheckpointMetadata.model_validate(item.metadata_json),
            created_at=item.created_at,
            updated_at=item.updated_at,
            started_at=item.started_at,
            completed_at=item.completed_at,
        )

    @staticmethod
    def _tool_view(item: PlannerToolCall) -> PlannerToolActivityView:
        return PlannerToolActivityView(
            sequence=item.sequence,
            execution_id=item.execution_id,
            round_number=item.round_number,
            call_id=item.call_id,
            tool_name=item.tool_name,
            status=cast(Literal["COMPLETED", "REJECTED", "FAILED"], item.status),
            error_code=item.error_code,
            latency_ms=item.latency_ms,
            arguments_digest=item.arguments_digest,
            result_digest=item.result_digest,
            activity=item.activity_json,
            created_at=item.created_at,
        )

    @staticmethod
    def _model_view(item: PlannerModelCall) -> PlannerModelActivityView:
        return PlannerModelActivityView(
            round_number=item.round_number,
            execution_id=item.execution_id,
            telemetry=ProviderTelemetry.model_validate(item.telemetry_json),
            recorded_at=item.recorded_at,
        )

    @staticmethod
    def _workspace_artifact(value: dict[str, object]) -> PlanningWorkspaceArtifact:
        artifact = PlanningArtifact.model_validate(value)
        return PlanningWorkspaceArtifact(
            schema_version=artifact.schema_version,
            run_id=artifact.run_id,
            repository_id=artifact.repository_id,
            checkpoint_id=artifact.checkpoint_id,
            generation=artifact.generation,
            attempt=artifact.attempt,
            base_sha=artifact.base_sha,
            repository_index_digest=artifact.repository_index_digest,
            context_digest=artifact.context_digest,
            plan=artifact.plan,
            proposal=PlanningProposalView(
                schema_version=artifact.proposal.schema_version,
                summary=artifact.proposal.summary,
                operations=[
                    PlanningOperationView(
                        operation=item.operation,
                        path=item.path,
                        base_blob_sha=item.base_blob_sha,
                        justification=item.justification,
                    )
                    for item in artifact.proposal.operations
                ],
            ),
            artifact_digest=artifact.artifact_digest,
        )
