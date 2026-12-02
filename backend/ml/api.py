"""Internal ML-1 HTTP API.

The endpoint runs the real ML-1 pipeline: masking and LLM extraction through
SSK-27, dictionary normalization, and the NFR-09 dictionary fallback when the
provider is unavailable. The response contract stays unchanged.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from backend.ml.config import LLMConfig, get_llm_config
from backend.ml.extraction import run_extraction
from backend.ml.llm import LLMClient, create_llm_client
from backend.ml.normalization import SkillDictionary, default_dictionary
from backend.ml.openrouter import DEFAULT_PROMPT, load_prompt
from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    SkillCandidate,
)
from backend.ml.service import LLMCallStore
from backend.repositories.llm_calls import AsyncpgLLMCallStore

router = APIRouter(prefix="/ml", tags=["ML"])


def llm_config() -> LLMConfig:
    return get_llm_config()


def llm_client(
    config: Annotated[LLMConfig, Depends(llm_config)],
) -> LLMClient:
    return create_llm_client(config)


def extraction_prompt() -> str:
    return load_prompt(DEFAULT_PROMPT)


def extraction_dictionary() -> SkillDictionary:
    return default_dictionary()


def llm_store(request: Request) -> LLMCallStore | None:
    pool = getattr(request.app.state, "db_pool", None)
    if pool is None:
        return None
    return AsyncpgLLMCallStore(pool)


@router.post(
    "/skills/extract",
    response_model=ExtractSkillsResponse,
    summary="Extract skills from a text (ML-1)",
    description=(
        "Accepts resume, profile, or project text. The response contains only "
        "canonical skill names and importance; no user identifiers, source "
        "text, contacts or ``skill_id`` are returned. The caller must verify "
        "the ``llm_processing`` consent before calling this endpoint. Phone "
        "numbers, emails, links, usernames and full names are masked before "
        "any external LLM call. If the provider is unavailable, the endpoint "
        "falls back to the skill dictionary and marks the result with "
        "``model_version='dictionary-fallback-v1'``."
    ),
)
async def extract_skills(
    request: ExtractSkillsRequest,
    config: Annotated[LLMConfig, Depends(llm_config)],
    client: Annotated[LLMClient, Depends(llm_client)],
    prompt: Annotated[str, Depends(extraction_prompt)],
    dictionary: Annotated[SkillDictionary, Depends(extraction_dictionary)],
    store: Annotated[LLMCallStore | None, Depends(llm_store)],
) -> ExtractSkillsResponse:
    """Extract and normalize skills from one resume, profile or project text."""
    outcome = await run_extraction(
        request.text,
        prompt=prompt,
        config=config,
        client=client,
        store=store,
        dictionary=dictionary,
    )
    return ExtractSkillsResponse(
        skills=[
            SkillCandidate(name=skill.name, importance=skill.importance)
            for skill in outcome.skills
        ],
        model_version=outcome.model_version,
    )
