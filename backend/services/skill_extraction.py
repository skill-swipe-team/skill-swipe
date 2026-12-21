from starlette.concurrency import run_in_threadpool

from backend.ml.config import LLMConfig
from backend.ml.extraction import fallback_extract_skills, run_extraction
from backend.ml.llm import LLMClient
from backend.ml.normalization import SkillDictionary, normalize_skill_key
from backend.ml.service import LLMCallStore
from backend.repositories.skills import get_dictionary_rows


def _build_dictionary(rows):
    ids = {row["name"]: row["id"] for row in rows}
    aliases = dict.fromkeys((name, name) for name in ids)
    for row in rows:
        if row["synonym"]:
            aliases[(row["synonym"], row["name"])] = None
    dictionary = SkillDictionary(
        tuple(ids), {normalize_skill_key(a): n for a, n in aliases}, tuple(aliases)
    )
    return ids, dictionary


def _match_skill_ids(text, rows):
    ids, dictionary = _build_dictionary(rows)
    extracted = fallback_extract_skills(text, dictionary)
    return list(dict.fromkeys(ids[s.name] for s in extracted if s.name in ids))


async def extract_skill_ids(connection, text):
    rows = await get_dictionary_rows(connection)
    return await run_in_threadpool(_match_skill_ids, text, rows)


async def extract_project_skills(
    connection,
    text,
    *,
    prompt: str,
    config: LLMConfig,
    client: LLMClient | None = None,
    store: LLMCallStore | None = None,
    user_id: int | None = None,
) -> list[tuple[int, float]]:
    """Extract project skills with ML-1 and map canonical names to dictionary ids."""
    rows = await get_dictionary_rows(connection)
    ids, dictionary = _build_dictionary(rows)
    outcome = await run_extraction(
        text,
        prompt=prompt,
        config=config,
        client=client,
        store=store,
        user_id=user_id,
        dictionary=dictionary,
    )
    return [
        (ids[skill.name], skill.importance)
        for skill in outcome.skills
        if skill.name in ids
    ]
