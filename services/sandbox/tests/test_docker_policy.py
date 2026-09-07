from __future__ import annotations

import hashlib
import sys
import threading
import uuid

import pytest
from conftest import source_archive
from issue_pr_sandbox.contracts import SandboxIdentity
from issue_pr_sandbox.docker_engine import build_create_arguments
from issue_pr_sandbox.process import BoundedProcessRunner
from issue_pr_sandbox.settings import SandboxSettings


def test_container_creation_applies_all_required_isolation_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive = source_archive()
    identity = SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="a" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )
    settings = SandboxSettings.from_env(
        {
            "SANDBOX_IMAGE": f"registry.example/runner@sha256:{'b' * 64}",
            "SANDBOX_ENV": "production",
        }
    )
    secret_names = (
        "OPENAI_API_KEY",
        "GITHUB_CLIENT_SECRET",
        "GITHUB_TOKEN_ENCRYPTION_KEY",
        "APP_SESSION_SECRET",
        "DATABASE_URL",
        "REDIS_URL",
        "SANDBOX_CONTROL_TOKEN",
        "GITHUB_ACCESS_TOKEN",
        "GITHUB_REFRESH_TOKEN",
        "GITHUB_APP_PRIVATE_KEY",
        "GITHUB_INSTALLATION_TOKEN",
    )
    for name in secret_names:
        monkeypatch.setenv(name, f"secret-{name}")

    args = build_create_arguments(settings, identity, "c" * 64, 1_788_000_000)
    rendered = "\n".join(args)

    assert args[0] == "create"
    assert "--network\nnone" in rendered
    assert "--read-only" in args
    assert "--cap-drop\nALL" in rendered
    assert "no-new-privileges=true" in args
    assert "--runtime\nrunsc" in rendered
    assert "--pids-limit\n64" in rendered
    assert "--memory\n536870912" in rendered
    assert "--memory-swap\n536870912" in rendered
    assert "--cpus\n1.0" in rendered
    assert "--privileged" not in args
    assert "--volume" not in args
    assert "--mount" not in args
    assert "--env-file" not in args
    assert "/var/run/docker.sock" not in rendered
    assert all(f"secret-{name}" not in rendered for name in secret_names)
    allowed_environment = {
        args[index + 1].split("=", 1)[0]
        for index, argument in enumerate(args)
        if argument == "--env"
    }
    assert allowed_environment == {
        "HOME",
        "LANG",
        "LC_ALL",
        "PATH",
        "SANDBOX_BASE_SHA",
        "SANDBOX_RUN_ID",
        "SANDBOX_SESSION_ID",
        "TMPDIR",
    }
    assert settings.image == args[-1]


def test_bounded_process_runner_stops_on_timeout_and_output_limit() -> None:
    runner = BoundedProcessRunner()
    aborted: list[bool] = []
    timeout = runner.run(
        [sys.executable, "-c", "import time; time.sleep(5)"],
        timeout_seconds=0.05,
        output_limit_bytes=4_096,
        on_abort=lambda: aborted.append(True),
    )
    output = runner.run(
        [sys.executable, "-c", "import sys; sys.stdout.write('x' * 10000)"],
        timeout_seconds=2,
        output_limit_bytes=4_096,
        on_abort=lambda: aborted.append(True),
    )

    assert timeout.timed_out is True
    assert timeout.return_code is not None
    assert output.output_truncated is True
    assert len(output.stdout) + len(output.stderr) == 4_096
    assert aborted == [True, True]


def test_bounded_process_runner_emits_genuine_incremental_stream_chunks() -> None:
    chunks: list[tuple[str, bytes]] = []
    result = BoundedProcessRunner().run(
        [sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr)"],
        timeout_seconds=2,
        output_limit_bytes=4_096,
        on_output=lambda stream, content: chunks.append((stream, content)),
    )

    assert result.return_code == 0
    assert b"".join(content for stream, content in chunks if stream == "stdout") == result.stdout
    assert b"".join(content for stream, content in chunks if stream == "stderr") == result.stderr


def test_small_output_is_emitted_before_process_exit() -> None:
    received = threading.Event()
    runner = BoundedProcessRunner()
    thread = threading.Thread(
        target=lambda: runner.run(
            [sys.executable, "-u", "-c", "import time; print('ready', flush=True); time.sleep(2)"],
            timeout_seconds=5,
            output_limit_bytes=4_096,
            on_output=lambda _stream, _content: received.set(),
        )
    )
    thread.start()
    try:
        assert received.wait(timeout=4)
        assert thread.is_alive()
    finally:
        thread.join(timeout=6)
    assert not thread.is_alive()
