import asyncio

from backend.ml.config import LLMConfig
from backend.ml.evaluation import ExtractedSkill
from backend.ml.extraction import (
    FALLBACK_MODEL_VERSION,
    fallback_extract_skills,
    normalize_extracted_skills,
    run_extraction,
)
from backend.ml.openrouter import LLMResult, LLMUsage, OpenRouterError


class FakeClient:
    provider = "test"
    model = "test-model"

    def __init__(self, result: LLMResult | None = None, error: Exception | None = None):
        self.result = result
        self.error = error
        self.calls = 0

    def extract(self, text: str, *, prompt: str) -> LLMResult:
        del text, prompt
        self.calls += 1
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def test_normalize_extracted_skills_keeps_canonical_names_and_max_importance():
    result = normalize_extracted_skills(
        [
            ExtractedSkill(name="python3", importance=0.4),
            ExtractedSkill(name="Python", importance=0.9),
            ExtractedSkill(name="Postgres", importance=0.7),
            ExtractedSkill(name="Asynchronous Programming", importance=0.8),
        ]
    )

    assert [(skill.name, skill.importance) for skill in result] == [
        ("Python", 0.9),
        ("PostgreSQL", 0.7),
    ]


def test_fallback_uses_longest_alias():
    skills = fallback_extract_skills("C#, C++ и JavaScript")

    assert [skill.name for skill in skills] == ["C#", "C++", "JavaScript"]


def test_fallback_extracts_dictionary_aliases_and_ignores_substrings():
    skills = fallback_extract_skills("Опыт JavaScript и JS, Python.")

    assert [skill.name for skill in skills] == ["JavaScript", "Python"]
    assert all(skill.importance == 0.5 for skill in skills)


def test_run_extraction_uses_fallback_on_provider_error(caplog):
    client = FakeClient(
        error=OpenRouterError(
            "private provider details", status_code=429, reason="provider_http_error"
        )
    )

    outcome = asyncio.run(
        run_extraction(
            "Python, FastAPI",
            prompt="prompt",
            config=LLMConfig(token="token"),
            client=client,
        )
    )

    assert client.calls == 1
    assert "reason=provider_http_error http_status=429" in caplog.text
    assert "private provider details" not in caplog.text
    assert "Python, FastAPI" not in caplog.text
    assert outcome.fallback is True
    assert outcome.model_version == FALLBACK_MODEL_VERSION
    assert [skill.name for skill in outcome.skills] == ["Python", "FastAPI"]


def test_run_extraction_keeps_empty_llm_result_without_fallback():
    client = FakeClient(
        result=LLMResult(
            skills=[],
            model_version="model/prompt-v3",
            usage=LLMUsage(),
            latency_ms=1,
        )
    )

    outcome = asyncio.run(
        run_extraction(
            "Python",
            prompt="prompt",
            config=LLMConfig(token="token"),
            client=client,
        )
    )

    assert outcome.fallback is False
    assert outcome.skills == []
    assert outcome.model_version == "model/prompt-v3"
