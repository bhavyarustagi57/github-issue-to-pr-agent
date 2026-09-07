"""Actual HTTP + hashed sessions + PostgreSQL ownership; only GitHub HTTP is mocked."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx2 as httpx
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.auth.security import CredentialCipher, sha256_hex
from app.core.config import Settings
from app.db.session import Database
from app.github.client import GitHubClient
from app.github.service import AuthenticatedUser, GitHubConnectionService
from app.main import create_app
from app.models import AgentRun, GitHubUserCredential, User, UserSession
from app.operations.query import RunDiagnosticService


async def verify_security_http(database_url: str) -> None:
    key = Fernet.generate_key().decode()
    settings = Settings.model_validate(
        {
            "database_url": database_url,
            "web_origin": "http://localhost:3000",
            "github_client_id": "test",
            "github_client_secret": "test-secret",
            "app_session_secret": "s" * 32,
            "github_token_encryption_key": key,
            "github_callback_url": "http://localhost:8000/api/v1/github/callback",
        }
    )
    database = Database.from_settings(settings)
    foreign_id = uuid.uuid4()
    now = datetime.now(UTC)
    async with database.session() as session:
        run = await session.scalar(
            select(AgentRun).where(AgentRun.issue_preparation_id.is_not(None))
        )
        assert run is not None
        diagnostic_run_id = run.id
        diagnostic_owner_id = run.user_id
        diagnostic_repository_id = run.repository_id
        session.add(User(id=foreign_id, github_user_id=9_100_001, github_login="security-attacker"))
        session.add(
            GitHubUserCredential(
                user_id=foreign_id,
                access_token_ciphertext=CredentialCipher(key).encrypt("ghu_controlled_sentinel"),
            )
        )
        for token, expired, revoked in [
            ("foreign-session", False, False),
            ("expired-session", True, False),
            ("revoked-session", False, True),
        ]:
            session.add(
                UserSession(
                    user_id=foreign_id,
                    token_hash=sha256_hex(token),
                    last_seen_at=now,
                    expires_at=now + timedelta(seconds=-60 if expired else 3600),
                    revoked_at=now if revoked else None,
                )
            )
        await session.commit()

    def remote(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/user/installations"
        return httpx.Response(200, json={"total_count": 0, "installations": []})

    transport = httpx.AsyncClient(transport=httpx.MockTransport(remote))
    github = GitHubConnectionService(settings, database, client=GitHubClient(settings, transport))
    app = create_app(
        settings=settings, database=database, github_service=github, job_queue=cast(Any, object())
    )
    base = f"/api/v1/runs/{run.id}"
    reads = [
        base,
        *(
            base + suffix
            for suffix in [
                "/plan",
                "/planning-workspace",
                "/execution-workspace",
                "/diagnostics",
                "/review-artifact",
                "/decisions",
                "/pull-request",
                "/events",
            ]
        ),
    ]
    writes = [
        (base + suffix, payload)
        for suffix, payload in [
            ("/retry", None),
            ("/resume", None),
            ("/cancel", None),
            (
                "/decisions",
                {
                    "decision": "APPROVE",
                    "review_artifact_id": str(uuid.uuid4()),
                    "artifact_digest": "a" * 64,
                },
            ),
            (
                "/decisions",
                {
                    "decision": "REJECT",
                    "review_artifact_id": str(uuid.uuid4()),
                    "artifact_digest": "a" * 64,
                },
            ),
            ("/pull-request", {"approval_id": str(uuid.uuid4())}),
        ]
    ]
    writes.append(("/api/v1/runs", {"preparation_id": str(run.issue_preparation_id)}))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            headers = {
                "Origin": "http://localhost:3000",
                "If-Match": "1",
                "Idempotency-Key": "security-test-key",
            }
            for request_token in [None, "expired-session", "revoked-session", "foreign-session"]:
                http.cookies.clear()
                if request_token:
                    http.cookies.set("issue_to_pr_session", request_token)
                for path in reads:
                    response = await http.get(path, headers={"Last-Event-ID": "malformed"})
                    assert response.status_code == (
                        404 if request_token == "foreign-session" else 401
                    ), (
                        path,
                        response.status_code,
                    )
                for path, payload in writes:
                    response = await http.post(path, headers=headers, json=payload)
                    assert response.status_code == (
                        404 if request_token == "foreign-session" else 401
                    ), (
                        path,
                        response.status_code,
                    )
            for suffix in ["/issues", "/issues/1"]:
                response = await http.get(f"/api/v1/repositories/{run.repository_id}" + suffix)
                assert response.status_code in {403, 404}
            response = await http.post(
                f"/api/v1/repositories/{run.repository_id}/issues/1/preparations", headers=headers
            )
            assert response.status_code in {403, 404}
            # Distinct routes and session calls charge the same canonical-user write quota.
            for _ in range(40):
                response = await http.post(base + "/resume", headers=headers)
                if response.status_code == 429:
                    break
                assert response.status_code == 404
            assert response.status_code == 429
            assert response.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

        class AuthorizedOwner:
            async def require_session(self, token: str | None) -> AuthenticatedUser:
                assert token == "owner-diagnostic"
                return AuthenticatedUser(
                    session_id=uuid.uuid4(),
                    user_id=diagnostic_owner_id,
                    github_user_id=1,
                    github_login="diagnostic-owner",
                    display_name=None,
                )

            async def authorize_repository(
                self, token: str | None, repository_id: uuid.UUID
            ) -> None:
                assert token == "owner-diagnostic"
                assert repository_id == diagnostic_repository_id

        diagnostic = await RunDiagnosticService(
            database, cast(GitHubConnectionService, AuthorizedOwner()), 3
        ).get("owner-diagnostic", diagnostic_run_id)
        assert diagnostic.run_id == diagnostic_run_id
        assert diagnostic.repository_id == diagnostic_repository_id
        assert len(diagnostic.events) <= 50
        assert len(diagnostic.work) <= 30
        assert diagnostic.verification.max_repair_attempts == 3
    finally:
        await github.close()
        await transport.aclose()
        await database.dispose()
