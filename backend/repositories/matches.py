from collections import defaultdict

import asyncpg

MATCH_PAGE = """
    SELECT m.id, m.status, m.created_at, m.expert_id, m.project_id,
           CASE WHEN m.expert_id = $1 THEN 'expert' ELSE 'owner' END AS role,
           p.title, p.description, p.status AS project_status
    FROM matches m JOIN projects p ON p.id = m.project_id
    WHERE (m.expert_id = $1 OR p.owner_id = $1)
      AND ($2 = 'all' OR ($2 = 'expert' AND m.expert_id = $1)
                      OR ($2 = 'owner' AND p.owner_id = $1))
    ORDER BY m.created_at DESC, m.id DESC
    LIMIT $3 OFFSET $4
"""

PROJECT_SKILLS = """
    SELECT ps.project_id AS card_id, s.id, s.name
    FROM project_skills ps JOIN skills s ON s.id = ps.skill_id
    WHERE ps.project_id = ANY($1::bigint[]) ORDER BY ps.project_id, s.name, s.id
"""

EXPERT_SKILLS = """
    SELECT us.user_id AS card_id, s.id, s.name
    FROM user_skills us JOIN skills s ON s.id = us.skill_id
    WHERE us.user_id = ANY($1::bigint[]) ORDER BY us.user_id, s.name, s.id
"""


async def _card_skills(connection, query, card_ids):
    grouped = defaultdict(list)
    for row in await connection.fetch(query, list(card_ids)):
        grouped[row["card_id"]].append({"id": row["id"], "name": row["name"]})
    return grouped


async def list_user_matches(
    connection: asyncpg.Connection, user_id: int, role: str, limit: int, offset: int
):
    async with connection.transaction(isolation="repeatable_read", readonly=True):
        rows = await connection.fetch(MATCH_PAGE, user_id, role, limit + 1, offset)
        page = rows[:limit]
        items = []
        if page:
            project_skills = await _card_skills(
                connection, PROJECT_SKILLS, {r["project_id"] for r in page}
            )
            expert_skills = await _card_skills(
                connection, EXPERT_SKILLS, {r["expert_id"] for r in page}
            )
            for row in page:
                items.append(
                    {
                        "id": row["id"],
                        "status": row["status"],
                        "created_at": row["created_at"],
                        "role": row["role"],
                        "project": {
                            "id": row["project_id"],
                            "title": row["title"],
                            "description": row["description"],
                            "status": row["project_status"],
                            "skills": project_skills[row["project_id"]],
                        },
                        "expert": {
                            "id": row["expert_id"],
                            "skills": expert_skills[row["expert_id"]],
                        },
                    }
                )
    return {
        "items": items,
        "limit": limit,
        "offset": offset,
        "has_more": len(rows) > limit,
    }
