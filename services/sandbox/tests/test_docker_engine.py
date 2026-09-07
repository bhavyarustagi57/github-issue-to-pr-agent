from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Sequence
from typing import Literal

import pytest
from conftest import source_archive
from issue_pr_sandbox.archive import sanitize_source_archive
from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxIdentity
from issue_pr_sandbox.docker_engine import DockerCliEngine
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.process import BoundedProcessRunner, ProcessResult
from issue_pr_sandbox.settings import SandboxSettings


class StaticProcessRunner(BoundedProcessRunner):
    def __init__(self, result: ProcessResult) -> None:
        self.result = result
        self.argv: list[list[str]] = []
        self.inputs: list[bytes | None] = []

    def run(
        self,
        argv: Sequence[str],
        *,
        timeout_seconds: float,
        output_limit_bytes: int,
        input_bytes: bytes | None = None,
        on_abort: Callable[[], None] | None = None,
        on_output: Callable[[Literal["stdout", "stderr"], bytes], None] | None = None,
    ) -> ProcessResult:
        del on_abort, on_output
        self.argv.append(list(argv))
        self.inputs.append(input_bytes)
        return self.result


def _engine_result(
    *, return_code: int, stdout: bytes = b"", stderr: bytes = b""
) -> DockerCliEngine:
    settings = SandboxSettings.from_env(
        {
            "SANDBOX_IMAGE": f"sha256:{'a' * 64}",
            "SANDBOX_ENV": "test",
            "SANDBOX_OCI_RUNTIME": "runc",
            "SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME": "1",
        }
    )
    result = ProcessResult(return_code, stdout, stderr, 1, False, False)
    return DockerCliEngine(settings, process_runner=StaticProcessRunner(result))


@pytest.mark.parametrize(
    "diagnostic",
    [
        b"Error: No such object: missing-sandbox",
        b"error: no such object: missing-sandbox",
        b"Error: No such container: missing-sandbox",
        b"error: no such container: missing-sandbox",
    ],
)
def test_inspect_treats_known_missing_target_diagnostics_as_absent(diagnostic: bytes) -> None:
    assert _engine_result(return_code=1, stderr=diagnostic)._inspect_raw("missing-sandbox") is None


def test_inspect_normalizes_unrelated_backend_failure_without_exposing_stderr() -> None:
    diagnostic = b"permission denied while connecting to the Docker daemon: sensitive endpoint"

    with pytest.raises(SandboxError) as caught:
        _engine_result(return_code=1, stderr=diagnostic)._inspect_raw("missing-sandbox")

    assert caught.value.code is SandboxFailureCode.UNAVAILABLE
    assert caught.value.safe_message == "The configured sandbox backend is unavailable."
    assert diagnostic.decode() not in str(caught.value)


def test_inspect_rejects_malformed_success_payload() -> None:
    with pytest.raises(SandboxError) as caught:
        _engine_result(return_code=0, stdout=b"[]")._inspect_raw("missing-sandbox")

    assert caught.value.code is SandboxFailureCode.UNAVAILABLE


@pytest.mark.parametrize("kind", ["source", "identity"])
def test_bootstrap_streams_to_fixed_image_helper_without_docker_cp(
    kind: str,
) -> None:
    payload = b"repository-controlled ../../workspace/control/identity.json"
    digest = hashlib.sha256(payload).hexdigest()
    result = ProcessResult(
        0,
        json.dumps({"digest": digest, "kind": kind}).encode(),
        b"",
        1,
        False,
        False,
    )
    process_runner = StaticProcessRunner(result)
    engine = DockerCliEngine(_settings(), process_runner=process_runner)

    if kind == "source":
        engine._bootstrap_input("owned-container", "source", payload, digest)
    else:
        engine._bootstrap_input("owned-container", "identity", payload, digest)

    argv = process_runner.argv[0]
    assert argv[:9] == [
        "docker",
        "exec",
        "--interactive",
        "--user",
        "0:0",
        "owned-container",
        "python",
        "/opt/issue-to-pr/bootstrap.py",
        kind,
    ]
    assert "cp" not in argv
    assert "/workspace/source" not in argv
    assert "/workspace/control" not in argv
    assert "../../workspace/control/identity.json" not in argv
    assert process_runner.inputs == [payload]


@pytest.mark.parametrize(
    "bootstrap_result",
    [
        ProcessResult(2, b"", b"rejected", 1, False, False),
        ProcessResult(0, b"not-json", b"", 1, False, False),
        ProcessResult(-9, b"", b"", 1_000, False, True),
    ],
)
def test_bootstrap_failure_or_malformed_acknowledgement_cleans_partial_container(
    bootstrap_result: ProcessResult,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive = source_archive()
    settings = _settings()
    source = sanitize_source_archive(archive, settings.policy)
    identity = SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="a" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    engine = DockerCliEngine(settings)
    calls: list[list[str]] = []

    def control(
        args: Sequence[str],
        *,
        input_bytes: bytes | None = None,
        timeout_seconds: float | None = None,
    ) -> ProcessResult:
        calls.append(list(args))
        if args[0] == "create":
            return ProcessResult(0, b"backend-id", b"", 1, False, False)
        if args[0] == "start":
            return ProcessResult(0, b"", b"", 1, False, False)
        if args[0] == "exec":
            return bootstrap_result
        if args[0] == "rm":
            return ProcessResult(0, b"", b"", 1, False, False)
        raise AssertionError(f"unexpected control call: {args!r}")

    monkeypatch.setattr(engine, "verify_available", lambda: None)
    monkeypatch.setattr(engine, "_inspect_name", lambda _name: None)
    monkeypatch.setattr(engine, "_control", control)

    with pytest.raises(SandboxError) as caught:
        engine.create(identity, source)

    assert caught.value.code is SandboxFailureCode.STARTUP_FAILED
    assert any(call[:3] == ["rm", "--force", "--volumes"] for call in calls)
    assert not any(call[0] == "cp" for call in calls)


def _settings() -> SandboxSettings:
    return SandboxSettings.from_env(
        {
            "SANDBOX_IMAGE": f"sha256:{'a' * 64}",
            "SANDBOX_ENV": "test",
            "SANDBOX_OCI_RUNTIME": "runc",
            "SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME": "1",
        }
    )
