class SwipeError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


async def save_swipe(connection, user_id, project_id, expert_id, direction):
    async with connection.transaction():
        actor = await connection.fetchrow(
            "SELECT active_mode, consent_at FROM users WHERE id=$1 FOR SHARE", user_id
        )
        if not actor or actor["consent_at"] is None:
            raise SwipeError(403, "CONSENT_REQUIRED")
        side = actor["active_mode"]
        if side not in ("expert", "owner"):
            raise SwipeError(403, "SWIPE_MODE_REQUIRED")
        if side == "expert":
            if expert_id is not None and expert_id != user_id:
                raise SwipeError(403, "SWIPE_ACCESS_DENIED")
            expert_id = user_id
        elif expert_id is None:
            raise SwipeError(422, "EXPERT_ID_REQUIRED")

        # Both sides acquire the same lock before reading or writing decisions.
        project = await connection.fetchrow(
            """SELECT p.owner_id, p.status, u.consent_at FROM projects p
               JOIN users u ON u.id=p.owner_id WHERE p.id=$1 FOR UPDATE OF p FOR SHARE OF u""",
            project_id,
        )
        if not project or project["consent_at"] is None:
            raise SwipeError(404, "PROJECT_NOT_FOUND")
        if side == "owner" and project["owner_id"] != user_id:
            raise SwipeError(403, "SWIPE_ACCESS_DENIED")
        if expert_id == project["owner_id"]:
            raise SwipeError(403, "SELF_MATCH_NOT_ALLOWED")
        if project["status"] != "active":
            raise SwipeError(409, "PROJECT_NOT_ACTIVE")
        if side == "owner" and not await connection.fetchval(
            """SELECT u.id FROM users u WHERE u.id=$1 AND u.active_mode='expert'
               AND u.consent_at IS NOT NULL AND EXISTS (SELECT FROM user_skills WHERE user_id=u.id)
               FOR SHARE""",
            expert_id,
        ):
            raise SwipeError(404, "EXPERT_NOT_AVAILABLE")

        previous = await connection.fetchrow(
            "SELECT id,direction FROM swipes WHERE expert_id=$1 AND project_id=$2 AND actor_side=$3",
            expert_id,
            project_id,
            side,
        )
        if previous:
            if previous["direction"] != direction:
                raise SwipeError(409, "SWIPE_ALREADY_EXISTS")
            swipe_id = previous["id"]
        else:
            swipe_id = await connection.fetchval(
                """INSERT INTO swipes(expert_id,project_id,actor_side,direction)
                   VALUES ($1,$2,$3,$4) RETURNING id""",
                expert_id,
                project_id,
                side,
                direction,
            )
            if direction == "right":
                await connection.execute(
                    """INSERT INTO matches(expert_id,project_id)
                       SELECT $1,p.id FROM projects p WHERE p.id=$2 AND p.owner_id <> $1
                       AND EXISTS (SELECT FROM swipes WHERE expert_id=$1 AND project_id=p.id
                                   AND actor_side <> $3 AND direction='right')
                       ON CONFLICT (expert_id,project_id) DO NOTHING""",
                    expert_id,
                    project_id,
                    side,
                )
        match_id = await connection.fetchval(
            "SELECT id FROM matches WHERE expert_id=$1 AND project_id=$2",
            expert_id,
            project_id,
        )
        return previous is None, {
            "swipe_id": swipe_id,
            "matched": match_id is not None,
            "match_id": match_id,
        }
