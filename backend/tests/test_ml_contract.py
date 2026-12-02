import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import app
from backend.ml.api import extract_skills
from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    SkillCandidate,
)

STUB_SKILLS = [
    ("Python", 0.9),
    ("FastAPI", 0.8),
    ("PostgreSQL", 0.7),
    ("Docker", 0.6),
]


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


def test_stub_returns_deterministic_synthetic_result():
    request = ExtractSkillsRequest(text="Python, FastAPI", source="resume")

    response = asyncio.run(extract_skills(request))

    assert response.model_version == "stub-v1"
    assert [(skill.name, skill.importance) for skill in response.skills] == STUB_SKILLS
    assert asyncio.run(extract_skills(request)) == response


def test_extract_endpoint_returns_stub_payload():
    client = TestClient(app)

    response = client.post(
        "/ml/skills/extract",
        json={"text": "Python, FastAPI", "source": "resume"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "skills": [
            {"name": "Python", "importance": 0.9},
            {"name": "FastAPI", "importance": 0.8},
            {"name": "PostgreSQL", "importance": 0.7},
            {"name": "Docker", "importance": 0.6},
        ],
        "model_version": "stub-v1",
    }


def test_openapi_documents_ml1_contract():
    paths = app.openapi()["paths"]

    assert "/ml/skills/extract" in paths
    assert "/ml/rank" not in paths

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
