"""Internal ML HTTP API.

Both endpoints are contracts and return ``501`` until their implementations
land. Backend can integrate against the OpenAPI schema and replace the calls
with stubs on its side.
"""

from fastapi import APIRouter, HTTPException, status

from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    RankRequest,
    RankResponse,
)

router = APIRouter(prefix="/ml", tags=["ML"])

_NOT_IMPLEMENTED_RESPONSE = {
    501: {"description": "ML implementation is not available yet."}
}


@router.post(
    "/skills/extract",
    response_model=ExtractSkillsResponse,
    responses=_NOT_IMPLEMENTED_RESPONSE,
    summary="Extract skills from a text (ML-1)",
    description=(
        "Accepts resume, profile, or project text. The caller must already "
        "have the ``llm_processing`` consent. Phone numbers, emails, links, "
        "and full names are masked before any external call."
    ),
)
async def extract_skills(request: ExtractSkillsRequest) -> ExtractSkillsResponse:
    """Return skills with importance; ML-1 is not implemented yet."""
    del request
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="ML-1 skill extraction is not implemented yet.",
    )


@router.post(
    "/rank",
    response_model=RankResponse,
    responses=_NOT_IMPLEMENTED_RESPONSE,
    summary="Rank candidates for a subject (ML-2)",
    description=(
        "Scores candidates for one expert or project. The backend falls back "
        "to rule-based ranking when ML-2 is unavailable."
    ),
)
async def rank(request: RankRequest) -> RankResponse:
    """Return candidate scores; ML-2 is not implemented yet."""
    del request
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="ML-2 ranking is not implemented yet.",
    )
