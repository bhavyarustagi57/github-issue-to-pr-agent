"""Publication HTTP boundary and request-policy tests without live GitHub mutations."""

import uuid
from typing import Any, cast

import httpx2 as httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.github.client import GitHubClient
from app.github.publication import PublicationAdapter
from app.main import create_app
from app.publication.contracts import PublicationFailure, PublicationRequest


@pytest.mark.parametrize(
    "field", ["repository_id", "branch", "commit", "files", "approved", "command"]
)
def test_publication_request_rejects_browser_authority(field: str) -> None:
    with pytest.raises(ValidationError):
        PublicationRequest.model_validate({"approval_id": str(uuid.uuid4()), field: "untrusted"})


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "code", "retry"),
    [
        (401, "GITHUB_CREDENTIAL_INVALID", False),
        (403, "GITHUB_WRITE_FORBIDDEN", False),
        (429, "GITHUB_RATE_LIMITED", True),
        (500, "GITHUB_WRITE_AMBIGUOUS", True),
        (422, "GITHUB_REF_OR_PR_CONFLICT", False),
        (302, "GITHUB_PUBLICATION_POLICY", False),
    ],
)
async def test_safe_failure_normalization(status: int, code: str, retry: bool) -> None:
    from types import SimpleNamespace

    async def fence() -> None:
        pass

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(status, text="secret-response-sentinel")
        )
    ) as http:
        adapter = PublicationAdapter(
            GitHubClient(Settings(), http),
            cast(
                Any,
                SimpleNamespace(
                    access_token="test-token",
                    repository=SimpleNamespace(owner="owner", name="repo"),
                ),
            ),
            fence,
        )
        with pytest.raises(PublicationFailure) as caught:
            await adapter.request(
                "POST", "/git/refs", {"ref": "refs/heads/example", "sha": "a" * 40}
            )
        assert caught.value.code == code and caught.value.retryable is retry
        assert "sentinel" not in str(caught.value)


@pytest.mark.anyio
async def test_write_without_fence_never_reaches_http() -> None:
    from types import SimpleNamespace

    calls: list[str] = []

    def receive(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as http:
        adapter = PublicationAdapter(
            GitHubClient(Settings(), http),
            cast(
                Any,
                SimpleNamespace(
                    access_token="test-token",
                    repository=SimpleNamespace(owner="owner", name="repo"),
                ),
            ),
        )
        with pytest.raises(PublicationFailure, match="WRITE_FENCE_REQUIRED"):
            await adapter.request("POST", "/pulls", {})
    assert not calls


@pytest.mark.anyio
async def test_publication_api_origin_headers_and_no_general_proxy() -> None:
    app = create_app(settings=Settings.model_validate({"web_origin": "http://localhost:3000"}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as http:
        path = f"/api/v1/runs/{uuid.uuid4()}/pull-request"
        assert (await http.get(path)).status_code == 503
        assert (await http.post(path, json={"approval_id": str(uuid.uuid4())})).status_code == 422
        denied = await http.post(
            path,
            json={"approval_id": str(uuid.uuid4())},
            headers={
                "If-Match": "1",
                "Idempotency-Key": "publication-key",
                "Origin": "http://hostile.example",
            },
        )
        assert denied.status_code == 403
        assert (await http.post("/api/v1/github/create-branch", json={})).status_code == 404
