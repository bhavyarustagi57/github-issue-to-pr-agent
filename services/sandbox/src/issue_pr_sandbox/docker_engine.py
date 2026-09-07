from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any, Literal

from issue_pr_sandbox.archive import SanitizedSourceBundle
from issue_pr_sandbox.contracts import (
    ProbeKind,
    SandboxExecutionResult,
    SandboxFailureCode,
    SandboxIdentity,
    SandboxInspection,
    SandboxSession,
    SandboxStatus,
)
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.execution import (
    CommandClassification,
    CommandKind,
    CommandResult,
    DiscoveredCommand,
    DiscoveryResult,
    OutputChunk,
    PackageManager,
    authorize_command,
    command_result,
)
from issue_pr_sandbox.process import BoundedProcessRunner, ProcessResult
from issue_pr_sandbox.settings import SandboxSettings

_LOGGER = logging.getLogger("issue_pr_sandbox.lifecycle")
_CONTROL_OUTPUT_LIMIT = 65_536
_IDENTITY_INPUT_LIMIT = 65_536
_TARGET_UID = "65532:65532"
_BOOTSTRAP_UID = "0:0"


class DockerCliEngine:
    """OCI control implementation; it never exposes an arbitrary target-command method."""

    def __init__(
        self,
        settings: SandboxSettings,
        *,
        process_runner: BoundedProcessRunner | None = None,
    ) -> None:
        self.settings = settings
        self.process_runner = process_runner or BoundedProcessRunner()

    def verify_available(self) -> None:
        self._verify_engine()
        runtimes = self._control(["info", "--format", "{{json .Runtimes}}"])
        if runtimes.return_code != 0:
            raise _unavailable()
        try:
            available = json.loads(runtimes.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _unavailable() from exc
        if not isinstance(available, dict) or self.settings.runtime not in available:
            raise _unavailable()
        image = self._control(["image", "inspect", self.settings.image, "--format", "{{.Id}}"])
        if image.return_code != 0 or not image.stdout.strip():
            raise _unavailable()

    def _verify_engine(self) -> None:
        version = self._control(["version", "--format", "{{.Server.Version}}"])
        if version.return_code != 0 or not version.stdout.strip():
            raise _unavailable()

    def create(
        self,
        identity: SandboxIdentity,
        source: SanitizedSourceBundle,
    ) -> SandboxSession:
        self.verify_available()
        existing = self._inspect_name(identity.container_name)
        if existing is not None:
            self._require_ownership(existing, identity)
            if existing.workspace_digest != source.digest:
                raise SandboxError(
                    SandboxFailureCode.OWNERSHIP_INVALID,
                    retryable=False,
                    safe_message="Sandbox workspace identity does not match this run.",
                )
            if existing.status is SandboxStatus.RUNNING:
                return SandboxSession(identity, existing.backend_id, source.digest)
            self._best_effort_remove(identity.container_name)

        created_epoch = int(time.time())
        created = self._control(
            build_create_arguments(self.settings, identity, source.digest, created_epoch),
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
        )
        if created.return_code != 0:
            self._best_effort_remove(identity.container_name)
            raise SandboxError(
                SandboxFailureCode.STARTUP_FAILED,
                retryable=True,
                safe_message="The sandbox could not be created.",
            )
        backend_id = created.stdout.decode("utf-8", errors="replace").strip()
        try:
            self._require_backend_id(backend_id)
            self._require_success(
                self._control(
                    ["start", identity.container_name],
                    timeout_seconds=self.settings.policy.operation_timeout_seconds,
                )
            )
            self._bootstrap_input(
                identity.container_name,
                "source",
                source.archive,
                source.digest,
            )
            identity_payload = _identity_payload(identity, source.digest)
            self._bootstrap_input(
                identity.container_name,
                "identity",
                identity_payload,
                hashlib.sha256(identity_payload).hexdigest(),
            )
            self._require_success(
                self._control(
                    [
                        "exec",
                        "--user",
                        _TARGET_UID,
                        identity.container_name,
                        "python",
                        "/opt/issue-to-pr/materialize.py",
                    ],
                    timeout_seconds=self.settings.policy.operation_timeout_seconds,
                )
            )
            inspection = self.inspect(identity)
            if not inspection.network_disabled or not inspection.read_only_root:
                raise SandboxError(
                    SandboxFailureCode.STARTUP_FAILED,
                    retryable=False,
                    safe_message="The sandbox isolation policy was not applied.",
                )
        except (SandboxError, ValueError):
            self._best_effort_remove(identity.container_name)
            raise
        return SandboxSession(identity, backend_id, source.digest)

    def inspect(self, identity: SandboxIdentity) -> SandboxInspection:
        self.verify_available()
        inspection = self._inspect_name(identity.container_name)
        if inspection is None:
            return SandboxInspection(
                identity=identity,
                backend_id=identity.container_name,
                status=SandboxStatus.ABSENT,
                network_disabled=True,
                read_only_root=True,
                workspace_digest=None,
            )
        self._require_ownership(inspection, identity)
        return inspection

    def destroy(self, identity: SandboxIdentity) -> bool:
        self._verify_engine()
        inspection = self._inspect_name(identity.container_name)
        if inspection is None:
            return False
        self._require_ownership(inspection, identity)
        removed = self._control(
            ["rm", "--force", "--volumes", identity.container_name],
            timeout_seconds=self.settings.policy.cleanup_timeout_seconds,
        )
        if removed.return_code != 0:
            raise SandboxError(
                SandboxFailureCode.CLEANUP_FAILED,
                retryable=True,
                safe_message="Sandbox cleanup did not complete.",
            )
        return True

    def execute_probe(
        self,
        session: SandboxSession,
        probe: ProbeKind,
    ) -> SandboxExecutionResult:
        inspection = self.inspect(session.identity)
        if inspection.status is not SandboxStatus.RUNNING:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="The owned sandbox is not running.",
            )
        abort_cleanup = False

        def terminate_workload() -> None:
            nonlocal abort_cleanup
            abort_cleanup = self._best_effort_remove(session.identity.container_name)

        result = self.process_runner.run(
            [
                self.settings.engine_binary,
                "exec",
                "--user",
                _TARGET_UID,
                session.identity.container_name,
                "python",
                "/opt/issue-to-pr/probe.py",
                probe.value,
            ],
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
            output_limit_bytes=self.settings.policy.output_limit_bytes,
            on_abort=terminate_workload,
        )
        failure_code: SandboxFailureCode | None = None
        terminated = False
        if result.timed_out:
            failure_code = SandboxFailureCode.TIMEOUT
            terminated = abort_cleanup
        elif result.output_truncated:
            failure_code = SandboxFailureCode.RESOURCE_LIMIT
            terminated = abort_cleanup
        elif result.return_code is None:
            failure_code = SandboxFailureCode.UNAVAILABLE
        elif result.return_code != 0:
            failure_code = SandboxFailureCode.EXECUTION_FAILED
        return SandboxExecutionResult(
            session_id=session.identity.session_id,
            run_id=session.identity.run_id,
            probe=probe,
            exit_code=result.return_code,
            stdout=_decode_output(result.stdout),
            stderr=_decode_output(result.stderr),
            duration_ms=result.duration_ms,
            output_truncated=result.output_truncated,
            timed_out=result.timed_out,
            workload_terminated=terminated,
            failure_code=failure_code,
        )

    def apply_proposal(self, session: SandboxSession, proposal: bytes) -> str:
        """Apply one prevalidated full-file proposal inside the owned ephemeral workspace."""
        self._require_running_session(session)
        expected_digest = hashlib.sha256(proposal).hexdigest()
        result = self.process_runner.run(
            [
                self.settings.engine_binary,
                "exec",
                "--interactive",
                "--user",
                _TARGET_UID,
                session.identity.container_name,
                "python",
                "/opt/issue-to-pr/apply_proposal.py",
            ],
            input_bytes=proposal,
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
            output_limit_bytes=_CONTROL_OUTPUT_LIMIT,
            on_abort=lambda: _remove_for_abort(self, session.identity.container_name),
        )
        if result.return_code != 0 or result.timed_out or result.output_truncated:
            self._best_effort_remove(session.identity.container_name)
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="The code-change proposal could not be applied safely.",
            )
        try:
            acknowledgement = json.loads(result.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._best_effort_remove(session.identity.container_name)
            raise _startup_failed() from exc
        if acknowledgement.get("proposal_digest") != expected_digest:
            self._best_effort_remove(session.identity.container_name)
            raise _startup_failed()
        return expected_digest

    def discover_commands(self, session: SandboxSession) -> DiscoveryResult:
        self._require_running_session(session)
        result = self.process_runner.run(
            [
                self.settings.engine_binary,
                "exec",
                "--user",
                _TARGET_UID,
                session.identity.container_name,
                "python",
                "/opt/issue-to-pr/discover.py",
            ],
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
            output_limit_bytes=_CONTROL_OUTPUT_LIMIT,
            on_abort=lambda: _remove_for_abort(self, session.identity.container_name),
        )
        if result.return_code != 0 or result.timed_out or result.output_truncated:
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="Executable project commands could not be discovered safely.",
            )
        try:
            payload = json.loads(result.stdout.decode("utf-8"))
            commands = tuple(
                DiscoveredCommand(
                    kind=CommandKind(item["kind"]),
                    argv=tuple(item["argv"]),
                    cwd=item["cwd"],
                    classification=CommandClassification(item["classification"]),
                )
                for item in payload["commands"]
            )
            return DiscoveryResult(
                package_manager=PackageManager(payload["package_manager"]),
                package_manager_evidence=tuple(payload["evidence"]),
                commands=commands,
            )
        except (KeyError, TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="Executable project discovery returned an invalid contract.",
            ) from exc

    def read_workspace(self, session: SandboxSession, request: bytes) -> dict[str, object]:
        self._require_running_session(session)
        if len(request) > 2097152:
            raise ValueError("workspace read request too large")
        result = self.process_runner.run(
            [
                self.settings.engine_binary,
                "exec",
                "--interactive",
                "--user",
                _TARGET_UID,
                session.identity.container_name,
                "python",
                "/opt/issue-to-pr/workspace_read.py",
            ],
            input_bytes=request,
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
            output_limit_bytes=524288,
            on_abort=lambda: _remove_for_abort(self, session.identity.container_name),
        )
        if result.return_code != 0 or result.timed_out or result.output_truncated:
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="Current workspace read failed closed.",
            )
        try:
            value = json.loads(result.stdout)
            if not isinstance(value, dict):
                raise ValueError("invalid read response")
            return value
        except (ValueError, UnicodeDecodeError):
            raise SandboxError(
                SandboxFailureCode.INVALID_WORKSPACE,
                retryable=False,
                safe_message="Current workspace read returned invalid data.",
            ) from None

    def execute_discovered_command(
        self,
        session: SandboxSession,
        discovery: DiscoveryResult,
        command: DiscoveredCommand,
        *,
        allow_elevated_install: bool,
        on_output: Callable[[OutputChunk], None] | None = None,
    ) -> CommandResult:
        """Execute only an exact command emitted by deterministic discovery; never a shell."""
        self._require_running_session(session)
        authorize_command(
            command,
            discovery,
            allow_elevated_install=allow_elevated_install,
        )
        chunks: list[OutputChunk] = []

        def emit(stream: Literal["stdout", "stderr"], content: bytes) -> None:
            chunk = OutputChunk(len(chunks) + 1, stream, content)
            chunks.append(chunk)
            if on_output is not None:
                on_output(chunk)

        result = self.process_runner.run(
            [
                self.settings.engine_binary,
                "exec",
                "--user",
                _TARGET_UID,
                "--workdir",
                "/workspace/work",
                session.identity.container_name,
                *command.argv,
            ],
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
            output_limit_bytes=self.settings.policy.output_limit_bytes,
            on_abort=lambda: _remove_for_abort(self, session.identity.container_name),
            on_output=emit,
        )
        return command_result(session, command, result, chunks)

    def _require_running_session(self, session: SandboxSession) -> None:
        inspection = self.inspect(session.identity)
        if inspection.status is not SandboxStatus.RUNNING:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="The owned sandbox is not running.",
            )

    def reap_expired(self, *, before_epoch: int) -> int:
        self._verify_engine()
        listed = self._control(
            [
                "ps",
                "--all",
                "--filter",
                "label=com.issue-to-pr.managed=true",
                "--format",
                "{{.Names}}",
            ]
        )
        if listed.return_code != 0:
            raise _unavailable()
        cleaned = 0
        for raw_name in listed.stdout.decode("utf-8", errors="replace").splitlines():
            name = raw_name.strip()
            if not name.startswith("issue-to-pr-"):
                continue
            inspection = self._inspect_raw(name)
            if inspection is None:
                continue
            labels = _labels(inspection)
            try:
                created_epoch = int(labels["com.issue-to-pr.created-epoch"])
            except (KeyError, ValueError):
                continue
            if created_epoch <= before_epoch:
                cleaned += int(self._best_effort_remove(name))
        return cleaned

    def _inspect_name(self, name: str) -> SandboxInspection | None:
        raw = self._inspect_raw(name)
        if raw is None:
            return None
        labels = _labels(raw)
        try:
            identity = SandboxIdentity(
                session_id=uuid.UUID(labels["com.issue-to-pr.session-id"]),
                run_id=uuid.UUID(labels["com.issue-to-pr.run-id"]),
                repository_id=uuid.UUID(labels["com.issue-to-pr.repository-id"]),
                preparation_id=uuid.UUID(labels["com.issue-to-pr.preparation-id"]),
                base_branch=labels["com.issue-to-pr.base-branch"],
                base_sha=labels["com.issue-to-pr.base-sha"],
                source_archive_sha256=labels["com.issue-to-pr.source-archive-sha256"],
            )
            backend_id = str(raw["Id"])
            state = raw["State"]
            host_config = raw["HostConfig"]
            running = bool(state["Running"])
            network_mode = str(host_config["NetworkMode"])
            read_only = bool(host_config["ReadonlyRootfs"])
            workspace_digest = labels["com.issue-to-pr.workspace-digest"]
            if len(workspace_digest) != 64 or any(
                character not in "0123456789abcdef" for character in workspace_digest
            ):
                raise ValueError("invalid workspace digest")
        except (KeyError, TypeError, ValueError) as exc:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership metadata is invalid.",
            ) from exc
        return SandboxInspection(
            identity=identity,
            backend_id=backend_id,
            status=SandboxStatus.RUNNING if running else SandboxStatus.CREATED,
            network_disabled=network_mode == "none",
            read_only_root=read_only,
            workspace_digest=workspace_digest,
        )

    def _inspect_raw(self, name: str) -> dict[str, Any] | None:
        result = self._control(["inspect", name])
        if result.return_code != 0:
            if _is_missing_inspect_target(result.stderr):
                return None
            raise _unavailable()
        try:
            payload = json.loads(result.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _unavailable() from exc
        if not isinstance(payload, list) or len(payload) != 1 or not isinstance(payload[0], dict):
            raise _unavailable()
        return payload[0]

    def _require_ownership(
        self,
        actual: SandboxInspection,
        expected: SandboxIdentity,
    ) -> None:
        if actual.identity != expected:
            raise SandboxError(
                SandboxFailureCode.OWNERSHIP_INVALID,
                retryable=False,
                safe_message="Sandbox ownership does not match this run.",
            )

    def _require_success(self, result: ProcessResult) -> None:
        if result.return_code != 0 or result.timed_out or result.output_truncated:
            raise SandboxError(
                SandboxFailureCode.STARTUP_FAILED,
                retryable=True,
                safe_message="The sandbox could not be initialized.",
            )

    def _bootstrap_input(
        self,
        name: str,
        kind: Literal["source", "identity"],
        payload: bytes,
        expected_digest: str,
    ) -> None:
        if kind == "identity" and len(payload) > _IDENTITY_INPUT_LIMIT:
            raise _startup_failed()
        arguments = [
            "exec",
            "--interactive",
            "--user",
            _BOOTSTRAP_UID,
            name,
            "python",
            "/opt/issue-to-pr/bootstrap.py",
            kind,
        ]
        if kind == "source":
            policy = self.settings.policy
            arguments.extend(
                [
                    str(policy.source_archive_bytes),
                    str(policy.source_file_bytes),
                    str(policy.source_file_count),
                ]
            )
        result = self._control(
            arguments,
            input_bytes=payload,
            timeout_seconds=self.settings.policy.operation_timeout_seconds,
        )
        self._require_success(result)
        try:
            acknowledgement = json.loads(result.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _startup_failed() from exc
        if acknowledgement != {"digest": expected_digest, "kind": kind}:
            raise _startup_failed()

    def _require_backend_id(self, value: str) -> None:
        if not value or len(value) > 128 or not value.replace("-", "").isalnum():
            raise SandboxError(
                SandboxFailureCode.STARTUP_FAILED,
                retryable=False,
                safe_message="The sandbox backend returned an invalid identity.",
            )

    def _control(
        self,
        args: Sequence[str],
        *,
        input_bytes: bytes | None = None,
        timeout_seconds: float | None = None,
    ) -> ProcessResult:
        return self.process_runner.run(
            [self.settings.engine_binary, *args],
            timeout_seconds=timeout_seconds or self.settings.policy.cleanup_timeout_seconds,
            output_limit_bytes=_CONTROL_OUTPUT_LIMIT,
            input_bytes=input_bytes,
        )

    def _best_effort_remove(self, name: str) -> bool:
        result = self._control(
            ["rm", "--force", "--volumes", name],
            timeout_seconds=self.settings.policy.cleanup_timeout_seconds,
        )
        _LOGGER.info(
            "sandbox cleanup attempted",
            extra={"sandbox_id": name, "cleanup_succeeded": result.return_code == 0},
        )
        return result.return_code == 0


def build_create_arguments(
    settings: SandboxSettings,
    identity: SandboxIdentity,
    workspace_digest: str,
    created_epoch: int,
) -> list[str]:
    policy = settings.policy
    labels = {
        **identity.labels(),
        "com.issue-to-pr.base-branch": identity.base_branch,
        "com.issue-to-pr.workspace-digest": workspace_digest,
        "com.issue-to-pr.created-epoch": str(created_epoch),
    }
    arguments = [
        "create",
        "--pull",
        "never",
        "--name",
        identity.container_name,
        "--hostname",
        "sandbox",
        "--runtime",
        settings.runtime,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges=true",
        "--user",
        _TARGET_UID,
        "--pids-limit",
        str(policy.process_limit),
        "--memory",
        str(policy.memory_bytes),
        "--memory-swap",
        str(policy.memory_bytes),
        "--cpus",
        str(policy.cpu_count),
        "--ulimit",
        "nofile=256:256",
        "--stop-timeout",
        str(round(policy.cleanup_timeout_seconds)),
        "--workdir",
        "/workspace/work",
        "--tmpfs",
        f"/workspace/source:rw,nosuid,nodev,size={policy.source_archive_bytes},uid=0,gid=0,mode=0755",
        "--tmpfs",
        "/workspace/control:rw,nosuid,nodev,size=1048576,uid=0,gid=0,mode=0755",
        "--tmpfs",
        f"/workspace/work:rw,nosuid,nodev,size={policy.workspace_bytes},uid=65532,gid=65532,mode=0700",
        "--tmpfs",
        "/workspace/home:rw,nosuid,nodev,size=16777216,uid=65532,gid=65532,mode=0700",
    ]
    for name, value in sorted(labels.items()):
        arguments.extend(["--label", f"{name}={value}"])
    environment = {
        "HOME": "/workspace/home",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "SANDBOX_BASE_SHA": identity.base_sha,
        "SANDBOX_RUN_ID": str(identity.run_id),
        "SANDBOX_SESSION_ID": str(identity.session_id),
        "TMPDIR": "/workspace/home",
    }
    for name, value in sorted(environment.items()):
        arguments.extend(["--env", f"{name}={value}"])
    arguments.append(settings.image)
    return arguments


def _identity_payload(identity: SandboxIdentity, workspace_digest: str) -> bytes:
    payload = json.dumps(
        {
            "schema_version": 1,
            "session_id": str(identity.session_id),
            "run_id": str(identity.run_id),
            "repository_id": str(identity.repository_id),
            "preparation_id": str(identity.preparation_id),
            "base_branch": identity.base_branch,
            "base_sha": identity.base_sha,
            "source_archive_sha256": identity.source_archive_sha256,
            "workspace_digest": workspace_digest,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(payload) > _IDENTITY_INPUT_LIMIT:
        raise _startup_failed()
    return payload


def _labels(payload: dict[str, Any]) -> dict[str, str]:
    try:
        labels = payload["Config"]["Labels"]
    except (KeyError, TypeError) as exc:
        raise _unavailable() from exc
    if not isinstance(labels, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in labels.items()
    ):
        raise _unavailable()
    return labels


def _decode_output(value: bytes) -> str:
    return value.decode("utf-8", errors="replace").replace("\x00", "�")


def _is_missing_inspect_target(stderr: bytes) -> bool:
    normalized = stderr.lower()
    return b"no such object" in normalized or b"no such container" in normalized


def _unavailable() -> SandboxError:
    return SandboxError(
        SandboxFailureCode.UNAVAILABLE,
        retryable=True,
        safe_message="The configured sandbox backend is unavailable.",
    )


def _startup_failed() -> SandboxError:
    return SandboxError(
        SandboxFailureCode.STARTUP_FAILED,
        retryable=True,
        safe_message="The sandbox could not be initialized.",
    )


def _remove_for_abort(engine: DockerCliEngine, name: str) -> None:
    engine._best_effort_remove(name)
