import logging

from backend.database import environment
from backend.ml.embeddings import model_directory
from backend.repositories.recommendations import cached_scores, load_batch

logger = logging.getLogger(__name__)


class ProjectNotFound(Exception):
    pass


class ProjectNotActive(Exception):
    pass


PROJECT_PAGE = """
    SELECT p.id,sw.direction, p.title, p.description, count(ps.skill_id) AS required_count,
           count(us.skill_id) AS matched_count,
           coalesce(count(us.skill_id)::numeric / nullif(count(ps.skill_id), 0), 0) AS score
    FROM projects p
    JOIN users owner ON owner.id = p.owner_id
    LEFT JOIN project_skills ps ON ps.project_id = p.id
    LEFT JOIN user_skills us ON us.user_id = $1 AND us.skill_id = ps.skill_id
    LEFT JOIN swipes sw ON sw.expert_id=$1 AND sw.project_id=p.id AND sw.actor_side='expert'
    WHERE owner.status='active' AND p.status = 'active' AND p.owner_id <> $1 AND owner.consent_at IS NOT NULL
      AND NOT EXISTS (SELECT FROM user_blocks b WHERE b.blocker_id=$1 AND b.blocked_id=p.owner_id)
      AND ($2::bigint[] IS NULL OR p.id=ANY($2) OR sw.direction IS NOT NULL)
    GROUP BY p.id,sw.direction
    ORDER BY score DESC, matched_count DESC, p.created_at DESC, p.id DESC
"""

EXPERT_PAGE = """
    WITH required AS (SELECT skill_id FROM project_skills WHERE project_id = $1)
    SELECT u.id,sw.direction, (SELECT count(*) FROM required) AS required_count,
           count(r.skill_id) AS matched_count,
           coalesce(count(r.skill_id)::numeric / nullif((SELECT count(*) FROM required), 0), 0) AS score
    FROM users u
    JOIN user_skills us ON us.user_id = u.id
    LEFT JOIN required r ON r.skill_id = us.skill_id
    LEFT JOIN swipes sw ON sw.expert_id=u.id AND sw.project_id=$1 AND sw.actor_side='owner'
    WHERE u.status='active' AND u.active_mode = 'expert' AND u.consent_at IS NOT NULL AND u.id <> $2
      AND NOT EXISTS (SELECT FROM user_blocks b WHERE b.blocker_id=$2 AND b.blocked_id=u.id)
      AND ($3::bigint[] IS NULL OR u.id=ANY($3) OR sw.direction IS NOT NULL)
    GROUP BY u.id,sw.direction
    ORDER BY score DESC, matched_count DESC, u.id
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


async def eligible(connection, kind, user_id, project_id=None, ids=None):
    if kind == "expert":
        return await connection.fetch(PROJECT_PAGE, user_id, ids)
    return await connection.fetch(EXPERT_PAGE, project_id, user_id, ids)


class PostgresRankSource:
    def __init__(self, pool):
        self.pool = pool

    async def load(self, subject, ids):
        async with (
            self.pool.acquire() as connection,
            connection.transaction(isolation="repeatable_read", readonly=True),
        ):
            if subject.type == "expert":
                uid = await connection.fetchval(
                    "SELECT id FROM users WHERE id=$1 AND status='active' AND consent_at IS NOT NULL AND active_mode='expert'",
                    subject.id,
                )
                pid = None
                project = None
            else:
                pid = subject.id
                project = await connection.fetchrow(
                    """SELECT owner_id, description FROM projects JOIN users ON owner_id=users.id
                    WHERE projects.id=$1 AND projects.status='active' AND users.status='active' AND consent_at IS NOT NULL""",
                    pid,
                )
                uid = project["owner_id"] if project else None
            if uid is None:
                return None
            rows = await eligible(connection, subject.type, uid, pid, list(ids))
            return await load_batch(connection, subject.type, subject.id, rows, project)


async def _recommend(connection, kind, user_id, project_id, limit, offset):
    settings = environment()
    enabled = settings.get("ML2_FEED_ENABLED", "1") == "1"
    async with connection.transaction(isolation="repeatable_read"):
        if not await connection.fetchval(
            "SELECT EXISTS(SELECT FROM users WHERE id=$1 AND status='active' AND consent_at IS NOT NULL)",
            user_id,
        ):
            raise PermissionError("Feed access denied")
        if kind == "project":
            project = await connection.fetchrow(
                "SELECT status,title,description FROM projects WHERE id=$1 AND owner_id=$2",
                project_id,
                user_id,
            )
            if project is None:
                raise ProjectNotFound
            if project["status"] != "active":
                raise ProjectNotActive
        rows = await eligible(connection, kind, user_id, project_id)
        visible = [dict(r) for r in rows if not r["direction"]]
        for card in visible:
            del card["direction"]
        version = "skills-overlap-v1"
        source_id = user_id if kind == "expert" else project_id
        if enabled and visible:
            try:
                # A savepoint isolates cache errors from the original SQL ranking.
                async with connection.transaction():
                    scores, model = await cached_scores(
                        connection,
                        kind,
                        source_id,
                        rows,
                        model_directory(settings),
                        None if kind == "expert" else dict(project),
                    )
                visible = sorted(
                    ({**r, "score": scores[r["id"]]} for r in visible),
                    key=lambda r: (-r["score"], r["id"]),
                )
                version = model
            except Exception:  # noqa: BLE001 - never broaden eligibility on ranking failure
                logger.warning("ML2 unavailable, serving eligible overlap results")
        key, query = (
            ("project", PROJECT_SKILLS)
            if kind == "expert"
            else ("expert", EXPERT_SKILLS)
        )
        page = await _build_page(
            connection,
            visible[offset : offset + limit + 1],
            limit,
            key,
            query,
            source_id,
        )
        return {**page, "ranking_version": version}


async def get_recommended_projects(connection, user_id, limit, offset):
    return await _recommend(connection, "expert", user_id, None, limit, offset)


async def get_recommended_experts(connection, owner_id, project_id, limit, offset):
    return await _recommend(connection, "project", owner_id, project_id, limit, offset)
