import asyncio
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.main import app
from backend.ml.api import extract_skills, rank
from backend.ml.schemas import (
    ExtractSkillsRequest,
    ExtractSkillsResponse,
    RankRequest,
    RankResponse,
    SkillCandidate,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "ml" / "prompts"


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


def test_rank_contract_round_trip():
    request = RankRequest(
        subject={"type": "expert", "id": 7},
        candidate_ids=[42, 43],
    )
    assert request.subject.type == "expert"

    response = RankResponse(
        ranking=[{"id": 42, "score": 0.82}],
        model_version="baseline/prompt-v2",
    )
    assert response.model_dump() == {
        "ranking": [{"id": 42, "score": 0.82}],
        "model_version": "baseline/prompt-v2",
    }


@pytest.mark.parametrize("payload", [{"subject": {"type": "expert", "id": 7}}])
def test_rank_request_requires_candidates(payload):
    with pytest.raises(ValidationError):
        RankRequest(**payload)


def test_openapi_documents_ml_contracts():
    paths = app.openapi()["paths"]

    assert "/ml/skills/extract" in paths
    assert "/ml/rank" in paths

    extract_schema = paths["/ml/skills/extract"]["post"]
    assert extract_schema["responses"]["200"]["content"]["application/json"] == {
        "schema": {"$ref": "#/components/schemas/ExtractSkillsResponse"}
    }
    assert extract_schema["responses"]["501"]["description"]

    components = app.openapi()["components"]["schemas"]
    assert set(components["ExtractSkillsRequest"]["required"]) == {"text", "source"}
    assert set(components["RankRequest"]["required"]) == {
        "subject",
        "candidate_ids",
    }


def test_ml_endpoints_are_explicit_stubs():
    with pytest.raises(HTTPException) as extract_error:
        asyncio.run(
            extract_skills(ExtractSkillsRequest(text="Python", source="resume"))
        )
    assert extract_error.value.status_code == 501

    with pytest.raises(HTTPException) as rank_error:
        asyncio.run(
            rank(RankRequest(subject={"type": "project", "id": 42}, candidate_ids=[7]))
        )
    assert rank_error.value.status_code == 501


def test_prompt_and_json_schema_describe_the_same_payload():
    prompt = (PROMPTS_DIR / "skill_extraction.v2.md").read_text(encoding="utf-8")
    schema = json.loads(
        (PROMPTS_DIR / "skill_extraction.schema.json").read_text(encoding="utf-8")
    )

    assert '"importance"' in prompt
    assert '"skills"' in prompt

    skill_item = schema["properties"]["skills"]["items"]
    assert set(skill_item["required"]) == {"name", "importance"}
    assert skill_item["additionalProperties"] is False
    assert skill_item["properties"]["importance"]["minimum"] == 0
    assert skill_item["properties"]["importance"]["maximum"] == 1
