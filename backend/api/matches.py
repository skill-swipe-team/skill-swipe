from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from backend.api.feed import ExpertCard, ProjectCard
from backend.api.skills import CurrentUser
from backend.auth.dependencies import Connection
from backend.repositories.matches import list_user_matches

router = APIRouter(prefix="/api/v1", tags=["Matches"])


class MatchProject(ProjectCard):
    status: str


class MatchItem(BaseModel):
    id: int
    role: Literal["expert", "owner"]
    status: str
    created_at: datetime
    project: MatchProject
    expert: ExpertCard


class MatchesPage(BaseModel):
    items: list[MatchItem]
    limit: int
    offset: int
    has_more: bool


@router.get(
    "/matches",
    response_model=MatchesPage,
    responses={
        401: {"description": "Valid JWT required"},
        403: {"description": "Core consent required"},
    },
)
async def get_matches(
    connection: Connection,
    user: CurrentUser,
    role: Annotated[
        Literal["all", "expert", "owner"],
        Query(description="Your role in the match, independent of active account mode"),
    ] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    """List your mutual matches, newest first, with current project details and skills."""
    return await list_user_matches(connection, user["id"], role, limit, offset)
