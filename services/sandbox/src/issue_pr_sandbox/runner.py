from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from typing import Protocol

from issue_pr_sandbox.archive import SanitizedSourceBundle, sanitize_source_archive
from issue_pr_sandbox.contracts import (
    ProbeKind,
    SandboxExecutionResult,
    SandboxFailureCode,
    SandboxIdentity,
    SandboxInspection,
    SandboxLifecycleResult,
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


class SandboxEngine(Protocol):
    def create(
        self,
        identity: SandboxIdentity,
        source: SanitizedSourceBundle,
    ) -> SandboxSession: ...

    def inspect(self, identity: SandboxIdentity) -> SandboxInspection: ...

    def destroy(self, identity: SandboxIdentity) -> bool: ...

    def execute_probe(
        self,
        session: SandboxSession,
        probe: ProbeKind,
    ) -> SandboxExecutionResult: ...

    def reap_expired(self, *, before_epoch: int) -> int: ...

    def apply_proposal(self, session: SandboxSession, proposal: bytes) -> str: ...

    def discover_commands(self, session: SandboxSession) -> DiscoveryResult: ...

    def read_workspace(self, session: SandboxSession, request: bytes) -> dict[str, object]: ...

    def execute_discovered_command(
        self,
        session: SandboxSession,
        discovery: DiscoveryResult,
        command: DiscoveredCommand,
        *,
        allow_elevated_install: bool,
        on_output: Callable[[OutputChunk], None] | None = None,
    ) -> CommandResult: ...


class SandboxRunner:
    """The sole application-facing lifecycle abstraction for isolated repository work."""

    def __init__(
        self,
        engine: SandboxEngine,
        policy: SandboxPolicy,
        *,
        logger: logging.Logger | None = None,
    ) -> None:
        self.engine = engine
        self.policy = policy
        self.logger = logger or logging.getLogger("issue_pr_sandbox.lifecycle")

    def create(self, identity: SandboxIdentity, raw_source_archive: bytes) -> SandboxSession:
        self._log("sandbox creation requested", identity)
        if hashlib.sha256(raw_source_archive).hexdigest() != identity.source_archive_sha256:
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="The repository source identity does not match the request.",
            )
        source = sanitize_source_archive(raw_source_archive, self.policy)
        try:
            session = self.engine.create(identity, source)
        except SandboxError:
            self._cleanup_after_startup_failure(identity)
            self._log("sandbox creation failed", identity)
            raise
        self._log("sandbox created", identity)
        return session

    def inspect(self, identity: SandboxIdentity) -> SandboxInspection:
        return self.engine.inspect(identity)

    def run_probe(self, session: SandboxSession, probe: ProbeKind) -> SandboxExecutionResult:
        result = self.engine.execute_probe(session, probe)
        if result.timed_out:
            self._log("sandbox timeout", session.identity)
        elif result.output_truncated:
            self._log("sandbox limit exceeded", session.identity)
        return result

    def apply_proposal(self, session: SandboxSession, proposal: bytes) -> str:
        return self.engine.apply_proposal(session, proposal)

    def discover_commands(self, session: SandboxSession) -> DiscoveryResult:
        return self.engine.discover_commands(session)

    def read_workspace(self, session: SandboxSession, request: bytes) -> dict[str, object]:
        return self.engine.read_workspace(session, request)

    def execute_command(
        self,
        session: SandboxSession,
        discovery: DiscoveryResult,
        command: DiscoveredCommand,
        *,
        allow_elevated_install: bool,
        on_output: Callable[[OutputChunk], None] | None = None,
    ) -> CommandResult:
        return self.engine.execute_discovered_command(
            session,
            discovery,
            command,
            allow_elevated_install=allow_elevated_install,
            on_output=on_output,
        )

    def cleanup(self, identity: SandboxIdentity) -> SandboxLifecycleResult:
        self._log("sandbox cleanup requested", identity)
        removed = self.engine.destroy(identity)
        result = SandboxLifecycleResult(
            session_id=identity.session_id,
            run_id=identity.run_id,
            status=SandboxStatus.DESTROYED if removed else SandboxStatus.ABSENT,
            cleanup_performed=removed,
            detail_code="SANDBOX_CLEANED" if removed else "SANDBOX_ALREADY_ABSENT",
        )
        self._log("sandbox cleanup completed", identity)
        return result

    def reap_expired(self, *, now_epoch: int | None = None) -> int:
        current = int(time.time()) if now_epoch is None else now_epoch
        return self.engine.reap_expired(before_epoch=current - self.policy.lifetime_seconds)

    def _cleanup_after_startup_failure(self, identity: SandboxIdentity) -> None:
        try:
            self.engine.destroy(identity)
        except SandboxError:
            self._log("sandbox startup cleanup failed", identity)

    def _log(self, message: str, identity: SandboxIdentity) -> None:
        self.logger.info(
            message,
            extra={
                "run_id": str(identity.run_id),
                "sandbox_id": str(identity.session_id),
                "stage": "sandbox_foundation",
            },
        )
