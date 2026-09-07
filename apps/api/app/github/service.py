import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import (
    CredentialCipher,
    CredentialDecryptionError,
    SignedPayloadCodec,
    SignedPayloadInvalid,
    pkce_challenge,
    random_urlsafe,
    sha256_hex,
)
from app.core.config import Settings
from app.core.errors import APIError
from app.db.session import Database
from app.github.client import GitHubClient, GitHubClientError, GitHubFailure
from app.github.schemas import (
    GitHubInstallation as GitHubInstallationPayload,
)
from app.github.schemas import (
    GitHubIssue,
    GitHubOAuthToken,
    IssueDetail,
    IssueListResponse,
    IssuePreparationResponse,
    IssueSummary,
    PageMetadata,
    RepositoryListResponse,
    RepositorySummary,
    SessionResponse,
    SessionUser,
)
from app.models import (
    GitHubInstallation,
    GitHubUserCredential,
    InstallationAccessStatus,
    InstallationStatus,
    IssuePreparation,
    Repository,
    User,
    UserInstallationAccess,
    UserSession,
    UserStatus,
)

OAUTH_COOKIE_PURPOSE = "github_oauth_transaction"
REPOSITORY_CURSOR_PURPOSE = "github_repository_cursor"
ISSUE_CURSOR_PURPOSE = "github_issue_cursor"


@dataclass(frozen=True)
class ConnectStart:
    authorization_url: str
    transaction_cookie: str


@dataclass(frozen=True)
class CallbackResult:
    session_token: str
    redirect_url: str


@dataclass(frozen=True)
class AuthenticatedUser:
    session_id: uuid.UUID
    user_id: uuid.UUID
    github_user_id: int
    github_login: str
    display_name: str | None


@dataclass(frozen=True)
class AuthorizedRepository:
    identity: AuthenticatedUser
    access_token: str
    repository: Repository


@dataclass(frozen=True)
class PreparationResult:
    preparation: IssuePreparationResponse
    created: bool


