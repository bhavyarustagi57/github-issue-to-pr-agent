import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Cookie, Request

from app.api.github import SESSION_COOKIE
from app.core.errors import APIError
from app.github.service import GitHubConnectionService
from app.planner.contracts import PlanningArtifactResponse, PlanningWorkspaceResponse
from app.planner.query import PlanningArtifactService

router = APIRouter(prefix="/api/v1/runs", tags=["planning"])


def _service(request: Request) -> PlanningArtifactService:
    github = cast(GitHubConnectionService | None, request.app.state.github_service)
    if github is None:
        raise APIError(
            status_code=503,
            code="GITHUB_AUTH_UNAVAILABLE",
            message="GitHub authentication is not configured.",
        )
    return PlanningArtifactService(request.app.state.database, github)


@router.get("/{run_id}/plan", response_model=PlanningArtifactResponse)
async def get_planning_artifact(
    run_id: uuid.UUID,
    request: Request,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> PlanningArtifactResponse:
    return await _service(request).get(session_token, run_id)


@router.get("/{run_id}/planning-workspace", response_model=PlanningWorkspaceResponse)
async def get_planning_workspace(
    run_id: uuid.UUID,
    request: Request,
    session_token: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> PlanningWorkspaceResponse:
    return await _service(request).get_workspace(session_token, run_id)
