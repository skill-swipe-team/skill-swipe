from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, StringConstraints

from backend.api.skills import CurrentUser, Skill
from backend.auth.dependencies import Connection
from backend.ml import api as ml_api
from backend.ml.config import LLMConfig
from backend.ml.llm import LLMClient
from backend.ml.service import DailyLimitExceeded, LLMCallStore
from backend.repositories import projects
from backend.repositories.skills import InvalidSkillIds
from backend.services.skill_extraction import extract_project_skills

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


def require_llm_processing(llm_processing: bool) -> None:
    if not llm_processing:
        raise HTTPException(403, "LLM_PROCESSING_CONSENT_REQUIRED")


@router.post("", response_model=Project, status_code=201)
async def create_project(
    body: ProjectCreate,
    connection: Connection,
    user: CurrentUser,
    config: Annotated[LLMConfig, Depends(ml_api.llm_config)],
    client: Annotated[LLMClient, Depends(ml_api.llm_client)],
    prompt: Annotated[str, Depends(ml_api.extraction_prompt)],
    store: Annotated[LLMCallStore | None, Depends(ml_api.llm_store)],
    llm_processing: Annotated[
        bool,
        Query(
            description="Я разрешаю передать описание проекта в LLM для извлечения навыков."
        ),
    ] = False,
):
    """Create a project in owner mode and extract its skills with ML-1."""
    require_owner(user)
    require_llm_processing(llm_processing)
    try:
        skill_weights = await extract_project_skills(
            connection,
            body.description,
            prompt=prompt,
            config=config,
            client=client,
            store=store,
            user_id=user["id"],
        )
        return await projects.create_project(
            connection,
            user["id"],
            **body.model_dump(),
            skill_weights=skill_weights,
        )
    except DailyLimitExceeded:
        raise HTTPException(429, "DAILY_LLM_LIMIT_EXCEEDED") from None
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
    config: Annotated[LLMConfig, Depends(ml_api.llm_config)],
    client: Annotated[LLMClient, Depends(ml_api.llm_client)],
    prompt: Annotated[str, Depends(ml_api.extraction_prompt)],
    store: Annotated[LLMCallStore | None, Depends(ml_api.llm_store)],
    llm_processing: Annotated[
        bool,
        Query(
            description="Я разрешаю передать описание проекта в LLM для извлечения навыков."
        ),
    ] = False,
):
    """Update your project in owner mode. A changed description replaces its skills."""
    require_owner(user)
    require_llm_processing(llm_processing)
    try:
        while True:
            expected_description = await projects.get_owned_project_description(
                connection, project_id, user["id"]
            )
            skill_weights = None
            if expected_description != body.description:
                skill_weights = await extract_project_skills(
                    connection,
                    body.description,
                    prompt=prompt,
                    config=config,
                    client=client,
                    store=store,
                    user_id=user["id"],
                )
            try:
                return await projects.update_project(
                    connection,
                    project_id,
                    user["id"],
                    **body.model_dump(),
                    expected_description=expected_description,
                    skill_weights=skill_weights,
                )
            except projects.ProjectChanged:
                continue
    except DailyLimitExceeded:
        raise HTTPException(429, "DAILY_LLM_LIMIT_EXCEEDED") from None
    except projects.ProjectAccessDenied:
        raise HTTPException(403, "PROJECT_ACCESS_DENIED") from None
    except projects.ProjectNotFound:
        raise HTTPException(404, "PROJECT_NOT_FOUND") from None
    except InvalidSkillIds:
        raise HTTPException(409, "SKILL_DICTIONARY_CHANGED") from None
