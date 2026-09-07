import base64
import json

import httpx2 as httpx
import pytest

from app.core.config import AppEnvironment, Settings
from app.github.client import GitHubClient, GitHubClientError, GitHubFailure


def github_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": AppEnvironment.TEST,
            "github_client_id": "client-id",
            "github_client_secret": "client-secret-marker",
            "github_callback_url": "http://127.0.0.1:8000/api/v1/github/callback",
        }
    )


@pytest.mark.anyio
async def test_token_exchange_uses_body_pkce_and_never_query_secrets() -> None:
    observed: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["body"] = request.content.decode("utf-8")
        return httpx.Response(
            200,
            json={
                "access_token": "ghu_access_marker",
                "token_type": "bearer",
                "expires_in": 28800,
                "refresh_token": "ghr_refresh_marker",
                "refresh_token_expires_in": 15897600,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = GitHubClient(github_settings(), http)
        token = await client.exchange_code(code="callback-code", code_verifier="pkce-verifier")

    assert token.access_token == "ghu_access_marker"
    assert "client-secret-marker" not in observed["url"]
    assert "callback-code" not in observed["url"]
    assert "client_secret=client-secret-marker" in observed["body"]
    assert "code_verifier=pkce-verifier" in observed["body"]


@pytest.mark.anyio
async def test_repository_page_is_typed_and_preserves_safe_rate_limit_metadata() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer ghu_token"
        assert request.url.params["per_page"] == "2"
        assert request.url.params["page"] == "3"
        return httpx.Response(
            200,
            headers={"X-RateLimit-Remaining": "41", "X-RateLimit-Reset": "2000000000"},
            json={
                "total_count": 7,
                "repositories": [
                    {
                        "id": 101,
                        "node_id": "R_101",
                        "name": "private-repo",
                        "owner": {"login": "octo-org"},
                        "private": True,
                        "archived": False,
                        "default_branch": "main",
                        "permissions": {"pull": True, "push": False},
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        page = await GitHubClient(github_settings(), http).list_repositories(
            "ghu_token", installation_id=88, page=3, per_page=2
        )

    assert page.response.total_count == 7
    assert page.response.repositories[0].private is True
    assert page.rate_limit.remaining == 41


@pytest.mark.anyio
async def test_issue_reads_are_typed_paginated_and_preserve_pull_request_marker() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/repos/private-owner/private-repo/issues"
        assert request.url.params["state"] == "open"
        assert request.url.params["per_page"] == "2"
        assert request.url.params["page"] == "1"
        return httpx.Response(
            200,
            headers={
                "Link": '<https://api.github.com/repositories/1/issues?page=2>; rel="next"',
                "X-RateLimit-Remaining": "40",
            },
            json=[
                {
                    "id": 201,
                    "node_id": "I_201",
                    "number": 7,
                    "title": "Real issue",
                    "body": "Bounded issue body",
                    "state": "open",
                    "state_reason": None,
                    "user": {"login": "octocat"},
                    "labels": [{"name": "bug"}],
                    "locked": False,
                    "comments": 2,
                    "created_at": "2026-08-30T10:00:00Z",
                    "updated_at": "2026-08-31T10:00:00Z",
                    "closed_at": None,
                },
                {
                    "id": 202,
                    "node_id": "I_202",
                    "number": 8,
                    "title": "Pull request entry",
                    "body": None,
                    "state": "open",
                    "user": {"login": "octocat"},
                    "labels": [],
                    "locked": False,
                    "comments": 0,
                    "created_at": "2026-08-30T10:00:00Z",
                    "updated_at": "2026-08-31T10:00:00Z",
                    "closed_at": None,
                    "pull_request": {"url": "https://api.github.test/pulls/8"},
                },
            ],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        page = await GitHubClient(github_settings(), http).list_issues(
            "ghu_token",
            owner="private-owner",
            repository="private-repo",
            page=1,
            per_page=2,
        )

    assert page.has_next is True
    assert page.rate_limit.remaining == 40
    assert page.issues[0].pull_request is None
    assert page.issues[1].pull_request is not None


@pytest.mark.anyio
async def test_single_issue_and_default_branch_commit_are_typed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/7"):
            return httpx.Response(
                200,
                json={
                    "id": 201,
                    "node_id": "I_201",
                    "number": 7,
                    "title": "Real issue",
                    "body": "Issue body",
                    "state": "open",
                    "user": {"login": "octocat"},
                    "labels": [{"name": "bug"}],
                    "locked": False,
                    "comments": 0,
                    "created_at": "2026-08-30T10:00:00Z",
                    "updated_at": "2026-08-31T10:00:00Z",
                    "closed_at": None,
                },
            )
        assert request.url.path.endswith("/commits/main")
        return httpx.Response(200, json={"sha": "a" * 40})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = GitHubClient(github_settings(), http)
        issue = await client.get_issue(
            "ghu_token", owner="private-owner", repository="private-repo", issue_number=7
        )
        commit = await client.get_commit(
            "ghu_token", owner="private-owner", repository="private-repo", ref="main"
        )

    assert issue.number == 7
    assert commit.sha == "a" * 40


@pytest.mark.anyio
async def test_exact_sha_tree_and_blob_reads_are_typed_and_read_only() -> None:
    content = b"export const fixture = true;"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer ghu_token"
        if "/git/trees/" in request.url.path:
            assert request.url.path.endswith("/git/trees/" + "a" * 40)
            assert request.url.params["recursive"] == "1"
            return httpx.Response(
                200,
                json={
                    "sha": "b" * 40,
                    "truncated": False,
                    "tree": [
                        {
                            "path": "src/index.ts",
                            "mode": "100644",
                            "type": "blob",
                            "sha": "c" * 40,
                            "size": len(content),
                        }
                    ],
                },
            )
        assert request.url.path.endswith("/git/blobs/" + "c" * 40)
        return httpx.Response(
            200,
            json={
                "content": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
                "sha": "c" * 40,
                "size": len(content),
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = GitHubClient(github_settings(), http)
        tree = await client.get_tree(
            "ghu_token",
            owner="private-owner",
            repository="private-repo",
            tree_sha="a" * 40,
        )
        blob = await client.get_blob(
            "ghu_token",
            owner="private-owner",
            repository="private-repo",
            blob_sha=tree.tree[0].sha,
        )

    assert tree.sha == "b" * 40
    assert tree.truncated is False
    assert tree.tree[0].path == "src/index.ts"
    assert blob.size == len(content)


@pytest.mark.anyio
async def test_missing_issue_is_a_resource_not_found_failure() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"message": "not found and not exposed"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(GitHubClientError) as caught:
            await GitHubClient(github_settings(), http).get_issue(
                "ghu_token", owner="private-owner", repository="private-repo", issue_number=7
            )

    assert caught.value.failure is GitHubFailure.RESOURCE_NOT_FOUND
    assert "not exposed" not in str(caught.value)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "headers", "failure"),
    [
        (401, {}, GitHubFailure.CREDENTIAL_INVALID),
        (403, {"X-RateLimit-Remaining": "0", "Retry-After": "12"}, GitHubFailure.RATE_LIMITED),
        (404, {}, GitHubFailure.INSTALLATION_INACCESSIBLE),
        (503, {}, GitHubFailure.UNAVAILABLE),
    ],
)
async def test_github_http_failures_are_normalized_without_response_body(
    status: int, headers: dict[str, str], failure: GitHubFailure
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status,
            headers=headers,
            content=b"provider-token-and-private-header-marker",
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(GitHubClientError) as caught:
            await GitHubClient(github_settings(), http).get_user("ghu_secret")

    assert caught.value.failure is failure
    assert "provider-token" not in str(caught.value)
    if failure is GitHubFailure.RATE_LIMITED:
        assert caught.value.retry_after_seconds == 12


@pytest.mark.anyio
async def test_timeout_and_malformed_provider_response_are_normalized() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("sensitive timeout marker", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler)) as http:
        with pytest.raises(GitHubClientError) as timeout:
            await GitHubClient(github_settings(), http).get_user("ghu_secret")
    assert timeout.value.failure is GitHubFailure.TIMEOUT
    assert "sensitive" not in str(timeout.value)

    def malformed_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps({"id": "not-an-integer"}).encode())

    async with httpx.AsyncClient(transport=httpx.MockTransport(malformed_handler)) as http:
        with pytest.raises(GitHubClientError) as malformed:
            await GitHubClient(github_settings(), http).get_user("ghu_secret")
    assert malformed.value.failure is GitHubFailure.RESPONSE_INVALID


@pytest.mark.anyio
async def test_oauth_error_body_is_normalized_without_exposing_description() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"error": "bad_verification_code", "error_description": "secret marker"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(GitHubClientError) as caught:
            await GitHubClient(github_settings(), http).exchange_code(
                code="bad-code", code_verifier="verifier"
            )

    assert caught.value.failure is GitHubFailure.CREDENTIAL_INVALID
    assert "secret marker" not in str(caught.value)
