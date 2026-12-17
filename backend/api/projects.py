from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.api.skills import CurrentUser, Skill
from backend.auth.dependencies import Connection
from backend.repositories import projects
from backend.repositories.skills import InvalidSkillIds

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])
ProjectId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Status = Literal["draft", "active", "paused", "closed"]


class ProjectFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ]


class ProjectCreate(ProjectFields):
    status: Literal["draft", "active"] = "active"


class ProjectUpdate(ProjectFields):
    status: Status


class ProjectSkill(Skill):
    weight: float | None


class Project(BaseModel):
    id: int
    owner_id: int
    title: str
    description: str
    status: Status
    created_at: datetime
    skills: list[ProjectSkill]


class ProjectList(BaseModel):
    projects: list[Project]


def require_owner(user):
    if user["active_mode"] != "owner":
        raise HTTPException(403, "OWNER_MODE_REQUIRED")


@router.post("", response_model=Project, status_code=201)
async def create_project(
    body: ProjectCreate, connection: Connection, user: CurrentUser
):
    """Create a project in owner mode and extract its skills locally."""
    require_owner(user)
    try:
        return await projects.create_project(
            connection, user["id"], **body.model_dump()
        )
    except InvalidSkillIds:
        raise HTTPException(409, "SKILL_DICTIONARY_CHANGED") from None


@router.get("/me", response_model=ProjectList)
async def list_my_projects(
    connection: Connection,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
):
    """List your projects in all statuses, newest first."""
    return {
        "projects": await projects.list_projects(connection, user["id"], limit, offset)
    }


@router.get("/{project_id}", response_model=Project)
async def get_project(project_id: ProjectId, connection: Connection, user: CurrentUser):
    """Read your own project in any status or another user's active project."""
    try:
        return await projects.get_project(connection, project_id, user["id"])
    except projects.ProjectNotFound:
        raise HTTPException(404, "PROJECT_NOT_FOUND") from None


@router.put("/{project_id}", response_model=Project)
async def update_project(
    project_id: ProjectId,
    body: ProjectUpdate,
    connection: Connection,
    user: CurrentUser,
):
    """Update your project in owner mode. A changed description replaces its extracted skills."""
    require_owner(user)
    try:
        return await projects.update_project(
            connection, project_id, user["id"], **body.model_dump()
        )
    except projects.ProjectAccessDenied:
        raise HTTPException(403, "PROJECT_ACCESS_DENIED") from None
    except projects.ProjectNotFound:
        raise HTTPException(404, "PROJECT_NOT_FOUND") from None
    except InvalidSkillIds:
        raise HTTPException(409, "SKILL_DICTIONARY_CHANGED") from None
