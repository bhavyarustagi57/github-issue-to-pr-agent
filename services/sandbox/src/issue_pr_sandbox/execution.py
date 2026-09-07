from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxSession
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.process import ProcessResult

_SCRIPT_NAMES = ("build", "lint", "test")
_PACKAGE_MANAGER = re.compile(r"^(npm|pnpm)@[0-9][A-Za-z0-9.+-]*$")


class PackageManager(StrEnum):
    NPM = "npm"
    PNPM = "pnpm"


class CommandKind(StrEnum):
    INSTALL = "INSTALL"
    BUILD = "BUILD"
    LINT = "LINT"
    TEST = "TEST"


class CommandClassification(StrEnum):
    SAFE_DEFAULT = "SAFE_DEFAULT"
    ELEVATED = "ELEVATED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True, slots=True)
class DiscoveredCommand:
    kind: CommandKind
    argv: tuple[str, ...]
    cwd: str
    classification: CommandClassification

    def __post_init__(self) -> None:
        if not self.argv or any(
            not isinstance(value, str) or not value or "\x00" in value for value in self.argv
        ):
            raise ValueError("command argv is invalid")
        if self.cwd != ".":
            raise ValueError("only the supported package root may be used")
        expected = (
            {("npm", "ci"), ("pnpm", "install", "--frozen-lockfile")}
            if self.kind is CommandKind.INSTALL
            else {("npm", "test"), ("pnpm", "run", "test")}
            if self.kind is CommandKind.TEST
            else {(manager, "run", self.kind.value.lower()) for manager in ("npm", "pnpm")}
        )
        classification = (
            CommandClassification.ELEVATED
            if self.kind is CommandKind.INSTALL
            else CommandClassification.SAFE_DEFAULT
        )
        if self.argv not in expected or self.classification is not classification:
            raise ValueError("command argv or classification is blocked by policy")


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    package_manager: PackageManager
    package_manager_evidence: tuple[str, ...]
    commands: tuple[DiscoveredCommand, ...]


@dataclass(frozen=True, slots=True)
class OutputChunk:
    sequence: int
    stream: Literal["stdout", "stderr"]
    content: bytes


@dataclass(frozen=True, slots=True)
class CommandResult:
    command: DiscoveredCommand
    exit_code: int | None
    duration_ms: int
    output_truncated: bool
    timed_out: bool
    stdout_bytes: int
    stderr_bytes: int
    chunks: tuple[OutputChunk, ...]
    failure_code: SandboxFailureCode | None


