import asyncpg


async def get_user(pool: asyncpg.Pool, telegram_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT telegram_id, username, consent_at, active_mode FROM users WHERE telegram_id = $1",
        telegram_id,
    )


async def accept_consent(
    pool: asyncpg.Pool, telegram_id: int, username: str | None
) -> None:
    await pool.execute(
        """
        INSERT INTO users (telegram_id, username, consent_at)
        VALUES ($1, $2, CURRENT_TIMESTAMP)
        ON CONFLICT (telegram_id) DO UPDATE
        SET consent_at = EXCLUDED.consent_at, username = EXCLUDED.username
        WHERE users.consent_at IS NULL
        """,
        telegram_id,
        username,
    )


async def set_active_mode(pool: asyncpg.Pool, telegram_id: int, mode: str) -> None:
    if mode not in ("expert", "owner"):
        raise ValueError("Invalid SkillSwipe mode")
    await pool.execute(
        "UPDATE users SET active_mode = $2 WHERE telegram_id = $1 AND consent_at IS NOT NULL",
        telegram_id,
        mode,
    )
