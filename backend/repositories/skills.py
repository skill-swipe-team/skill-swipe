import asyncpg


class InvalidSkillIds(ValueError):
    pass


async def get_dictionary_rows(connection: asyncpg.Connection):
    return await connection.fetch(
        """SELECT s.id, s.name, ss.synonym FROM skills s
           LEFT JOIN skill_synonyms ss ON ss.skill_id = s.id
           ORDER BY s.id, ss.id"""
    )


async def search_skills(
    connection: asyncpg.Connection, query: str, limit: int, offset: int
):
    return await connection.fetch(
        """
        SELECT s.id, s.name FROM skills s
        WHERE $1 = '' OR strpos(lower(s.name), lower($1)) > 0 OR EXISTS (
            SELECT 1 FROM skill_synonyms ss
            WHERE ss.skill_id = s.id AND strpos(lower(ss.synonym), lower($1)) > 0
        )
        ORDER BY s.name, s.id LIMIT $2 OFFSET $3
        """,
        query.strip(),
        limit,
        offset,
    )


async def get_user_skills(connection: asyncpg.Connection, user_id: int):
    return await connection.fetch(
        """
        SELECT s.id, s.name FROM skills s
        JOIN user_skills us ON us.skill_id = s.id
        WHERE us.user_id = $1 ORDER BY s.name, s.id
        """,
        user_id,
    )


async def replace_user_skills(
    connection: asyncpg.Connection, user_id: int, skill_ids: list[int]
):
    async with connection.transaction():
        await connection.fetchval(
            "SELECT id FROM users WHERE id = $1 FOR UPDATE", user_id
        )
        if any(skill_id > 2**63 - 1 for skill_id in skill_ids):
            raise InvalidSkillIds
        existing = await connection.fetch(
            "SELECT id FROM skills WHERE id = ANY($1::bigint[]) FOR KEY SHARE",
            skill_ids,
        )
        if len(existing) != len(skill_ids):
            raise InvalidSkillIds
        await connection.execute(
            "DELETE FROM user_skills WHERE user_id = $1 AND skill_id <> ALL($2::bigint[])",
            user_id,
            skill_ids,
        )
        await connection.execute(
            """
            INSERT INTO user_skills (user_id, skill_id)
            SELECT $1, skill_id FROM unnest($2::bigint[]) AS ids(skill_id)
            ON CONFLICT (user_id, skill_id) DO NOTHING
            """,
            user_id,
            skill_ids,
        )
        return await get_user_skills(connection, user_id)
