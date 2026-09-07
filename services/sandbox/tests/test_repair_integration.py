"""Real OCI execution plus explicitly scripted TEST PROVIDER evidence; no paid OpenAI calls."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import source_archive
from issue_pr_sandbox.contracts import SandboxIdentity, SandboxStatus
from issue_pr_sandbox.docker_engine import DockerCliEngine
from issue_pr_sandbox.execution import (
    CommandClassification,
    CommandKind,
    DiscoveredCommand,
    OutputChunk,
)
from issue_pr_sandbox.runner import SandboxRunner
from issue_pr_sandbox.settings import SandboxSettings

from app.implementation.contracts import (
    DiscoveryResult,
    SandboxCommandFinal,
    SandboxExecutionIdentity,
    SandboxOutputChunk,
)
from app.implementation.sandbox_client import SandboxControlClient
from app.model_provider.contracts import (
    ModelUsage,
    ProviderName,
    ProviderTelemetry,
    StructuredGenerationResult,
)
from app.model_provider.provider import ModelProvider
from app.planner.contracts import CodeChangeProposal
from app.verification.contracts import (
    RepairDiagnosis,
    VerificationOutcome,
    WorkspaceView,
    stop_reason,
    validate_current_proposal,
)
from app.verification.handler import proposal_envelope
from app.verification.persistence import VerificationSink
from app.verification.service import diagnose, verify_suite

pytestmark = pytest.mark.sandbox_integration


class EvidenceSink:
    """Controlled in-memory capture only; PostgreSQL durability has a separate guarded gate."""

    def __init__(self) -> None:
        self.commands: list[dict[str, Any]] = []
        self.chunks: list[bytes] = []

    async def fence(self) -> None:
        pass

    async def update(self, **values: Any) -> None:
        pass

    async def start_command(self, **values: Any) -> uuid.UUID:
        self.commands.append(values)
        return uuid.uuid4()

    async def record_output(self, **values: Any) -> None:
        self.chunks.append(values["content"])

    async def complete_command(self, **values: Any) -> None:
        self.commands[-1]["final"] = values


async def scenario(*, repairable: bool) -> None:
    settings = SandboxSettings.from_env()
    fixture = Path(__file__).parents[3] / "tests" / "fixtures" / "repos" / "repair-node-npm"
    files = {
        path.relative_to(fixture).as_posix(): path.read_bytes()
        for path in fixture.rglob("*")
        if path.is_file()
    }
    archive = source_archive(files)
    identity = SandboxExecutionIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_sha="a" * 40,
        base_branch="main",
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    runner = SandboxRunner(DockerCliEngine(settings), settings.policy)
    bound = SandboxIdentity(**identity.model_dump())
    session = await asyncio.to_thread(runner.create, bound, archive)

    class Bridge:
        decode_chunk = staticmethod(SandboxControlClient.decode_chunk)

        async def execute(
            self, requested_identity: Any, command: Any, *, allow_elevated_install: bool
        ) -> AsyncIterator[SandboxOutputChunk | SandboxCommandFinal]:
            assert requested_identity == identity
            discovered = await asyncio.to_thread(runner.discover_commands, session)
            exact = DiscoveredCommand(
                CommandKind(command.kind.value),
                tuple(command.argv),
                command.cwd,
                CommandClassification(command.classification.value),
            )
            queue: asyncio.Queue[OutputChunk | None] = asyncio.Queue(maxsize=4097)
            loop = asyncio.get_running_loop()

            def output(chunk: OutputChunk) -> None:
                loop.call_soon_threadsafe(queue.put_nowait, chunk)

            task = asyncio.create_task(
                asyncio.to_thread(
                    runner.execute_command,
                    session,
                    discovered,
                    exact,
                    allow_elevated_install=allow_elevated_install,
                    on_output=output,
                )
            )
            task.add_done_callback(lambda _: queue.put_nowait(None))
            while True:
                chunk = await queue.get()
                if chunk is None:
                    break
                yield SandboxOutputChunk(
                    type="output",
                    sequence=chunk.sequence,
                    stream=chunk.stream,
                    content_base64=base64.b64encode(chunk.content).decode(),
                )
            result = await task
            yield SandboxCommandFinal(
                type="final",
                exit_code=result.exit_code,
                duration_ms=result.duration_ms,
                timed_out=result.timed_out,
                output_truncated=result.output_truncated,
                stdout_bytes=result.stdout_bytes,
                stderr_bytes=result.stderr_bytes,
                failure_code=None if result.failure_code is None else result.failure_code.value,
            )

    async def view() -> WorkspaceView:
        payload = json.dumps({"manifest": sorted(files), "selected": ["src/value.js"]}).encode()
        return WorkspaceView.model_validate(
            await asyncio.to_thread(runner.read_workspace, session, payload)
        )

    def patch(current: WorkspaceView, value: int) -> CodeChangeProposal:
        return CodeChangeProposal.model_validate(
            {
                "summary": "Controlled value change",
                "operations": [
                    {
                        "operation": "MODIFY",
                        "path": "src/value.js",
                        "base_blob_sha": current.files[0].blob_sha,
                        "replacement_content": f"export const value = {value};\n",
                        "justification": "Controlled repair scenario",
                    }
                ],
            }
        )

    async def apply(proposal: CodeChangeProposal) -> None:
        await asyncio.to_thread(
            runner.apply_proposal,
            session,
            json.dumps(proposal_envelope(identity, proposal)).encode(),
        )

    calls = 0

    class TestProvider:
        async def generate_structured(
            self, request: Any
        ) -> StructuredGenerationResult[RepairDiagnosis]:
            nonlocal calls
            calls += 1
            current = await view()
            diagnosis = RepairDiagnosis(
                summary="Correct the asserted value",
                repairable=True,
                confidence=0.95,
                evidence=("Real node:test assertion failure",),
                stop_reason=None,
                proposal=patch(current, 2 if repairable else calls + 2),
            )
            return StructuredGenerationResult(
                diagnosis,
                ProviderTelemetry(
                    provider=ProviderName.OPENAI,
                    model="scripted-test-provider-not-live-openai",
                    latency_ms=0,
                    usage=ModelUsage(),
                ),
            )

    try:
        original = await view()
        await apply(patch(original, 1))  # A real deliberately incorrect accepted implementation.
        prior = None
        fingerprints: list[str] = []
        history: list[dict[str, Any]] = []
        for cycle in range(4):
            native = await asyncio.to_thread(runner.discover_commands, session)
            discovery = DiscoveryResult.model_validate(
                {
                    "package_manager": native.package_manager.value,
                    "evidence": native.package_manager_evidence,
                    "commands": [
                        {
                            "kind": command.kind.value,
                            "argv": command.argv,
                            "cwd": command.cwd,
                            "classification": command.classification.value,
                        }
                        for command in native.commands
                    ],
                }
            )
            sink = EvidenceSink()
            result = await verify_suite(
                cast(SandboxControlClient, Bridge()),
                identity,
                discovery,
                cast(VerificationSink, sink),
                allow_install=True,
                prior_kind=prior,
            )
            history.append(result.evidence)
            if cycle == 0:
                assert result.outcome is VerificationOutcome.FAIL
            if result.outcome is VerificationOutcome.PASS:
                assert repairable and calls == 1
                assert [
                    item["kind"] for item in sink.commands if item["verification_scope"] == "FULL"
                ] == ["BUILD", "LINT", "TEST"]
                break
            assert result.outcome is VerificationOutcome.FAIL and result.fingerprint is not None
            reason = stop_reason(
                repairs=calls,
                maximum=3,
                fingerprint=result.fingerprint,
                previous=tuple(fingerprints),
            )
            if reason is not None:
                assert not repairable and reason == "MAX_REPAIR_ATTEMPTS_REACHED" and calls == 3
                break
            fingerprints.append(result.fingerprint)
            current = await view()
            diagnosis, _ = await diagnose(
                cast(ModelProvider, TestProvider()),
                issue="Value must equal two",
                plan="Correct value",
                workspace=current,
                failure=result.evidence,
                repair_number=calls + 1,
                prior_summary=None,
            )
            validate_current_proposal(diagnosis, current)
            assert diagnosis.proposal is not None
            await apply(diagnosis.proposal)
            assert (await view()).digest != current.digest
            prior = result.evidence["failing_kind"]
        assert len(history) == (2 if repairable else 4)
    finally:
        await asyncio.to_thread(runner.cleanup, bound)
        assert (await asyncio.to_thread(runner.inspect, bound)).status is SandboxStatus.ABSENT


@pytest.mark.parametrize("repairable", [True, False], ids=["fail-repair-pass", "bounded-unfixable"])
def test_real_bounded_repair_scenarios(repairable: bool) -> None:
    if os.environ.get("ALLOW_SANDBOX_INTEGRATION_TESTS") != "1":
        pytest.skip("requires explicitly configured disposable runtime")
    asyncio.run(scenario(repairable=repairable))
