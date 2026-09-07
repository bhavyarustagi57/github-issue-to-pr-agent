"""Handler wiring with controlled database, GitHub, sandbox and provider boundaries."""

from __future__ import annotations

import asyncio
import hashlib
import io
import tarfile
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.core.config import Settings
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.implementation.sandbox_client import SandboxControlError
from app.model_provider.contracts import (
    ModelUsage,
    ProviderName,
    ProviderTelemetry,
    StructuredGenerationResult,
)
from app.model_provider.errors import ProviderError, ProviderErrorCode
from app.models import AgentRun, ImplementationAttempt, IssuePreparation, PlanningArtifactRecord
from app.orchestration.contracts import StageExecutionContext, StageExecutionFailure
from app.planner.contracts import PlanningArtifact, canonical_digest
from app.repository_intelligence.contracts import PreparedRepositoryTarget
from app.verification import handler as module
from app.verification.contracts import RepairDiagnosis
from tests.test_verification import (
    RecordingSink,
    ScriptedCommands,
    diagnosis_payload,
    discovery,
    final,
)


class Harness:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, stage: AgentRunState, mode: str) -> None:
        self.sink = RecordingSink()
        self.applies = 0
        self.cleaned = False
        self.provider_calls = 0
        self.context = StageExecutionContext(
            run_id=uuid.uuid4(),
            checkpoint_id=uuid.uuid4(),
            stage=stage,
            generation=3,
            attempt=1,
            run_version=5,
            execution_id=uuid.uuid4(),
        )
        run = SimpleNamespace(
            id=self.context.run_id, user_id=uuid.uuid4(), repository_id=uuid.uuid4()
        )
        impl = SimpleNamespace(
            id=uuid.uuid4(),
            preparation_id=uuid.uuid4(),
            planning_artifact_id=uuid.uuid4(),
            base_sha="a" * 40,
            discovery_json=discovery(("TEST",)).model_dump(mode="json"),
        )
        self.parent = SimpleNamespace(
            id=uuid.uuid4(),
            stage="VERIFYING",
            result="FAIL",
            workspace_after="b" * 64,
            fingerprint="f" * 64,
            result_json={"commands": [], "failing_kind": "TEST"},
        )
        row = SimpleNamespace(
            id=uuid.uuid4(),
            implementation_attempt_id=impl.id,
            status="RUNNING" if mode == "redelivery" else "PENDING",
            parent_id=self.parent.id,
            repair_number=1,
        )
        self.row = row
        preparation = SimpleNamespace(
            id=impl.preparation_id,
            base_sha=impl.base_sha,
            base_branch="main",
            issue_title="Controlled issue",
            issue_body="Body",
        )
        artifact = {
            "schema_version": 1,
            "run_id": str(run.id),
            "repository_id": str(run.repository_id),
            "checkpoint_id": str(uuid.uuid4()),
            "generation": 1,
            "attempt": 1,
            "base_sha": impl.base_sha,
            "repository_index_digest": "a" * 64,
            "context_digest": "b" * 64,
            "plan": {
                "objective": "Correct value",
                "steps": [
                    {
                        "order": 1,
                        "title": "Fix",
                        "description": "Fix value",
                        "paths": [{"path": "src/value.js", "kind": "EXISTING", "reason": "Target"}],
                    }
                ],
                "verification": [{"command": "npm test", "purpose": "Check"}],
            },
            "proposal": diagnosis_payload()["proposal"],
        }
        # Hash canonical validated shapes, including schema defaults.
        validated = PlanningArtifact.model_validate(artifact | {"artifact_digest": "d" * 64})
        artifact = validated.model_dump(mode="json", exclude={"artifact_digest"})
        digest = canonical_digest(artifact)
        record = SimpleNamespace(
            artifact_json=artifact | {"artifact_digest": digest}, artifact_digest=digest
        )
        impl.proposal_digest = canonical_digest(validated.proposal)
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            entry = tarfile.TarInfo("src/value.js")
            entry.size = 1
            archive.addfile(entry, io.BytesIO(b"x"))
        raw = buffer.getvalue()
        impl.source_archive_digest = (
            "0" * 64 if mode == "source_changed" else hashlib.sha256(raw).hexdigest()
        )
        harness = self

        class Session:
            async def scalar(self, query: Any) -> Any:
                return row

            async def get(self, model: Any, key: Any) -> Any:
                return {
                    AgentRun: run,
                    ImplementationAttempt: impl,
                    IssuePreparation: preparation,
                    PlanningArtifactRecord: record,
                }[model]

            async def scalars(self, query: Any) -> Any:
                return SimpleNamespace(
                    all=lambda: [harness.parent] if stage is AgentRunState.REPAIRING else []
                )

        class DB:
            @asynccontextmanager
            async def session(self) -> AsyncIterator[Session]:
                yield Session()

        class GitHub:
            client = None

            async def authorize_repository_for_user(self, *args: Any) -> Any:
                return SimpleNamespace(repository=None, access_token="controlled-github-boundary")

            async def close(self) -> None:
                pass

        class Client(ScriptedCommands):
            async def create(self, *args: Any) -> None:
                pass

            async def apply_proposal(self, *args: Any) -> None:
                harness.applies += 1
                if mode == "partial" and harness.applies == 2:
                    raise SandboxControlError("CONTROLLED_PARTIAL_APPLICATION")

            async def read_workspace(self, *args: Any) -> dict[str, Any]:
                return {
                    "digest": "c" * 64
                    if harness.applies == 2 or mode == "wrong_parent"
                    else "b" * 64,
                    "files": [{"path": "src/value.js", "blob_sha": "a" * 40, "content": "current"}],
                }

            async def discover(self, *args: Any) -> Any:
                return discovery(("BUILD",)) if mode == "suite_changed" else discovery(("TEST",))

            async def cleanup(self, *args: Any) -> None:
                harness.cleaned = True

            async def close(self) -> None:
                pass

        class Provider:
            async def generate_structured(
                self, request: Any
            ) -> StructuredGenerationResult[RepairDiagnosis]:
                harness.provider_calls += 1
                if mode == "provider_timeout":
                    raise ProviderError(ProviderErrorCode.TIMEOUT)
                if mode == "cancelled":
                    raise asyncio.CancelledError
                payload = diagnosis_payload()
                if mode == "low_confidence":
                    payload["confidence"] = 0.1
                if mode == "nonrepairable":
                    payload.update(repairable=False, proposal=None)
                return StructuredGenerationResult(
                    RepairDiagnosis.model_validate(payload),
                    ProviderTelemetry(
                        provider=ProviderName.OPENAI,
                        model="controlled-test-provider",
                        latency_ms=1,
                        usage=ModelUsage(),
                    ),
                )

            async def close(self) -> None:
                pass

        async def source(*args: Any) -> bytes:
            return raw

        monkeypatch.setattr(module, "VerificationSink", lambda *args, **kwargs: self.sink)
        monkeypatch.setattr(module, "GitHubConnectionService", lambda *args: GitHub())
        monkeypatch.setattr(module, "GitHubRepositorySnapshotSource", lambda *args: None)
        monkeypatch.setattr(
            PreparedRepositoryTarget,
            "from_records",
            lambda *args: SimpleNamespace(base_sha=impl.base_sha),
        )
        monkeypatch.setattr(module, "_build_source_archive", source)
        monkeypatch.setattr(
            module,
            "SandboxControlClient",
            lambda *args: Client([final(1 if mode == "test_failed" else 0)]),
        )
        self.handler = module.VerificationStageHandler(
            Settings.model_validate(
                {"sandbox_control_url": "http://127.0.0.1:9000", "sandbox_control_token": "x" * 32}
            ),
            cast(Database, DB()),
            provider_factory=cast(Any, Provider),
        )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mode,target,detail",
    [
        ("pass", AgentRunState.PREPARING_REVIEW, "VERIFICATION_PASSED"),
        ("test_failed", AgentRunState.REPAIRING, "VERIFICATION_REPAIRABLE"),
        ("suite_changed", AgentRunState.FAILED, "VERIFICATION_SUITE_CHANGED"),
    ],
)
async def test_verification_handler_outcomes(
    monkeypatch: pytest.MonkeyPatch, mode: str, target: AgentRunState, detail: str
) -> None:
    harness = Harness(monkeypatch, stage=AgentRunState.VERIFYING, mode=mode)
    result = await harness.handler.execute(harness.context)
    assert result.next_state is target and result.detail_code == detail
    assert harness.cleaned and harness.provider_calls == 0


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mode,detail,applies",
    [
        ("pass", "REPAIR_APPLIED", 2),
        ("low_confidence", "LOW_REPAIR_CONFIDENCE", 1),
        ("nonrepairable", "NON_REPAIRABLE_FAILURE", 1),
    ],
)
async def test_repair_handler_policy(
    monkeypatch: pytest.MonkeyPatch, mode: str, detail: str, applies: int
) -> None:
    harness = Harness(monkeypatch, stage=AgentRunState.REPAIRING, mode=mode)
    result = await harness.handler.execute(harness.context)
    assert result.detail_code == detail and harness.applies == applies and harness.cleaned
    assert ("repair_artifact" in harness.sink.updates) == (mode == "pass")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "mode,code,retryable",
    [
        ("wrong_parent", "REPAIR_PARENT_INVALID", False),
        ("source_changed", "VERIFICATION_SOURCE_CHANGED", False),
        ("redelivery", "VERIFICATION_RECONCILIATION_REQUIRED", True),
        ("provider_timeout", "PROVIDER_TIMEOUT", True),
        ("cancelled", "VERIFICATION_CANCELLED_OR_STALE", False),
        ("partial", "VERIFICATION_SANDBOX_UNAVAILABLE", True),
    ],
)
async def test_repair_rejects_stale_cancelled_incomplete_and_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    code: str,
    retryable: bool,
) -> None:
    harness = Harness(monkeypatch, stage=AgentRunState.REPAIRING, mode=mode)
    with pytest.raises(StageExecutionFailure) as failure:
        await harness.handler.execute(harness.context)
    assert failure.value.code == code and failure.value.retryable is retryable
    assert harness.cleaned or mode in {"redelivery", "source_changed"}
