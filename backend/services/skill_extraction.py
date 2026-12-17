from starlette.concurrency import run_in_threadpool

from backend.ml.extraction import fallback_extract_skills
from backend.ml.normalization import SkillDictionary, normalize_skill_key
from backend.repositories.skills import get_dictionary_rows


def _match_skill_ids(text, rows):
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


async def extract_skill_ids(connection, text):
    rows = await get_dictionary_rows(connection)
    return await run_in_threadpool(_match_skill_ids, text, rows)
