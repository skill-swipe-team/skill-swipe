from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.api.skills import CurrentUser
from backend.auth.dependencies import Connection
from backend.repositories.swipes import SwipeError, save_swipe

router = APIRouter(prefix="/api/v1", tags=["Swipes"])
PositiveId = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


class SwipeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: PositiveId
    expert_id: PositiveId | None = None
    direction: Literal["right", "left"]


class SwipeResult(BaseModel):
    swipe_id: int
    matched: bool
    match_id: int | None


@router.post(
    "/swipes",
    status_code=201,
    response_model=SwipeResult,
    responses={
        200: {"model": SwipeResult, "description": "Existing decision"},
        401: {"description": "Authentication required"},
        403: {"description": "Forbidden interaction"},
        404: {"description": "Unavailable project or expert"},
        409: {"description": "Inactive project or conflicting decision"},
    },
)
async def swipe(
    body: SwipeRequest, response: Response, connection: Connection, user: CurrentUser
):
    """Record a decision for a project. Owners must specify the expert.
    Two right swipes for the same pair create one match.
    """
    try:
        created, result = await save_swipe(
            connection, user["id"], body.project_id, body.expert_id, body.direction
        )
    except SwipeError as exc:
        raise HTTPException(exc.status, exc.code) from None
    if not created:
        response.status_code = 200
    return result
