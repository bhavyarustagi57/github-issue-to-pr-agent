import uuid
from datetime import UTC, datetime
from typing import cast

from fastapi.testclient import TestClient

from app.core.config import AppEnvironment, Settings
from app.core.errors import APIError
from app.db.session import Database
from app.github.client import GitHubClientError, GitHubFailure
from app.github.schemas import (
    IssueDetail,
    IssueListResponse,
    IssuePreparationResponse,
    IssueSummary,
    PageMetadata,
    RateLimitMetadata,
    RepositoryListResponse,
    RepositorySummary,
    SessionResponse,
    SessionUser,
)
from app.github.service import (
    CallbackResult,
    ConnectStart,
    GitHubConnectionService,
    PreparationResult,
)
from app.main import create_app
from app.redis_runtime import RedisRuntime


class NoopDatabase(Database):
    def __init__(self) -> None:
        super().__init__(None, 0.1)

    async def dispose(self) -> None:
        return None


class NoopRedis(RedisRuntime):
    def __init__(self) -> None:
        super().__init__(None, namespace="test", timeout_seconds=0.1)

    async def dispose(self) -> None:
        return None


class FakeGitHubService:
    def __init__(self) -> None:
        self.settings = Settings.model_validate(
            {
                "app_env": AppEnvironment.TEST,
                "web_origin": "http://localhost:3000",
            }
        )
        self.repository_calls: list[tuple[str | None, int, str | None]] = []
        self.issue_calls: list[tuple[str | None, uuid.UUID, int | None]] = []
        self.preparation_calls = 0

    async def close(self) -> None:
        return None

    def start_connect(self) -> ConnectStart:
        return ConnectStart(
            authorization_url=(
                "https://github.com/login/oauth/authorize?client_id=public-id"
                "&state=public-state&code_challenge=public-challenge"
            ),
            transaction_cookie="sealed-transaction-marker",
        )

    def validate_oauth_transaction(self, state: str, transaction_cookie: str) -> str:
        if state != "public-state" or transaction_cookie != "sealed-transaction-marker":
            raise APIError(
                status_code=401,
                code="OAUTH_STATE_INVALID",
                message="The GitHub authorization transaction is invalid or expired.",
            )
        return "verifier"

    async def complete_callback(
        self, *, code: str, state: str, transaction_cookie: str
    ) -> CallbackResult:
        self.validate_oauth_transaction(state, transaction_cookie)
        if code != "provider-code":
            raise AssertionError("unexpected callback code")
        return CallbackResult(
            session_token="opaque-application-session",
            redirect_url="http://localhost:3000/?github_status=connected",
        )

    async def session_summary(self, session_token: str | None) -> SessionResponse:
        if session_token != "opaque-application-session":
            raise APIError(
                status_code=401,
                code="AUTHENTICATION_REQUIRED",
                message="Authentication is required.",
            )
        return SessionResponse(
            authenticated=True,
            user=SessionUser(
                id=uuid.UUID("00000000-0000-0000-0000-000000000111"),
                github_user_id=1234,
                github_login="octocat",
                display_name="The Octocat",
            ),
            github_connected=True,
            installation_count=1,
        )

    async def list_repositories(
        self, session_token: str | None, *, limit: int, cursor: str | None
    ) -> RepositoryListResponse:
        if session_token != "opaque-application-session":
            raise APIError(
                status_code=401,
                code="AUTHENTICATION_REQUIRED",
                message="Authentication is required.",
            )
        self.repository_calls.append((session_token, limit, cursor))
        return RepositoryListResponse(
            items=[
                RepositorySummary(
                    id=uuid.UUID("00000000-0000-0000-0000-000000000222"),
                    installation_id=uuid.UUID("00000000-0000-0000-0000-000000000333"),
                    owner="private-owner",
                    name="authorized-private-repository",
                    is_private=True,
                    is_archived=False,
                    default_branch="main",
                    permissions={"pull": True, "push": False},
                    last_synced_at=datetime(2026, 8, 30, tzinfo=UTC),
                )
            ],
            page=PageMetadata(next_cursor="signed-next-cursor", has_more=True),
            rate_limit=RateLimitMetadata(remaining=42),
        )

    async def list_issues(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        *,
        limit: int,
        cursor: str | None,
    ) -> IssueListResponse:
        self._require_session(session_token)
        self.issue_calls.append((session_token, repository_id, None))
        return IssueListResponse(
            items=[self._issue_summary(repository_id)],
            page=PageMetadata(next_cursor="signed-issue-cursor", has_more=True),
            rate_limit=RateLimitMetadata(remaining=41),
        )

    async def get_issue(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        issue_number: int,
    ) -> IssueDetail:
        self._require_session(session_token)
        self.issue_calls.append((session_token, repository_id, issue_number))
        return IssueDetail(
            **self._issue_summary(repository_id).model_dump(), body="A real issue body"
        )

    async def prepare_issue(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        issue_number: int,
        *,
        idempotency_key: str,
    ) -> PreparationResult:
        self._require_session(session_token)
        assert idempotency_key == "prepare-key-123"
        self.preparation_calls += 1
        self.issue_calls.append((session_token, repository_id, issue_number))
        return PreparationResult(
            preparation=IssuePreparationResponse(
                id=uuid.UUID("00000000-0000-0000-0000-000000000444"),
                repository_id=repository_id,
                github_issue_id=7001,
                github_issue_node_id="I_7001",
                issue_number=issue_number,
                issue_title="A real issue",
                issue_body="A real issue body",
                issue_state="OPEN",
                issue_state_reason=None,
                issue_author_login="octocat",
                issue_labels=["bug"],
                issue_created_at=datetime(2026, 8, 30, tzinfo=UTC),
                issue_updated_at=datetime(2026, 8, 31, tzinfo=UTC),
                issue_closed_at=None,
                base_branch="main",
                base_sha="a" * 40,
                captured_at=datetime(2026, 8, 31, tzinfo=UTC),
                version=1,
                created_at=datetime(2026, 8, 31, tzinfo=UTC),
            ),
            created=self.preparation_calls == 1,
        )

    @staticmethod
    def _require_session(session_token: str | None) -> None:
        if session_token != "opaque-application-session":
            raise APIError(
                status_code=401,
                code="AUTHENTICATION_REQUIRED",
                message="Authentication is required.",
            )

    @staticmethod
    def _issue_summary(repository_id: uuid.UUID) -> IssueSummary:
        return IssueSummary(
            repository_id=repository_id,
            github_issue_id=7001,
            number=7,
            title="A real issue",
            state="open",
            state_reason=None,
            author_login="octocat",
            labels=["bug"],
            is_locked=False,
            comments_count=1,
            created_at=datetime(2026, 8, 30, tzinfo=UTC),
            updated_at=datetime(2026, 8, 31, tzinfo=UTC),
            closed_at=None,
        )


