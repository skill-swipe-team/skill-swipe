import io
import json

import pytest

from backend.ml import openrouter
from backend.ml.openrouter import (
    OpenRouterError,
    extract_skills,
    extract_skills_result,
    parse_response,
)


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


class _Response:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()


def test_extract_skills_retries_invalid_response_then_succeeds(monkeypatch):
    calls = 0
    responses = iter(
        [
            _response("not json"),
            _response(json.dumps({"skills": [{"name": "Python", "importance": 0.9}]})),
        ]
    )

    def fake_urlopen(request, timeout):
        nonlocal calls
        calls += 1
        return _Response(next(responses))

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)
    monkeypatch.setattr(openrouter.time, "sleep", lambda _: None)

    result = extract_skills_result("Python", prompt="prompt", token="token")

    assert calls == 2
    assert [(skill.name, skill.importance) for skill in result.skills] == [
        ("Python", 0.9)
    ]
    assert result.model_version == "openrouter/deepseek/deepseek-chat-v3.1/prompt-v2"


def test_extract_skills_does_not_retry_authentication_errors(monkeypatch):
    calls = 0

    def fake_urlopen(request, timeout):
        nonlocal calls
        calls += 1
        raise openrouter.HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error": "invalid token"}'),
        )

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)

    with pytest.raises(OpenRouterError, match="HTTP 401"):
        extract_skills_result("Python", prompt="prompt", token="token")

    assert calls == 1


def test_extract_skills_returns_usage_and_latency(monkeypatch):
    response = _response(
        json.dumps({"skills": [{"name": "Python", "importance": 0.9}]})
    )
    response["usage"] = {
        "prompt_tokens": 12,
        "completion_tokens": 7,
        "total_cost": 0.00042,
    }
    monkeypatch.setattr(
        openrouter, "urlopen", lambda request, timeout: _Response(response)
    )

    result = extract_skills_result("Python", prompt="prompt", token="token")

    assert result.usage.prompt_tokens == 12
    assert result.usage.completion_tokens == 7
    assert result.usage.cost == pytest.approx(0.00042)
    assert result.latency_ms >= 0


def test_extract_skills_uses_configured_endpoint_and_temperature(monkeypatch):
    sent: dict = {}

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["payload"] = json.loads(request.data)
        return _Response(_response('{"skills": []}'))

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)

    extract_skills_result(
        "Python",
        prompt="prompt",
        token="token",
        base_url="https://proxy.example/v1/",
        max_tokens=64,
        temperature=0,
        max_retries=0,
    )

    assert sent["url"] == "https://proxy.example/v1/chat/completions"
    assert sent["payload"]["max_tokens"] == 64
    assert sent["payload"]["temperature"] == 0


def test_extract_skills_retries_timeout_and_raises_controlled_error(monkeypatch):
    calls = 0

    def fake_urlopen(request, timeout):
        nonlocal calls
        calls += 1
        raise TimeoutError("timed out")

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)
    monkeypatch.setattr(openrouter.time, "sleep", lambda _: None)

    with pytest.raises(OpenRouterError, match="Could not reach OpenRouter"):
        extract_skills_result("Python", prompt="prompt", token="token")

    assert calls == 3


def test_extract_skills_retries_429(monkeypatch):
    calls = 0

    def fake_urlopen(request, timeout):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise openrouter.HTTPError(
                request.full_url,
                429,
                "Too Many Requests",
                {},
                io.BytesIO(b"rate limited"),
            )
        return _Response(_response('{"skills": []}'))

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)
    monkeypatch.setattr(openrouter.time, "sleep", lambda _: None)

    assert extract_skills_result("Python", prompt="prompt", token="token").skills == []
    assert calls == 2


def test_provider_error_does_not_include_response_body(monkeypatch):
    def fake_urlopen(request, timeout):
        raise openrouter.HTTPError(
            request.full_url,
            400,
            "Bad Request",
            {},
            io.BytesIO("Иван Петров, ivan@example.com".encode()),
        )

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)

    with pytest.raises(OpenRouterError) as error:
        extract_skills_result("Python", prompt="prompt", token="token")

    assert "Иван Петров" not in str(error.value)
    assert "ivan@example.com" not in str(error.value)


def test_extract_skills_requires_token_without_calling_network():
    with pytest.raises(OpenRouterError, match="OPENROUTER_TOKEN"):
        extract_skills("Python", prompt="prompt", token="")
