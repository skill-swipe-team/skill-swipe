"""Minimal OpenRouter client for ML-1 skill extraction.

This is the temporary provider used for NFR-07 measurements. A provider-agnostic
client with masking, caching and an LLM call journal is a separate task (T52).
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.ml.evaluation import ExtractedSkill

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROMPT = PROJECT_ROOT / "backend" / "ml" / "prompts" / "skill_extraction.v2.md"
DEFAULT_MODEL = "deepseek/deepseek-chat-v3.1"
API_URL = "https://openrouter.ai/api/v1/chat/completions"


class OpenRouterError(RuntimeError):
    """Raised when OpenRouter is unavailable or returns an invalid payload."""


def load_prompt(path: Path = DEFAULT_PROMPT) -> str:
    return path.read_text(encoding="utf-8")


def extract_skills(
    text: str,
    *,
    prompt: str,
    token: str,
    model: str = DEFAULT_MODEL,
    timeout: float = 60,
) -> list[ExtractedSkill]:
    """Call OpenRouter and return validated skill names with importance."""
    if not token:
        raise OpenRouterError("OPENROUTER_TOKEN is not set")
    if not text.strip():
        raise ValueError("Text must not be empty")

    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 512,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": f"Извлеки навыки из текста ниже.\n\n<text>\n{text}\n</text>",
            },
        ],
    }
    request = Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Skill Swipe ML-1 evaluation",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            api_response = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise OpenRouterError(
            f"OpenRouter returned HTTP {error.code}: {details}"
        ) from error
    except URLError as error:
        raise OpenRouterError(f"Could not reach OpenRouter: {error.reason}") from error
    except TimeoutError as error:
        raise OpenRouterError("OpenRouter request timed out") from error

    return parse_response(api_response)


def parse_response(api_response: object) -> list[ExtractedSkill]:
    """Validate the chat-completions response and its JSON content."""
    try:
        content = api_response["choices"][0]["message"]["content"]  # type: ignore[index]
        result = json.loads(content)
        if not isinstance(result, dict) or not isinstance(result.get("skills"), list):
            raise TypeError('Expected a JSON object with a "skills" array')
        skills: list[ExtractedSkill] = []
        for skill in result["skills"]:
            if not isinstance(skill, dict):
                raise TypeError("Each skill must be a JSON object")
            name = skill.get("name")
            importance = skill.get("importance")
            if not isinstance(name, str) or not name.strip():
                raise TypeError('"name" must be a non-empty string')
            if (
                not isinstance(importance, (int, float))
                or isinstance(importance, bool)
                or not 0 <= importance <= 1
            ):
                raise TypeError('"importance" must be a number from 0 to 1')
            skills.append(ExtractedSkill(name=name, importance=float(importance)))
        return skills
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValueError) as error:
        raise OpenRouterError(f"Could not parse model response: {error}") from error
