import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import app
from backend.ml import api
from backend.ml.config import LLMConfig
from backend.ml.evaluation import ExtractedSkill
from backend.ml.openrouter import LLMResult, LLMUsage, OpenRouterError
from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    SkillCandidate,
)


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
        skills=[
            ExtractedSkill(name="python3", importance=0.9),
            ExtractedSkill(name="Postgres", importance=0.7),
            ExtractedSkill(name="Unknown skill", importance=0.4),
        ],
        model_version="openrouter/test-model/prompt-v2",
        usage=LLMUsage(prompt_tokens=1, completion_tokens=1, cost=0),
        latency_ms=1,
    )


@pytest.fixture
def endpoint_overrides():
    yield

    app.dependency_overrides.clear()


def _set_endpoint_overrides(fake: FakeClient) -> None:
    app.dependency_overrides[api.llm_config] = lambda: LLMConfig(token="test")
    app.dependency_overrides[api.llm_client] = lambda: fake
    app.dependency_overrides[api.extraction_prompt] = lambda: "prompt"
    app.dependency_overrides[api.llm_store] = lambda: None


def test_extract_contract_round_trip():
    request = ExtractSkillsRequest(text="Python, FastAPI", source="resume")
    assert request.source == "resume"

    response = ExtractSkillsResponse(
        skills=[SkillCandidate(name="Python", importance=0.93)],
        model_version="test-model/prompt-v2",
    )
    assert response.model_dump() == {
        "skills": [{"name": "Python", "importance": 0.93}],
        "model_version": "test-model/prompt-v2",
    }


@pytest.mark.parametrize("importance", [-0.01, 1.01])
def test_importance_is_between_zero_and_one(importance):
    with pytest.raises(ValidationError):
        SkillCandidate(name="Python", importance=importance)


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "", "importance": 0.5},
        {"name": "Python", "importance": 0.5, "weight": 1},
    ],
)
def test_skill_candidate_rejects_invalid_payload(payload):
    with pytest.raises(ValidationError):
        SkillCandidate(**payload)


def test_extract_request_rejects_unknown_fields_and_sources():
    with pytest.raises(ValidationError):
        ExtractSkillsRequest(text="Python", source="resume", user_id=7)
    with pytest.raises(ValidationError):
        ExtractSkillsRequest(text="Python", source="vacancy")
    with pytest.raises(ValidationError):
        ExtractSkillsRequest(text="", source="resume")


def test_endpoint_returns_normalized_skills_from_llm(
    endpoint_overrides,
):
    _set_endpoint_overrides(FakeClient(_result()))
    client = TestClient(app)

    response = client.post(
        "/ml/skills/extract",
        json={"text": "python3, Postgres, Unknown skill", "source": "resume"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "skills": [
            {"name": "Python", "importance": 0.9},
            {"name": "PostgreSQL", "importance": 0.7},
        ],
        "model_version": "openrouter/test-model/prompt-v2",
    }


def test_endpoint_uses_dictionary_fallback_when_provider_fails(
    endpoint_overrides,
):
    _set_endpoint_overrides(FakeClient(error=OpenRouterError("provider down")))
    client = TestClient(app)

    response = client.post(
        "/ml/skills/extract",
        json={"text": "Python, FastAPI, PostgreSQL", "source": "resume"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "skills": [
            {"name": "Python", "importance": 0.5},
            {"name": "FastAPI", "importance": 0.5},
            {"name": "PostgreSQL", "importance": 0.5},
        ],
        "model_version": "dictionary-fallback-v1",
    }


def test_endpoint_does_not_return_source_text_or_pii(endpoint_overrides):
    _set_endpoint_overrides(
        FakeClient(
            LLMResult(
                skills=[ExtractedSkill(name="Python", importance=0.9)],
                model_version="model/prompt-v2",
                usage=LLMUsage(),
                latency_ms=1,
            )
        )
    )
    client = TestClient(app)
    text = "Иван Петров, +7 (999) 123-45-67, ivan@example.com. Python."

    response = client.post(
        "/ml/skills/extract",
        json={"text": text, "source": "resume"},
    )

    assert response.status_code == 200
    payload = response.text
    assert "Иван Петров" not in payload
    assert "999" not in payload
    assert "ivan@example.com" not in payload
    assert response.json() == {
        "skills": [{"name": "Python", "importance": 0.9}],
        "model_version": "model/prompt-v2",
    }


def test_endpoint_returns_empty_list_for_unknown_skills(endpoint_overrides):
    _set_endpoint_overrides(
        FakeClient(
            LLMResult(
                skills=[ExtractedSkill(name="Not in dictionary", importance=0.9)],
                model_version="model/prompt-v2",
                usage=LLMUsage(),
                latency_ms=1,
            )
        )
    )
    client = TestClient(app)

    response = client.post(
        "/ml/skills/extract",
        json={"text": "Not in dictionary", "source": "project"},
    )

    assert response.status_code == 200
    assert response.json()["skills"] == []
    assert response.json()["model_version"] == "model/prompt-v2"


def test_openapi_documents_ml1_contract():
    paths = app.openapi()["paths"]

    assert "/ml/skills/extract" in paths
    assert paths["/ml/rank"]["post"]["security"] == [{"APIKeyHeader": []}]

    operation = paths["/ml/skills/extract"]["post"]
    assert operation["responses"]["200"]["content"]["application/json"] == {
        "schema": {"$ref": "#/components/schemas/ExtractSkillsResponse"}
    }
    assert "501" not in operation["responses"]

    components = app.openapi()["components"]["schemas"]
    assert set(components["ExtractSkillsRequest"]["required"]) == {"text", "source"}
    assert set(components["ExtractSkillsResponse"]["required"]) == {
        "skills",
        "model_version",
    }
