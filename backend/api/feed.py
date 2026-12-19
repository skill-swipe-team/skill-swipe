from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.api.skills import CurrentUser, Skill
from backend.auth.dependencies import Connection
from backend.repositories import feed

router = APIRouter(prefix="/api/v1", tags=["Feed"])


class ExpertCard(BaseModel):
    id: int
    skills: list[Skill]


class ProjectCard(BaseModel):
    id: int
    title: str
    description: str
    skills: list[Skill]


class MatchMetrics(BaseModel):
    score: float
    matched_count: int
    required_count: int
    matching_skills: list[Skill]


class RecommendedProject(MatchMetrics):
    project: ProjectCard


class RecommendedExpert(MatchMetrics):
    expert: ExpertCard


class FeedPage(BaseModel):
    ranking_version: str = "skills-overlap-v1"
    limit: int
    offset: int
    has_more: bool


class ProjectFeed(FeedPage):
    mode: Literal["expert"]
    project_id: None
    items: list[RecommendedProject]


class ExpertFeed(FeedPage):
    mode: Literal["owner"]
    project_id: int
    items: list[RecommendedExpert]


@router.get(
    "/feed",
    response_model=ProjectFeed | ExpertFeed,
    responses={
        401: {"description": "A valid user JWT is required"},
        403: {"description": "Consent and an active account mode are required"},
        404: {"description": "Project not found or belongs to another user"},
        409: {"description": "The selected project is not active"},
    },
)
async def get_feed(
    connection: Connection,
    user: CurrentUser,
    project_id: Annotated[
        int | None, Query(gt=0, le=2**63 - 1, description="Required only in owner mode")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    """Rank active projects for experts or experts for an owner's selected project.
    Score is ML-2 compatibility or skill coverage when using the rules fallback.
    """
    mode = user["active_mode"]
    try:
        if mode == "expert":
            if project_id is not None:
                raise HTTPException(422, "PROJECT_ID_NOT_ALLOWED")
            page = await feed.get_recommended_projects(
                connection, user["id"], limit, offset
            )
        elif mode == "owner":
            if project_id is None:
                raise HTTPException(422, "PROJECT_ID_REQUIRED")
            try:
                page = await feed.get_recommended_experts(
                    connection, user["id"], project_id, limit, offset
                )
            except feed.ProjectNotFound:
                raise HTTPException(404, "PROJECT_NOT_FOUND") from None
            except feed.ProjectNotActive:
                raise HTTPException(409, "PROJECT_NOT_ACTIVE") from None
        else:
            raise HTTPException(403, "FEED_MODE_REQUIRED")
    except PermissionError:
        raise HTTPException(403, "FEED_ACCESS_DENIED") from None
    return {
        "mode": mode,
        "project_id": project_id,
        "limit": limit,
        "offset": offset,
        **page,
    }
