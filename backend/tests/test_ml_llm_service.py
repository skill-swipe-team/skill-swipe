import asyncio
from unittest.mock import AsyncMock

import asyncpg
import pytest

from backend.ml.config import LLMConfig
from backend.ml.evaluation import ExtractedSkill
from backend.ml.llm import OpenRouterLLMClient, create_llm_client
from backend.ml.openrouter import LLMResult, LLMUsage, OpenRouterError
from backend.ml.service import DailyLimitExceeded, extract_skills_with_limits, hash_text
from backend.repositories.llm_calls import (
    AsyncpgLLMCallStore,
    LLMCallRecord,
    count_successful_calls_today,
    record_llm_call,
)


class FakeStore:
    def __init__(self, used: int = 0) -> None:
        self.used = used
        self.records: list[LLMCallRecord] = []

    async def count_today(self, user_id: int) -> int:
        return self.used

    async def record(self, call: LLMCallRecord) -> None:
        self.records.append(call)


class FakeClient:
    provider = "test"
    model = "test-model"

    def __init__(
        self,
        result: LLMResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self._result = result
        self._error = error

    def extract(self, text: str, *, prompt: str) -> LLMResult:
        del text, prompt
        if self._error is not None:
            raise self._error
        assert self._result is not None
        return self._result


def _result() -> LLMResult:
    return LLMResult(
        skills=[ExtractedSkill(name="Python", importance=0.9)],
        model_version="openrouter/model/prompt-v2",
        usage=LLMUsage(prompt_tokens=12, completion_tokens=7, cost=0.00042),
        latency_ms=25,
    )


def test_extract_skills_with_limits_records_only_metadata():
    store = FakeStore(used=1)

    result = asyncio.run(
        extract_skills_with_limits(
            "Иван Петров, Python",
            prompt="prompt",
            config=LLMConfig(token="token"),
            store=store,
            user_id=42,
            client=FakeClient(_result()),
        )
    )

    assert result.skills[0].name == "Python"
    assert len(store.records) == 1
    call = store.records[0]
    assert call.user_id == 42
    assert call.status == "success"
    assert call.tokens_in == 12
    assert call.tokens_out == 7
    assert call.cost == pytest.approx(0.00042)
    assert call.latency_ms == 25
    assert call.input_hash == hash_text("Иван Петров, Python")
    assert "Иван" not in str(call)


def test_extract_skills_with_limits_blocks_before_provider_call():
    store = FakeStore(used=5)

    with pytest.raises(DailyLimitExceeded, match="5/5"):
        asyncio.run(
            extract_skills_with_limits(
                "Python",
                prompt="prompt",
                config=LLMConfig(token="token", daily_limit=5),
                store=store,
                user_id=42,
                client=FakeClient(),
            )
        )

    assert store.records == []


def test_extract_skills_with_limits_records_provider_error():
    store = FakeStore()
    error = OpenRouterError("provider is down")

    with pytest.raises(OpenRouterError, match="provider is down"):
        asyncio.run(
            extract_skills_with_limits(
                "Python",
                prompt="prompt",
                config=LLMConfig(token="token"),
                store=store,
                user_id=42,
                client=FakeClient(error=error),
            )
        )

    assert store.records[0].status == "error"
    assert store.records[0].tokens_in is None
    assert store.records[0].model == "test-model"


def test_openrouter_client_passes_config_to_provider(monkeypatch):
    captured: dict = {}

    def fake_extract(text, **kwargs):
        captured["text"] = text
        captured.update(kwargs)
        return _result()

    monkeypatch.setattr("backend.ml.llm.extract_skills_result", fake_extract)
    config = LLMConfig(
        token="token",
        model="model",
        base_url="https://proxy.example/v1",
        timeout=7,
        max_tokens=64,
        max_retries=1,
        temperature=0,
        prompt_version="v2",
    )

    client = OpenRouterLLMClient(config)
    result = client.extract("Python", prompt="prompt")

    assert client.provider == "openrouter"
    assert client.model == "model"
    assert result == _result()
    assert captured["text"] == "Python"
    assert captured["prompt"] == "prompt"
    assert captured["token"] == "token"
    assert captured["model"] == "model"
    assert captured["base_url"] == "https://proxy.example/v1"
    assert captured["timeout"] == 7
    assert captured["max_tokens"] == 64
    assert captured["max_retries"] == 1
    assert captured["temperature"] == 0
    assert captured["prompt_version"] == "v2"


def test_create_llm_client_rejects_unknown_provider():
    with pytest.raises(RuntimeError, match="Unsupported LLM provider"):
        create_llm_client(LLMConfig(provider="yandex"))


def test_count_successful_calls_today_uses_user_and_status():
    pool = AsyncMock(spec=asyncpg.Pool)
    pool.fetchval.return_value = 4

    assert asyncio.run(count_successful_calls_today(pool, 42)) == 4

    query, user_id = pool.fetchval.await_args.args
    assert "status = 'success'" in query
    assert user_id == 42


def test_record_llm_call_inserts_metadata_without_text():
    pool = AsyncMock(spec=asyncpg.Pool)
    call = LLMCallRecord(
        user_id=42,
        input_hash="a" * 64,
        purpose="skill_extraction",
        model="model",
        tokens_in=12,
        tokens_out=7,
        cost=0.001,
        latency_ms=25,
        status="success",
    )

    asyncio.run(record_llm_call(pool, call))

    query, *args = pool.execute.await_args.args
    assert "INSERT INTO llm_call" in query
    assert args == [
        42,
        "a" * 64,
        "skill_extraction",
        "model",
        12,
        7,
        0.001,
        25,
        "success",
    ]


def test_asyncpg_store_wraps_repository_functions(monkeypatch):
    pool = AsyncMock(spec=asyncpg.Pool)
    store = AsyncpgLLMCallStore(pool)
    monkeypatch.setattr(
        "backend.repositories.llm_calls.count_successful_calls_today",
        AsyncMock(return_value=2),
    )
    monkeypatch.setattr(
        "backend.repositories.llm_calls.record_llm_call",
        AsyncMock(),
    )

    assert asyncio.run(store.count_today(7)) == 2
    asyncio.run(
        store.record(
            LLMCallRecord(input_hash="a" * 64, purpose="p", model="m", status="success")
        )
    )
