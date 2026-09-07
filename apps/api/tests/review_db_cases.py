"""Real PostgreSQL review/decision checks over controlled Phase 6 evidence."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import httpx2 as httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.implementation.query import ExecutionHistoryService
from app.main import create_app
from app.models import AgentRun, Approval, ReviewArtifactRecord, RunJob, VerificationAttempt
from app.orchestration.contracts import StageExecutionResult
from app.orchestration.state import (
    StaleOrchestrationWork,
    cancel_orchestration,
    claim_orchestration_job,
    complete_orchestration_stage,
    recover_orchestration,
)
from app.planner.contracts import canonical_digest
from app.review.contracts import DecisionRequest, ReviewArtifact
from app.review.service import ReviewService
from app.review.state import FreezeReview, prepare_review_job, verified_input


async def verify_review_history(
    database: Database, run_id: uuid.UUID, *, decision: str, publication_case: int = 0
) -> None:
    async with database.session() as session:
        run = await session.get(AgentRun, run_id)
        assert run is not None
        final, impl, commands = await verified_input(session, run)
        repairs = list(
            (
                await session.scalars(
                    select(VerificationAttempt.id)
                    .where(
                        VerificationAttempt.run_id == run.id,
                        VerificationAttempt.stage == "REPAIRING",
                        VerificationAttempt.status == "COMPLETED",
                        VerificationAttempt.result == "PASS",
                    )
                    .order_by(VerificationAttempt.generation)
                )
            ).all()
        )
        values = {
            "schema_version": 1,
            "run_id": str(run.id),
            "repository_id": str(run.repository_id),
            "preparation_id": str(run.issue_preparation_id),
            "planning_artifact_id": str(impl.planning_artifact_id),
            "implementation_attempt_id": str(impl.id),
            "verification_attempt_id": str(final.id),
            "base_sha": impl.base_sha,
            "workspace_digest": final.workspace_after,
            "repair_ids": [str(r) for r in repairs],
            "command_ids": [str(c.id) for c in commands],
            "files": [
                {
                    "path": "src/new.ts",
                    "before": None,
                    "after": "export {};\n",
                    "mode": "100644",
                    "diff": "--- /dev/null\n+++ b/src/new.ts\n@@ -0,0 +1 @@\n+export {};\n",
                }
            ],
        }
        artifact = ReviewArtifact.model_validate(
            {**values, "artifact_digest": canonical_digest(values)}
        )
        dispatch = await prepare_review_job(
            session, run_id, request_id="controlled-review", event_payload_max_bytes=16384
        )
        await session.commit()
    assert dispatch.payload is not None and dispatch.created
    payload = dispatch.payload
    async with database.session() as session:
        duplicate = await prepare_review_job(
            session, run_id, request_id="duplicate-review", event_payload_max_bytes=16384
        )
        assert duplicate.payload == payload and not duplicate.created
        claim = await claim_orchestration_job(
            session, payload, lease_seconds=120, event_payload_max_bytes=16384
        )
        await session.commit()
    assert claim.context and claim.lease_owner
    async with database.session() as session:
        duplicate_claim = await claim_orchestration_job(
            session, payload, lease_seconds=120, event_payload_max_bytes=16384
        )
        assert not duplicate_claim.applied
        job = await session.get(RunJob, payload.job_id)
        assert job is not None
        job.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
    async with database.session() as session:
        recovery = await recover_orchestration(
            session,
            run_id,
            expected_run_version=claim.context.run_version,
            request_id="review-restart",
            event_payload_max_bytes=16384,
        )
        await session.commit()
    assert recovery.payload is not None
    result = StageExecutionResult(
        AgentRunState.WAITING_APPROVAL, "REVIEW_READY", FreezeReview(artifact)
    )
    async with database.session() as session:
        with pytest.raises(StaleOrchestrationWork):
            await complete_orchestration_stage(
                session,
                payload,
                claim.lease_owner,
                claim.context.run_version,
                result,
                event_payload_max_bytes=16384,
            )
    async with database.session() as session:
        recovered = await claim_orchestration_job(
            session, recovery.payload, lease_seconds=120, event_payload_max_bytes=16384
        )
        await session.commit()
    assert recovered.context and recovered.lease_owner
    async with database.session() as session:
        await complete_orchestration_stage(
            session,
            recovery.payload,
            recovered.lease_owner,
            recovered.context.run_version,
            result,
            event_payload_max_bytes=16384,
        )
        await session.commit()

    owner_id, selected_repository_id = run.user_id, run.repository_id

    class AuthorizedGitHub:
        user_id = owner_id
        revoked = False

        async def require_session(self, token: str | None) -> Any:
            if token != "controlled-session":
                raise APIError(status_code=401, code="SESSION_EXPIRED", message="Session required.")
            return SimpleNamespace(user_id=self.user_id)

        async def authorize_repository(self, token: str | None, repository_id: uuid.UUID) -> None:
            assert repository_id == selected_repository_id
            if self.revoked:
                raise APIError(
                    status_code=403, code="REPOSITORY_NOT_AUTHORIZED", message="Access revoked."
                )

    github = AuthorizedGitHub()
    service = ReviewService(database, cast(Any, github))
    view = await service.get("controlled-session", run_id)
    assert view.state == "WAITING_APPROVAL" and view.decision_eligible and view.artifact == artifact
    assert (
        await ReviewService(database, cast(Any, github)).get("controlled-session", run_id) == view
    )
    assert view.artifact_id is not None
    request = DecisionRequest.model_validate(
        {
            "decision": decision,
            "review_artifact_id": str(view.artifact_id),
            "artifact_digest": artifact.artifact_digest,
        }
    )
    for token, owner, revoked, status in [
        (None, run.user_id, False, 401),
        ("controlled-session", uuid.uuid4(), False, 404),
        ("controlled-session", run.user_id, True, 403),
    ]:
        github.user_id, github.revoked = owner, revoked
        with pytest.raises(APIError) as denied:
            await service.decide(
                token,
                run_id,
                request,
                expected_version=view.run_version,
                idempotency_key="denied-decision",
            )
        assert denied.value.status_code == status
    github.user_id, github.revoked = run.user_id, False
    for version, supplied in [
        (view.run_version - 1, request),
        (view.run_version, request.model_copy(update={"artifact_digest": "f" * 64})),
        (view.run_version, request.model_copy(update={"review_artifact_id": uuid.uuid4()})),
    ]:
        with pytest.raises(APIError):
            await service.decide(
                "controlled-session",
                run_id,
                supplied,
                expected_version=version,
                idempotency_key="invalid-decision",
            )
    first, replay = await asyncio.gather(
        *(
            service.decide(
                "controlled-session",
                run_id,
                request,
                expected_version=view.run_version,
                idempotency_key="concurrent-decision",
            )
            for _ in range(2)
        )
    )
    assert first == replay
    with pytest.raises(APIError):
        await service.decide(
            "controlled-session",
            run_id,
            request.model_copy(
                update={"decision": "REJECT" if decision == "APPROVE" else "APPROVE"}
            ),
            expected_version=view.run_version,
            idempotency_key="concurrent-decision",
        )
    refreshed = await ReviewService(database, cast(Any, github)).get("controlled-session", run_id)
    assert not refreshed.decision_eligible and len(refreshed.decisions) == 1
    assert refreshed.state == ("WAITING_APPROVAL" if decision == "APPROVE" else "REJECTED")
    assert (
        await ExecutionHistoryService(database, cast(Any, github)).get("controlled-session", run_id)
    ).full_suite_passed
    application = create_app(
        settings=Settings.model_validate({"web_origin": "http://localhost:3000"}),
        database=database,
        github_service=cast(Any, github),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application),
        base_url="http://localhost:8000",
        cookies={"issue_to_pr_session": "controlled-session"},
    ) as client:
        canonical = await client.get(f"/api/v1/runs/{run_id}/review-artifact")
        assert canonical.status_code == 200 and canonical.headers["Cache-Control"] == "no-store"
        assert canonical.json()["decisions"][0]["decision"] == decision
        replay_response = await client.post(
            f"/api/v1/runs/{run_id}/decisions",
            json=request.model_dump(mode="json"),
            headers={
                "Origin": "http://localhost:3000",
                "If-Match": str(view.run_version),
                "Idempotency-Key": "concurrent-decision",
            },
        )
        assert replay_response.status_code == 200 and replay_response.json()["id"] == str(first.id)
        history_response = await client.get(f"/api/v1/runs/{run_id}/decisions")
        assert len(history_response.json()) == 1
    async with database.session() as session:
        for model in (ReviewArtifactRecord, Approval):
            with pytest.raises(DBAPIError):
                async with session.begin_nested():
                    await session.execute(
                        update(model).where(model.run_id == run_id).values(artifact_digest="f" * 64)
                    )
    if publication_case:
        from tests.publication_db_cases import verify_publication

        await verify_publication(database, run_id, publication_case)
        return
    if decision == "APPROVE":
        async with database.session() as session:
            current = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id).with_for_update()
            )
            assert current is not None
            await cancel_orchestration(
                session, current, user_id=run.user_id, event_payload_max_bytes=16384
            )
            await session.commit()
        cancelled = await service.get("controlled-session", run_id)
        assert cancelled.state == "CANCELLED" and not cancelled.decision_eligible
        assert cancelled.decisions == refreshed.decisions
        assert (
            await service.decide(
                "controlled-session",
                run_id,
                request,
                expected_version=view.run_version,
                idempotency_key="concurrent-decision",
            )
            == first
        )
