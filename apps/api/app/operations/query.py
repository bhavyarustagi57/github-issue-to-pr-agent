"""Bounded run diagnostics reconstructed only from canonical PostgreSQL records."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import APIError
from app.db.session import Database
from app.github.service import GitHubConnectionService
from app.implementation.redaction import safe_text
from app.model_provider.contracts import ProviderTelemetry
from app.models import (
    AgentRun,
    Approval,
    ExecutionCommand,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    PlannerModelCall,
    PullRequestRecord,
    ReviewArtifactRecord,
    RunEvent,
    RunJob,
    VerificationAttempt,
)
from app.operations.contracts import (
    EventDiagnostic,
    ExecutionDiagnostic,
    LifecycleDiagnostic,
    ProviderDiagnostic,
    PublicationDiagnostic,
    RunDiagnostic,
    VerificationDiagnostic,
    WorkDiagnostic,
)

MAX_EVENTS = 50
MAX_WORK = 30
MAX_MODEL_CALLS = 40
MAX_ATTEMPTS = 40
MAX_COMMANDS = 100


def duration_ms(started: datetime | None, completed: datetime | None) -> int | None:
    if started is None or completed is None:
        return None
    return max(0, int((completed - started).total_seconds() * 1000))


def _sum_optional(values: list[int | None]) -> int | None:
    present = [value for value in values if value is not None]
    return sum(present) if present else None


class RunDiagnosticService:
    def __init__(
        self, database: Database, github: GitHubConnectionService, max_repairs: int
    ) -> None:
        self.database = database
        self.github = github
        self.max_repairs = max_repairs

    async def get(self, token: str | None, run_id: uuid.UUID) -> RunDiagnostic:
        identity = await self.github.require_session(token)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
            )
        if run is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        await self.github.authorize_repository(token, run.repository_id)

        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
                .with_for_update(read=True)
            )
            if run is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            events = list(
                (
                    await session.scalars(
                        select(RunEvent)
                        .where(RunEvent.run_id == run_id)
                        .order_by(RunEvent.sequence.desc())
                        .limit(MAX_EVENTS + 1)
                    )
                ).all()
            )
            jobs = list(
                (
                    await session.scalars(
                        select(RunJob)
                        .where(RunJob.run_id == run_id)
                        .order_by(RunJob.created_at.desc())
                        .limit(MAX_WORK + 1)
                    )
                ).all()
            )
            checkpoints = list(
                (
                    await session.scalars(
                        select(OrchestrationCheckpoint)
                        .where(OrchestrationCheckpoint.run_id == run_id)
                        .order_by(OrchestrationCheckpoint.created_at.desc())
                        .limit(MAX_WORK)
                    )
                ).all()
            )
            model_calls = list(
                (
                    await session.scalars(
                        select(PlannerModelCall)
                        .where(PlannerModelCall.run_id == run_id)
                        .order_by(PlannerModelCall.recorded_at.desc())
                        .limit(MAX_MODEL_CALLS)
                    )
                ).all()
            )
            implementations = list(
                (
                    await session.scalars(
                        select(ImplementationAttempt)
                        .where(ImplementationAttempt.run_id == run_id)
                        .order_by(ImplementationAttempt.created_at.desc())
                        .limit(MAX_ATTEMPTS)
                    )
                ).all()
            )
            verifications = list(
                (
                    await session.scalars(
                        select(VerificationAttempt)
                        .where(VerificationAttempt.run_id == run_id)
                        .order_by(VerificationAttempt.created_at.desc())
                        .limit(MAX_ATTEMPTS)
                    )
                ).all()
            )
            implementation_ids = [row.id for row in implementations]
            commands = (
                []
                if not implementation_ids
                else list(
                    (
                        await session.scalars(
                            select(ExecutionCommand)
                            .where(
                                ExecutionCommand.implementation_attempt_id.in_(implementation_ids)
                            )
                            .order_by(ExecutionCommand.created_at.desc())
                            .limit(MAX_COMMANDS)
                        )
                    ).all()
                )
            )
            review = await session.scalar(
                select(ReviewArtifactRecord).where(ReviewArtifactRecord.run_id == run_id)
            )
            approval = await session.scalar(select(Approval).where(Approval.run_id == run_id))
            publication = await session.scalar(
                select(PullRequestRecord).where(PullRequestRecord.run_id == run_id)
            )

        checkpoint_by_job = {row.job_id: row for row in checkpoints}
        now = datetime.now(UTC)
        work = []
        for job in jobs[:MAX_WORK]:
            checkpoint = checkpoint_by_job.get(job.id)
            raw_error_code = job.last_error_code if checkpoint is None else checkpoint.error_code
            started_at = None if checkpoint is None else checkpoint.started_at
            completed_at = job.completed_at if checkpoint is None else checkpoint.completed_at
            lease_expired = bool(
                job.status == "RUNNING" and job.lease_expires_at and job.lease_expires_at < now
            )
            work.append(
                WorkDiagnostic(
                    job_id=job.id,
                    checkpoint_id=None if checkpoint is None else checkpoint.id,
                    request_id=safe_text(job.request_id, 128),
                    stage=job.stage,
                    generation=job.generation,
                    attempt=job.attempt,
                    run_version=job.expected_version
                    if checkpoint is None
                    else checkpoint.run_version,
                    status=job.status if checkpoint is None else checkpoint.status,
                    delivery_count=job.delivery_count,
                    retryable=False if checkpoint is None else checkpoint.retryable,
                    stale_lease=lease_expired,
                    error_code=safe_text(raw_error_code, 100) if raw_error_code else None,
                    started_at=started_at,
                    completed_at=completed_at,
                    duration_ms=duration_ms(started_at, completed_at),
                )
            )

        telemetry: list[ProviderTelemetry] = []
        for call in model_calls:
            try:
                telemetry.append(ProviderTelemetry.model_validate(call.telemetry_json))
            except ValidationError:
                continue
        for attempt in verifications:
            if attempt.telemetry_json:
                try:
                    telemetry.append(ProviderTelemetry.model_validate(attempt.telemetry_json))
                except ValidationError:
                    continue
        costs = [item.estimated_cost.amount_usd for item in telemetry if item.estimated_cost]
        complete_cost = bool(telemetry) and len(costs) == len(telemetry)
        provider_errors = sorted(
            {
                safe_text(row.error_code, 100)
                for row in checkpoints
                if row.stage in {"PLANNING", "REPAIRING"} and row.error_code
            }
        )[:20]
        latest_verification = verifications[0] if verifications else None
        event_items = list(reversed(events[:MAX_EVENTS]))
        run_end = run.completed_at or (now if run.started_at else None)
        return RunDiagnostic(
            run_id=run.id,
            repository_id=run.repository_id,
            generated_at=now,
            lifecycle=LifecycleDiagnostic(
                state=run.state,
                reason_code=run.state_reason_code,
                run_version=run.version,
                generation=run.orchestration_generation,
                current_step=run.current_step,
                current_attempt=run.current_attempt,
                event_sequence=run.event_sequence,
                created_at=run.created_at,
                started_at=run.started_at,
                completed_at=run.completed_at,
                updated_at=run.updated_at,
                duration_ms=duration_ms(run.started_at, run_end),
                cancel_requested=run.cancel_requested_at is not None,
                failure_code=safe_text(run.failure_category, 100) if run.failure_category else None,
            ),
            events=[
                EventDiagnostic(
                    sequence=row.sequence,
                    event=row.event_name,
                    stage=row.stage,
                    occurred_at=row.occurred_at,
                )
                for row in event_items
            ],
            events_truncated=len(events) > MAX_EVENTS,
            work=work,
            work_truncated=len(jobs) > MAX_WORK,
            provider=ProviderDiagnostic(
                call_count=len(telemetry),
                latency_ms=sum(item.latency_ms for item in telemetry),
                input_tokens=_sum_optional([item.usage.input_tokens for item in telemetry]),
                cached_input_tokens=_sum_optional(
                    [item.usage.cached_input_tokens for item in telemetry]
                ),
                output_tokens=_sum_optional([item.usage.output_tokens for item in telemetry]),
                reasoning_tokens=_sum_optional([item.usage.reasoning_tokens for item in telemetry]),
                total_tokens=_sum_optional([item.usage.total_tokens for item in telemetry]),
                estimated_cost_usd=sum(costs, Decimal(0)) if complete_cost else None,
                cost_source="configured_environment" if complete_cost else None,
                error_codes=provider_errors,
            ),
            execution=ExecutionDiagnostic(
                implementation_attempts=len(implementations),
                sandbox_sessions=len({row.sandbox_session_id for row in implementations}),
                commands=len(commands),
                timed_out_commands=sum(row.timed_out for row in commands),
                truncated_commands=sum(row.output_truncated for row in commands),
                command_failure_codes=sorted(
                    {safe_text(row.failure_code, 100) for row in commands if row.failure_code}
                )[:20],
            ),
            verification=VerificationDiagnostic(
                attempts=len(verifications),
                repair_attempts=sum(row.stage == "REPAIRING" for row in verifications),
                max_repair_attempts=self.max_repairs,
                latest_result=None if latest_verification is None else latest_verification.result,
                latest_stop_code=(
                    None
                    if latest_verification is None or not latest_verification.stop_code
                    else safe_text(latest_verification.stop_code, 100)
                ),
            ),
            publication=PublicationDiagnostic(
                review_ready=review is not None,
                approval_decision=None if approval is None else approval.decision,
                operation_id=None if publication is None else publication.id,
                status=None if publication is None else publication.status,
                confirmed_step=None if publication is None else publication.confirmed_step,
                last_error_code=(
                    None
                    if publication is None or not publication.last_error_code
                    else safe_text(publication.last_error_code, 100)
                ),
                last_reconciled_at=None if publication is None else publication.last_reconciled_at,
                pr_number=None if publication is None else publication.pr_number,
                pr_url=None if publication is None else publication.pr_url,
            ),
        )
