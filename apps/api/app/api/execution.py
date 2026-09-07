import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Request, Response

from app.api.github import SESSION_COOKIE
from app.core.errors import APIError
from app.github.service import GitHubConnectionService
from app.implementation.query import ExecutionHistoryService, ExecutionWorkspace

router = APIRouter(prefix="/api/v1/runs", tags=["execution"])


@router.get("/{run_id}/execution-workspace", response_model=ExecutionWorkspace)
async def execution_workspace(
    run_id: uuid.UUID,
    request: Request,
    response: Response,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> ExecutionWorkspace:
    github = cast(GitHubConnectionService | None, request.app.state.github_service)
    if github is None:
        raise APIError(
            status_code=503,
            code="GITHUB_AUTH_UNAVAILABLE",
            message="GitHub authentication is not configured.",
        )
    response.headers["Cache-Control"] = "no-store"
    return await ExecutionHistoryService(request.app.state.database, github).get(
        session_token, run_id
    )
