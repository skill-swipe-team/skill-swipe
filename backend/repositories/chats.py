from fastapi import HTTPException


async def list_chats(db, uid, limit, offset):
    rows = await db.fetch(
        """
        SELECT m.id AS match_id, m.status AS match_status,
               CASE WHEN m.expert_id=$1 THEN 'expert' ELSE 'owner' END AS role,
               p.id AS project_id,p.title,p.status AS project_status,
               last.id,last.body,last.created_at,last.sender_id=$1 AS is_mine,
               coalesce(last.created_at,m.created_at) AS last_activity_at,
               (SELECT count(*) FROM chat_messages WHERE match_id=m.id
                AND sender_id<>$1 AND read_at IS NULL) AS unread_count
        FROM matches m JOIN projects p ON p.id=m.project_id
        LEFT JOIN LATERAL (SELECT id,body,created_at,sender_id FROM chat_messages
                           WHERE match_id=m.id ORDER BY created_at DESC,id DESC LIMIT 1) last ON true
        WHERE m.expert_id=$1 OR p.owner_id=$1
        ORDER BY last_activity_at DESC,m.id DESC LIMIT $2 OFFSET $3
    """,
        uid,
        limit + 1,
        offset,
    )
    items = []
    for row in rows[:limit]:
        items.append(
            {
                **{
                    k: row[k]
                    for k in (
                        "match_id",
                        "match_status",
                        "role",
                        "last_activity_at",
                        "unread_count",
                    )
                },
                "project": {
                    "id": row["project_id"],
                    "title": row["title"],
                    "status": row["project_status"],
                },
                "last_message": {
                    k: row[k] for k in ("id", "body", "created_at", "is_mine")
                }
                if row["id"] is not None
                else None,
            }
        )
    return {
        "items": items,
        "has_more": len(rows) > limit,
        "limit": limit,
        "offset": offset,
    }


async def _access(db, mid, uid, *, lock=False):
    query = """SELECT m.status FROM matches m JOIN projects p ON p.id=m.project_id
             WHERE m.id=$1 AND (m.expert_id=$2 OR p.owner_id=$2)"""
    status = await db.fetchval(query + (" FOR SHARE OF m,p" if lock else ""), mid, uid)
    if status is None:
        raise HTTPException(404, "CHAT_NOT_FOUND")
    return status


async def _anchor(db, mid, message_id):
    time = await db.fetchval(
        "SELECT created_at FROM chat_messages WHERE match_id=$1 AND id=$2",
        mid,
        message_id,
    )
    if time is None:
        raise HTTPException(404, "MESSAGE_NOT_FOUND")
    return time


async def history(db, mid, uid, limit, before, after):
    async with db.transaction(isolation="repeatable_read", readonly=True):
        await _access(db, mid, uid)
        args = [mid, uid, limit + 1]
        query = "SELECT id,match_id,sender_id,body,created_at,read_at,sender_id=$2 AS is_mine FROM chat_messages WHERE match_id=$1"
        cursor = after or before
        if cursor:
            args.extend([await _anchor(db, mid, cursor), cursor])
            query += (
                " AND (created_at,id)>($4,$5)"
                if after
                else " AND (created_at,id)<($4,$5)"
            )
        query += (
            " ORDER BY created_at,id LIMIT $3"
            if after
            else " ORDER BY created_at DESC,id DESC LIMIT $3"
        )
        rows = await db.fetch(query, *args)
    more = len(rows) > limit
    items = [dict(r) for r in rows[:limit]]
    if not after:
        items.reverse()
    return {
        "match_id": mid,
        "items": items,
        "limit": limit,
        "has_more": more,
        "next_before_id": items[0]["id"] if more and not after else None,
        "next_after_id": items[-1]["id"] if more and after else None,
    }


async def send(db, mid, uid, key, body):
    async with db.transaction():
        if await _access(db, mid, uid, lock=True) != "active":
            raise HTTPException(409, "CHAT_NOT_ACTIVE")
        row = await db.fetchrow(
            """INSERT INTO chat_messages(match_id,sender_id,client_message_id,body)
            VALUES ($1,$2,$3,$4) ON CONFLICT (match_id,sender_id,client_message_id) DO NOTHING RETURNING *""",
            mid,
            uid,
            key,
            body,
        )
        created = row is not None
        if not created:
            row = await db.fetchrow(
                "SELECT * FROM chat_messages WHERE match_id=$1 AND sender_id=$2 AND client_message_id=$3",
                mid,
                uid,
                key,
            )
            if row["body"] != body:
                raise HTTPException(409, "CLIENT_MESSAGE_CONFLICT")
        return created, {**row, "is_mine": True}


async def mark_read(db, mid, uid, message_id):
    async with db.transaction():
        await _access(db, mid, uid, lock=True)
        time = await _anchor(db, mid, message_id)
        count = await db.fetchval(
            """WITH changed AS (
            UPDATE chat_messages SET read_at=now() WHERE match_id=$1 AND sender_id<>$2
            AND read_at IS NULL AND (created_at,id)<=($3,$4) RETURNING 1)
            SELECT count(*) FROM changed""",
            mid,
            uid,
            time,
            message_id,
        )
        return {"marked_read": count}
