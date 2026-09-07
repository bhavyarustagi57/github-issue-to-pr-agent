"""Bounded read-only reconstruction over canonical execution tables (no new state store)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.errors import APIError
from app.db.session import Database
from app.domain.run_lifecycle import AgentRunState
from app.github.service import GitHubConnectionService
from app.implementation.contracts import DiscoveredCommand, DiscoveryResult, SandboxCommandFinal
from app.implementation.redaction import safe_output, safe_text
from app.models import (
    AgentRun,
    ExecutionCommand,
    ExecutionOutputChunk,
    ImplementationAttempt,
    OrchestrationCheckpoint,
    VerificationAttempt,
)
from app.verification.contracts import full_suite, normalize_result

MAX_ATTEMPTS = 40
MAX_OUTPUT_CHARACTERS = 65536


class View(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CommandView(View):
    id: uuid.UUID
    sequence: int
    kind: str
    argv: list[str]
    cwd: Literal["."] = "."
    classification: str
    scope: str
    status: str
    result: str
    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None
    exit_code: int | None
    timed_out: bool
    output_truncated: bool
    failure_code: str | None
    stdout_bytes: int
    stderr_bytes: int
    stdout: str = Field(max_length=8192)
    stderr: str = Field(max_length=8192)
    excerpt_truncated: bool


class AttemptView(View):
    id: uuid.UUID
    implementation_attempt_id: uuid.UUID
    parent_id: uuid.UUID | None
    generation: int
    delivery: int
    repair_number: int
    stage: str
    status: str
    result: str | None
    started_at: datetime | None
    completed_at: datetime | None
    stop_code: str | None
    target_status: str | None
    full_suite_passed: bool
    diagnosis_summary: str | None
    confidence: float | None = Field(ge=0, le=1)
    repairable: bool | None
    affected_files: list[str] = Field(max_length=12)
    commands: list[CommandView] = Field(max_length=5)


class ExecutionWorkspace(View):
    run_id: uuid.UUID
    repository_id: uuid.UUID
    state: AgentRunState
    run_version: int
    event_sequence: int
    cancel_requested: bool
    failure_code: str | None
    attempts: list[AttemptView] = Field(max_length=MAX_ATTEMPTS)
    history_truncated: bool
    full_suite_passed: bool


def command_view(row: ExecutionCommand, chunks: list[ExecutionOutputChunk]) -> CommandView:
    # Revalidate the fixed command contract before exposing any stored argv/cwd.
    command = DiscoveredCommand.model_validate(
        {
            "kind": row.kind,
            "argv": row.argv_json,
            "cwd": row.cwd,
            "classification": row.classification,
        }
    )
    final = SandboxCommandFinal(
        type="final",
        exit_code=row.exit_code,
        duration_ms=row.duration_ms or 0,
        stdout_bytes=row.stdout_bytes,
        stderr_bytes=row.stderr_bytes,
        timed_out=row.timed_out,
        output_truncated=row.output_truncated,
        failure_code=row.failure_code,
    )
    output = {}
    for stream in ("stdout", "stderr"):
        text = "".join(item.content for item in chunks if item.stream == stream)
        # Legacy rows receive redaction again before leaving the backend.
        output[stream] = safe_output(text)[:8192]
    return CommandView(
        id=row.id,
        sequence=row.sequence,
        kind=command.kind.value,
        argv=list(command.argv),
        classification=command.classification.value,
        scope=row.verification_scope,
        status=row.status,
        result=normalize_result(final, kind=row.kind).value
        if row.status == "COMPLETED"
        else row.status,
        started_at=row.started_at,
        completed_at=row.completed_at,
        duration_ms=row.duration_ms,
        exit_code=row.exit_code,
        timed_out=row.timed_out,
        output_truncated=row.output_truncated,
        failure_code=None if row.failure_code is None else safe_text(row.failure_code, 100),
        stdout_bytes=row.stdout_bytes,
        stderr_bytes=row.stderr_bytes,
        stdout=output["stdout"],
        stderr=output["stderr"],
        excerpt_truncated=(
            sum(item.byte_count for item in chunks) < row.stdout_bytes + row.stderr_bytes
            or any(
                sum(len(item.content) for item in chunks if item.stream == stream) > 4096
                for stream in ("stdout", "stderr")
            )
        ),
    )


def suite_passed(row: VerificationAttempt, commands: list[CommandView]) -> bool:
    if row.stage != "VERIFYING" or row.status != "COMPLETED" or row.result != "PASS":
        return False
    required = full_suite(DiscoveryResult.model_validate(row.discovery_json))
    actual = [item for item in commands if item.scope == "FULL"]
    return (
        bool(required)
        and len(actual) == len(required)
        and all(item.result == "PASS" for item in commands)
        and all(
            item.kind == expected.kind.value and item.argv == list(expected.argv)
            for item, expected in zip(actual, required, strict=True)
        )
    )


class ExecutionHistoryService:
    def __init__(self, database: Database, github: GitHubConnectionService) -> None:
        self.database, self.github = database, github

    async def get(self, token: str | None, run_id: uuid.UUID) -> ExecutionWorkspace:
        identity = await self.github.require_session(token)
        async with self.database.session() as session:
            run = await session.scalar(
                select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
            )
        if run is None:
            raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
        await self.github.authorize_repository(token, run.repository_id)
        async with self.database.session() as session:
            # Every execution writer locks this aggregate first. A short shared lock makes
            # this bounded multi-table read coherent without holding it during GitHub I/O.
            run = await session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == identity.user_id)
                .with_for_update(read=True)
            )
            if run is None:
                raise APIError(status_code=404, code="RUN_NOT_FOUND", message="Run not found.")
            implementations = list(
                (
                    await session.scalars(
                        select(ImplementationAttempt)
                        .where(ImplementationAttempt.run_id == run_id)
                        .order_by(
                            ImplementationAttempt.generation.desc(),
                            ImplementationAttempt.attempt.desc(),
                        )
                        .limit(MAX_ATTEMPTS + 1)
                    )
                ).all()
            )
            verifications = list(
                (
                    await session.scalars(
                        select(VerificationAttempt)
                        .where(VerificationAttempt.run_id == run_id)
                        .order_by(
                            VerificationAttempt.generation.desc(),
                            VerificationAttempt.attempt.desc(),
                        )
                        .limit(MAX_ATTEMPTS + 1)
                    )
                ).all()
            )
            rows: list[ImplementationAttempt | VerificationAttempt] = sorted(
                [*implementations, *verifications], key=lambda item: (item.generation, item.attempt)
            )
            truncated = len(rows) > MAX_ATTEMPTS
            rows = rows[-MAX_ATTEMPTS:]
            attempts = []
            budget = MAX_OUTPUT_CHARACTERS
            for row in rows:
                checkpoint = await session.get(OrchestrationCheckpoint, row.checkpoint_id)
                command_rows = list(
                    (
                        await session.scalars(
                            select(ExecutionCommand)
                            .where(
                                ExecutionCommand.verification_attempt_id == row.id
                                if isinstance(row, VerificationAttempt)
                                else (ExecutionCommand.implementation_attempt_id == row.id)
                                & ExecutionCommand.verification_attempt_id.is_(None)
                            )
                            .order_by(ExecutionCommand.sequence)
                            .limit(5)
                        )
                    ).all()
                )
                commands = []
                for command in command_rows:
                    chunks = (
                        []
                        if budget <= 0
                        else list(
                            (
                                await session.scalars(
                                    select(ExecutionOutputChunk)
                                    .where(ExecutionOutputChunk.command_id == command.id)
                                    .order_by(ExecutionOutputChunk.sequence)
                                    .limit(min(4, budget // 4096))
                                )
                            ).all()
                        )
                    )
                    view = command_view(command, chunks)
                    if isinstance(row, VerificationAttempt):
                        evidence = (row.result_json or {}).get("commands", [])
                        recorded = next(
                            (
                                item
                                for item in evidence
                                if item.get("command_id") == str(command.id)
                            ),
                            None,
                        )
                        if recorded and recorded.get("result") in {"PASS", "FAIL", "BLOCKED"}:
                            view.result = recorded["result"]
                    budget -= len(view.stdout) + len(view.stderr)
                    commands.append(view)
                diagnosis = (
                    ((row.result_json or {}).get("diagnosis") or {})
                    if isinstance(row, VerificationAttempt)
                    else {}
                )
                proposal = diagnosis.get("proposal") or {}
                stop = row.stop_code if isinstance(row, VerificationAttempt) else row.error_code
                attempts.append(
                    AttemptView(
                        id=row.id,
                        implementation_attempt_id=row.implementation_attempt_id
                        if isinstance(row, VerificationAttempt)
                        else row.id,
                        parent_id=row.parent_id if isinstance(row, VerificationAttempt) else None,
                        generation=row.generation,
                        delivery=row.attempt,
                        repair_number=row.repair_number
                        if isinstance(row, VerificationAttempt)
                        else 0,
                        stage=row.stage if isinstance(row, VerificationAttempt) else "IMPLEMENTING",
                        status=row.status,
                        result=row.result if isinstance(row, VerificationAttempt) else None,
                        started_at=None if checkpoint is None else checkpoint.started_at,
                        completed_at=row.completed_at,
                        stop_code=safe_text(stop, 100) if stop else None,
                        target_status=row.target_status
                        if isinstance(row, VerificationAttempt)
                        else None,
                        full_suite_passed=suite_passed(row, commands)
                        if isinstance(row, VerificationAttempt)
                        else False,
                        diagnosis_summary=safe_text(str(diagnosis["summary"]), 2048)
                        if diagnosis
                        else None,
                        confidence=diagnosis.get("confidence"),
                        repairable=diagnosis.get("repairable"),
                        affected_files=[
                            safe_text(str(op["path"]), 1024)
                            for op in proposal.get("operations", [])[:12]
                        ],
                        commands=commands,
                    )
                )
            latest = next((item for item in reversed(attempts) if item.stage == "VERIFYING"), None)
            return ExecutionWorkspace(
                run_id=run.id,
                repository_id=run.repository_id,
                state=AgentRunState(run.state),
                run_version=run.version,
                event_sequence=run.event_sequence,
                cancel_requested=run.cancel_requested_at is not None,
                failure_code=safe_text(run.failure_category, 100) if run.failure_category else None,
                attempts=attempts,
                history_truncated=truncated,
                full_suite_passed=bool(
                    latest
                    and latest.full_suite_passed
                    and run.state
                    in {
                        "PREPARING_REVIEW",
                        "WAITING_APPROVAL",
                        "REJECTED",
                        "PR_CREATING",
                        "COMPLETED",
                        "BLOCKED_STALE_BASE",
                    }
                ),
            )
