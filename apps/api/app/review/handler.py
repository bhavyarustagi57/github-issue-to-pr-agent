from __future__ import annotations

import hashlib

from anyio import to_thread
from sqlalchemy import select

from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.service import GitHubConnectionService
from app.implementation.handler import _build_source_archive
from app.models import AgentRun, IssuePreparation, PlanningArtifactRecord, VerificationAttempt
from app.orchestration.contracts import (
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.planner.contracts import PlanningArtifact, canonical_digest
from app.repository_intelligence.contracts import (
    PreparedRepositoryTarget,
    RepositorySnapshotReadError,
)
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource
from app.review.build import reconstruct
from app.review.contracts import ReviewArtifact
from app.review.state import FreezeReview, verified_input
from app.verification.contracts import RepairArtifact


class ReviewStageHandler:
    capability_name = "review"

    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings, self.database = settings, database

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        github = GitHubConnectionService(self.settings, self.database)
        try:
            async with self.database.session() as session:
                run = await session.get(AgentRun, context.run_id)
                if (
                    run is None
                    or run.state != "PREPARING_REVIEW"
                    or run.version != context.run_version
                    or run.orchestration_generation != context.generation
                    or run.cancel_requested_at
                ):
                    raise ValueError("stale review work")
                final, impl, commands = await verified_input(session, run)
                preparation = await session.get(IssuePreparation, impl.preparation_id)
                record = await session.get(PlanningArtifactRecord, impl.planning_artifact_id)
                rows = list(
                    (
                        await session.scalars(
                            select(VerificationAttempt)
                            .where(
                                VerificationAttempt.implementation_attempt_id == impl.id,
                                VerificationAttempt.stage == "REPAIRING",
                                VerificationAttempt.status == "COMPLETED",
                                VerificationAttempt.result == "PASS",
                            )
                            .order_by(VerificationAttempt.generation)
                            .limit(4)
                        )
                    ).all()
                )
            if preparation is None or record is None or preparation.base_sha != impl.base_sha:
                raise ValueError("review source binding missing")
            planning = PlanningArtifact.model_validate(record.artifact_json)
            if (
                planning.run_id != run.id
                or planning.repository_id != run.repository_id
                or planning.base_sha != impl.base_sha
                or canonical_digest(planning.model_dump(mode="json", exclude={"artifact_digest"}))
                != record.artifact_digest
                or planning.artifact_digest != record.artifact_digest
                or canonical_digest(planning.proposal) != impl.proposal_digest
            ):
                raise ValueError("review planning digest mismatch")
            repairs = [RepairArtifact.model_validate(row.repair_artifact) for row in rows]
            if len(repairs) != final.repair_number or any(
                r.repair_attempt_id != row.id
                or r.implementation_attempt_id != impl.id
                or row.workspace_before != r.workspace_before
                for row, r in zip(rows, repairs, strict=True)
            ):
                raise ValueError("review repair identity mismatch")
            authorized = await github.authorize_repository_for_user(run.user_id, run.repository_id)
            target = PreparedRepositoryTarget.from_records(preparation, authorized.repository)
            archive = await _build_source_archive(
                GitHubRepositorySnapshotSource(github.client, authorized.access_token, target),
                impl.base_sha,
            )
            if hashlib.sha256(archive).hexdigest() != impl.source_archive_digest:
                raise ValueError("review source digest mismatch")
            assert final.workspace_after is not None
            files = await to_thread.run_sync(
                reconstruct, archive, planning, repairs, final.workspace_after
            )
            values = dict(
                schema_version=1,
                run_id=str(run.id),
                repository_id=str(run.repository_id),
                preparation_id=str(preparation.id),
                planning_artifact_id=str(record.id),
                implementation_attempt_id=str(impl.id),
                verification_attempt_id=str(final.id),
                base_sha=impl.base_sha,
                workspace_digest=final.workspace_after,
                repair_ids=[str(r.id) for r in rows],
                command_ids=[str(c.id) for c in commands],
                files=[f.model_dump(mode="json") for f in files],
            )
            artifact = ReviewArtifact.model_validate(
                {**values, "artifact_digest": canonical_digest(values)}
            )
            await github.authorize_repository_for_user(run.user_id, run.repository_id)
            return StageExecutionResult(
                AgentRunState.WAITING_APPROVAL, "REVIEW_READY", FreezeReview(artifact)
            )
        except APIError as exc:
            raise StageExecutionFailure(exc.code, retryable=exc.retryable) from None
        except RepositorySnapshotReadError as exc:
            raise StageExecutionFailure(
                "REVIEW_SOURCE_" + exc.code,
                retryable=exc.code in {"RATE_LIMITED", "TIMEOUT", "UNAVAILABLE"},
            ) from None
        except ValueError:
            raise StageExecutionFailure("REVIEW_EVIDENCE_INVALID", retryable=False) from None
        finally:
            await github.close()
