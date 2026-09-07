from __future__ import annotations

import hashlib
import uuid

import pytest
from conftest import source_archive
from issue_pr_sandbox.contracts import SandboxFailureCode, SandboxIdentity, SandboxPolicy
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.settings import SandboxSettings


def test_identity_requires_exact_full_sha_and_source_digest() -> None:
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

    assert identity.labels()["com.issue-to-pr.base-sha"] == "a" * 40
    with pytest.raises(ValueError, match="full lowercase"):
        SandboxIdentity(
            session_id=identity.session_id,
            run_id=identity.run_id,
            repository_id=identity.repository_id,
            preparation_id=identity.preparation_id,
            base_branch="main",
            base_sha="HEAD",
            source_archive_sha256=identity.source_archive_sha256,
        )


def test_policy_rejects_unbounded_and_network_enabled_values() -> None:
    with pytest.raises(ValueError, match="operation timeout"):
        SandboxPolicy(operation_timeout_seconds=0)
    with pytest.raises(ValueError, match="memory"):
        SandboxPolicy(memory_bytes=4_096)


def test_settings_require_pinned_image_and_hardened_production_runtime() -> None:
    base = {
        "SANDBOX_IMAGE": f"registry.example/runner@sha256:{'b' * 64}",
        "SANDBOX_ENV": "production",
    }
    settings = SandboxSettings.from_env(base)
    assert settings.runtime == "runsc"
    assert settings.policy.network.value == "DISABLED"

    with pytest.raises(SandboxError) as mutable_image:
        SandboxSettings.from_env({**base, "SANDBOX_IMAGE": "runner:latest"})
    assert mutable_image.value.code is SandboxFailureCode.CONFIGURATION_INVALID

    with pytest.raises(SandboxError) as ordinary_runtime:
        SandboxSettings.from_env({**base, "SANDBOX_OCI_RUNTIME": "runc"})
    assert ordinary_runtime.value.code is SandboxFailureCode.CONFIGURATION_INVALID


def test_unhardened_runtime_requires_explicit_nonproduction_opt_in() -> None:
    settings = SandboxSettings.from_env(
        {
            "SANDBOX_IMAGE": f"local/runner@sha256:{'c' * 64}",
            "SANDBOX_ENV": "test",
            "SANDBOX_OCI_RUNTIME": "runc",
            "SANDBOX_ALLOW_UNHARDENED_LOCAL_RUNTIME": "1",
        }
    )
    assert settings.allow_unhardened_local_runtime is True


def test_invalid_limit_is_normalized_as_configuration_failure() -> None:
    with pytest.raises(SandboxError) as caught:
        SandboxSettings.from_env(
            {
                "SANDBOX_IMAGE": f"local/runner@sha256:{'c' * 64}",
                "SANDBOX_OPERATION_TIMEOUT_SECONDS": "999999",
            }
        )

    assert caught.value.code is SandboxFailureCode.CONFIGURATION_INVALID