class GitHubConnectionService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        client: GitHubClient | None = None,
    ) -> None:
        if not settings.github_is_configured():
            raise RuntimeError("GitHub authentication is not configured")
        assert settings.app_session_secret is not None
        assert settings.github_token_encryption_key is not None
        self.settings = settings
        self.database = database
        self.client = client or GitHubClient(settings)
        self._codec = SignedPayloadCodec(settings.app_session_secret.get_secret_value())
        self._cipher = CredentialCipher(settings.github_token_encryption_key.get_secret_value())

    async def close(self) -> None:
        await self.client.close()

    def start_connect(self) -> ConnectStart:
        state = random_urlsafe(32)
        verifier = random_urlsafe(48)
        transaction = self._cipher.encrypt(
            self._codec.seal(
                OAUTH_COOKIE_PURPOSE,
                {"state": state, "verifier": verifier},
                self.settings.github_oauth_transaction_seconds,
            )
        ).decode("ascii")
        return ConnectStart(
            authorization_url=self.client.authorization_url(
                state=state, code_challenge=pkce_challenge(verifier)
            ),
            transaction_cookie=transaction,
        )

    async def complete_callback(
        self,
        *,
        code: str,
        state: str,
        transaction_cookie: str,
    ) -> CallbackResult:
        verifier = self.validate_oauth_transaction(state, transaction_cookie)
        try:
            token = await self.client.exchange_code(code=code, code_verifier=verifier)
            github_user = await self.client.get_user(token.access_token)
            installations, _ = await self.client.list_installations(token.access_token)
        except GitHubClientError as exc:
            raise self._api_error(exc) from exc

        now = datetime.now(UTC)
        raw_session_token = random_urlsafe(48)
        session_id = uuid.uuid4()
        async with self.database.session() as session:
            user_id = await session.scalar(
                insert(User)
                .values(
                    id=uuid.uuid4(),
                    github_user_id=github_user.id,
                    github_login=github_user.login,
                    display_name=github_user.name,
                    status=UserStatus.ACTIVE,
                    last_login_at=now,
                )
                .on_conflict_do_update(
                    index_elements=[User.github_user_id],
                    set_={
                        "github_login": github_user.login,
                        "display_name": github_user.name,
                        "status": UserStatus.ACTIVE,
                        "last_login_at": now,
                        "updated_at": now,
                    },
                )
                .returning(User.id)
            )
            if user_id is None:
                raise RuntimeError("GitHub user upsert did not return an identity")
            credential_values = self._credential_values(user_id, token, now)
            await session.execute(
                insert(GitHubUserCredential)
                .values(**credential_values)
                .on_conflict_do_update(
                    index_elements=[GitHubUserCredential.user_id],
                    set_={
                        key: value for key, value in credential_values.items() if key != "user_id"
                    },
                )
            )
            await self._sync_installations(session, user_id, installations, now)
            session.add(
                UserSession(
                    id=session_id,
                    user_id=user_id,
                    token_hash=sha256_hex(raw_session_token),
                    expires_at=now + timedelta(seconds=self.settings.session_lifetime_seconds),
                    last_seen_at=now,
                )
            )
            await session.commit()

        web_origin = str(self.settings.web_origin).rstrip("/")
        return CallbackResult(
            session_token=raw_session_token,
            redirect_url=f"{web_origin}/?github_status=connected",
        )

    def validate_oauth_transaction(self, state: str, transaction_cookie: str) -> str:
        try:
            signed_transaction = self._cipher.decrypt(transaction_cookie.encode("ascii"))
            transaction = self._codec.open(signed_transaction, OAUTH_COOKIE_PURPOSE)
            expected_state = transaction.get("state")
            verifier = transaction.get("verifier")
            if not isinstance(expected_state, str) or not isinstance(verifier, str):
                raise SignedPayloadInvalid
            if not hmac.compare_digest(state, expected_state):
                raise SignedPayloadInvalid
        except (CredentialDecryptionError, SignedPayloadInvalid, UnicodeEncodeError) as exc:
            raise APIError(
                status_code=401,
                code="OAUTH_STATE_INVALID",
                message="The GitHub authorization transaction is invalid or expired.",
            ) from exc

        return verifier

    async def session_summary(self, session_token: str | None) -> SessionResponse:
        identity = await self.require_session(session_token)
        async with self.database.session() as session:
            installation_count = await session.scalar(
                select(func.count())
                .select_from(UserInstallationAccess)
                .where(
                    UserInstallationAccess.user_id == identity.user_id,
                    UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
                )
            )
            credential_active = await session.scalar(
                select(GitHubUserCredential.user_id).where(
                    GitHubUserCredential.user_id == identity.user_id,
                    GitHubUserCredential.revoked_at.is_(None),
                )
            )
        return SessionResponse(
            authenticated=True,
            user=SessionUser(
                id=identity.user_id,
                github_user_id=identity.github_user_id,
                github_login=identity.github_login,
                display_name=identity.display_name,
            ),
            github_connected=credential_active is not None,
            installation_count=int(installation_count or 0),
        )

    async def require_session(self, session_token: str | None) -> AuthenticatedUser:
        from app.core.http_security import charge_authenticated_user

        if not session_token:
            raise APIError(
                status_code=401,
                code="AUTHENTICATION_REQUIRED",
                message="Authentication is required.",
            )
        now = datetime.now(UTC)
        async with self.database.session() as session:
            row = (
                await session.execute(
                    select(UserSession, User)
                    .join(User, User.id == UserSession.user_id)
                    .where(
                        UserSession.token_hash == sha256_hex(session_token),
                        UserSession.revoked_at.is_(None),
                        UserSession.expires_at > now,
                        User.status == UserStatus.ACTIVE,
                    )
                )
            ).one_or_none()
            if row is None:
                raise APIError(
                    status_code=401,
                    code="SESSION_EXPIRED",
                    message="The application session is invalid or expired.",
                )
            user_session, user = row
            if user.github_user_id is None or user.github_login is None:
                raise APIError(
                    status_code=401,
                    code="SESSION_EXPIRED",
                    message="The application session is invalid or expired.",
                )
            charge_authenticated_user(str(user.id))
            user_session.last_seen_at = now
            await session.commit()
            return AuthenticatedUser(
                session_id=user_session.id,
                user_id=user.id,
                github_user_id=user.github_user_id,
                github_login=user.github_login,
                display_name=user.display_name,
            )

    async def list_repositories(
        self,
        session_token: str | None,
        *,
        limit: int,
        cursor: str | None,
    ) -> RepositoryListResponse:
        identity = await self.require_session(session_token)
        access_token = await self._active_access_token(identity.user_id)
        try:
            installations, installation_rate = await self.client.list_installations(access_token)
        except GitHubClientError as exc:
            await self._handle_access_failure(identity.user_id, exc)
            raise self._api_error(exc) from exc

        now = datetime.now(UTC)
        async with self.database.session() as session:
            active_installations = await self._sync_installations(
                session, identity.user_id, installations, now
            )
            await session.commit()

        ordered = sorted(active_installations, key=lambda item: item.github_installation_id)
        if not ordered:
            return RepositoryListResponse(
                items=[],
                page=PageMetadata(next_cursor=None, has_more=False),
                rate_limit=installation_rate,
            )

        installation_index = 0
        github_page = 1
        if cursor is not None:
            installation_index, github_page = self._decode_cursor(cursor, identity.user_id, ordered)
        installation = ordered[installation_index]

        try:
            provider_page = await self.client.list_repositories(
                access_token,
                installation_id=installation.github_installation_id,
                page=github_page,
                per_page=limit,
            )
        except GitHubClientError as exc:
            if exc.failure is GitHubFailure.INSTALLATION_INACCESSIBLE:
                await self._revoke_installation_access(identity.user_id, installation.id)
            await self._handle_access_failure(identity.user_id, exc)
            raise self._api_error(exc) from exc

        provider_response = provider_page.response
        same_installation_has_more = github_page * limit < provider_response.total_count
        if same_installation_has_more:
            next_index, next_page = installation_index, github_page + 1
        elif installation_index + 1 < len(ordered):
            next_index, next_page = installation_index + 1, 1
        else:
            next_index, next_page = installation_index, github_page
        has_more = same_installation_has_more or installation_index + 1 < len(ordered)
        next_cursor = (
            self._encode_cursor(
                identity.user_id, ordered[next_index].github_installation_id, next_page
            )
            if has_more
            else None
        )

        async with self.database.session() as session:
            summaries: list[RepositorySummary] = []
            for repository in provider_response.repositories:
                repository_id = await session.scalar(
                    insert(Repository)
                    .values(
                        id=uuid.uuid4(),
                        installation_id=installation.id,
                        github_repository_id=repository.id,
                        github_node_id=repository.node_id,
                        owner=repository.owner.login,
                        name=repository.name,
                        is_private=repository.private,
                        is_archived=repository.archived,
                        default_branch=repository.default_branch,
                        permissions=repository.permissions,
                        last_synced_at=now,
                    )
                    .on_conflict_do_update(
                        index_elements=[Repository.github_repository_id],
                        set_={
                            "installation_id": installation.id,
                            "github_node_id": repository.node_id,
                            "owner": repository.owner.login,
                            "name": repository.name,
                            "is_private": repository.private,
                            "is_archived": repository.archived,
                            "default_branch": repository.default_branch,
                            "permissions": repository.permissions,
                            "last_synced_at": now,
                            "updated_at": now,
                        },
                    )
                    .returning(Repository.id)
                )
                if repository_id is None:
                    raise RuntimeError("Repository upsert did not return an identity")
                summaries.append(
                    RepositorySummary(
                        id=repository_id,
                        installation_id=installation.id,
                        owner=repository.owner.login,
                        name=repository.name,
                        is_private=repository.private,
                        is_archived=repository.archived,
                        default_branch=repository.default_branch,
                        permissions=repository.permissions,
                        last_synced_at=now,
                    )
                )
            await session.commit()

        return RepositoryListResponse(
            items=summaries,
            page=PageMetadata(next_cursor=next_cursor, has_more=has_more),
            rate_limit=provider_page.rate_limit,
        )

    async def list_issues(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        *,
        limit: int,
        cursor: str | None,
    ) -> IssueListResponse:
        context = await self._authorized_repository(session_token, repository_id)
        page = (
            1
            if cursor is None
            else self._decode_issue_cursor(cursor, context.identity.user_id, context.repository.id)
        )
        try:
            provider_page = await self.client.list_issues(
                context.access_token,
                owner=context.repository.owner,
                repository=context.repository.name,
                page=page,
                per_page=limit,
            )
        except GitHubClientError as exc:
            raise await self._issue_api_error(
                context.identity.user_id,
                exc,
                not_found_code="REPOSITORY_NOT_AUTHORIZED",
                not_found_message="The repository is not authorized for this user.",
            ) from exc

        issues = [issue for issue in provider_page.issues if issue.pull_request is None]
        next_cursor = (
            self._encode_issue_cursor(context.identity.user_id, context.repository.id, page + 1)
            if provider_page.has_next
            else None
        )
        return IssueListResponse(
            items=[self._issue_summary(context.repository.id, issue) for issue in issues],
            page=PageMetadata(
                next_cursor=next_cursor,
                has_more=provider_page.has_next,
            ),
            rate_limit=provider_page.rate_limit,
        )

    async def get_issue(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        issue_number: int,
    ) -> IssueDetail:
        context = await self._authorized_repository(session_token, repository_id)
        issue = await self._get_selectable_issue(context, issue_number)
        return self._issue_detail(context.repository.id, issue)

    async def authorize_repository(
        self, session_token: str | None, repository_id: uuid.UUID
    ) -> AuthorizedRepository:
        """Revalidate a browser session and its live read access to one repository."""
        return await self._authorized_repository(session_token, repository_id)

    async def authorize_repository_for_user(
        self, user_id: uuid.UUID, repository_id: uuid.UUID
    ) -> AuthorizedRepository:
        """Revalidate a durable worker identity without placing credentials on the queue."""
        async with self.database.session() as session:
            user = await session.get(User, user_id)
        if user is None or user.github_user_id is None or user.github_login is None:
            raise APIError(
                status_code=401,
                code="GITHUB_AUTHORIZATION_REVOKED",
                message="GitHub authorization is missing or revoked.",
            )
        identity = AuthenticatedUser(
            session_id=uuid.UUID(int=0),
            user_id=user.id,
            github_user_id=user.github_user_id,
            github_login=user.github_login,
            display_name=user.display_name,
        )
        return await self._authorized_repository_for_identity(identity, repository_id)

    async def prepare_issue(
        self,
        session_token: str | None,
        repository_id: uuid.UUID,
        issue_number: int,
        *,
        idempotency_key: str,
    ) -> PreparationResult:
        identity = await self.require_session(session_token)
        key_hash = sha256_hex(idempotency_key)
        request_fingerprint = sha256_hex(f"issue-preparation:v1:{repository_id}:{issue_number}")
        existing = await self._existing_preparation(
            identity,
            repository_id,
            issue_number,
            key_hash=key_hash,
            request_fingerprint=request_fingerprint,
        )
        if existing is not None:
            return PreparationResult(
                preparation=self._preparation_response(existing),
                created=False,
            )

        context = await self._authorized_repository_for_identity(identity, repository_id)
        issue = await self._get_selectable_issue(context, issue_number)
        if issue.state != "open":
            raise APIError(
                status_code=409,
                code="ISSUE_NOT_OPEN",
                message="Only an open issue can be prepared.",
            )
        try:
            commit = await self.client.get_commit(
                context.access_token,
                owner=context.repository.owner,
                repository=context.repository.name,
                ref=context.repository.default_branch,
            )
        except GitHubClientError as exc:
            raise await self._issue_api_error(
                context.identity.user_id,
                exc,
                not_found_code="BASE_REF_NOT_FOUND",
                not_found_message="The repository default branch head could not be resolved.",
                not_found_status=409,
            ) from exc

        now = datetime.now(UTC)
        values = {
            "id": uuid.uuid4(),
            "user_id": context.identity.user_id,
            "repository_id": context.repository.id,
            "github_issue_id": issue.id,
            "github_issue_node_id": issue.node_id,
            "issue_number": issue.number,
            "issue_title": issue.title,
            "issue_body": issue.body,
            "issue_state": issue.state.upper(),
            "issue_state_reason": issue.state_reason,
            "issue_author_login": issue.user.login if issue.user is not None else None,
            "issue_labels": [label.name for label in issue.labels],
            "issue_created_at": issue.created_at,
            "issue_updated_at": issue.updated_at,
            "issue_closed_at": issue.closed_at,
            "base_branch": context.repository.default_branch,
            "base_sha": commit.sha.lower(),
            "captured_at": now,
            "version": 1,
            "idempotency_key_hash": key_hash,
            "request_fingerprint": request_fingerprint,
        }
        async with self.database.session() as session:
            still_authorized = await session.scalar(
                select(UserInstallationAccess.user_id)
                .join(
                    Repository,
                    Repository.installation_id == UserInstallationAccess.installation_id,
                )
                .where(
                    UserInstallationAccess.user_id == context.identity.user_id,
                    UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
                    Repository.id == context.repository.id,
                )
            )
            if still_authorized is None:
                raise APIError(
                    status_code=404,
                    code="REPOSITORY_NOT_AUTHORIZED",
                    message="The repository is not authorized for this user.",
                )
            preparation_id = await session.scalar(
                insert(IssuePreparation)
                .values(**values)
                .on_conflict_do_nothing(constraint="uq_issue_preparations_user_key")
                .returning(IssuePreparation.id)
            )
            created = preparation_id is not None
            if preparation_id is None:
                preparation = await session.scalar(
                    select(IssuePreparation).where(
                        IssuePreparation.user_id == context.identity.user_id,
                        IssuePreparation.idempotency_key_hash == key_hash,
                    )
                )
            else:
                preparation = await session.get(IssuePreparation, preparation_id)
            if preparation is None:
                raise RuntimeError("Issue preparation upsert did not return a record")
            if preparation.request_fingerprint != request_fingerprint:
                raise APIError(
                    status_code=409,
                    code="IDEMPOTENCY_KEY_REUSED",
                    message="The idempotency key was already used for a different request.",
                )
            await session.commit()
            return PreparationResult(
                preparation=self._preparation_response(preparation),
                created=created,
            )

    async def _existing_preparation(
        self,
        identity: AuthenticatedUser,
        repository_id: uuid.UUID,
        issue_number: int,
        *,
        key_hash: str,
        request_fingerprint: str,
    ) -> IssuePreparation | None:
        async with self.database.session() as session:
            existing = await session.scalar(
                select(IssuePreparation).where(
                    IssuePreparation.user_id == identity.user_id,
                    IssuePreparation.idempotency_key_hash == key_hash,
                )
            )
            if existing is None:
                return None
            if (
                not hmac.compare_digest(existing.request_fingerprint, request_fingerprint)
                or existing.repository_id != repository_id
                or existing.issue_number != issue_number
            ):
                raise APIError(
                    status_code=409,
                    code="IDEMPOTENCY_KEY_REUSED",
                    message="The idempotency key was already used for a different request.",
                )
            authorized = await session.scalar(
                select(UserInstallationAccess.user_id)
                .join(
                    Repository,
                    Repository.installation_id == UserInstallationAccess.installation_id,
                )
                .join(
                    GitHubInstallation,
                    GitHubInstallation.id == UserInstallationAccess.installation_id,
                )
                .where(
                    UserInstallationAccess.user_id == identity.user_id,
                    UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
                    GitHubInstallation.status == InstallationStatus.ACTIVE,
                    Repository.id == existing.repository_id,
                )
            )
            if authorized is None:
                raise APIError(
                    status_code=404,
                    code="REPOSITORY_NOT_AUTHORIZED",
                    message="The repository is not authorized for this user.",
                )
            return existing

    async def _authorized_repository(
        self, session_token: str | None, repository_id: uuid.UUID
    ) -> AuthorizedRepository:
        identity = await self.require_session(session_token)
        return await self._authorized_repository_for_identity(identity, repository_id)

    async def _authorized_repository_for_identity(
        self, identity: AuthenticatedUser, repository_id: uuid.UUID
    ) -> AuthorizedRepository:
        access_token = await self._active_access_token(identity.user_id)
        try:
            installations, _ = await self.client.list_installations(access_token)
        except GitHubClientError as exc:
            await self._handle_access_failure(identity.user_id, exc)
            raise self._api_error(exc) from exc

        now = datetime.now(UTC)
        async with self.database.session() as session:
            await self._sync_installations(session, identity.user_id, installations, now)
            await session.commit()
        async with self.database.session() as session:
            repository = await session.scalar(
                select(Repository)
                .join(
                    UserInstallationAccess,
                    UserInstallationAccess.installation_id == Repository.installation_id,
                )
                .join(
                    GitHubInstallation,
                    GitHubInstallation.id == Repository.installation_id,
                )
                .where(
                    Repository.id == repository_id,
                    UserInstallationAccess.user_id == identity.user_id,
                    UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
                    GitHubInstallation.status == InstallationStatus.ACTIVE,
                )
            )
        if repository is None:
            raise APIError(
                status_code=404,
                code="REPOSITORY_NOT_AUTHORIZED",
                message="The repository is not authorized for this user.",
            )

        try:
            live_repository = await self.client.get_repository(
                access_token,
                owner=repository.owner,
                repository=repository.name,
            )
        except GitHubClientError as exc:
            await self._handle_access_failure(identity.user_id, exc)
            if exc.failure in {
                GitHubFailure.RESOURCE_NOT_FOUND,
                GitHubFailure.INSTALLATION_INACCESSIBLE,
            }:
                raise APIError(
                    status_code=404,
                    code="REPOSITORY_NOT_AUTHORIZED",
                    message="The repository is not authorized for this user.",
                ) from exc
            raise self._api_error(exc) from exc
        if live_repository.id != repository.github_repository_id:
            raise APIError(
                status_code=404,
                code="REPOSITORY_NOT_AUTHORIZED",
                message="The repository is not authorized for this user.",
            )

        repository.github_node_id = live_repository.node_id
        repository.owner = live_repository.owner.login
        repository.name = live_repository.name
        repository.is_private = live_repository.private
        repository.is_archived = live_repository.archived
        repository.default_branch = live_repository.default_branch
        repository.permissions = live_repository.permissions
        repository.last_synced_at = now
        async with self.database.session() as session:
            await session.execute(
                update(Repository)
                .where(Repository.id == repository.id)
                .values(
                    github_node_id=repository.github_node_id,
                    owner=repository.owner,
                    name=repository.name,
                    is_private=repository.is_private,
                    is_archived=repository.is_archived,
                    default_branch=repository.default_branch,
                    permissions=repository.permissions,
                    last_synced_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
        return AuthorizedRepository(
            identity=identity,
            access_token=access_token,
            repository=repository,
        )

    async def _get_selectable_issue(
        self, context: AuthorizedRepository, issue_number: int
    ) -> GitHubIssue:
        try:
            issue = await self.client.get_issue(
                context.access_token,
                owner=context.repository.owner,
                repository=context.repository.name,
                issue_number=issue_number,
            )
        except GitHubClientError as exc:
            raise await self._issue_api_error(
                context.identity.user_id,
                exc,
                not_found_code="ISSUE_NOT_FOUND",
                not_found_message="The issue was not found or is not accessible.",
            ) from exc
        if issue.pull_request is not None:
            raise APIError(
                status_code=404,
                code="ISSUE_NOT_FOUND",
                message="The issue was not found or is not accessible.",
            )
        return issue

    async def _issue_api_error(
        self,
        user_id: uuid.UUID,
        error: GitHubClientError,
        *,
        not_found_code: str,
        not_found_message: str,
        not_found_status: int = 404,
    ) -> APIError:
        await self._handle_access_failure(user_id, error)
        if error.failure is GitHubFailure.RESOURCE_NOT_FOUND:
            return APIError(
                status_code=not_found_status,
                code=not_found_code,
                message=not_found_message,
            )
        if error.failure is GitHubFailure.INSTALLATION_INACCESSIBLE:
            return APIError(
                status_code=403,
                code="GITHUB_PERMISSION_LOST",
                message="The required GitHub read permission is unavailable.",
            )
        return self._api_error(error)

    def _encode_issue_cursor(self, user_id: uuid.UUID, repository_id: uuid.UUID, page: int) -> str:
        return self._codec.seal(
            ISSUE_CURSOR_PURPOSE,
            {
                "version": 1,
                "user_id": str(user_id),
                "repository_id": str(repository_id),
                "page": page,
            },
            900,
        )

    def _decode_issue_cursor(
        self, cursor: str, user_id: uuid.UUID, repository_id: uuid.UUID
    ) -> int:
        try:
            payload = self._codec.open(cursor, ISSUE_CURSOR_PURPOSE)
            if (
                payload.get("version") != 1
                or payload.get("user_id") != str(user_id)
                or payload.get("repository_id") != str(repository_id)
            ):
                raise SignedPayloadInvalid
            page = payload.get("page")
            if not isinstance(page, int) or page < 1:
                raise SignedPayloadInvalid
            return page
        except SignedPayloadInvalid as exc:
            raise APIError(
                status_code=400,
                code="INVALID_CURSOR",
                message="The issue cursor is invalid or expired.",
            ) from exc

    @staticmethod
    def _issue_summary(repository_id: uuid.UUID, issue: GitHubIssue) -> IssueSummary:
        return IssueSummary(
            repository_id=repository_id,
            github_issue_id=issue.id,
            number=issue.number,
            title=issue.title,
            state=issue.state,
            state_reason=issue.state_reason,
            author_login=issue.user.login if issue.user is not None else None,
            labels=[label.name for label in issue.labels],
            is_locked=issue.locked,
            comments_count=issue.comments,
            created_at=issue.created_at,
            updated_at=issue.updated_at,
            closed_at=issue.closed_at,
        )

    @classmethod
    def _issue_detail(cls, repository_id: uuid.UUID, issue: GitHubIssue) -> IssueDetail:
        return IssueDetail(
            **cls._issue_summary(repository_id, issue).model_dump(),
            body=issue.body,
        )

    @staticmethod
    def _preparation_response(preparation: IssuePreparation) -> IssuePreparationResponse:
        return IssuePreparationResponse(
            id=preparation.id,
            repository_id=preparation.repository_id,
            github_issue_id=preparation.github_issue_id,
            github_issue_node_id=preparation.github_issue_node_id,
            issue_number=preparation.issue_number,
            issue_title=preparation.issue_title,
            issue_body=preparation.issue_body,
            issue_state=preparation.issue_state,
            issue_state_reason=preparation.issue_state_reason,
            issue_author_login=preparation.issue_author_login,
            issue_labels=preparation.issue_labels,
            issue_created_at=preparation.issue_created_at,
            issue_updated_at=preparation.issue_updated_at,
            issue_closed_at=preparation.issue_closed_at,
            base_branch=preparation.base_branch,
            base_sha=preparation.base_sha,
            captured_at=preparation.captured_at,
            version=preparation.version,
            created_at=preparation.created_at,
        )

    async def _active_access_token(self, user_id: uuid.UUID) -> str:
        now = datetime.now(UTC)
        async with self.database.session() as session:
            credential = await session.scalar(
                select(GitHubUserCredential)
                .where(GitHubUserCredential.user_id == user_id)
                .with_for_update()
            )
            if credential is None or credential.revoked_at is not None:
                raise APIError(
                    status_code=401,
                    code="GITHUB_AUTHORIZATION_REVOKED",
                    message="GitHub authorization is missing or revoked.",
                )
            try:
                access_token = self._cipher.decrypt(credential.access_token_ciphertext)
            except CredentialDecryptionError as exc:
                raise APIError(
                    status_code=500,
                    code="GITHUB_CREDENTIAL_UNAVAILABLE",
                    message="The stored GitHub credential cannot be used.",
                ) from exc
            if credential.access_token_expires_at is None or (
                credential.access_token_expires_at > now + timedelta(seconds=60)
            ):
                return access_token
            if (
                credential.refresh_token_ciphertext is None
                or credential.refresh_token_expires_at is None
                or credential.refresh_token_expires_at <= now
            ):
                await self._revoke_user_authorization(session, user_id, now)
                await session.commit()
                raise APIError(
                    status_code=401,
                    code="GITHUB_AUTHORIZATION_REVOKED",
                    message="GitHub authorization expired and must be reconnected.",
                )
            try:
                refresh_token = self._cipher.decrypt(credential.refresh_token_ciphertext)
                refreshed = await self.client.refresh_user_token(refresh_token)
            except CredentialDecryptionError as exc:
                raise APIError(
                    status_code=500,
                    code="GITHUB_CREDENTIAL_UNAVAILABLE",
                    message="The stored GitHub credential cannot be used.",
                ) from exc
            except GitHubClientError as exc:
                if exc.failure is GitHubFailure.CREDENTIAL_INVALID:
                    await self._revoke_user_authorization(session, user_id, now)
                    await session.commit()
                raise self._api_error(exc) from exc
            values = self._credential_values(user_id, refreshed, now)
            for key, value in values.items():
                if key != "user_id":
                    setattr(credential, key, value)
            await session.commit()
            return refreshed.access_token

    async def _sync_installations(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        installations: list[GitHubInstallationPayload],
        now: datetime,
    ) -> list[GitHubInstallation]:
        active: list[GitHubInstallation] = []
        observed_ids: list[uuid.UUID] = []
        for provider_installation in installations:
            status = (
                InstallationStatus.SUSPENDED
                if provider_installation.suspended_at is not None
                else InstallationStatus.ACTIVE
            )
            installation_id = await session.scalar(
                insert(GitHubInstallation)
                .values(
                    id=uuid.uuid4(),
                    github_installation_id=provider_installation.id,
                    account_id=provider_installation.account.id,
                    account_login=provider_installation.account.login,
                    account_type=provider_installation.account.type,
                    status=status,
                    repository_selection=provider_installation.repository_selection,
                    permissions=provider_installation.permissions,
                    suspended_at=provider_installation.suspended_at,
                    revoked_at=None,
                    last_synced_at=now,
                )
                .on_conflict_do_update(
                    index_elements=[GitHubInstallation.github_installation_id],
                    set_={
                        "account_id": provider_installation.account.id,
                        "account_login": provider_installation.account.login,
                        "account_type": provider_installation.account.type,
                        "status": status,
                        "repository_selection": provider_installation.repository_selection,
                        "permissions": provider_installation.permissions,
                        "suspended_at": provider_installation.suspended_at,
                        "revoked_at": None,
                        "last_synced_at": now,
                        "updated_at": now,
                    },
                )
                .returning(GitHubInstallation.id)
            )
            if installation_id is None:
                raise RuntimeError("Installation upsert did not return an identity")
            observed_ids.append(installation_id)
            access_values = {
                "user_id": user_id,
                "installation_id": installation_id,
                "authorization_source": "USER_ACCESS_TOKEN",
                "status": (
                    InstallationAccessStatus.ACTIVE
                    if status == InstallationStatus.ACTIVE
                    else InstallationAccessStatus.REVOKED
                ),
                "granted_at": now,
                "revoked_at": None if status == InstallationStatus.ACTIVE else now,
                "last_verified_at": now,
            }
            await session.execute(
                insert(UserInstallationAccess)
                .values(**access_values)
                .on_conflict_do_update(
                    index_elements=[
                        UserInstallationAccess.user_id,
                        UserInstallationAccess.installation_id,
                    ],
                    set_={
                        key: value
                        for key, value in access_values.items()
                        if key not in {"user_id", "installation_id", "granted_at"}
                    },
                )
            )
            if status == InstallationStatus.ACTIVE:
                installation = await session.get(GitHubInstallation, installation_id)
                if installation is not None:
                    active.append(installation)

        revoke_filter = [UserInstallationAccess.user_id == user_id]
        if observed_ids:
            revoke_filter.append(UserInstallationAccess.installation_id.not_in(observed_ids))
        await session.execute(
            update(UserInstallationAccess)
            .where(*revoke_filter, UserInstallationAccess.status == InstallationAccessStatus.ACTIVE)
            .values(
                status=InstallationAccessStatus.REVOKED,
                revoked_at=now,
                last_verified_at=now,
            )
        )
        return active

    def _credential_values(
        self, user_id: uuid.UUID, token: GitHubOAuthToken, now: datetime
    ) -> dict[str, Any]:
        return {
            "user_id": user_id,
            "access_token_ciphertext": self._cipher.encrypt(token.access_token),
            "access_token_expires_at": (
                now + timedelta(seconds=token.expires_in) if token.expires_in is not None else None
            ),
            "refresh_token_ciphertext": (
                self._cipher.encrypt(token.refresh_token)
                if token.refresh_token is not None
                else None
            ),
            "refresh_token_expires_at": (
                now + timedelta(seconds=token.refresh_token_expires_in)
                if token.refresh_token_expires_in is not None
                else None
            ),
            "revoked_at": None,
            "updated_at": now,
        }

    def _encode_cursor(self, user_id: uuid.UUID, installation_id: int, page: int) -> str:
        return self._codec.seal(
            REPOSITORY_CURSOR_PURPOSE,
            {
                "version": 1,
                "user_id": str(user_id),
                "installation_id": installation_id,
                "page": page,
            },
            900,
        )

    def _decode_cursor(
        self,
        cursor: str,
        user_id: uuid.UUID,
        installations: list[GitHubInstallation],
    ) -> tuple[int, int]:
        try:
            payload = self._codec.open(cursor, REPOSITORY_CURSOR_PURPOSE)
            if payload.get("version") != 1 or payload.get("user_id") != str(user_id):
                raise SignedPayloadInvalid
            installation_id = payload.get("installation_id")
            page = payload.get("page")
            if not isinstance(installation_id, int) or not isinstance(page, int) or page < 1:
                raise SignedPayloadInvalid
            index = next(
                index
                for index, installation in enumerate(installations)
                if installation.github_installation_id == installation_id
            )
            return index, page
        except (SignedPayloadInvalid, StopIteration) as exc:
            raise APIError(
                status_code=400,
                code="INVALID_CURSOR",
                message="The repository cursor is invalid or expired.",
            ) from exc

    async def _handle_access_failure(self, user_id: uuid.UUID, error: GitHubClientError) -> None:
        if error.failure is not GitHubFailure.CREDENTIAL_INVALID:
            return
        now = datetime.now(UTC)
        async with self.database.session() as session:
            await self._revoke_user_authorization(session, user_id, now)
            await session.commit()

    async def _revoke_user_authorization(
        self, session: AsyncSession, user_id: uuid.UUID, now: datetime
    ) -> None:
        await session.execute(
            update(GitHubUserCredential)
            .where(GitHubUserCredential.user_id == user_id)
            .values(revoked_at=now, updated_at=now)
        )
        await session.execute(
            update(UserInstallationAccess)
            .where(
                UserInstallationAccess.user_id == user_id,
                UserInstallationAccess.status == InstallationAccessStatus.ACTIVE,
            )
            .values(
                status=InstallationAccessStatus.REVOKED,
                revoked_at=now,
                last_verified_at=now,
            )
        )

    async def _revoke_installation_access(
        self, user_id: uuid.UUID, installation_id: uuid.UUID
    ) -> None:
        now = datetime.now(UTC)
        async with self.database.session() as session:
            await session.execute(
                update(UserInstallationAccess)
                .where(
                    UserInstallationAccess.user_id == user_id,
                    UserInstallationAccess.installation_id == installation_id,
                )
                .values(
                    status=InstallationAccessStatus.REVOKED,
                    revoked_at=now,
                    last_verified_at=now,
                )
            )
            await session.commit()

    @staticmethod
    def _api_error(error: GitHubClientError) -> APIError:
        retry_headers = (
            {"Retry-After": str(error.retry_after_seconds)}
            if error.retry_after_seconds is not None
            else None
        )
        if error.failure is GitHubFailure.CREDENTIAL_INVALID:
            return APIError(
                status_code=401,
                code="GITHUB_AUTHORIZATION_REVOKED",
                message="GitHub authorization is invalid or revoked.",
            )
        if error.failure is GitHubFailure.AUTHORIZATION_DENIED:
            return APIError(
                status_code=400,
                code="GITHUB_AUTHORIZATION_DENIED",
                message="GitHub authorization was denied.",
            )
        if error.failure is GitHubFailure.INSTALLATION_INACCESSIBLE:
            return APIError(
                status_code=403,
                code="INSTALLATION_ACCESS_REVOKED",
                message="The GitHub installation is no longer accessible.",
            )
        if error.failure is GitHubFailure.RATE_LIMITED:
            return APIError(
                status_code=429,
                code="GITHUB_RATE_LIMITED",
                message="GitHub rate limiting prevents this request right now.",
                retryable=True,
                headers=retry_headers,
            )
        if error.failure is GitHubFailure.TIMEOUT:
            return APIError(
                status_code=504,
                code="GITHUB_TIMEOUT",
                message="GitHub did not respond within the configured timeout.",
                retryable=True,
            )
        if error.failure is GitHubFailure.UNAVAILABLE:
            return APIError(
                status_code=503,
                code="GITHUB_UNAVAILABLE",
                message="GitHub is temporarily unavailable.",
                retryable=True,
                headers=retry_headers,
            )
        return APIError(
            status_code=502,
            code="GITHUB_RESPONSE_INVALID",
            message="GitHub returned an invalid response.",
        )
