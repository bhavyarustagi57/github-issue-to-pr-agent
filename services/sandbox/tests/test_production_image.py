from __future__ import annotations

from pathlib import Path

DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile"


def test_production_image_sources_and_toolchain_are_immutable() -> None:
    content = DOCKERFILE.read_text(encoding="utf-8")

    assert "ARG BASE_IMAGE" not in content
    assert "FROM docker.io/library/node:24.20.0-bookworm-slim@sha256:" in content
    assert "FROM docker.io/library/python:3.13.15-slim-bookworm@sha256:" in content
    assert "pnpm/-/pnpm-9.15.9.tgz" in content
    assert "ADD --checksum=sha256:" in content
    assert "npm install --global --ignore-scripts /tmp/pnpm.tgz" in content
    assert "libatomic.so.1*" in content
    assert "libstdc++.so.6*" in content
    assert "libgcc_s.so.1" in content
    assert "python --version && node --version && npm --version && pnpm --version" in content


def test_production_image_preserves_non_root_target_and_contains_no_secret_inputs() -> None:
    content = DOCKERFILE.read_text(encoding="utf-8")

    assert "USER 65532:65532" in content
    assert 'ENTRYPOINT ["python", "/opt/issue-to-pr/idle.py"]' in content
    for forbidden in (
        "OPENAI_API_KEY",
        "GITHUB_CLIENT_SECRET",
        "DATABASE_URL",
        "REDIS_URL",
        "APP_SESSION_SECRET",
        "SANDBOX_CONTROL_TOKEN",
    ):
        assert forbidden not in content
