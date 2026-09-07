from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator

import httpx

from app.implementation.contracts import (
    DiscoveredCommand,
    DiscoveryResult,
    SandboxCommandFinal,
    SandboxExecutionIdentity,
    SandboxOutputChunk,
)


class SandboxControlError(RuntimeError):
    pass


class SandboxControlClient:
    """Typed client for the separately deployed sandbox control boundary."""

    def __init__(self, base_url: str, token: str, *, timeout_seconds: float = 120) -> None:
        self.client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout_seconds,
            trust_env=False,
            follow_redirects=False,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def ping(self) -> None:
        """Check sandbox-control process reachability without sending credentials or work."""
        response = await self.client.get("/health")
        self._require_success(response)
        if response.json() != {"status": "ok"}:
            raise SandboxControlError("SANDBOX_RESPONSE_INVALID")

    async def create(self, identity: SandboxExecutionIdentity, source_archive: bytes) -> None:
        response = await self.client.post(
            "/internal/v1/sessions",
            headers=self._identity_headers(identity),
            content=source_archive,
        )
        self._require_success(response)

    async def apply_proposal(
        self, identity: SandboxExecutionIdentity, proposal: dict[str, object]
    ) -> str:
        response = await self.client.post(
            f"/internal/v1/sessions/{identity.session_id}/proposal",
            headers=self._identity_headers(identity),
            json=proposal,
        )
        self._require_success(response)
        value = response.json().get("proposal_digest")
        if not isinstance(value, str) or len(value) != 64:
            raise SandboxControlError("SANDBOX_RESPONSE_INVALID")
        return value

    async def discover(self, identity: SandboxExecutionIdentity) -> DiscoveryResult:
        response = await self.client.get(
            f"/internal/v1/sessions/{identity.session_id}/discovery",
            headers=self._identity_headers(identity),
        )
        self._require_success(response)
        return DiscoveryResult.model_validate(response.json())

    async def execute(
        self,
        identity: SandboxExecutionIdentity,
        command: DiscoveredCommand,
        *,
        allow_elevated_install: bool,
    ) -> AsyncIterator[SandboxOutputChunk | SandboxCommandFinal]:
        async with self.client.stream(
            "POST",
            f"/internal/v1/sessions/{identity.session_id}/commands",
            headers=self._identity_headers(identity),
            json={
                "command": command.model_dump(mode="json"),
                "allow_elevated_install": allow_elevated_install,
            },
        ) as response:
            self._require_success(response)
            async for line in response.aiter_lines():
                if not line:
                    continue
                payload = json.loads(line)
                if payload.get("type") == "output":
                    yield SandboxOutputChunk.model_validate(payload)
                elif payload.get("type") == "final":
                    yield SandboxCommandFinal.model_validate(payload)
                else:
                    raise SandboxControlError("SANDBOX_STREAM_INVALID")

    async def cleanup(self, identity: SandboxExecutionIdentity) -> None:
        response = await self.client.delete(
            f"/internal/v1/sessions/{identity.session_id}",
            headers=self._identity_headers(identity),
        )
        self._require_success(response)

    async def read_workspace(
        self, identity: SandboxExecutionIdentity, manifest: list[str], selected: list[str]
    ) -> dict[str, object]:
        response = await self.client.post(
            f"/internal/v1/sessions/{identity.session_id}/workspace-read",
            headers=self._identity_headers(identity),
            json={"manifest": manifest, "selected": selected},
        )
        self._require_success(response)
        value = response.json()
        if not isinstance(value, dict):
            raise SandboxControlError("SANDBOX_RESPONSE_INVALID")
        return value

    @staticmethod
    def decode_chunk(chunk: SandboxOutputChunk) -> bytes:
        return base64.b64decode(chunk.content_base64.encode("ascii"), validate=True)

    @staticmethod
    def _identity_headers(identity: SandboxExecutionIdentity) -> dict[str, str]:
        return {
            "X-Sandbox-Session-ID": str(identity.session_id),
            "X-Sandbox-Run-ID": str(identity.run_id),
            "X-Sandbox-Repository-ID": str(identity.repository_id),
            "X-Sandbox-Preparation-ID": str(identity.preparation_id),
            "X-Sandbox-Base-Branch": identity.base_branch,
            "X-Sandbox-Base-SHA": identity.base_sha,
            "X-Sandbox-Source-SHA256": identity.source_archive_sha256,
        }

    @staticmethod
    def _require_success(response: httpx.Response) -> None:
        if response.status_code < 200 or response.status_code >= 300:
            raise SandboxControlError("SANDBOX_CONTROL_FAILED")
