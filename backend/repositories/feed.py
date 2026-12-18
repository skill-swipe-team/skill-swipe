class ProjectNotFound(Exception):
    pass


class ProjectNotActive(Exception):
    pass


PROJECT_PAGE = """
    SELECT p.id, p.title, p.description, count(ps.skill_id) AS required_count,
           count(us.skill_id) AS matched_count,
           coalesce(count(us.skill_id)::numeric / nullif(count(ps.skill_id), 0), 0) AS score
    FROM projects p
    JOIN users owner ON owner.id = p.owner_id
    LEFT JOIN project_skills ps ON ps.project_id = p.id
    LEFT JOIN user_skills us ON us.user_id = $1 AND us.skill_id = ps.skill_id
    WHERE p.status = 'active' AND p.owner_id <> $1 AND owner.consent_at IS NOT NULL
      AND NOT EXISTS (SELECT FROM swipes sw WHERE sw.expert_id = $1
                      AND sw.project_id = p.id AND sw.actor_side = 'expert')
    GROUP BY p.id
    ORDER BY score DESC, matched_count DESC, p.created_at DESC, p.id DESC
    LIMIT $2 OFFSET $3
"""

EXPERT_PAGE = """
    WITH required AS (SELECT skill_id FROM project_skills WHERE project_id = $1)
    SELECT u.id, (SELECT count(*) FROM required) AS required_count,
           count(r.skill_id) AS matched_count,
           coalesce(count(r.skill_id)::numeric / nullif((SELECT count(*) FROM required), 0), 0) AS score
    FROM users u
    JOIN user_skills us ON us.user_id = u.id
    LEFT JOIN required r ON r.skill_id = us.skill_id
    WHERE u.active_mode = 'expert' AND u.consent_at IS NOT NULL AND u.id <> $2
      AND NOT EXISTS (SELECT FROM swipes sw WHERE sw.project_id = $1
                      AND sw.expert_id = u.id AND sw.actor_side = 'owner')
    GROUP BY u.id
    ORDER BY score DESC, matched_count DESC, u.id
    LIMIT $3 OFFSET $4
"""

PROJECT_SKILLS = """
    SELECT ps.project_id AS card_id, s.id, s.name, us.skill_id IS NOT NULL AS matched
    FROM project_skills ps JOIN skills s ON s.id = ps.skill_id
    LEFT JOIN user_skills us ON us.user_id = $2 AND us.skill_id = ps.skill_id
    WHERE ps.project_id = ANY($1::bigint[])
    ORDER BY ps.project_id, s.name, s.id
"""

EXPERT_SKILLS = """
    SELECT us.user_id AS card_id, s.id, s.name, ps.skill_id IS NOT NULL AS matched
    FROM user_skills us JOIN skills s ON s.id = us.skill_id
    LEFT JOIN project_skills ps ON ps.project_id = $2 AND ps.skill_id = us.skill_id
    WHERE us.user_id = ANY($1::bigint[])
    ORDER BY us.user_id, s.name, s.id
"""


async def _build_page(connection, rows, limit, card_key, skills_query, source_id):
    items = {}
    for row in rows[:limit]:
        card = dict(row)
        metrics = {
            key: card.pop(key) for key in ("score", "matched_count", "required_count")
        }
        metrics["score"] = round(metrics["score"], 6)
        items[card["id"]] = {
            card_key: {**card, "skills": []},
            **metrics,
            "matching_skills": [],
        }

    if items:
        for row in await connection.fetch(skills_query, list(items), source_id):
            item = items[row["card_id"]]
            skill = {"id": row["id"], "name": row["name"]}
            item[card_key]["skills"].append(skill)
            if row["matched"]:
                item["matching_skills"].append(skill)
    return {"items": list(items.values()), "has_more": len(rows) > limit}


async def get_recommended_projects(connection, user_id, limit, offset):
    async with connection.transaction(isolation="repeatable_read", readonly=True):
        rows = await connection.fetch(PROJECT_PAGE, user_id, limit + 1, offset)
        return await _build_page(
            connection, rows, limit, "project", PROJECT_SKILLS, user_id
        )


async def get_recommended_experts(connection, owner_id, project_id, limit, offset):
    async with connection.transaction(isolation="repeatable_read", readonly=True):
        status = await connection.fetchval(
            "SELECT status FROM projects WHERE id = $1 AND owner_id = $2",
            project_id,
            owner_id,
        )
        if status is None:
            raise ProjectNotFound
        if status != "active":
            raise ProjectNotActive
        rows = await connection.fetch(
            EXPERT_PAGE, project_id, owner_id, limit + 1, offset
        )
        return await _build_page(
            connection, rows, limit, "expert", EXPERT_SKILLS, project_id
        )
