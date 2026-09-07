import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.events import _events_after, _sse
from app.core.config import Settings
from app.domain.run_lifecycle import AgentRunState
from app.implementation.query import (
    ExecutionHistoryService,
    ExecutionWorkspace,
    command_view,
    suite_passed,
)
from app.implementation.redaction import safe_output, safe_text
from app.main import create_app
from app.models import ExecutionCommand, ExecutionOutputChunk, RunEvent, VerificationAttempt


def command(**values: Any) -> ExecutionCommand:
    return ExecutionCommand(
        **{
            "id": uuid.uuid4(),
            "sequence": 1,
            "kind": "TEST",
            "argv_json": ["npm", "test"],
            "cwd": ".",
            "classification": "SAFE_DEFAULT",
            "verification_scope": "FULL",
            "status": "COMPLETED",
            "exit_code": 0,
            "duration_ms": 24,
            "stdout_bytes": 3,
            "stderr_bytes": 0,
            "timed_out": False,
            "output_truncated": False,
            "started_at": datetime.now(UTC),
            "completed_at": datetime.now(UTC),
            "failure_code": None,
            **values,
        }
    )


@pytest.mark.parametrize(
    "secret",
    [
        "OPENAI_API_KEY=sk-test-credential",
        "ghp_fakecredentiallongenough",
        "github_pat_fakevalue",
        "postgresql+asyncpg://user:password@db/x",
        "redis://user:password@host/1",
        "APP_SESSION_SECRET=private-value",
        "GITHUB_TOKEN_ENCRYPTION_KEY=private-value",
        "SANDBOX_CONTROL_TOKEN=private-value",
        "Authorization: Bearer private-value",
        "ARBITRARY_ENV=private-value",
        '"PRIVATE_ENV": "private-value"',
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef0123456789+/",
    ],
)
def test_output_secrets_and_every_split_are_withheld(secret: str) -> None:
    assert safe_text(secret) == "[REDACTED sensitive line]"
    for offset in range(1, len(secret)):
        left = safe_output(secret[:offset])
        right = safe_output(secret[offset:] + "\n", continuation=True)
        assert secret not in left + right
        assert "[REDACTED" in left and "[REDACTED" in right
        assert secret[offset:] not in right.replace("[REDACTED continued line]", "")


def test_complete_safe_lines_survive_and_control_markup_is_inert() -> None:
    assert safe_output("\x1b[31mtest failed\x1b[0m\n") == "test failed\n"
    assert safe_output("unfinished") == "[REDACTED partial line]"
    assert (
        safe_output("tail\nnext line\n", continuation=True)
        == "[REDACTED continued line]\nnext line\n"
    )


@pytest.mark.parametrize(
    "values,result",
    [
        ({}, "PASS"),
        ({"status": "RUNNING", "exit_code": None}, "RUNNING"),
        ({"exit_code": 1, "failure_code": "SANDBOX_COMMAND_NONZERO"}, "FAIL"),
        ({"timed_out": True}, "BLOCKED"),
        ({"output_truncated": True}, "BLOCKED"),
        ({"exit_code": None, "failure_code": "SANDBOX_COMMAND_POLICY_DENIED"}, "BLOCKED"),
        ({"exit_code": 127}, "BLOCKED"),
    ],
)
def test_command_projection_outcomes_and_metadata(values: dict[str, Any], result: str) -> None:
    row = command(**values)
    view = command_view(row, [ExecutionOutputChunk(content="ok\n", stream="stdout", byte_count=3)])
    assert view.result == result and view.stdout == "ok\n" and view.stderr == ""
    assert view.timed_out == row.timed_out and view.output_truncated == row.output_truncated
    assert view.started_at == row.started_at and view.duration_ms == 24


def test_projection_redacts_legacy_chunks_and_marks_bounded_excerpt() -> None:
    row = command(stdout_bytes=10000, stderr_bytes=2)
    view = command_view(
        row,
        [
            ExecutionOutputChunk(content="OPENAI_API_", stream="stdout", byte_count=11),
            ExecutionOutputChunk(content="KEY=sk-fixture\n", stream="stdout", byte_count=15),
            ExecutionOutputChunk(content="!\n", stream="stderr", byte_count=2),
        ],
    )
    assert "sk-fixture" not in view.model_dump_json()
    assert view.stderr == "!\n" and view.excerpt_truncated
    with pytest.raises(ValidationError):
        command_view(command(argv_json=["sh", "-c", "evil"]), [])


def test_targeted_only_or_failed_full_suite_never_claims_pass() -> None:
    row = VerificationAttempt(
        stage="VERIFYING",
        status="COMPLETED",
        result="PASS",
        discovery_json={
            "package_manager": "npm",
            "evidence": ["package-lock.json"],
            "commands": [
                {"kind": "TEST", "argv": ["npm", "test"], "classification": "SAFE_DEFAULT"},
            ],
        },
    )
    assert not suite_passed(row, [command_view(command(verification_scope="TARGETED"), [])])
    assert not suite_passed(row, [command_view(command(exit_code=1), [])])
    assert suite_passed(row, [command_view(command(), [])])


def test_historical_sse_output_is_redacted_without_changing_identity() -> None:
    row = RunEvent(
        id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        sequence=2,
        occurred_at=datetime.now(UTC),
        event_name="execution.output",
        stage="VERIFYING",
        payload={"content": "OPENAI_API_KEY=sk-test\n"},
    )
    encoded = _sse(row)
    assert "sk-test" not in encoded and "REDACTED" in encoded and '"sequence":2' in encoded
    assert (
        row.payload["content"] == "OPENAI_API_KEY=sk-test\n"
    )  # read projection never mutates history


def test_execution_route_uses_session_and_no_store(monkeypatch: pytest.MonkeyPatch) -> None:
    run_id = uuid.uuid4()

    async def get(self: object, token: str | None, selected: uuid.UUID) -> ExecutionWorkspace:
        assert token == "test-session" and selected == run_id
        return ExecutionWorkspace(
            run_id=run_id,
            repository_id=uuid.uuid4(),
            state=AgentRunState.VERIFYING,
            run_version=4,
            event_sequence=8,
            cancel_requested=False,
            failure_code=None,
            attempts=[],
            history_truncated=False,
            full_suite_passed=False,
        )

    monkeypatch.setattr(ExecutionHistoryService, "get", get)
    app = create_app(settings=Settings(), github_service=cast(Any, object()))
    client = TestClient(app)
    client.cookies.set("issue_to_pr_session", "test-session")
    response = client.get(f"/api/v1/runs/{run_id}/execution-workspace")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["attempts"] == []
    assert client.post(f"/api/v1/runs/{run_id}/execution-workspace").status_code == 405


@pytest.mark.anyio
async def test_sse_replay_query_has_a_hard_batch_bound() -> None:
    class Rows:
        def all(self) -> list[Any]:
            return []

    class Session:
        async def scalars(self, query: Any) -> Rows:
            compiled = query.compile()
            assert 200 in compiled.params.values()
            assert "LIMIT" in str(compiled) and "ORDER BY run_events.sequence" in str(compiled)
            return Rows()

    class DB:
        @asynccontextmanager
        async def session(self) -> AsyncIterator[Session]:
            yield Session()

    assert await _events_after(cast(Any, DB()), uuid.uuid4(), 100) == []
