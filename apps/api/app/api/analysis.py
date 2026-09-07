import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Header, Request, Response, status

from app.analysis.contracts import AnalysisRunCreateRequest, AnalysisRunResponse
from app.analysis.service import RepositoryAnalysisService
from app.core.errors import APIError
from app.core.request_id import request_id_from_scope
from app.github.service import GitHubConnectionService
from app.queueing.broker import DramatiqJobQueue

router = APIRouter(prefix="/api/v1/runs", tags=["repository-analysis"])
SESSION_COOKIE = "issue_to_pr_session"


def _service(request: Request) -> RepositoryAnalysisService:
    github = cast(GitHubConnectionService | None, request.app.state.github_service)
    queue = cast(DramatiqJobQueue | None, request.app.state.job_queue)
    if github is None:
        raise APIError(
            status_code=503,
            code="GITHUB_CONFIGURATION_ERROR",
            message="GitHub authentication is not configured.",
        )
    if queue is None:
        raise APIError(
            status_code=503,
            code="JOB_QUEUE_UNAVAILABLE",
            message="The background job queue is not configured.",
            retryable=True,
        )
    return RepositoryAnalysisService(
        request.app.state.settings,
        request.app.state.database,
        github,
        queue,
        request.app.state.outbox_publisher,
    )


def _require_origin(request: Request, origin: str | None) -> None:
    expected = str(request.app.state.settings.web_origin).rstrip("/")
    if request.app.state.settings.web_origin is None or origin != expected:
        raise APIError(
            status_code=403,
            code="CSRF_ORIGIN_INVALID",
            message="The request origin is not authorized.",
        )


@router.post("", response_model=AnalysisRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_analysis_run(
    payload: AnalysisRunCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> AnalysisRunResponse:
    _require_origin(request, origin)
    result = await _service(request).create(
        session_token,
        payload.preparation_id,
        idempotency_key=idempotency_key,
        request_id=request_id_from_scope(request.scope),
    )
    response.status_code = 202 if result.created else 200
    return result.response


@router.get("/{run_id}", response_model=AnalysisRunResponse)
async def get_analysis_run(
    run_id: uuid.UUID,
    request: Request,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> AnalysisRunResponse:
    return await _service(request).get(session_token, run_id)


@router.post("/{run_id}/retry", response_model=AnalysisRunResponse, status_code=202)
async def retry_analysis_run(
    run_id: uuid.UUID,
    request: Request,
    if_match: Annotated[int, Header(alias="If-Match", ge=1)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> AnalysisRunResponse:
    _require_origin(request, origin)
    return await _service(request).retry(
        session_token,
        run_id,
        request_id=request_id_from_scope(request.scope),
        expected_run_version=if_match,
    )


@router.post("/{run_id}/cancel", response_model=AnalysisRunResponse)
async def cancel_analysis_run(
    run_id: uuid.UUID,
    request: Request,
    if_match: Annotated[int, Header(alias="If-Match", ge=1)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> AnalysisRunResponse:
    _require_origin(request, origin)
    return await _service(request).cancel(
        session_token,
        run_id,
        expected_run_version=if_match,
        idempotency_key=idempotency_key,
    )


@router.post("/{run_id}/resume", response_model=AnalysisRunResponse, status_code=202)
async def resume_agent_run(
    run_id: uuid.UUID,
    request: Request,
    if_match: Annotated[int, Header(alias="If-Match", ge=1)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> AnalysisRunResponse:
    _require_origin(request, origin)
    return await _service(request).resume(
        session_token,
        run_id,
        request_id=request_id_from_scope(request.scope),
        expected_run_version=if_match,
    )
