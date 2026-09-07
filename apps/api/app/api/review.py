import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Header, Request, Response

from app.api.analysis import _require_origin
from app.api.github import SESSION_COOKIE
from app.core.errors import APIError
from app.events.publisher import EventPublicationUnavailable
from app.github.service import GitHubConnectionService
from app.review.contracts import DecisionRequest, DecisionView, ReviewView
from app.review.service import ReviewService

router = APIRouter(prefix="/api/v1/runs", tags=["review"])


def _service(request: Request) -> ReviewService:
    github = cast(GitHubConnectionService | None, request.app.state.github_service)
    if github is None:
        raise APIError(
            status_code=503,
            code="GITHUB_AUTH_UNAVAILABLE",
            message="GitHub authentication is not configured.",
        )
    return ReviewService(
        request.app.state.database, github, request.app.state.settings.event_payload_max_bytes
    )


@router.get("/{run_id}/review-artifact", response_model=ReviewView)
async def get_review(
    run_id: uuid.UUID,
    request: Request,
    response: Response,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> ReviewView:
    response.headers["Cache-Control"] = "no-store"
    return await _service(request).get(session_token, run_id)


@router.get("/{run_id}/decisions", response_model=list[DecisionView])
async def get_decisions(
    run_id: uuid.UUID,
    request: Request,
    response: Response,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> list[DecisionView]:
    response.headers["Cache-Control"] = "no-store"
    return (await _service(request).get(session_token, run_id)).decisions


@router.post("/{run_id}/decisions", response_model=DecisionView)
async def post_decision(
    run_id: uuid.UUID,
    payload: DecisionRequest,
    request: Request,
    response: Response,
    if_match: Annotated[int, Header(alias="If-Match", ge=1)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    origin: Annotated[str | None, Header(alias="Origin", min_length=1, max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> DecisionView:
    _require_origin(request, origin)
    response.headers["Cache-Control"] = "no-store"
    result = await _service(request).decide(
        session_token, run_id, payload, expected_version=if_match, idempotency_key=idempotency_key
    )
    try:
        await request.app.state.outbox_publisher.publish_pending_for_run(run_id)
    except EventPublicationUnavailable:
        pass
    return result
