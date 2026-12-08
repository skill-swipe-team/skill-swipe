"""ML-1 extraction pipeline: LLM, normalization and dictionary fallback."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from backend.ml.config import LLMConfig
from backend.ml.evaluation import ExtractedSkill
from backend.ml.llm import LLMClient
from backend.ml.normalization import SkillDictionary, default_dictionary
from backend.ml.openrouter import OpenRouterError
from backend.ml.service import LLMCallStore, extract_skills_with_limits

FALLBACK_MODEL_VERSION = "dictionary-fallback-v1"


@dataclass(frozen=True)
class ExtractionOutcome:
    """Validated skills plus the path that produced them."""

    skills: list[ExtractedSkill]
    model_version: str
    fallback: bool = False


def normalize_extracted_skills(
    skills: list[ExtractedSkill],
    dictionary: SkillDictionary | None = None,
) -> list[ExtractedSkill]:
    """Map names to canonical skills and drop names outside the dictionary."""
    index = dictionary or default_dictionary()
    importance_by_name: dict[str, float] = {}
    order: list[str] = []

    for skill in skills:
        canonical = index.normalize(skill.name)
        if canonical is None:
            continue
        if canonical not in importance_by_name:
            order.append(canonical)
            importance_by_name[canonical] = skill.importance
        else:
            importance_by_name[canonical] = max(
                importance_by_name[canonical], skill.importance
            )

    return [
        ExtractedSkill(name=name, importance=importance_by_name[name]) for name in order
    ]


def fallback_extract_skills(
    text: str,
    dictionary: SkillDictionary | None = None,
) -> list[ExtractedSkill]:
    """Extract known skills by scanning the text with the dictionary aliases."""
    index = dictionary or default_dictionary()
    return [
        ExtractedSkill(name=name, importance=0.5) for name in index.find_skills(text)
    ]


async def run_extraction(
    text: str,
    *,
    prompt: str,
    config: LLMConfig,
    client: LLMClient | None = None,
    store: LLMCallStore | None = None,
    user_id: int | None = None,
    dictionary: SkillDictionary | None = None,
) -> ExtractionOutcome:
    """Run the LLM path and fall back to the dictionary when it is unavailable."""
    index = dictionary or default_dictionary()
    try:
        result = await extract_skills_with_limits(
            text,
            prompt=prompt,
            config=config,
            client=client,
            store=store,
            user_id=user_id,
        )
    except (OpenRouterError, TimeoutError, ValueError) as error:
        if isinstance(error, OpenRouterError):
            reason = error.reason
        elif isinstance(error, TimeoutError):
            reason = "timeout"
        else:
            reason = "invalid_value"
        logging.getLogger(__name__).warning(
            "ML extraction used dictionary fallback: reason=%s http_status=%s",
            reason,
            getattr(error, "status_code", None),
        )
        return ExtractionOutcome(
            skills=fallback_extract_skills(text, index),
            model_version=FALLBACK_MODEL_VERSION,
            fallback=True,
        )

    return ExtractionOutcome(
        skills=normalize_extracted_skills(result.skills, index),
        model_version=result.model_version,
        fallback=False,
    )
