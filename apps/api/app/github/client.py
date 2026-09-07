import email.utils
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from urllib.parse import quote

import httpx2 as httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.config import Settings
from app.github.schemas import (
    GitHubBlob,
    GitHubCommit,
    GitHubInstallation,
    GitHubInstallationsResponse,
    GitHubIssue,
    GitHubOAuthToken,
    GitHubRepositoriesResponse,
    GitHubRepository,
    GitHubTree,
    GitHubUser,
    RateLimitMetadata,
)


class GitHubFailure(StrEnum):
    AUTHORIZATION_DENIED = "AUTHORIZATION_DENIED"
    CREDENTIAL_INVALID = "CREDENTIAL_INVALID"
    INSTALLATION_INACCESSIBLE = "INSTALLATION_INACCESSIBLE"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    RATE_LIMITED = "RATE_LIMITED"
    TIMEOUT = "TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"
    RESPONSE_INVALID = "RESPONSE_INVALID"


class GitHubClientError(Exception):
    def __init__(
        self,
        failure: GitHubFailure,
        *,
        retry_after_seconds: int | None = None,
    ) -> None:
        self.failure = failure
        self.retry_after_seconds = retry_after_seconds
        super().__init__(failure.value)


class GitHubRepositoryPage(BaseModel):
    response: GitHubRepositoriesResponse
    rate_limit: RateLimitMetadata


class GitHubIssuePage(BaseModel):
    issues: list[GitHubIssue]
    has_next: bool
    rate_limit: RateLimitMetadata


