"""Internal ML-1 HTTP API.

The endpoint currently returns a deterministic synthetic result so the backend
can integrate against the agreed contract before the real model is connected.
The stub never calls an LLM and is marked with ``model_version="stub-v1"``.
"""

from fastapi import APIRouter

from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    SkillCandidate,
)

router = APIRouter(prefix="/ml", tags=["ML"])

_STUB_SKILLS = (
    SkillCandidate(name="Python", importance=0.9),
    SkillCandidate(name="FastAPI", importance=0.8),
    SkillCandidate(name="PostgreSQL", importance=0.7),
    SkillCandidate(name="Docker", importance=0.6),
)
_STUB_MODEL_VERSION = "stub-v1"


@router.post(
    "/skills/extract",
    response_model=ExtractSkillsResponse,
    summary="Extract skills from a text (ML-1)",
    description=(
        "Accepts resume, profile, or project text. The current implementation "
        "returns a deterministic synthetic result with "
        "``model_version='stub-v1'`` and does not call an LLM. When the real "
        "model is connected, the caller must already have the "
        "``llm_processing`` consent, and phone numbers, emails, links, and "
        "full names are masked before any external call."
    ),
)
async def extract_skills(request: ExtractSkillsRequest) -> ExtractSkillsResponse:
    """Return predefined skills without calling an LLM."""
    del request
    return ExtractSkillsResponse(
        skills=list(_STUB_SKILLS),
        model_version=_STUB_MODEL_VERSION,
    )