def discover_node_commands(files: Mapping[str, bytes]) -> DiscoveryResult:
    """Discover the intentionally narrow, single-package Node command surface."""
    if "package.json" not in files:
        raise _invalid_workspace("A root package.json is required.")
    try:
        package = json.loads(files["package.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid_workspace("The root package.json is invalid.") from exc
    if not isinstance(package, dict):
        raise _invalid_workspace("The root package.json is invalid.")
    if "workspaces" in package:
        raise _invalid_workspace("Workspace/monorepo packages are outside the supported profile.")
    if any(name in files for name in ("pnpm-workspace.yaml", "yarn.lock", "bun.lock", "bun.lockb")):
        raise _invalid_workspace("Unsupported package-manager/workspace evidence was found.")

    locks = tuple(
        name
        for name in ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml")
        if name in files
    )
    npm_lock = next((name for name in locks if name != "pnpm-lock.yaml"), None)
    pnpm_lock = "pnpm-lock.yaml" if "pnpm-lock.yaml" in locks else None
    if (npm_lock and pnpm_lock) or len(locks) > 1:
        raise _invalid_workspace("Conflicting package-manager lockfiles were found.")

    declared = package.get("packageManager")
    declared_manager: PackageManager | None = None
    evidence: list[str] = []
    if declared is not None:
        if not isinstance(declared, str) or _PACKAGE_MANAGER.fullmatch(declared) is None:
            raise _invalid_workspace("packageManager must pin supported npm or pnpm.")
        declared_manager = PackageManager(declared.split("@", 1)[0])
        evidence.append(f"packageManager:{declared}")
    locked_manager = PackageManager.NPM if npm_lock else PackageManager.PNPM if pnpm_lock else None
    if locked_manager is not None:
        evidence.append(f"lockfile:{npm_lock or pnpm_lock}")
    if declared_manager and locked_manager and declared_manager is not locked_manager:
        raise _invalid_workspace("packageManager conflicts with the committed lockfile.")
    manager = declared_manager or locked_manager
    if manager is None:
        raise _invalid_workspace("A supported package-manager declaration or lockfile is required.")
    if manager is PackageManager.NPM and not npm_lock:
        raise _invalid_workspace("npm execution requires a committed npm lockfile.")
    if manager is PackageManager.PNPM and not pnpm_lock:
        raise _invalid_workspace("pnpm execution requires a committed pnpm lockfile.")

    commands = [
        DiscoveredCommand(
            kind=CommandKind.INSTALL,
            argv=("npm", "ci")
            if manager is PackageManager.NPM
            else ("pnpm", "install", "--frozen-lockfile"),
            cwd=".",
            classification=CommandClassification.ELEVATED,
        )
    ]
    scripts = package.get("scripts", {})
    if not isinstance(scripts, dict):
        raise _invalid_workspace("package.json scripts must be an object.")
    for script_name in _SCRIPT_NAMES:
        script = scripts.get(script_name)
        if script is None:
            continue
        if not isinstance(script, str) or not script.strip():
            raise _invalid_workspace(f"The {script_name} script is invalid.")
        argv = (
            ("npm", "test")
            if manager is PackageManager.NPM and script_name == "test"
            else (manager.value, "run", script_name)
        )
        commands.append(
            DiscoveredCommand(
                kind=CommandKind(script_name.upper()),
                argv=argv,
                cwd=".",
                classification=CommandClassification.SAFE_DEFAULT,
            )
        )
    return DiscoveryResult(manager, tuple(evidence), tuple(commands))


def authorize_command(
    command: DiscoveredCommand,
    discovery: DiscoveryResult,
    *,
    allow_elevated_install: bool,
) -> None:
    if command not in discovery.commands:
        raise SandboxError(
            SandboxFailureCode.COMMAND_BLOCKED,
            retryable=False,
            safe_message="The requested command was not discovered and is blocked.",
        )
    if command.classification is CommandClassification.BLOCKED:
        raise SandboxError(
            SandboxFailureCode.COMMAND_BLOCKED,
            retryable=False,
            safe_message="The requested command is blocked.",
        )
    if command.classification is CommandClassification.ELEVATED and not allow_elevated_install:
        raise SandboxError(
            SandboxFailureCode.COMMAND_POLICY_DENIED,
            retryable=False,
            safe_message="Dependency installation requires explicit elevated capability.",
        )


def normalize_command_cwd(value: str) -> str:
    if value != "." or posixpath.isabs(value) or "\\" in value:
        raise ValueError("command cwd is outside the supported package root")
    return value


def command_result(
    session: SandboxSession,
    command: DiscoveredCommand,
    result: ProcessResult,
    chunks: Sequence[OutputChunk],
) -> CommandResult:
    del session
    failure: SandboxFailureCode | None = None
    if result.timed_out:
        failure = SandboxFailureCode.TIMEOUT
    elif result.output_truncated:
        failure = SandboxFailureCode.RESOURCE_LIMIT
    elif result.return_code is None:
        failure = SandboxFailureCode.UNAVAILABLE
    elif result.return_code != 0:
        failure = (
            SandboxFailureCode.DEPENDENCY_INSTALL_FAILED
            if command.kind is CommandKind.INSTALL
            else SandboxFailureCode.COMMAND_NONZERO
        )
    return CommandResult(
        command=command,
        exit_code=result.return_code,
        duration_ms=result.duration_ms,
        output_truncated=result.output_truncated,
        timed_out=result.timed_out,
        stdout_bytes=len(result.stdout),
        stderr_bytes=len(result.stderr),
        chunks=tuple(chunks),
        failure_code=failure,
    )


def _invalid_workspace(message: str) -> SandboxError:
    return SandboxError(
        SandboxFailureCode.INVALID_WORKSPACE,
        retryable=False,
        safe_message=message,
    )
