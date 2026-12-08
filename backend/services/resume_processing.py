import logging

import asyncpg
from starlette.concurrency import run_in_threadpool

from backend.ml.extraction import FALLBACK_MODEL_VERSION, fallback_extract_skills
from backend.ml.normalization import SkillDictionary, normalize_skill_key
from backend.repositories.skills import (
    InvalidSkillIds,
    get_dictionary_rows,
    replace_user_skills,
)
from backend.services.resume_parser import ResumeError, parse_resume


def extract_resume_skills(text, rows):
    ids = {row["name"]: row["id"] for row in rows}
    aliases = dict.fromkeys((name, name) for name in ids)
    for row in rows:
        if row["synonym"]:
            aliases[(row["synonym"], row["name"])] = None
    dictionary = SkillDictionary(
        tuple(ids), {normalize_skill_key(a): n for a, n in aliases}, tuple(aliases)
    )
    extracted = fallback_extract_skills(text, dictionary)
    return list(dict.fromkeys(ids[s.name] for s in extracted if s.name in ids))


async def process_resume(
    connection: asyncpg.Connection, user_id: int, filename: str, data: bytes
):
    text = await run_in_threadpool(parse_resume, filename, data)
    rows = await get_dictionary_rows(connection)
    skill_ids = await run_in_threadpool(extract_resume_skills, text, rows)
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