def github_client() -> tuple[TestClient, FakeGitHubService]:
    service = FakeGitHubService()
    app = create_app(
        settings=service.settings,
        database=NoopDatabase(),
        redis=NoopRedis(),
        github_service=cast(GitHubConnectionService, service),
    )
    return TestClient(app, raise_server_exceptions=False), service


def test_top_level_connect_sets_transaction_cookie_and_redirects_to_github() -> None:
    client, _ = github_client()
    with client:
        response = client.get("/api/v1/github/connect", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == (
        "https://github.com/login/oauth/authorize?client_id=public-id"
        "&state=public-state&code_challenge=public-challenge"
    )
    cookie = response.headers["set-cookie"]
    assert "issue_to_pr_github_oauth=sealed-transaction-marker" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/v1/github/callback" in cookie
    assert "Max-Age=600" in cookie
    assert "Secure" not in cookie
    assert "client_secret" not in response.text.lower()


def test_top_level_connect_cookie_is_secure_in_production() -> None:
    client, service = github_client()
    service.settings = service.settings.model_copy(update={"app_env": AppEnvironment.PRODUCTION})
    with client:
        response = client.get("/api/v1/github/connect", follow_redirects=False)

    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/v1/github/callback" in cookie


def test_post_connect_remains_compatible_for_non_browser_clients() -> None:
    client, _ = github_client()
    with client:
        response = client.post("/api/v1/github/connect")

    assert response.status_code == 200
    assert response.json() == {
        "authorization_url": (
            "https://github.com/login/oauth/authorize?client_id=public-id"
            "&state=public-state&code_challenge=public-challenge"
        )
    }
    cookie = response.headers["set-cookie"]
    assert "issue_to_pr_github_oauth=sealed-transaction-marker" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "client_secret" not in response.text.lower()


def test_callback_requires_oauth_transaction_cookie() -> None:
    client, _ = github_client()
    with client:
        response = client.get(
            "/api/v1/github/callback?code=provider-code&state=public-state",
            follow_redirects=False,
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "OAUTH_STATE_INVALID"


def test_top_level_navigation_cookie_round_trip_completes_exact_callback() -> None:
    client, _ = github_client()
    with client:
        started = client.get("/api/v1/github/connect", follow_redirects=False)
        completed = client.get(
            "/api/v1/github/callback?code=provider-code&state=public-state",
            follow_redirects=False,
        )

    assert started.status_code == 303
    assert completed.status_code == 303
    assert completed.headers["location"] == "http://localhost:3000/?github_status=connected"
    assert "issue_to_pr_session=opaque-application-session" in completed.headers["set-cookie"]


def test_callback_rejects_bad_state_and_establishes_opaque_http_only_session() -> None:
    client, _ = github_client()
    with client:
        client.cookies.set("issue_to_pr_github_oauth", "sealed-transaction-marker")
        bad = client.get(
            "/api/v1/github/callback?code=provider-code&state=wrong-state",
            follow_redirects=False,
        )
        good = client.get(
            "/api/v1/github/callback?code=provider-code&state=public-state",
            follow_redirects=False,
        )

    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "OAUTH_STATE_INVALID"
    assert good.status_code == 303
    assert good.headers["location"] == "http://localhost:3000/?github_status=connected"
    cookie = good.headers["set-cookie"]
    assert "issue_to_pr_session=opaque-application-session" in cookie
    assert "HttpOnly" in cookie
    assert "ghu_" not in good.text


def test_denied_callback_is_state_validated_and_redirected_without_session() -> None:
    client, _ = github_client()
    with client:
        client.cookies.set("issue_to_pr_github_oauth", "sealed-transaction-marker")
        response = client.get(
            "/api/v1/github/callback?error=access_denied&state=public-state",
            follow_redirects=False,
        )

    assert response.status_code == 303
    assert response.headers["location"].endswith("github_status=denied")
    assert "issue_to_pr_session" not in response.headers.get("set-cookie", "")


def test_session_and_repository_routes_require_session_and_return_normalized_data() -> None:
    client, service = github_client()
    with client:
        unauthorized = client.get("/api/v1/repositories")
        client.cookies.set("issue_to_pr_session", "opaque-application-session")
        session_response = client.get("/api/v1/session")
        repositories = client.get("/api/v1/repositories?limit=1&cursor=current-cursor")

    assert unauthorized.status_code == 401
    assert unauthorized.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
    assert session_response.status_code == 200
    assert session_response.json()["user"]["github_login"] == "octocat"
    assert repositories.status_code == 200
    assert repositories.json()["items"][0]["is_private"] is True
    assert repositories.json()["page"] == {
        "next_cursor": "signed-next-cursor",
        "has_more": True,
    }
    assert service.repository_calls == [("opaque-application-session", 1, "current-cursor")]
    assert "opaque-application-session" not in repositories.text


def test_cookie_authenticated_cors_is_exact_origin_only() -> None:
    client, _ = github_client()
    with client:
        allowed = client.post("/api/v1/github/connect", headers={"Origin": "http://localhost:3000"})
        untrusted = client.post(
            "/api/v1/github/connect", headers={"Origin": "https://untrusted.example"}
        )

    assert allowed.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert allowed.headers["Access-Control-Allow-Credentials"] == "true"
    assert "Access-Control-Allow-Origin" not in untrusted.headers


def test_issue_routes_forward_only_validated_selection_and_require_csrf_origin() -> None:
    client, service = github_client()
    repository_id = uuid.UUID("00000000-0000-0000-0000-000000000222")
    with client:
        client.cookies.set("issue_to_pr_session", "opaque-application-session")
        listed = client.get(f"/api/v1/repositories/{repository_id}/issues?limit=1")
        detail = client.get(f"/api/v1/repositories/{repository_id}/issues/7")
        rejected = client.post(
            f"/api/v1/repositories/{repository_id}/issues/7/preparations",
            headers={"Idempotency-Key": "prepare-key-123", "Origin": "https://evil.example"},
        )
        prepared = client.post(
            f"/api/v1/repositories/{repository_id}/issues/7/preparations",
            headers={
                "Idempotency-Key": "prepare-key-123",
                "Origin": "http://localhost:3000",
            },
        )
        replayed = client.post(
            f"/api/v1/repositories/{repository_id}/issues/7/preparations",
            headers={
                "Idempotency-Key": "prepare-key-123",
                "Origin": "http://localhost:3000",
            },
        )

    assert listed.status_code == 200
    assert listed.json()["items"][0]["number"] == 7
    assert detail.status_code == 200
    assert detail.json()["body"] == "A real issue body"
    assert rejected.status_code == 403
    assert rejected.json()["error"]["code"] == "CSRF_ORIGIN_INVALID"
    assert prepared.status_code == 201
    assert replayed.status_code == 200
    assert replayed.json()["id"] == prepared.json()["id"]
    assert replayed.json()["base_sha"] == prepared.json()["base_sha"]
    assert prepared.json()["base_branch"] == "main"
    assert prepared.json()["base_sha"] == "a" * 40
    assert service.issue_calls == [
        ("opaque-application-session", repository_id, None),
        ("opaque-application-session", repository_id, 7),
        ("opaque-application-session", repository_id, 7),
        ("opaque-application-session", repository_id, 7),
    ]


def test_preparation_cors_preflight_allows_only_required_idempotency_header() -> None:
    client, _ = github_client()
    with client:
        response = client.options(
            "/api/v1/repositories/00000000-0000-0000-0000-000000000222/issues/7/preparations",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Idempotency-Key",
            },
        )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"
    assert "Idempotency-Key" in response.headers["Access-Control-Allow-Headers"]


def test_rate_limit_mapping_is_safe_retryable_and_preserves_only_retry_after() -> None:
    error = GitHubConnectionService._api_error(
        GitHubClientError(GitHubFailure.RATE_LIMITED, retry_after_seconds=17)
    )

    assert error.status_code == 429
    assert error.code == "GITHUB_RATE_LIMITED"
    assert error.retryable is True
    assert error.headers == {"Retry-After": "17"}
    assert "token" not in error.message.lower()
