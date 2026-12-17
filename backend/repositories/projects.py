import json

import asyncpg

from backend.repositories.skills import InvalidSkillIds
from backend.services.skill_extraction import extract_skill_ids


class ProjectNotFound(Exception):
    pass


class ProjectAccessDenied(Exception):
    pass


# Fetch skills in the same statement so reads see a consistent project snapshot.
PROJECT_SELECT = """
    SELECT p.*, (
        SELECT COALESCE(json_agg(json_build_object(
            'id', s.id, 'name', s.name, 'weight', ps.weight
        ) ORDER BY s.name, s.id), '[]'::json)
        FROM project_skills ps JOIN skills s ON s.id = ps.skill_id
        WHERE ps.project_id = p.id
    ) AS skills
    FROM projects p
"""


def _project(row):
    return {**row, "skills": json.loads(row["skills"])}


async def get_project(connection, project_id, user_id):
    row = await connection.fetchrow(
        PROJECT_SELECT
        + " WHERE p.id = $1 AND (p.owner_id = $2 OR p.status = 'active')",
        project_id,
        user_id,
    )
    if row is None:
        raise ProjectNotFound
    return _project(row)


async def list_projects(connection, owner_id, limit, offset):
    rows = await connection.fetch(
        PROJECT_SELECT
        + """
        WHERE p.owner_id = $1 ORDER BY p.created_at DESC, p.id DESC LIMIT $2 OFFSET $3
        """,
        owner_id,
        limit,
        offset,
    )
    return [_project(row) for row in rows]


async def _insert_skills(connection, project_id, skill_ids):
    try:
        await connection.execute(
            """INSERT INTO project_skills (project_id, skill_id)
               SELECT $1, skill_id FROM unnest($2::bigint[]) AS ids(skill_id)""",
            project_id,
            skill_ids,
        )
    except asyncpg.ForeignKeyViolationError as exc:
        if exc.constraint_name == "project_skills_skill_id_fkey":
            raise InvalidSkillIds from exc
        raise


async def create_project(connection, owner_id, title, description, status):
    skill_ids = await extract_skill_ids(connection, description)
    async with connection.transaction():
        project_id = await connection.fetchval(
            """INSERT INTO projects (owner_id, title, description, status)
               VALUES ($1, $2, $3, $4) RETURNING id""",
            owner_id,
            title,
            description,
            status,
        )
        await _insert_skills(connection, project_id, skill_ids)
        return await get_project(connection, project_id, owner_id)


async def update_project(connection, project_id, owner_id, title, description, status):
    async with connection.transaction():
        current = await connection.fetchrow(
            "SELECT owner_id, description FROM projects WHERE id = $1 FOR UPDATE",
            project_id,
        )
        if current is None:
            raise ProjectNotFound
        if current["owner_id"] != owner_id:
            raise ProjectAccessDenied
        if current["description"] != description:
            skill_ids = await extract_skill_ids(connection, description)
            await connection.execute(
                "DELETE FROM project_skills WHERE project_id = $1", project_id
            )
            await _insert_skills(connection, project_id, skill_ids)
        await connection.execute(
            "UPDATE projects SET title = $2, description = $3, status = $4 WHERE id = $1",
            project_id,
            title,
            description,
            status,
        )
        return await get_project(connection, project_id, owner_id)
