import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Request, Response

from app.api.github import SESSION_COOKIE
from app.core.errors import APIError
from app.github.service import GitHubConnectionService
from app.operations.contracts import RunDiagnostic
from app.operations.query import RunDiagnosticService

router = APIRouter(prefix="/api/v1/runs", tags=["operations"])


@router.get("/{run_id}/diagnostics", response_model=RunDiagnostic)
async def run_diagnostics(
    run_id: uuid.UUID,
    request: Request,
    response: Response,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> RunDiagnostic:
    github = cast(GitHubConnectionService | None, request.app.state.github_service)
    if github is None:
        raise APIError(
            status_code=503,
            code="GITHUB_AUTH_UNAVAILABLE",
            message="GitHub authentication is not configured.",
        )
    response.headers["Cache-Control"] = "no-store"
    return await RunDiagnosticService(
        request.app.state.database, github, request.app.state.settings.max_repair_attempts
    ).get(session_token, run_id)
