import logging

import asyncpg
from starlette.concurrency import run_in_threadpool

from backend.ml.extraction import FALLBACK_MODEL_VERSION
from backend.repositories.skills import (
    InvalidSkillIds,
    replace_user_skills,
)
from backend.services.resume_parser import ResumeError, parse_resume
from backend.services.skill_extraction import extract_skill_ids


async def process_resume(
    connection: asyncpg.Connection, user_id: int, filename: str, data: bytes
):
    text = await run_in_threadpool(parse_resume, filename, data)
    skill_ids = await extract_skill_ids(connection, text)
    if not skill_ids:
        raise ResumeError(422, "NO_SKILLS_FOUND")
    try:
        saved = await replace_user_skills(connection, user_id, skill_ids)
    except InvalidSkillIds:
        raise ResumeError(409, "SKILL_DICTIONARY_CHANGED") from None
    logging.getLogger("uvicorn.error").info(
        "Resume extraction used local dictionary: reason=resume_local_only"
    )
    return {
        "skills": [dict(row) for row in saved],
        "model_version": FALLBACK_MODEL_VERSION,
    }
