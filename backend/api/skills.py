from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.auth.dependencies import Connection, get_current_user
from backend.repositories import skills

router = APIRouter(prefix="/api/v1", tags=["Skills"])
CurrentUser = Annotated[asyncpg.Record, Depends(get_current_user)]


class Skill(BaseModel):
    id: int
    name: str


class SkillList(BaseModel):
    skills: list[Skill]


class SkillSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(max_length=100)

    @field_validator("skill_ids")
    @classmethod
    def unique_ids(cls, values: list[int]) -> list[int]:
        if len(set(values)) != len(values):
            raise ValueError("skill_ids must be unique")
        return values


@router.get(
    "/skills", response_model=SkillList, dependencies=[Depends(get_current_user)]
)
async def search_skills(
    connection: Connection,
    query: str = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    rows = await skills.search_skills(connection, query, limit, offset)
    return {"skills": [dict(row) for row in rows]}


@router.get("/users/me/skills", response_model=SkillList)
async def get_my_skills(connection: Connection, user: CurrentUser):
    rows = await skills.get_user_skills(connection, user["id"])
    return {"skills": [dict(row) for row in rows]}


@router.put("/users/me/skills", response_model=SkillList)
async def replace_my_skills(
    selection: SkillSelection, connection: Connection, user: CurrentUser
):
    try:
        rows = await skills.replace_user_skills(
            connection, user["id"], selection.skill_ids
        )
    except skills.InvalidSkillIds:
        raise HTTPException(400, "INVALID_SKILL_IDS") from None
    return {"skills": [dict(row) for row in rows]}
