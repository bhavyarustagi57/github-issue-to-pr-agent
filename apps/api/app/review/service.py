from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState, transition_rule
from app.events.contracts import RunStateChangedPayload
from app.github.service import GitHubConnectionService
from app.models import AgentRun, Approval, OrchestrationCheckpoint, ReviewArtifactRecord
from app.orchestration.state import _append_event_once
from app.planner.contracts import canonical_digest
from app.review.contracts import DecisionRequest, DecisionView, ReviewArtifact, ReviewView


def conflict(code: str) -> APIError:
    return APIError(
        status_code=409,
        code=code,
        message="The review changed or is not eligible; refresh canonical state.",
    )


def read_artifact(record: ReviewArtifactRecord, run: AgentRun) -> ReviewArtifact:
    try:
        artifact = ReviewArtifact.model_validate(record.artifact_json)
    except ValueError:
        raise conflict("REVIEW_INTEGRITY_INVALID") from None
    if (
        artifact.run_id != run.id
        or artifact.repository_id != run.repository_id
        or artifact.preparation_id != run.issue_preparation_id
        or artifact.artifact_digest != record.artifact_digest
        or artifact.verification_attempt_id != record.verification_attempt_id
    ):
        raise conflict("REVIEW_INTEGRITY_INVALID")
    return artifact


class ReviewService:
    def __init__(
        self,
        database: Database,
        github: GitHubConnectionService,
        event_payload_max_bytes: int = 16384,
    ) -> None:
        self.database, self.github = database, github
        self.max_bytes = event_payload_max_bytes

    async def authorize(self, token: str | None, run_id: uuid.UUID) -> uuid.UUID:
        identity = await self.github.require_session(token)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
            )
        if run is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        await self.github.authorize_repository(token, run.repository_id)
        return identity.user_id

    async def get(self, token: str | None, run_id: uuid.UUID) -> ReviewView:
        actor = await self.authorize(token, run_id)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == actor)
                .with_for_update(read=True)
            )
            if run is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            record = await session.scalar(
                select(ReviewArtifactRecord).where(ReviewArtifactRecord.run_id == run.id)
            )
            decisions = list(
                (
                    await session.scalars(
                        select(Approval)
                        .where(Approval.run_id == run.id)
                        .order_by(Approval.created_at)
                        .limit(2)
                    )
                ).all()
            )
            return ReviewView(
                run_id=run.id,
                state=run.state,
                run_version=run.version,
                event_sequence=run.event_sequence,
                artifact_id=None if record is None else record.id,
                artifact=None if record is None else read_artifact(record, run),
                frozen_at=None if record is None else record.frozen_at,
                decisions=[DecisionView.model_validate(d) for d in decisions],
                decision_eligible=bool(
                    record
                    and run.state == "WAITING_APPROVAL"
                    and run.cancel_requested_at is None
                    and record.generation == run.orchestration_generation
                    and not decisions
                ),
            )

    async def decide(
        self,
        token: str | None,
        run_id: uuid.UUID,
        payload: DecisionRequest,
        *,
        expected_version: int,
        idempotency_key: str,
    ) -> DecisionView:
        actor = await self.authorize(token, run_id)
        key_hash = hashlib.sha256(idempotency_key.encode()).hexdigest()
        fingerprint = canonical_digest(
            {"run_id": str(run_id), "version": expected_version, **payload.model_dump(mode="json")}
        )
        try:
            async with self.database.session() as session:
                run = await session.scalar(
                    select(AgentRun)
                    .where(AgentRun.id == run_id, AgentRun.user_id == actor)
                    .with_for_update()
                )
                if run is None:
                    raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
                prior = await session.scalar(
                    select(Approval).where(
                        Approval.actor_user_id == actor, Approval.idempotency_key_hash == key_hash
                    )
                )
                if prior is not None:
                    if prior.request_fingerprint != fingerprint:
                        raise conflict("IDEMPOTENCY_KEY_REUSED")
                    return DecisionView.model_validate(prior)
                record = await session.scalar(
                    select(ReviewArtifactRecord).where(ReviewArtifactRecord.run_id == run_id)
                )
                existing = await session.scalar(
                    select(Approval.id).where(Approval.run_id == run_id)
                )
                if existing is not None:
                    raise conflict("REVIEW_ALREADY_DECIDED")
                if run.version != expected_version:
                    raise conflict("RUN_VERSION_STALE")
                if (
                    record is None
                    or run.state != "WAITING_APPROVAL"
                    or run.cancel_requested_at is not None
                    or run.orchestration_generation != record.generation
                ):
                    raise conflict("REVIEW_NOT_READY")
                artifact = read_artifact(record, run)
                if (
                    record.id != payload.review_artifact_id
                    or artifact.artifact_digest != payload.artifact_digest
                ):
                    raise conflict("REVIEW_ARTIFACT_MISMATCH")
                checkpoint = await session.get(OrchestrationCheckpoint, record.checkpoint_id)
                if (
                    checkpoint is None
                    or checkpoint.status != "COMPLETED"
                    or not checkpoint.work_completed
                ):
                    raise conflict("REVIEW_NOT_READY")
                decision = Approval(
                    id=uuid.uuid4(),
                    run_id=run.id,
                    review_artifact_id=record.id,
                    actor_user_id=actor,
                    decision=payload.decision,
                    artifact_digest=artifact.artifact_digest,
                    expected_run_version=expected_version,
                    generation=record.generation,
                    idempotency_key_hash=key_hash,
                    request_fingerprint=fingerprint,
                    created_at=datetime.now(UTC),
                )
                session.add(decision)
                if payload.decision == "REJECT":
                    transition_rule(AgentRunState(run.state), AgentRunState.REJECTED)
                    run.state = "REJECTED"
                    run.completed_at = datetime.now(UTC)
                run.version += 1
                run.current_step = (
                    "REVIEW_APPROVED" if payload.decision == "APPROVE" else "REVIEW_REJECTED"
                )
                await _append_event_once(
                    session,
                    run,
                    None,
                    event_name="run.state_changed",
                    payload=RunStateChangedPayload(
                        previous_state=AgentRunState.WAITING_APPROVAL,
                        current_state=AgentRunState(run.state),
                        reason_code=run.current_step,
                        version=run.version,
                        logical_job_id=checkpoint.job_id,
                        attempt=checkpoint.attempt,
                    ),
                    max_bytes=self.max_bytes,
                )
                await session.flush()
                result = DecisionView.model_validate(decision)
                await session.commit()
                return result
        except IntegrityError:
            raise conflict("REVIEW_DECISION_CONFLICT") from None
