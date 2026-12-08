"""OpenRouter client for ML-1 skill extraction.

OpenRouter is the temporary working provider (SSK-27). The client masks PII
before sending text, validates the JSON response and retries invalid responses
up to the configured limit. The caller is responsible for consent and for
recording the call in ``llm_call``; use ``backend.ml.service`` for that.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.ml.config import DEFAULT_MODEL, DEFAULT_PROMPT_VERSION
from backend.ml.evaluation import ExtractedSkill
from backend.ml.masking import mask_pii

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROMPT = PROJECT_ROOT / "backend" / "ml" / "prompts" / "skill_extraction.v2.md"
DEFAULT_API_URL = "https://openrouter.ai/api/v1/chat/completions"
API_URL = DEFAULT_API_URL
MAX_RETRIES = 2


class OpenRouterError(RuntimeError):
    """Raised when OpenRouter is unavailable or returns an invalid payload."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
        reason: str = "provider_error",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason
        self.retryable = retryable


@dataclass(frozen=True)
class LLMUsage:
    """Token and cost metadata returned by the provider, when available."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost: float | None = None


@dataclass(frozen=True)
class LLMResult:
    """Validated extraction result plus call metadata for the journal."""

    skills: list[ExtractedSkill]
    model_version: str
    usage: LLMUsage
    latency_ms: int


def load_prompt(path: Path = DEFAULT_PROMPT) -> str:
    return path.read_text(encoding="utf-8")


def _completion_url(base_url: str) -> str:
    if base_url.rstrip("/").endswith("/chat/completions"):
        return base_url.rstrip("/")
    return f"{base_url.rstrip('/')}/chat/completions"


def _optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _optional_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_payload(
    text: str,
    *,
    prompt: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 512,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Build a chat-completions payload after masking PII in *text*."""
    masked = mask_pii(text)
    return {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": f"Извлеки навыки из текста ниже.\n\n<text>\n{masked.text}\n</text>",
            },
        ],
    }


def model_version(model: str, prompt_version: str = DEFAULT_PROMPT_VERSION) -> str:
    """Return the provider/model/prompt identifier stored with extracted data."""
    return f"openrouter/{model}/prompt-{prompt_version}"


def _parse_content(api_response: object) -> list[ExtractedSkill]:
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
        raise OpenRouterError(
            f"Could not parse model response: {error}",
            retryable=True,
            reason="invalid_model_response",
        ) from error


def _parse_usage(api_response: object) -> LLMUsage:
    if not isinstance(api_response, dict):
        return LLMUsage()
    usage = api_response.get("usage")
    if not isinstance(usage, dict):
        return LLMUsage()
    return LLMUsage(
        prompt_tokens=_optional_int(usage.get("prompt_tokens")),
        completion_tokens=_optional_int(usage.get("completion_tokens")),
        cost=_optional_float(usage.get("total_cost", usage.get("cost"))),
    )


def parse_response(api_response: object) -> list[ExtractedSkill]:
    """Validate the chat-completions response and its JSON content."""
    return _parse_content(api_response)


def _post_once(request: Request, timeout: float) -> object:
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        # Do not include the provider response body: it may echo user content.
        retryable = error.code in (408, 409, 425, 429, 500, 502, 503, 504)
        raise OpenRouterError(
            f"OpenRouter returned HTTP {error.code}",
            status_code=error.code,
            reason="provider_http_error",
            retryable=retryable,
        ) from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise OpenRouterError(
            f"Could not parse provider response: {error}",
            retryable=True,
            reason="invalid_provider_response",
        ) from error
    except (URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise OpenRouterError(
            f"Could not reach OpenRouter: {reason}",
            retryable=True,
            reason="timeout"
            if isinstance(reason, TimeoutError)
            else "connection_error",
        ) from error


def extract_skills_result(
    text: str,
    *,
    prompt: str,
    token: str | None,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_API_URL,
    timeout: float = 60,
    max_tokens: int = 512,
    max_retries: int = MAX_RETRIES,
    temperature: float = 0.0,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> LLMResult:
    """Call OpenRouter and return skills plus usage and latency metadata."""
    if not token:
        raise OpenRouterError("OPENROUTER_TOKEN is not set", reason="missing_token")
    if not text.strip():
        raise ValueError("Text must not be empty")

    payload = build_payload(
        text,
        prompt=prompt,
        model=model,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    request = Request(
        _completion_url(base_url),
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Skill Swipe ML-1",
        },
        method="POST",
    )

    started = time.monotonic()
    last_error: OpenRouterError | None = None
    for attempt in range(max_retries + 1):
        try:
            api_response = _post_once(request, timeout)
            skills = _parse_content(api_response)
            latency_ms = round((time.monotonic() - started) * 1000)
            return LLMResult(
                skills=skills,
                model_version=model_version(model, prompt_version),
                usage=_parse_usage(api_response),
                latency_ms=max(0, latency_ms),
            )
        except OpenRouterError as error:
            last_error = error
            if not error.retryable or attempt >= max_retries:
                raise
            time.sleep(min(0.5 * (2**attempt), 2.0))

    raise last_error or OpenRouterError("OpenRouter request failed")


def extract_skills(
    text: str,
    *,
    prompt: str,
    token: str | None,
    model: str = DEFAULT_MODEL,
    timeout: float = 60,
    base_url: str = DEFAULT_API_URL,
    max_tokens: int = 512,
    max_retries: int = MAX_RETRIES,
    temperature: float = 0.0,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> list[ExtractedSkill]:
    """Backward-compatible wrapper returning only validated skill candidates."""
    return extract_skills_result(
        text,
        prompt=prompt,
        token=token,
        model=model,
        base_url=base_url,
        timeout=timeout,
        max_tokens=max_tokens,
        max_retries=max_retries,
        temperature=temperature,
        prompt_version=prompt_version,
    ).skills
