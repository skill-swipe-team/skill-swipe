"""Internal ID-only contract. Only the backend holds the service token."""

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from secrets import compare_digest
from typing import Annotated, Literal, Protocol

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field

from backend.database import environment
from backend.ml.ranking import History, Profile, Skill, rank

Identifier = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]
Kind = Literal["expert", "project"]


class Subject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Kind
    id: Identifier


class RankRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: Subject
    candidate_ids: list[Identifier] = Field(max_length=500)


class Match(BaseModel):
    id: Identifier
    score: float = Field(ge=0, le=1)


class RankResponse(BaseModel):
    ranking: list[Match]
    model_version: str


@dataclass(frozen=True)
class Batch:
    subject: Profile
    candidates: dict[int, Profile]
    history: History = field(default_factory=History)


class RankSource(Protocol):
    async def load(self, subject: Subject, ids: tuple[int, ...]) -> Batch | None:
        """Return None for a missing subject. Omit ineligible candidates."""
        ...


@lru_cache(maxsize=1)
def samples():
    root = Path(__file__).resolve().parents[2] / "data/samples"
    profiles = {}
    for kind, folder, key in (
        ("expert", "resumes", "skills_expected"),
        ("project", "projects", "project_skills_expected"),
    ):
        for path in (root / folder).glob("*.expected.json"):
            row = json.loads(path.read_text(encoding="utf-8-sig"))
            identifier = int(row["sample_id"].split("_")[-1])
            profiles[kind, identifier] = Profile(
                tuple(Skill(s["name"]) for s in row[key])
            )
    if not profiles:
        raise FileNotFoundError("Missing ML2 samples")
    return profiles


class SampleSource:
    async def load(self, subject: Subject, ids: tuple[int, ...]) -> Batch | None:
        data = samples()
        other = "project" if subject.type == "expert" else "expert"
        profile = data.get((subject.type, subject.id))
        if profile is None:
            return None
        return Batch(profile, {i: data[other, i] for i in ids if (other, i) in data})


key_header = APIKeyHeader(name="X-ML2-Token", auto_error=False)


def authorize(token: Annotated[str | None, Security(key_header)]):
    expected = environment().get("ML2_INTERNAL_TOKEN")
    if (
        not expected
        or not token
        or not compare_digest(token.encode(), expected.encode())
    ):
        raise HTTPException(403, "Internal access required")


def source_for(request: Request) -> RankSource:
    source = getattr(request.app.state, "ml2_source", None)
    if source is not None:
        return source
    if environment().get("ML2_SOURCE") == "samples":
        return SampleSource()
    raise HTTPException(503, "Rank source unavailable")


router = APIRouter(prefix="/ml", tags=["ML"])


@router.post(
    "/rank",
    dependencies=[Depends(authorize)],
    responses={
        403: {"description": "Internal access required"},
        404: {"description": "Unknown subject"},
        503: {"description": "Rank source unavailable"},
    },
)
async def rank_ids(
    payload: RankRequest, source: Annotated[RankSource, Depends(source_for)]
) -> RankResponse:
    ids = tuple(dict.fromkeys(payload.candidate_ids))
    try:
        batch = await source.load(payload.subject, ids)
    except (OSError, ValueError, RuntimeError) as exc:
        raise HTTPException(503, "Rank source unavailable") from exc
    if batch is None:
        raise HTTPException(404, "Unknown subject")
    candidates = {i: batch.candidates[i] for i in ids if i in batch.candidates}
    return RankResponse(
        **rank(
            batch.subject,
            candidates,
            subject_type=payload.subject.type,
            history=batch.history,
        )
    )


router_demo = FastAPI(title="ML2 local integration")
router_demo.include_router(router)