class GitHubClient:
    """Bounded GitHub HTTP adapter with typed responses and safe normalized failures."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._owned_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=settings.github_timeout_seconds,
            trust_env=False,
        )

    async def close(self) -> None:
        if self._owned_client:
            await self._client.aclose()

    def authorization_url(self, *, state: str, code_challenge: str) -> str:
        if self._settings.github_client_id is None or self._settings.github_callback_url is None:
            raise RuntimeError("GitHub authorization is not configured")
        query = httpx.QueryParams(
            {
                "client_id": self._settings.github_client_id,
                "redirect_uri": str(self._settings.github_callback_url),
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{str(self._settings.github_authorize_url)}?{query}"

    async def exchange_code(self, *, code: str, code_verifier: str) -> GitHubOAuthToken:
        return await self._token_request(
            {
                "client_id": self._required_client_id(),
                "client_secret": self._required_client_secret(),
                "code": code,
                "redirect_uri": str(self._settings.github_callback_url),
                "code_verifier": code_verifier,
            }
        )

    async def refresh_user_token(self, refresh_token: str) -> GitHubOAuthToken:
        return await self._token_request(
            {
                "client_id": self._required_client_id(),
                "client_secret": self._required_client_secret(),
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
        )

    async def _token_request(self, data: Mapping[str, str]) -> GitHubOAuthToken:
        response = await self._request(
            "POST",
            str(self._settings.github_token_url),
            data=data,
            headers={"Accept": "application/json"},
            authenticated=False,
        )
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            failure = (
                GitHubFailure.AUTHORIZATION_DENIED
                if payload["error"] == "access_denied"
                else GitHubFailure.CREDENTIAL_INVALID
            )
            raise GitHubClientError(failure)
        return self._parse(response, GitHubOAuthToken)

    async def get_user(self, access_token: str) -> GitHubUser:
        response = await self._api_request("GET", "/user", access_token)
        return self._parse(response, GitHubUser)

    async def list_installations(
        self, access_token: str
    ) -> tuple[list[GitHubInstallation], RateLimitMetadata]:
        installations: list[GitHubInstallation] = []
        total_count: int | None = None
        rate_limit = RateLimitMetadata()
        for page in range(1, self._settings.github_max_pages + 1):
            response = await self._api_request(
                "GET",
                "/user/installations",
                access_token,
                params={"per_page": 100, "page": page},
            )
            parsed = self._parse(response, GitHubInstallationsResponse)
            rate_limit = self._rate_limit(response.headers)
            if total_count is None:
                total_count = parsed.total_count
                if total_count > self._settings.github_max_pages * 100:
                    raise GitHubClientError(GitHubFailure.RESPONSE_INVALID)
            installations.extend(parsed.installations)
            if len(installations) >= parsed.total_count:
                return installations, rate_limit
            if not parsed.installations:
                raise GitHubClientError(GitHubFailure.RESPONSE_INVALID)
        raise GitHubClientError(GitHubFailure.RESPONSE_INVALID)

    async def list_repositories(
        self,
        access_token: str,
        *,
        installation_id: int,
        page: int,
        per_page: int,
    ) -> GitHubRepositoryPage:
        response = await self._api_request(
            "GET",
            f"/user/installations/{installation_id}/repositories",
            access_token,
            params={"per_page": per_page, "page": page},
        )
        return GitHubRepositoryPage(
            response=self._parse(response, GitHubRepositoriesResponse),
            rate_limit=self._rate_limit(response.headers),
        )

    async def get_repository(
        self, access_token: str, *, owner: str, repository: str
    ) -> GitHubRepository:
        response = await self._api_request(
            "GET",
            self._repository_path(owner, repository),
            access_token,
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        return self._parse(response, GitHubRepository)

    async def list_issues(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        page: int,
        per_page: int,
    ) -> GitHubIssuePage:
        response = await self._api_request(
            "GET",
            f"{self._repository_path(owner, repository)}/issues",
            access_token,
            params={"state": "open", "per_page": per_page, "page": page},
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        try:
            issues = TypeAdapter(list[GitHubIssue]).validate_python(response.json())
        except (ValueError, ValidationError) as exc:
            raise GitHubClientError(GitHubFailure.RESPONSE_INVALID) from exc
        if len(issues) > per_page:
            raise GitHubClientError(GitHubFailure.RESPONSE_INVALID)
        return GitHubIssuePage(
            issues=issues,
            has_next="next" in response.links,
            rate_limit=self._rate_limit(response.headers),
        )

    async def get_issue(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        issue_number: int,
    ) -> GitHubIssue:
        response = await self._api_request(
            "GET",
            f"{self._repository_path(owner, repository)}/issues/{issue_number}",
            access_token,
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        return self._parse(response, GitHubIssue)

    async def get_commit(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        ref: str,
    ) -> GitHubCommit:
        response = await self._api_request(
            "GET",
            f"{self._repository_path(owner, repository)}/commits/{quote(ref, safe='')}",
            access_token,
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        return self._parse(response, GitHubCommit)

    async def get_tree(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        tree_sha: str,
    ) -> GitHubTree:
        response = await self._api_request(
            "GET",
            f"{self._repository_path(owner, repository)}/git/trees/{quote(tree_sha, safe='')}",
            access_token,
            params={"recursive": "1"},
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        return self._parse(response, GitHubTree)

    async def get_blob(
        self,
        access_token: str,
        *,
        owner: str,
        repository: str,
        blob_sha: str,
    ) -> GitHubBlob:
        response = await self._api_request(
            "GET",
            f"{self._repository_path(owner, repository)}/git/blobs/{quote(blob_sha, safe='')}",
            access_token,
            not_found_failure=GitHubFailure.RESOURCE_NOT_FOUND,
        )
        return self._parse(response, GitHubBlob)

    async def _api_request(
        self,
        method: str,
        path: str,
        access_token: str,
        *,
        params: Mapping[str, str | int] | None = None,
        not_found_failure: GitHubFailure = GitHubFailure.INSTALLATION_INACCESSIBLE,
    ) -> httpx.Response:
        base = str(self._settings.github_api_base_url).rstrip("/")
        return await self._request(
            method,
            f"{base}{path}",
            params=params,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {access_token}",
                "X-GitHub-Api-Version": self._settings.github_api_version,
                "User-Agent": "issue-to-pr-agent",
            },
            authenticated=True,
            not_found_failure=not_found_failure,
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        authenticated: bool,
        headers: Mapping[str, str],
        data: Mapping[str, str] | None = None,
        params: Mapping[str, str | int] | None = None,
        not_found_failure: GitHubFailure = GitHubFailure.INSTALLATION_INACCESSIBLE,
    ) -> httpx.Response:
        try:
            response = await self._client.request(
                method,
                url,
                headers=headers,
                data=data,
                params=params,
            )
        except httpx.TimeoutException as exc:
            raise GitHubClientError(GitHubFailure.TIMEOUT) from exc
        except httpx.HTTPError as exc:
            raise GitHubClientError(GitHubFailure.UNAVAILABLE) from exc

        if response.status_code < 400:
            return response
        retry_after = self._retry_after(response.headers)
        if response.status_code == 401:
            raise GitHubClientError(GitHubFailure.CREDENTIAL_INVALID)
        if response.status_code in (403, 429):
            if response.status_code == 429 or response.headers.get("X-RateLimit-Remaining") == "0":
                raise GitHubClientError(GitHubFailure.RATE_LIMITED, retry_after_seconds=retry_after)
            failure = (
                GitHubFailure.CREDENTIAL_INVALID
                if not authenticated
                else GitHubFailure.INSTALLATION_INACCESSIBLE
            )
            raise GitHubClientError(failure)
        if response.status_code == 404:
            raise GitHubClientError(not_found_failure)
        if response.status_code >= 500:
            raise GitHubClientError(GitHubFailure.UNAVAILABLE, retry_after_seconds=retry_after)
        raise GitHubClientError(GitHubFailure.RESPONSE_INVALID)

    @staticmethod
    def _parse[T: BaseModel](response: httpx.Response, schema: type[T]) -> T:
        try:
            return schema.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise GitHubClientError(GitHubFailure.RESPONSE_INVALID) from exc

    @staticmethod
    def _retry_after(headers: Mapping[str, str]) -> int | None:
        raw = headers.get("Retry-After")
        if raw is None:
            return None
        try:
            return max(0, min(int(raw), 86_400))
        except ValueError:
            try:
                parsed = email.utils.parsedate_to_datetime(raw)
                seconds = int((parsed - datetime.now(UTC)).total_seconds())
                return max(0, min(seconds, 86_400))
            except (TypeError, ValueError, OverflowError):
                return None

    @staticmethod
    def _rate_limit(headers: Mapping[str, str]) -> RateLimitMetadata:
        remaining: int | None = None
        reset_at: datetime | None = None
        try:
            raw_remaining = headers.get("X-RateLimit-Remaining")
            remaining = int(raw_remaining) if raw_remaining is not None else None
        except ValueError:
            remaining = None
        try:
            raw_reset = headers.get("X-RateLimit-Reset")
            reset_at = (
                datetime.fromtimestamp(int(raw_reset), UTC) if raw_reset is not None else None
            )
        except (ValueError, OSError, OverflowError):
            reset_at = None
        return RateLimitMetadata(remaining=remaining, reset_at=reset_at)

    def _required_client_id(self) -> str:
        if self._settings.github_client_id is None:
            raise RuntimeError("GITHUB_CLIENT_ID is not configured")
        return self._settings.github_client_id

    def _required_client_secret(self) -> str:
        if self._settings.github_client_secret is None:
            raise RuntimeError("GITHUB_CLIENT_SECRET is not configured")
        return self._settings.github_client_secret.get_secret_value()

    @staticmethod
    def _repository_path(owner: str, repository: str) -> str:
        return f"/repos/{quote(owner, safe='')}/{quote(repository, safe='')}"
