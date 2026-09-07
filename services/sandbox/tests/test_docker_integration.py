from __future__ import annotations

import hashlib
import json
import os
import uuid

import pytest
from conftest import source_archive
from issue_pr_sandbox.contracts import ProbeKind, SandboxIdentity, SandboxPolicy, SandboxStatus
from issue_pr_sandbox.docker_engine import DockerCliEngine
from issue_pr_sandbox.execution import OutputChunk
from issue_pr_sandbox.runner import SandboxRunner
from issue_pr_sandbox.settings import SandboxSettings

pytestmark = pytest.mark.sandbox_integration


def _blob_sha(content: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(content)).encode("ascii") + b"\0" + content).hexdigest()


def test_real_hardened_sandbox_lifecycle_identity_secrets_network_and_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if os.environ.get("ALLOW_SANDBOX_INTEGRATION_TESTS") != "1":
        pytest.skip("requires explicit sandbox integration acknowledgement")
    settings = SandboxSettings.from_env()
    policy = settings.policy
    archive = source_archive(
        {
            "package.json": b'{"name":"sandbox-fixture","private":true}\n',
            "src/index.js": b"export const value = 1;\n",
        }
    )
    identity = SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="a" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    for name in (
        "OPENAI_API_KEY",
        "GITHUB_CLIENT_SECRET",
        "GITHUB_TOKEN_ENCRYPTION_KEY",
        "APP_SESSION_SECRET",
        "DATABASE_URL",
        "REDIS_URL",
    ):
        monkeypatch.setenv(name, f"controlled-{name}-secret")

    runner = SandboxRunner(DockerCliEngine(settings), policy)
    session = None
    try:
        session = runner.create(identity, archive)
        inspection = runner.inspect(identity)
        result = runner.run_probe(session, ProbeKind.IDENTITY)
        payload = json.loads(result.stdout)

        assert inspection.status is SandboxStatus.RUNNING
        assert inspection.network_disabled is True
        assert inspection.read_only_root is True
        assert result.failure_code is None
        assert payload["identity"]["run_id"] == str(identity.run_id)
        assert payload["identity"]["preparation_id"] == str(identity.preparation_id)
        assert payload["identity"]["base_sha"] == identity.base_sha
        assert payload["workspace_writable"] is True
        assert payload["network_disabled"] is True
        assert not {
            "OPENAI_API_KEY",
            "GITHUB_CLIENT_SECRET",
            "GITHUB_TOKEN_ENCRYPTION_KEY",
            "APP_SESSION_SECRET",
            "DATABASE_URL",
            "REDIS_URL",
        }.intersection(payload["environment_names"])
        failed = runner.run_probe(session, ProbeKind.FAILURE)
        assert failed.failure_code is not None
        assert failed.exit_code == 7
    finally:
        if session is not None:
            runner.cleanup(identity)
            assert runner.cleanup(identity).status is SandboxStatus.ABSENT


def test_real_timeout_terminates_container_and_descendants() -> None:
    if os.environ.get("ALLOW_SANDBOX_INTEGRATION_TESTS") != "1":
        pytest.skip("requires explicit sandbox integration acknowledgement")
    settings = SandboxSettings.from_env()
    policy = SandboxPolicy(
        operation_timeout_seconds=1,
        cleanup_timeout_seconds=settings.policy.cleanup_timeout_seconds,
    )
    archive = source_archive()
    identity = SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="b" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    runner = SandboxRunner(DockerCliEngine(settings), policy)
    session = runner.create(identity, archive)

    result = runner.run_probe(session, ProbeKind.TIMEOUT)

    assert result.timed_out is True
    assert result.workload_terminated is True
    assert runner.inspect(identity).status is SandboxStatus.ABSENT


def test_real_proposal_discovery_and_dependency_free_npm_commands() -> None:
    if os.environ.get("ALLOW_SANDBOX_INTEGRATION_TESTS") != "1":
        pytest.skip("requires explicit sandbox integration acknowledgement")
    settings = SandboxSettings.from_env()
    original = b"export const value = 1;\n"
    archive = source_archive(
        {
            "package.json": json.dumps(
                {
                    "name": "sandbox-execution-fixture",
                    "version": "1.0.0",
                    "private": True,
                    "type": "module",
                    "packageManager": "npm@10.8.2",
                    "scripts": {
                        "build": "node -e \"console.log('build passed')\"",
                        "lint": "node -e \"console.log('lint passed')\"",
                        "test": "node --test",
                    },
                }
            ).encode(),
            "package-lock.json": json.dumps(
                {
                    "name": "sandbox-execution-fixture",
                    "version": "1.0.0",
                    "lockfileVersion": 3,
                    "requires": True,
                    "packages": {
                        "": {
                            "name": "sandbox-execution-fixture",
                            "version": "1.0.0",
                        }
                    },
                }
            ).encode(),
            "src/index.js": original,
            "index.test.js": (
                b"import test from 'node:test'; "
                b"import assert from 'node:assert/strict'; "
                b"import { readFileSync } from 'node:fs'; "
                b"import { value } from './src/index.js'; "
                b"test('value',()=>assert.equal(value,2));\n"
                b"test('source unchanged',()=>assert.equal("
                b"readFileSync('/workspace/source/src/index.js','utf8'),"
                b"'export const value = 1;\\n'));\n"
            ),
        }
    )
    identity = SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="c" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    runner = SandboxRunner(DockerCliEngine(settings), settings.policy)
    session = runner.create(identity, archive)
    try:
        proposal = json.dumps(
            {
                "identity": {
                    "session_id": str(identity.session_id),
                    "run_id": str(identity.run_id),
                    "base_sha": identity.base_sha,
                },
                "operations": [
                    {
                        "kind": "MODIFY",
                        "path": "src/index.js",
                        "base_blob_sha": _blob_sha(original),
                        "replacement": "export const value = 2;\n",
                    }
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        runner.apply_proposal(session, proposal)
        discovery = runner.discover_commands(session)
        chunks: list[OutputChunk] = []
        results = [
            runner.execute_command(
                session,
                discovery,
                command,
                allow_elevated_install=command.kind.value == "INSTALL",
                on_output=chunks.append,
            )
            for command in discovery.commands
        ]

        assert [command.kind.value for command in discovery.commands] == [
            "INSTALL",
            "BUILD",
            "LINT",
            "TEST",
        ]
        assert all(result.exit_code == 0 for result in results)
        assert all(result.failure_code is None for result in results)
        assert chunks
    finally:
        runner.cleanup(identity)
