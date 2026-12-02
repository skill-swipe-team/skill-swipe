import json

import pytest

from backend.ml.openrouter import OpenRouterError, extract_skills, parse_response


def _response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_parse_response_returns_typed_skills():
    response = _response(
        json.dumps(
            {
                "skills": [
                    {"name": "Python", "importance": 0.9},
                    {"name": "Docker", "importance": 0.4},
                ]
            }
        )
    )

    skills = parse_response(response)

    assert [(skill.name, skill.importance) for skill in skills] == [
        ("Python", 0.9),
        ("Docker", 0.4),
    ]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"skills": "Python"}),
        json.dumps({"skills": [{"name": "", "importance": 0.5}]}),
        json.dumps({"skills": [{"name": "Python", "importance": True}]}),
        json.dumps({"skills": [{"name": "Python", "importance": 1.1}]}),
    ],
)
def test_parse_response_rejects_invalid_payload(content):
    with pytest.raises(OpenRouterError, match="Could not parse"):
        parse_response(_response(content))


def test_extract_skills_requires_token_without_calling_network():
    with pytest.raises(OpenRouterError, match="OPENROUTER_TOKEN"):
        extract_skills("Python", prompt="prompt", token="")
