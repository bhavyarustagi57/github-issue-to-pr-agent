from __future__ import annotations

import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxInspection, SandboxStatus
from issue_pr_sandbox.control_service import create_control_app
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.execution import discover_node_commands
from issue_pr_sandbox.runner import SandboxRunner
from issue_pr_sandbox.settings import SandboxSettings


def control_app() -> FastAPI:
    settings = SandboxSettings.from_env(
        {
            "SANDBOX_IMAGE": f"sha256:{'a' * 64}",
            "SANDBOX_ENV": "test",
            "SANDBOX_OCI_RUNTIME": "runc",
            "SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME": "1",
        }
    )
    return create_control_app(settings, "sandbox-control-test-token-123456")


def test_control_service_requires_server_token_before_backend_contact() -> None:
    with TestClient(control_app()) as client:
        response = client.post("/internal/v1/sessions", content=b"not-an-archive")
    assert response.status_code == 401
    assert response.json() == {"detail": "SANDBOX_CONTROL_UNAUTHORIZED"}


def test_control_service_health_is_lightweight_and_does_not_contact_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        SandboxRunner,
        "inspect",
        lambda *args: (_ for _ in ()).throw(AssertionError("backend contacted")),
    )
    with TestClient(control_app()) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_control_service_has_no_browser_cors_or_public_docs_surface() -> None:
    with TestClient(control_app()) as client:
        docs = client.get("/docs")
        preflight = client.options(
            "/internal/v1/sessions",
            headers={"Origin": "https://attacker.example"},
        )
    assert docs.status_code == 404
    assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.parametrize(
    "argv,cwd",
    [
        (["sh", "-c", "env"], "."),
        (["npm", "test; curl attacker"], "."),
        (["npm", "test"], ".."),
        (["npm", "test"], "C:/host"),
        (["npm", "test"], "/etc"),
    ],
)
def test_invalid_command_request_never_reaches_execution(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], cwd: str
) -> None:
    monkeypatch.setattr(
        SandboxRunner,
        "inspect",
        lambda self, identity: SandboxInspection(
            identity, "fixture", SandboxStatus.RUNNING, True, True, "b" * 64
        ),
    )

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("Invalid request reached execution")

    monkeypatch.setattr(SandboxRunner, "execute_command", forbidden)
    headers = {
        "Authorization": "Bearer sandbox-control-test-token-123456",
        "X-Sandbox-Run-ID": str(uuid.uuid4()),
        "X-Sandbox-Repository-ID": str(uuid.uuid4()),
        "X-Sandbox-Preparation-ID": str(uuid.uuid4()),
        "X-Sandbox-Base-Branch": "main",
        "X-Sandbox-Base-SHA": "a" * 40,
        "X-Sandbox-Source-SHA256": "b" * 64,
    }
    with TestClient(control_app()) as client:
        response = client.post(
            f"/internal/v1/sessions/{uuid.uuid4()}/commands",
            headers=headers,
            json={
                "command": {
                    "kind": "TEST",
                    "argv": argv,
                    "cwd": cwd,
                    "classification": "SAFE_DEFAULT",
                },
                "allow_elevated_install": False,
            },
        )
    assert response.status_code == 400
    assert response.json() == {"detail": "SANDBOX_COMMAND_INVALID"}


def test_denied_install_streams_a_canonical_non_execution_outcome(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        SandboxRunner,
        "inspect",
        lambda self, identity: SandboxInspection(
            identity, "fixture-container", SandboxStatus.RUNNING, True, True, "b" * 64
        ),
    )
    discovery = discover_node_commands(
        {"package.json": b'{"scripts":{}}', "package-lock.json": b"controlled-lock"}
    )
    monkeypatch.setattr(SandboxRunner, "discover_commands", lambda self, session: discovery)

    def denied(*args: object, **kwargs: object) -> None:
        assert kwargs["allow_elevated_install"] is False
        raise SandboxError(
            SandboxFailureCode.COMMAND_POLICY_DENIED,
            retryable=False,
            safe_message="Dependency installation is denied.",
        )

    monkeypatch.setattr(SandboxRunner, "execute_command", denied)
    headers = {
        "Authorization": "Bearer sandbox-control-test-token-123456",
        "X-Sandbox-Run-ID": str(uuid.uuid4()),
        "X-Sandbox-Repository-ID": str(uuid.uuid4()),
        "X-Sandbox-Preparation-ID": str(uuid.uuid4()),
        "X-Sandbox-Base-Branch": "main",
        "X-Sandbox-Base-SHA": "a" * 40,
        "X-Sandbox-Source-SHA256": "b" * 64,
    }
    with TestClient(control_app()) as client:
        response = client.post(
            f"/internal/v1/sessions/{uuid.uuid4()}/commands",
            headers=headers,
            json={
                "command": {
                    "kind": "INSTALL",
                    "argv": ["npm", "ci"],
                    "cwd": ".",
                    "classification": "ELEVATED",
                },
                "allow_elevated_install": False,
            },
        )
    assert response.status_code == 200
    assert [json.loads(line) for line in response.text.splitlines()] == [
        {
            "type": "final",
            "exit_code": None,
            "duration_ms": 0,
            "timed_out": False,
            "output_truncated": False,
            "stdout_bytes": 0,
            "stderr_bytes": 0,
            "failure_code": "SANDBOX_COMMAND_POLICY_DENIED",
        }
    ]
