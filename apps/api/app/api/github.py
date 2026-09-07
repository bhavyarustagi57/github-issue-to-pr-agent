from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Cookie, Header, Path, Query, Request, Response
from fastapi.responses import RedirectResponse

from app.core.config import AppEnvironment, Settings
from app.core.errors import APIError
from app.github.schemas import (
    ConnectResponse,
    IssueDetail,
    IssueListResponse,
    IssuePreparationResponse,
    RepositoryListResponse,
    SessionResponse,
)
from app.github.service import GitHubConnectionService

router = APIRouter(prefix="/api/v1", tags=["github"])

SESSION_COOKIE = "issue_to_pr_session"
OAUTH_TRANSACTION_COOKIE = "issue_to_pr_github_oauth"


def _service(request: Request) -> GitHubConnectionService:
    service = cast(GitHubConnectionService | None, request.app.state.github_service)
    if service is None:
        raise APIError(
            status_code=503,
            code="GITHUB_CONFIGURATION_ERROR",
            message="GitHub authentication is not configured.",
        )
    return service


def _secure_cookie(settings: Settings) -> bool:
    return settings.app_env is AppEnvironment.PRODUCTION


def _require_trusted_origin(settings: Settings, origin: str | None) -> None:
    expected = None if settings.web_origin is None else str(settings.web_origin).rstrip("/")
    if expected is None or origin != expected:
        raise APIError(
            status_code=403,
            code="CSRF_ORIGIN_INVALID",
            message="The request origin is not authorized.",
        )


def _set_oauth_transaction_cookie(
    response: Response,
    service: GitHubConnectionService,
    transaction_cookie: str,
) -> None:
    response.set_cookie(
        OAUTH_TRANSACTION_COOKIE,
        transaction_cookie,
        max_age=service.settings.github_oauth_transaction_seconds,
        secure=_secure_cookie(service.settings),
        httponly=True,
        samesite="lax",
        path="/api/v1/github/callback",
    )


@router.get("/github/connect", response_model=None)
async def navigate_to_github(request: Request) -> RedirectResponse:
    service = _service(request)
    started = service.start_connect()
    response = RedirectResponse(started.authorization_url, status_code=303)
    _set_oauth_transaction_cookie(response, service, started.transaction_cookie)
    return response


@router.post("/github/connect", response_model=ConnectResponse)
async def connect_github(request: Request, response: Response) -> ConnectResponse:
    service = _service(request)
    started = service.start_connect()
    _set_oauth_transaction_cookie(response, service, started.transaction_cookie)
    return ConnectResponse(authorization_url=started.authorization_url)


@router.get("/github/callback", response_model=None)
async def github_callback(
    request: Request,
    code: Annotated[str | None, Query(min_length=1, max_length=1024)] = None,
    state: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
    error: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    transaction_cookie: Annotated[str | None, Cookie(alias=OAUTH_TRANSACTION_COOKIE)] = None,
) -> RedirectResponse:
    service = _service(request)
    if state is None or transaction_cookie is None:
        raise APIError(
            status_code=401,
            code="OAUTH_STATE_INVALID",
            message="The GitHub authorization transaction is invalid or expired.",
        )
    if error is not None:
        service.validate_oauth_transaction(state, transaction_cookie)
        if error != "access_denied":
            raise APIError(
                status_code=400,
                code="GITHUB_AUTHORIZATION_FAILED",
                message="GitHub authorization could not be completed.",
            )
        target = f"{str(service.settings.web_origin).rstrip('/')}/?github_status=denied"
        response = RedirectResponse(target, status_code=303)
        response.delete_cookie(OAUTH_TRANSACTION_COOKIE, path="/api/v1/github/callback")
        return response
    if code is None:
        raise APIError(
            status_code=400,
            code="GITHUB_CALLBACK_INVALID",
            message="The GitHub authorization callback is malformed.",
        )
    completed = await service.complete_callback(
        code=code,
        state=state,
        transaction_cookie=transaction_cookie,
    )
    response = RedirectResponse(completed.redirect_url, status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        completed.session_token,
        max_age=service.settings.session_lifetime_seconds,
        secure=_secure_cookie(service.settings),
        httponly=True,
        samesite="lax",
        path="/",
    )
    response.delete_cookie(OAUTH_TRANSACTION_COOKIE, path="/api/v1/github/callback")
    return response


@router.get("/session", response_model=SessionResponse)
async def get_session(
    request: Request,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> SessionResponse:
    return await _service(request).session_summary(session_token)


@router.get("/repositories", response_model=RepositoryListResponse)
async def list_repositories(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: Annotated[str | None, Query(min_length=1, max_length=4096)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> RepositoryListResponse:
    service = _service(request)
    if limit > service.settings.github_repository_page_size_max:
        raise APIError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="The requested repository page size exceeds the configured maximum.",
        )
    return await service.list_repositories(session_token, limit=limit, cursor=cursor)


@router.get(
    "/repositories/{repository_id}/issues",
    response_model=IssueListResponse,
)
async def list_issues(
    request: Request,
    repository_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: Annotated[str | None, Query(min_length=1, max_length=4096)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> IssueListResponse:
    return await _service(request).list_issues(
        session_token,
        repository_id,
        limit=limit,
        cursor=cursor,
    )


@router.get(
    "/repositories/{repository_id}/issues/{issue_number}",
    response_model=IssueDetail,
)
async def get_issue(
    request: Request,
    repository_id: UUID,
    issue_number: Annotated[int, Path(ge=1, le=2_147_483_647)],
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> IssueDetail:
    return await _service(request).get_issue(
        session_token,
        repository_id,
        issue_number,
    )


@router.post(
    "/repositories/{repository_id}/issues/{issue_number}/preparations",
    response_model=IssuePreparationResponse,
    status_code=201,
)
async def prepare_issue(
    request: Request,
    response: Response,
    repository_id: UUID,
    issue_number: Annotated[int, Path(ge=1, le=2_147_483_647)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> IssuePreparationResponse:
    service = _service(request)
    _require_trusted_origin(service.settings, origin)
    result = await service.prepare_issue(
        session_token,
        repository_id,
        issue_number,
        idempotency_key=idempotency_key,
    )
    response.status_code = 201 if result.created else 200
    return result.preparation
