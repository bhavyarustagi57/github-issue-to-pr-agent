import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Header, Request, Response
from redis.exceptions import RedisError

from app.api.analysis import _require_origin
from app.api.github import SESSION_COOKIE
from app.api.review import _service as review_service
from app.core.errors import APIError
from app.core.request_id import request_id_from_scope
from app.events.publisher import EventPublicationUnavailable
from app.publication.contracts import PublicationRequest, PublicationSnapshot
from app.publication.service import PublicationService

router = APIRouter(prefix="/api/v1/runs", tags=["publication"])


def service(request: Request) -> PublicationService:
    review = review_service(request)
    return PublicationService(review.database, review.github, review.max_bytes)


@router.get("/{run_id}/pull-request", response_model=PublicationSnapshot)
async def get_publication(
    run_id: uuid.UUID,
    request: Request,
    response: Response,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> PublicationSnapshot:
    response.headers["Cache-Control"] = "no-store"
    return await service(request).get(session_token, run_id)


@router.post("/{run_id}/pull-request", response_model=PublicationSnapshot, status_code=202)
async def post_publication(
    run_id: uuid.UUID,
    payload: PublicationRequest,
    request: Request,
    response: Response,
    if_match: Annotated[int, Header(alias="If-Match", ge=1)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    origin: Annotated[str | None, Header(alias="Origin", max_length=2048)] = None,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> PublicationSnapshot:
    _require_origin(request, origin)
    if request.app.state.job_queue is None:
        raise APIError(
            status_code=503, code="JOB_QUEUE_UNAVAILABLE", message="The job queue is unavailable."
        )
    current = service(request)
    job = await current.start(
        session_token,
        run_id,
        payload.approval_id,
        if_match,
        idempotency_key,
        request_id_from_scope(request.scope),
    )
    if job is not None:
        try:
            request.app.state.job_queue.enqueue_orchestration(job)
        except RedisError:
            raise APIError(
                status_code=503,
                code="JOB_QUEUE_UNAVAILABLE",
                message="Publication is recorded; recover dispatch when the queue returns.",
                retryable=True,
            ) from None
    try:
        await request.app.state.outbox_publisher.publish_pending_for_run(run_id)
    except EventPublicationUnavailable:
        pass
    response.headers["Cache-Control"] = "no-store"
    return await current.get(session_token, run_id)
