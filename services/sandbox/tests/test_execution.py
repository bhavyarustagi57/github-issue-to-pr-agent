from __future__ import annotations

import json

import pytest
from issue_pr_sandbox.contracts import SandboxFailureCode
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.execution import (
    CommandClassification,
    CommandKind,
    DiscoveredCommand,
    PackageManager,
    authorize_command,
    discover_node_commands,
)


def package_files(
    *,
    manager: str = "npm@10.8.2",
    lock: str = "package-lock.json",
    scripts: dict[str, str] | None = None,
) -> dict[str, bytes]:
    return {
        "package.json": json.dumps({"packageManager": manager, "scripts": scripts or {}}).encode(),
        lock: b"lock",
    }


def test_npm_discovery_is_deterministic_and_missing_scripts_stay_absent() -> None:
    result = discover_node_commands(package_files(scripts={"test": "node --test"}))
    assert result.package_manager is PackageManager.NPM
    assert [(command.kind, command.argv) for command in result.commands] == [
        (CommandKind.INSTALL, ("npm", "ci")),
        (CommandKind.TEST, ("npm", "test")),
    ]
    assert result.commands[0].classification is CommandClassification.ELEVATED
    assert result.commands[1].classification is CommandClassification.SAFE_DEFAULT


def test_pnpm_discovery_uses_frozen_lockfile_and_fixed_script_argv() -> None:
    result = discover_node_commands(
        package_files(
            manager="pnpm@9.12.0",
            lock="pnpm-lock.yaml",
            scripts={"build": "untrusted script body"},
        )
    )
    assert [command.argv for command in result.commands] == [
        ("pnpm", "install", "--frozen-lockfile"),
        ("pnpm", "run", "build"),
    ]


@pytest.mark.parametrize(
    "files",
    [
        package_files() | {"pnpm-lock.yaml": b"lock"},
        package_files(manager="pnpm@9.12.0"),
        {"package.json": b'{"packageManager":"npm@10.8.2"}'},
        {"package.json": b'{"workspaces":["packages/*"]}', "package-lock.json": b"x"},
        {"package.json": b"not json", "package-lock.json": b"x"},
    ],
)
def test_ambiguous_or_unsupported_projects_fail_closed(files: dict[str, bytes]) -> None:
    with pytest.raises(SandboxError) as raised:
        discover_node_commands(files)
    assert raised.value.code is SandboxFailureCode.INVALID_WORKSPACE


def test_install_needs_explicit_elevation_and_undiscovered_argv_is_blocked() -> None:
    discovery = discover_node_commands(package_files())
    install = discovery.commands[0]
    with pytest.raises(SandboxError):
        authorize_command(install, discovery, allow_elevated_install=False)
    authorize_command(install, discovery, allow_elevated_install=True)
    with pytest.raises(ValueError, match="blocked by policy"):
        DiscoveredCommand(
            CommandKind.TEST,
            ("node", "-e", "process.exit(0)"),
            ".",
            CommandClassification.SAFE_DEFAULT,
        )
