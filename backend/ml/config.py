"""Configuration for the LLM provider used by ML-1.

OpenRouter is the temporary working provider (see task SSK-27); the final
provider choice remains D4 in ``docs/legal/personal-data.md``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
DEFAULT_MODEL = "deepseek/deepseek-chat-v3.1"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_PROMPT_VERSION = "v2"


@dataclass(frozen=True)
class LLMConfig:
    """Provider settings with safe defaults for local development."""

    provider: str = "openrouter"
    token: str | None = None
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 60.0
    max_tokens: int = 512
    max_retries: int = 2
    daily_limit: int = 5
    temperature: float = 0.0
    prompt_version: str = DEFAULT_PROMPT_VERSION


def _value(values: dict[str, str], name: str, default: str | None = None) -> str:
    value = values.get(name)
    if value is None or not str(value).strip():
        if default is None:
            return ""
        return default
    return str(value).strip()


def _positive_int(values: dict[str, str], name: str, default: int) -> int:
    raw = _value(values, name, str(default))
    try:
        result = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer") from None
    if result < 1:
        raise RuntimeError(f"{name} must be positive")
    return result


def _non_negative_int(values: dict[str, str], name: str, default: int) -> int:
    raw = _value(values, name, str(default))
    try:
        result = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be an integer") from None
    if result < 0:
        raise RuntimeError(f"{name} must not be negative")
    return result


def _positive_float(values: dict[str, str], name: str, default: float) -> float:
    raw = _value(values, name, str(default))
    try:
        result = float(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be a number") from None
    if result <= 0:
        raise RuntimeError(f"{name} must be positive")
    return result


def _non_negative_float(values: dict[str, str], name: str, default: float) -> float:
    raw = _value(values, name, str(default))
    try:
        result = float(raw)
    except ValueError:
        raise RuntimeError(f"{name} must be a number") from None
    if result < 0:
        raise RuntimeError(f"{name} must not be negative")
    return result


def get_llm_config(env_file: Path = ENV_FILE) -> LLMConfig:
    """Build config from ``.env`` with process environment taking precedence."""
    values = {**dotenv_values(env_file), **os.environ}
    provider = _value(values, "LLM_PROVIDER", "openrouter").lower()
    if provider != "openrouter":
        raise RuntimeError(
            f"Unsupported LLM_PROVIDER={provider!r}; only openrouter is implemented"
        )

    base_url = _value(values, "OPENROUTER_BASE_URL", DEFAULT_BASE_URL)
    if not base_url.startswith(("https://", "http://")):
        raise RuntimeError("OPENROUTER_BASE_URL must start with http:// or https://")

    temperature = _non_negative_float(values, "LLM_TEMPERATURE", 0.0)
    if temperature > 2:
        raise RuntimeError("LLM_TEMPERATURE must be between 0 and 2")

    return LLMConfig(
        provider=provider,
        token=_value(values, "OPENROUTER_TOKEN") or None,
        model=_value(values, "OPENROUTER_MODEL", DEFAULT_MODEL),
        base_url=base_url.rstrip("/"),
        timeout=_positive_float(values, "LLM_TIMEOUT_SECONDS", 60.0),
        max_tokens=_positive_int(values, "LLM_MAX_TOKENS", 512),
        max_retries=_non_negative_int(values, "LLM_MAX_RETRIES", 2),
        daily_limit=_positive_int(values, "LLM_DAILY_LIMIT", 5),
        temperature=temperature,
        prompt_version=_value(values, "LLM_PROMPT_VERSION", DEFAULT_PROMPT_VERSION),
    )
