"""Persistence for the anonymous LLM call journal.

The table stores metadata only: no prompt text, user text or PII. The hash is
used for debugging and does not allow recovering the original text.
"""

from __future__ import annotations

from dataclasses import dataclass

import asyncpg


@dataclass(frozen=True)
class LLMCallRecord:
    """Metadata for one logical LLM extraction call."""

    input_hash: str
    purpose: str
    model: str
    status: str
    user_id: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost: float | None = None
    latency_ms: int | None = None


async def count_successful_calls_today(
    pool: asyncpg.Pool,
    user_id: int,
) -> int:
    """Count successful extraction calls made by a user today."""
    value = await pool.fetchval(
        """
        SELECT count(*)
        FROM llm_call
        WHERE user_id = $1
          AND status = 'success'
          AND created_at >= date_trunc('day', now())
        """,
        user_id,
    )
    return int(value or 0)


async def record_llm_call(pool: asyncpg.Pool, call: LLMCallRecord) -> None:
    """Insert one journal row without storing the request text."""
    await pool.execute(
        """
        INSERT INTO llm_call (
            user_id,
            input_hash,
            purpose,
            model,
            tokens_in,
            tokens_out,
            cost,
            latency_ms,
            status
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        """,
        call.user_id,
        call.input_hash,
        call.purpose,
        call.model,
        call.tokens_in,
        call.tokens_out,
        call.cost,
        call.latency_ms,
        call.status,
    )


class AsyncpgLLMCallStore:
    """Store adapter used by the ML extraction service."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def count_today(self, user_id: int) -> int:
        return await count_successful_calls_today(self._pool, user_id)

    async def record(self, call: LLMCallRecord) -> None:
        await record_llm_call(self._pool, call)
