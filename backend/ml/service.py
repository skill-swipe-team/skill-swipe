"""Application-level LLM extraction with limits and call journaling."""

from __future__ import annotations

import asyncio
import hashlib
import time
from typing import Protocol

from backend.ml.config import LLMConfig
from backend.ml.llm import LLMClient, create_llm_client
from backend.ml.openrouter import LLMResult, OpenRouterError
from backend.repositories.llm_calls import LLMCallRecord


class DailyLimitExceeded(RuntimeError):
    """Raised before a provider call when the user's daily limit is exhausted."""


class LLMCallStore(Protocol):
    """Minimal persistence interface needed by the extraction service."""

    async def count_today(self, user_id: int) -> int: ...

    async def record(self, call: LLMCallRecord) -> None: ...


def hash_text(text: str) -> str:
    """Return a stable SHA-256 hash for the journal without storing text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def extract_skills_with_limits(
    text: str,
    *,
    prompt: str,
    config: LLMConfig,
    store: LLMCallStore | None = None,
    user_id: int | None = None,
    purpose: str = "skill_extraction",
    client: LLMClient | None = None,
) -> LLMResult:
    """Extract skills while enforcing the daily limit and logging metadata.

    The caller must check the ``llm_processing`` consent before calling this
    function. When ``store`` is provided, every provider attempt is journaled
    without the original text or PII.
    """
    if store is not None and user_id is not None:
        used = await store.count_today(user_id)
        if used >= config.daily_limit:
            raise DailyLimitExceeded(
                f"Daily LLM limit exceeded: {used}/{config.daily_limit}"
            )

    llm_client = client or create_llm_client(config)
    started = time.monotonic()
    try:
        result = await asyncio.to_thread(llm_client.extract, text, prompt=prompt)
    except (OpenRouterError, ValueError):
        if store is not None:
            await store.record(
                LLMCallRecord(
                    user_id=user_id,
                    input_hash=hash_text(text),
                    purpose=purpose,
                    model=llm_client.model,
                    latency_ms=round((time.monotonic() - started) * 1000),
                    status="error",
                )
            )
        raise

    if store is not None:
        await store.record(
            LLMCallRecord(
                user_id=user_id,
                input_hash=hash_text(text),
                purpose=purpose,
                model=llm_client.model,
                tokens_in=result.usage.prompt_tokens,
                tokens_out=result.usage.completion_tokens,
                cost=result.usage.cost,
                latency_ms=result.latency_ms,
                status="success",
            )
        )
    return result
