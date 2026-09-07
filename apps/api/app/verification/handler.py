from __future__ import annotations

import asyncio
import hashlib
import io
import tarfile
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from app.core.config import Settings
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.events.publisher import OutboxPublisher
from app.github.service import GitHubConnectionService
from app.implementation.contracts import DiscoveryResult, SandboxExecutionIdentity
from app.implementation.handler import _build_source_archive
from app.implementation.persistence import StaleImplementationWork
from app.implementation.sandbox_client import SandboxControlClient, SandboxControlError
from app.model_provider.errors import ProviderError
from app.model_provider.openai_adapter import OpenAIModelProvider
from app.model_provider.provider import ModelProvider
from app.models import (
    AgentRun,
    ImplementationAttempt,
    IssuePreparation,
    PlanningArtifactRecord,
    VerificationAttempt,
)
from app.orchestration.contracts import (
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.planner.contracts import CodeChangeProposal, PlanningArtifact, canonical_digest
from app.repository_intelligence.contracts import PreparedRepositoryTarget
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource
from app.verification.contracts import (
    RepairArtifact,
    VerificationOutcome,
    WorkspaceView,
    diagnosis_stop_reason,
    full_suite,
    stop_reason,
    validate_current_proposal,
)
from app.verification.persistence import CompleteVerification, VerificationSink
from app.verification.service import diagnose, verify_suite


def proposal_envelope(
    identity: SandboxExecutionIdentity, proposal: CodeChangeProposal
) -> dict[str, object]:
    return {
        "identity": {
            "session_id": str(identity.session_id),
            "run_id": str(identity.run_id),
            "repository_id": str(identity.repository_id),
            "preparation_id": str(identity.preparation_id),
            "base_sha": identity.base_sha,
        },
        "operations": [
            {
                "kind": op.operation.value,
                "path": op.path,
                "base_blob_sha": op.base_blob_sha,
                "replacement": op.replacement_content,
            }
            for op in proposal.operations
        ],
    }


class VerificationStageHandler:
    capability_name = "verification"

    def __init__(
        self,
        settings: Settings,
        database: Database,
        publisher: OutboxPublisher | None = None,
        provider_factory: Callable[[], ModelProvider] | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.publisher = publisher
        self.provider_factory = provider_factory or (lambda: OpenAIModelProvider(settings))

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        async with self.database.session() as session:
            row = await session.scalar(
                select(VerificationAttempt).where(
                    VerificationAttempt.checkpoint_id == context.checkpoint_id
                )
            )
            if row is None:
                raise StageExecutionFailure("VERIFICATION_BINDING_MISSING", retryable=False)
            impl = await session.get(ImplementationAttempt, row.implementation_attempt_id)
            run = await session.get(AgentRun, context.run_id)
            if impl is None or run is None:
                raise StageExecutionFailure("VERIFICATION_BINDING_MISSING", retryable=False)
            preparation = await session.get(IssuePreparation, impl.preparation_id)
            record = await session.get(PlanningArtifactRecord, impl.planning_artifact_id)
            history = list(
                (
                    await session.scalars(
                        select(VerificationAttempt)
                        .where(
                            VerificationAttempt.implementation_attempt_id == impl.id,
                            VerificationAttempt.status == "COMPLETED",
                        )
                        .order_by(VerificationAttempt.generation)
                    )
                ).all()
            )
        if preparation is None or record is None:
            raise StageExecutionFailure("VERIFICATION_BINDING_MISSING", retryable=False)
        artifact = PlanningArtifact.model_validate(record.artifact_json)
        if (
            artifact.run_id != run.id
            or artifact.repository_id != run.repository_id
            or preparation.base_sha != impl.base_sha
            or artifact.base_sha != impl.base_sha
            or canonical_digest(artifact.model_dump(mode="json", exclude={"artifact_digest"}))
            != record.artifact_digest
            or canonical_digest(artifact.proposal) != impl.proposal_digest
        ):
            raise StageExecutionFailure("VERIFICATION_LINEAGE_INVALID", retryable=False)
        if row.status != "PENDING":
            raise StageExecutionFailure("VERIFICATION_RECONCILIATION_REQUIRED", retryable=True)
        sink = VerificationSink(
            self.database,
            run_id=run.id,
            checkpoint_id=context.checkpoint_id,
            execution_id=context.execution_id,
            run_version=context.run_version,
            event_payload_max_bytes=self.settings.event_payload_max_bytes,
            publisher=self.publisher,
            verification_id=row.id,
        )
        session_id = uuid.uuid5(row.id, str(context.execution_id))
        await sink.update(
            status="RUNNING", execution_id=context.execution_id, sandbox_session_id=session_id
        )
        task = asyncio.current_task()

        async def monitor() -> None:
            while True:
                await asyncio.sleep(0.25)
                try:
                    await sink.fence()
                except Exception:
                    if task is not None:
                        task.cancel()
                    return

        watcher = asyncio.create_task(monitor())
        client: SandboxControlClient | None = None
        github: GitHubConnectionService | None = None
        provider: ModelProvider | None = None
        identity: SandboxExecutionIdentity | None = None
        try:
            await sink.fence()
            github = GitHubConnectionService(self.settings, self.database)
            authorized = await github.authorize_repository_for_user(run.user_id, run.repository_id)
            target = PreparedRepositoryTarget.from_records(preparation, authorized.repository)
            archive = await _build_source_archive(
                GitHubRepositorySnapshotSource(github.client, authorized.access_token, target),
                target.base_sha,
            )
            if hashlib.sha256(archive).hexdigest() != impl.source_archive_digest:
                raise StageExecutionFailure("VERIFICATION_SOURCE_CHANGED", retryable=False)
            assert (
                self.settings.sandbox_control_url is not None
                and self.settings.sandbox_control_token is not None
            )
            client = SandboxControlClient(
                str(self.settings.sandbox_control_url),
                self.settings.sandbox_control_token.get_secret_value(),
            )
            identity = SandboxExecutionIdentity(
                session_id=session_id,
                run_id=run.id,
                repository_id=run.repository_id,
                preparation_id=preparation.id,
                base_branch=preparation.base_branch,
                base_sha=impl.base_sha,
                source_archive_sha256=impl.source_archive_digest,
            )
            await sink.fence()
            await client.create(identity, archive)
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                manifest = {item.name for item in tar.getmembers() if item.isfile()}
            selected = sorted({path.path for step in artifact.plan.steps for path in step.paths})
            manifest.update(selected)
            manifest.update(op.path for op in artifact.proposal.operations)
            selected = sorted({op.path for op in artifact.proposal.operations}) + selected
            selected = list(dict.fromkeys(selected))[:12]
            await sink.fence()
            await client.apply_proposal(identity, proposal_envelope(identity, artifact.proposal))
            parent_digest = impl.proposal_digest
            applied = [
                prior for prior in history if prior.stage == "REPAIRING" and prior.result == "PASS"
            ]
            if len(applied) > self.settings.max_repair_attempts:
                raise StageExecutionFailure("REPAIR_HISTORY_INVALID", retryable=False)
            for index, prior in enumerate(applied, start=1):
                repair = RepairArtifact.model_validate(prior.repair_artifact)
                view = WorkspaceView.model_validate(
                    await client.read_workspace(identity, sorted(manifest), [])
                )
                if (
                    repair.run_id != run.id
                    or repair.repair_attempt_id != prior.id
                    or repair.repair_number != index
                    or prior.repair_number != index
                    or repair.implementation_attempt_id != impl.id
                    or repair.base_sha != impl.base_sha
                    or repair.parent_digest != parent_digest
                    or view.digest != repair.workspace_before
                ):
                    raise StageExecutionFailure("REPAIR_LINEAGE_INVALID", retryable=False)
                assert repair.diagnosis.proposal is not None
                await sink.fence()
                await client.apply_proposal(
                    identity, proposal_envelope(identity, repair.diagnosis.proposal)
                )
                after = WorkspaceView.model_validate(
                    await client.read_workspace(identity, sorted(manifest), [])
                )
                if after.digest != prior.workspace_after:
                    raise StageExecutionFailure("REPAIR_RECONSTRUCTION_MISMATCH", retryable=False)
                parent_digest = repair.artifact_digest
            await sink.fence()
            before = WorkspaceView.model_validate(
                await client.read_workspace(
                    identity,
                    sorted(manifest),
                    selected if context.stage is AgentRunState.REPAIRING else [],
                )
            )
            await sink.update(workspace_before=before.digest)
            if context.stage is AgentRunState.VERIFYING:
                discovery = await client.discover(identity)
                baseline = DiscoveryResult.model_validate(impl.discovery_json)
                if discovery.package_manager != baseline.package_manager or full_suite(
                    discovery
                ) != full_suite(baseline):
                    return self._result(row.id, "BLOCKED", "VERIFICATION_SUITE_CHANGED")
                failures = [
                    prior
                    for prior in history
                    if prior.stage == "VERIFYING" and prior.result == "FAIL"
                ]
                prior_kind = (
                    None if not failures else (failures[-1].result_json or {}).get("failing_kind")
                )
                suite = await verify_suite(
                    client,
                    identity,
                    discovery,
                    sink,
                    allow_install=self.settings.sandbox_allow_dependency_install,
                    prior_kind=prior_kind,
                )
                await sink.update(result_json=suite.evidence)
                if suite.outcome is VerificationOutcome.BLOCKED:
                    return self._result(
                        row.id, "BLOCKED", suite.stop_code or "VERIFICATION_BLOCKED"
                    )
                after = WorkspaceView.model_validate(
                    await client.read_workspace(identity, sorted(manifest), [])
                )
                if after.digest != before.digest:
                    return self._result(row.id, "BLOCKED", "VERIFICATION_SOURCE_MUTATED")
                await sink.update(workspace_after=after.digest)
                if suite.outcome is VerificationOutcome.PASS:
                    return StageExecutionResult(
                        AgentRunState.PREPARING_REVIEW,
                        "VERIFICATION_PASSED",
                        CompleteVerification(row.id, "PASS"),
                    )
                assert suite.fingerprint is not None
                reason = stop_reason(
                    repairs=len(applied),
                    maximum=self.settings.max_repair_attempts,
                    fingerprint=suite.fingerprint,
                    previous=tuple(prior.fingerprint for prior in failures if prior.fingerprint),
                )
                if reason is not None:
                    return self._result(row.id, "FAIL", reason, suite.fingerprint)
                return StageExecutionResult(
                    AgentRunState.REPAIRING,
                    "VERIFICATION_REPAIRABLE",
                    CompleteVerification(row.id, "FAIL", fingerprint=suite.fingerprint),
                )
            if context.stage is not AgentRunState.REPAIRING:
                raise StageExecutionFailure("VERIFICATION_STAGE_INVALID", retryable=False)
            parent = next((prior for prior in history if prior.id == row.parent_id), None)
            if parent is None or parent.result != "FAIL" or parent.workspace_after != before.digest:
                raise StageExecutionFailure("REPAIR_PARENT_INVALID", retryable=False)
            if (
                row.repair_number != len(applied) + 1
                or row.repair_number > self.settings.max_repair_attempts
            ):
                return self._result(row.id, "FAIL", "MAX_REPAIR_ATTEMPTS_REACHED")
            await sink.fence()
            provider = self.provider_factory()
            diagnosis, telemetry = await diagnose(
                provider,
                issue=preparation.issue_title + "\n" + (preparation.issue_body or ""),
                plan=artifact.plan.objective,
                workspace=before,
                failure=parent.result_json or {},
                repair_number=row.repair_number,
                prior_summary=None
                if not applied
                else RepairArtifact.model_validate(applied[-1].repair_artifact).diagnosis.summary,
            )
            await sink.fence()
            await sink.update(
                telemetry_json=telemetry,
                result_json={"diagnosis": diagnosis.model_dump(mode="json")},
            )
            reason = diagnosis_stop_reason(diagnosis)
            if reason is not None:
                return self._result(row.id, "FAIL", reason)
            validate_current_proposal(diagnosis, before)
            binding: dict[str, Any] = {
                "schema_version": 1,
                "run_id": str(run.id),
                "implementation_attempt_id": str(impl.id),
                "repair_attempt_id": str(row.id),
                "repair_number": row.repair_number,
                "base_sha": impl.base_sha,
                "parent_digest": parent_digest,
                "workspace_before": before.digest,
                "diagnosis": diagnosis.model_dump(mode="json"),
            }
            repair = RepairArtifact.model_validate(
                binding | {"artifact_digest": canonical_digest(binding)}
            )
            await sink.update(repair_artifact=repair.model_dump(mode="json"))
            await sink.fence()
            assert diagnosis.proposal is not None
            await client.apply_proposal(identity, proposal_envelope(identity, diagnosis.proposal))
            after = WorkspaceView.model_validate(
                await client.read_workspace(identity, sorted(manifest), [])
            )
            await sink.update(workspace_after=after.digest)
            return StageExecutionResult(
                AgentRunState.VERIFYING, "REPAIR_APPLIED", CompleteVerification(row.id, "PASS")
            )
        except ProviderError as error:
            raise StageExecutionFailure(error.code.value, retryable=error.retryable) from None
        except asyncio.CancelledError:
            raise StageExecutionFailure(
                "VERIFICATION_CANCELLED_OR_STALE", retryable=False
            ) from None
        except StaleImplementationWork:
            raise StageExecutionFailure("VERIFICATION_STALE", retryable=False) from None
        except SandboxControlError:
            raise StageExecutionFailure(
                "VERIFICATION_SANDBOX_UNAVAILABLE", retryable=True
            ) from None
        except ValueError:
            raise StageExecutionFailure("REPAIR_CONTRACT_INVALID", retryable=False) from None
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
            try:
                if client is not None and identity is not None:
                    await asyncio.shield(client.cleanup(identity))
            finally:
                if client is not None:
                    await client.close()
                if github is not None:
                    await github.close()
                if provider is not None:
                    await provider.close()

    @staticmethod
    def _result(
        attempt_id: uuid.UUID, outcome: str, code: str, fingerprint: str | None = None
    ) -> StageExecutionResult:
        return StageExecutionResult(
            AgentRunState.FAILED, code, CompleteVerification(attempt_id, outcome, code, fingerprint)
        )
