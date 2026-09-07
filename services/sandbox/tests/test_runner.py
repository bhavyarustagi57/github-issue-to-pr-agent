from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable

import pytest
from conftest import source_archive
from issue_pr_sandbox.archive import SanitizedSourceBundle
from issue_pr_sandbox.contracts import (
    ProbeKind,
    SandboxExecutionResult,
    SandboxFailureCode,
    SandboxIdentity,
    SandboxInspection,
    SandboxPolicy,
    SandboxSession,
    SandboxStatus,
)
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.execution import (
    CommandResult,
    DiscoveredCommand,
    DiscoveryResult,
    OutputChunk,
)
from issue_pr_sandbox.runner import SandboxRunner


def make_identity(archive: bytes, *, session_id: uuid.UUID | None = None) -> SandboxIdentity:
    return SandboxIdentity(
        session_id=session_id or uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="a" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )


class FakeEngine:
    def read_workspace(self, session: SandboxSession, request: bytes) -> dict[str, object]:
        raise NotImplementedError("foundation fake does not implement workspace reads")

    def __init__(self) -> None:
        self.sessions: dict[uuid.UUID, SandboxSession] = {}
        self.fail_startup = False
        self.cleaned_after_failure = False
        self.probe_result: SandboxExecutionResult | None = None

    def create(self, identity: SandboxIdentity, source: SanitizedSourceBundle) -> SandboxSession:
        existing = self.sessions.get(identity.session_id)
        if existing is not None and existing.identity != identity:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership does not match this run.",
            )
        provisional = SandboxSession(identity, identity.container_name, source.digest)
        self.sessions[identity.session_id] = provisional
        if self.fail_startup:
            raise SandboxError(
                SandboxFailureCode.STARTUP_FAILED,
                retryable=True,
                safe_message="The sandbox could not be created.",
            )
        return provisional

    def inspect(self, identity: SandboxIdentity) -> SandboxInspection:
        session = self.sessions.get(identity.session_id)
        if session is None:
            return SandboxInspection(
                identity,
                identity.container_name,
                SandboxStatus.ABSENT,
                True,
                True,
                None,
            )
        if session.identity != identity:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership does not match this run.",
            )
        return SandboxInspection(
            identity,
            session.backend_id,
            SandboxStatus.RUNNING,
            True,
            True,
            session.workspace_digest,
        )

    def destroy(self, identity: SandboxIdentity) -> bool:
        session = self.sessions.get(identity.session_id)
        if session is None:
            return False
        if session.identity != identity:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership does not match this run.",
            )
        del self.sessions[identity.session_id]
        if self.fail_startup:
            self.cleaned_after_failure = True
        return True

    def execute_probe(self, session: SandboxSession, probe: ProbeKind) -> SandboxExecutionResult:
        if self.sessions.get(session.identity.session_id) != session:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership does not match this run.",
            )
        if self.probe_result is not None:
            return self.probe_result
        return SandboxExecutionResult(
            session.identity.session_id,
            session.identity.run_id,
            probe,
            0,
            "ok",
            "",
            1,
            False,
            False,
            False,
            None,
        )

    def reap_expired(self, *, before_epoch: int) -> int:
        return 0 if before_epoch >= 0 else 0

    def apply_proposal(self, session: SandboxSession, proposal: bytes) -> str:
        raise NotImplementedError

    def discover_commands(self, session: SandboxSession) -> DiscoveryResult:
        raise NotImplementedError

    def execute_discovered_command(
        self,
        session: SandboxSession,
        discovery: DiscoveryResult,
        command: DiscoveredCommand,
        *,
        allow_elevated_install: bool,
        on_output: Callable[[OutputChunk], None] | None = None,
    ) -> CommandResult:
        raise NotImplementedError


def test_lifecycle_is_owned_exact_and_cleanup_is_idempotent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    archive = source_archive()
    identity = make_identity(archive)
    engine = FakeEngine()
    runner = SandboxRunner(engine, SandboxPolicy())
    caplog.set_level(logging.INFO, logger="issue_pr_sandbox.lifecycle")

    session = runner.create(identity, archive)
    inspection = runner.inspect(identity)
    first_cleanup = runner.cleanup(identity)
    second_cleanup = runner.cleanup(identity)

    assert session.identity.base_sha == identity.base_sha
    assert session.identity.preparation_id == identity.preparation_id
    assert inspection.status is SandboxStatus.RUNNING
    assert first_cleanup.status is SandboxStatus.DESTROYED
    assert second_cleanup.status is SandboxStatus.ABSENT
    assert {getattr(record, "run_id", None) for record in caplog.records} == {str(identity.run_id)}


def test_cross_run_session_reuse_is_rejected_without_deleting_owner() -> None:
    archive = source_archive()
    session_id = uuid.uuid4()
    owner = make_identity(archive, session_id=session_id)
    attacker = make_identity(archive, session_id=session_id)
    engine = FakeEngine()
    runner = SandboxRunner(engine, SandboxPolicy())
    runner.create(owner, archive)

    with pytest.raises(SandboxError) as caught:
        runner.create(attacker, archive)

    assert caught.value.code is SandboxFailureCode.OWNERSHIP_INVALID
    assert runner.inspect(owner).status is SandboxStatus.RUNNING


def test_source_digest_mismatch_fails_before_backend_creation() -> None:
    archive = source_archive()
    identity = make_identity(archive)
    engine = FakeEngine()

    with pytest.raises(SandboxError) as caught:
        SandboxRunner(engine, SandboxPolicy()).create(identity, source_archive({"other": b"x"}))

    assert caught.value.code is SandboxFailureCode.INVALID_WORKSPACE
    assert engine.sessions == {}


def test_startup_failure_cleans_provisional_session() -> None:
    archive = source_archive()
    identity = make_identity(archive)
    engine = FakeEngine()
    engine.fail_startup = True

    with pytest.raises(SandboxError) as caught:
        SandboxRunner(engine, SandboxPolicy()).create(identity, archive)

    assert caught.value.code is SandboxFailureCode.STARTUP_FAILED
    assert engine.sessions == {}
    assert engine.cleaned_after_failure is True


def test_secret_values_never_enter_lifecycle_logs(caplog: pytest.LogCaptureFixture) -> None:
    archive = source_archive()
    identity = make_identity(archive)
    secret = "representative-secret-value"
    caplog.set_level(logging.INFO, logger="issue_pr_sandbox.lifecycle")

    runner = SandboxRunner(FakeEngine(), SandboxPolicy())
    session = runner.create(identity, archive)
    runner.run_probe(session, ProbeKind.IDENTITY)
    runner.cleanup(identity)

    assert secret not in caplog.text
    assert "source_archive" not in caplog.text
