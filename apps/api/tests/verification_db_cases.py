"""Controlled state evidence inside the guarded disposable PostgreSQL gate, not OCI evidence."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy import select

from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.implementation.persistence import StaleImplementationWork
from app.implementation.query import ExecutionHistoryService
from app.models import (
    AgentRun,
    ExecutionCommand,
    ExecutionOutputChunk,
    RunEvent,
    VerificationAttempt,
)
from app.orchestration.contracts import (
    OrchestrationJobPayload,
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.orchestration.policy import RetryPolicy
from app.orchestration.state import (
    claim_orchestration_job,
    complete_orchestration_stage,
    fail_orchestration_stage,
)
from app.planner.contracts import canonical_digest
from app.verification.contracts import RepairArtifact, RepairDiagnosis
from app.verification.persistence import CompleteVerification, VerificationSink
from app.verification.state import prepare_verification_job


async def verify_repair_history(database: Database, run_id: uuid.UUID) -> None:
    async def prepare() -> OrchestrationJobPayload:
        async with database.session() as session:
            dispatch = await prepare_verification_job(
                session, run_id, request_id="controlled-verification", event_payload_max_bytes=16384
            )
            await session.commit()
        assert dispatch.created and dispatch.payload is not None
        async with database.session() as session:
            duplicate = await prepare_verification_job(
                session, run_id, request_id="duplicate", event_payload_max_bytes=16384
            )
            await session.commit()
        assert not duplicate.created and duplicate.payload == dispatch.payload
        return dispatch.payload

    async def claim(
        payload: OrchestrationJobPayload,
    ) -> tuple[VerificationSink, VerificationAttempt, StageExecutionContext]:
        async with database.session() as session:
            result = await claim_orchestration_job(
                session, payload, lease_seconds=120, event_payload_max_bytes=16384
            )
            await session.commit()
            row = await session.scalar(
                select(VerificationAttempt).where(
                    VerificationAttempt.checkpoint_id == payload.checkpoint_id
                )
            )
        assert result.applied and result.context is not None and row is not None
        async with database.session() as session:
            duplicate = await claim_orchestration_job(
                session, payload, lease_seconds=120, event_payload_max_bytes=16384
            )
            await session.commit()
        assert not duplicate.applied
        context = result.context
        sink = VerificationSink(
            database,
            run_id=run_id,
            checkpoint_id=payload.checkpoint_id,
            execution_id=context.execution_id,
            run_version=context.run_version,
            event_payload_max_bytes=16384,
            verification_id=row.id,
        )
        await sink.update(
            status="RUNNING", execution_id=context.execution_id, sandbox_session_id=uuid.uuid4()
        )
        return sink, row, context

    async def complete(
        payload: OrchestrationJobPayload,
        context: StageExecutionContext,
        row: VerificationAttempt,
        target: AgentRunState,
        result: str,
        detail: str,
    ) -> None:
        async with database.session() as session:
            await complete_orchestration_stage(
                session,
                payload,
                context.execution_id,
                context.run_version,
                StageExecutionResult(
                    target,
                    detail,
                    CompleteVerification(
                        row.id, result, fingerprint="f" * 64 if result == "FAIL" else None
                    ),
                ),
                event_payload_max_bytes=16384,
            )
            await session.commit()

    discovery = {
        "package_manager": "npm",
        "evidence": ["lockfile:package-lock.json"],
        "commands": [
            {"kind": "TEST", "classification": "SAFE_DEFAULT", "cwd": ".", "argv": ["npm", "test"]}
        ],
    }

    async def command(sink: VerificationSink, *, sequence: int, scope: str, code: int) -> uuid.UUID:
        command_id = await sink.start_command(
            sequence=sequence,
            kind="TEST",
            classification="SAFE_DEFAULT",
            package_manager="npm",
            argv=["npm", "test"],
            cwd=".",
            verification_scope=scope,
        )
        await sink.record_output(
            command_id=command_id,
            command_sequence=sequence,
            chunk_sequence=1,
            stream="stdout",
            content=b"controlled evidence",
        )
        fragments = [b"OPENAI_API_KEY=sk-", b"private-fixture\n", b"ok\n"]
        for number, fragment in enumerate(fragments, 2):
            await sink.record_output(
                command_id=command_id,
                command_sequence=sequence,
                chunk_sequence=number,
                stream="stdout",
                content=fragment,
            )
        # Identical replay is harmless; changed redacted bytes must still fail identity.
        await sink.record_output(
            command_id=command_id,
            command_sequence=sequence,
            chunk_sequence=3,
            stream="stdout",
            content=fragments[1],
        )
        with pytest.raises(StaleImplementationWork):
            await sink.record_output(
                command_id=command_id,
                command_sequence=sequence,
                chunk_sequence=3,
                stream="stdout",
                content=b"changed-fixture\n",
            )
        await sink.complete_command(
            command_id=command_id,
            exit_code=code,
            duration_ms=1,
            stdout_bytes=19 + sum(map(len, fragments)),
            stderr_bytes=0,
            timed_out=False,
            output_truncated=False,
            failure_code=None if code == 0 else "SANDBOX_COMMAND_NONZERO",
        )
        return command_id

    initial = await prepare()
    assert initial.stage is AgentRunState.VERIFYING
    sink, first, context = await claim(initial)
    await sink.update(workspace_before="a" * 64, workspace_after="a" * 64, discovery_json=discovery)
    with pytest.raises(StaleImplementationWork, match="incomplete"):
        await complete(
            initial, context, first, AgentRunState.PREPARING_REVIEW, "PASS", "VERIFICATION_PASSED"
        )
    initial_command = await command(sink, sequence=1, scope="FULL", code=1)
    await sink.update(result_json={"failing_kind": "TEST", "commands": []})
    await complete(
        initial, context, first, AgentRunState.REPAIRING, "FAIL", "VERIFICATION_REPAIRABLE"
    )
    with pytest.raises(StaleImplementationWork):
        await sink.update(workspace_after="b" * 64)
    repair_payload = await prepare()
    assert repair_payload.stage is AgentRunState.REPAIRING
    repair_sink, repair, repair_context = await claim(repair_payload)
    assert repair.parent_id == first.id and repair.repair_number == 1
    # Provider failure creates a new delivery row, not a second code-repair number.
    async with database.session() as session:
        failure = await fail_orchestration_stage(
            session,
            repair_payload,
            repair_context.execution_id,
            repair_context.run_version,
            StageExecutionFailure("PROVIDER_RATE_LIMITED", retryable=True),
            retry_policy=RetryPolicy(3),
            request_id="controlled-provider-retry",
            event_payload_max_bytes=16384,
        )
        await session.commit()
    assert failure.retry_payload is not None
    with pytest.raises(StaleImplementationWork):
        await repair_sink.fence()
    repair_payload = failure.retry_payload
    repair_sink, accepted, repair_context = await claim(repair_payload)
    assert accepted.repair_number == 1 and accepted.parent_id == first.id and accepted.attempt == 2
    diagnosis = RepairDiagnosis.model_validate(
        {
            "summary": "Controlled fix",
            "repairable": True,
            "confidence": 0.9,
            "evidence": ["Controlled failure"],
            "stop_reason": None,
            "proposal": {
                "summary": "Fix",
                "operations": [
                    {
                        "operation": "MODIFY",
                        "path": "src/value.js",
                        "base_blob_sha": "a" * 40,
                        "replacement_content": "export const value = 2;\n",
                        "justification": "Controlled repair",
                    }
                ],
            },
        }
    )
    binding = {
        "schema_version": 1,
        "run_id": str(run_id),
        "implementation_attempt_id": str(accepted.implementation_attempt_id),
        "repair_attempt_id": str(accepted.id),
        "repair_number": 1,
        "base_sha": "a" * 40,
        "parent_digest": "c" * 64,
        "workspace_before": "a" * 64,
        "diagnosis": diagnosis.model_dump(mode="json"),
    }
    artifact = RepairArtifact.model_validate(
        binding | {"artifact_digest": canonical_digest(binding)}
    )
    await repair_sink.update(
        workspace_before="a" * 64,
        workspace_after="b" * 64,
        repair_artifact=artifact.model_dump(mode="json"),
    )
    with pytest.raises(StaleImplementationWork):
        await repair_sink.update(repair_artifact={})
    await complete(
        repair_payload, repair_context, accepted, AgentRunState.VERIFYING, "PASS", "REPAIR_APPLIED"
    )
    final_payload = await prepare()
    final_sink, last, final_context = await claim(final_payload)
    assert last.parent_id == accepted.id and last.repair_number == 1
    await final_sink.update(
        workspace_before="b" * 64, workspace_after="b" * 64, discovery_json=discovery
    )
    await command(final_sink, sequence=1, scope="TARGETED", code=0)
    with pytest.raises(StaleImplementationWork, match="incomplete"):
        await complete(
            final_payload,
            final_context,
            last,
            AgentRunState.PREPARING_REVIEW,
            "PASS",
            "VERIFICATION_PASSED",
        )
    await command(final_sink, sequence=2, scope="FULL", code=0)
    await complete(
        final_payload,
        final_context,
        last,
        AgentRunState.PREPARING_REVIEW,
        "PASS",
        "VERIFICATION_PASSED",
    )
    with pytest.raises(StaleImplementationWork):
        await sink.record_output(
            command_id=initial_command,
            command_sequence=1,
            chunk_sequence=2,
            stream="stdout",
            content=b"stale",
        )
    async with database.session() as session:
        history = list(
            (
                await session.scalars(
                    select(VerificationAttempt)
                    .where(VerificationAttempt.run_id == run_id)
                    .order_by(VerificationAttempt.generation, VerificationAttempt.attempt)
                )
            ).all()
        )
        run = await session.get(AgentRun, run_id)
        events = list(
            (
                await session.scalars(select(RunEvent.event_name).where(RunEvent.run_id == run_id))
            ).all()
        )
        linked = list(
            (
                await session.scalars(
                    select(ExecutionCommand).where(
                        ExecutionCommand.verification_attempt_id.in_([first.id, last.id])
                    )
                )
            ).all()
        )
        next_work = await prepare_verification_job(
            session, run_id, request_id="no-phase-seven", event_payload_max_bytes=16384
        )
    assert [item.status for item in history] == ["COMPLETED", "FAILED", "COMPLETED", "COMPLETED"]
    assert [item.repair_number for item in history] == [0, 1, 1, 1]
    assert history[2].repair_artifact == artifact.model_dump(mode="json")
    assert run is not None and run.state == AgentRunState.PREPARING_REVIEW
    assert next_work.payload is None and len(linked) == 3
    assert {"verification.failed", "repair.applied", "verification.passed"}.issubset(events)

    owner_id, repository_id = run.user_id, run.repository_id

    class AuthorizedGitHub:
        user_id = owner_id

        async def require_session(self, token: str | None) -> Any:
            if token != "controlled-session":
                raise APIError(status_code=401, code="SESSION_EXPIRED", message="Session required.")
            return SimpleNamespace(user_id=self.user_id)

        async def authorize_repository(self, token: str | None, selected: uuid.UUID) -> None:
            assert selected == repository_id

    github = AuthorizedGitHub()
    query = ExecutionHistoryService(database, cast(Any, github))
    history_view = await query.get("controlled-session", run_id)
    assert history_view == await query.get("controlled-session", run_id)
    assert history_view.state == "PREPARING_REVIEW" and history_view.full_suite_passed
    assert [item.id for item in history_view.attempts][-4:] == [item.id for item in history]
    assert [item.scope for item in history_view.attempts[-1].commands] == ["TARGETED", "FULL"]
    assert history_view.attempts[-1].parent_id == accepted.id
    assert "private-fixture" not in history_view.model_dump_json()
    assert history_view.attempts[-1].commands[-1].stdout.endswith("ok\n")
    with pytest.raises(APIError) as missing:
        await query.get(None, run_id)
    assert missing.value.status_code == 401
    github.user_id = uuid.uuid4()
    with pytest.raises(APIError) as other:
        await query.get("controlled-session", run_id)
    assert other.value.status_code == 404
    async with database.session() as session:
        chunks = list(
            (
                await session.scalars(
                    select(ExecutionOutputChunk).where(
                        ExecutionOutputChunk.command_id == initial_command
                    )
                )
            ).all()
        )
        projected = list(
            (await session.scalars(select(RunEvent).where(RunEvent.run_id == run_id))).all()
        )
    assert all("private-fixture" not in item.content for item in chunks)
    assert all("private-fixture" not in str(item.payload) for item in projected)
