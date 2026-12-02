"""Provider-independent LLM interface for ML-1.

ML-1 code depends on :class:`LLMClient`, not on OpenRouter. A future Russian
provider only needs another adapter that returns the same :class:`LLMResult`.
"""

from __future__ import annotations

from typing import Protocol

from backend.ml.config import LLMConfig
from backend.ml.openrouter import LLMResult, extract_skills_result


class LLMClient(Protocol):
    """Minimal provider interface required by the extraction service."""

    provider: str
    model: str

    def extract(self, text: str, *, prompt: str) -> LLMResult: ...


class OpenRouterLLMClient:
    """OpenRouter adapter for the temporary SSK-27 baseline."""

    provider = "openrouter"

    def __init__(self, config: LLMConfig) -> None:
        self._config = config

    @property
    def model(self) -> str:
        return self._config.model

    def extract(self, text: str, *, prompt: str) -> LLMResult:
        config = self._config
        return extract_skills_result(
            text,
            prompt=prompt,
            token=config.token,
            model=config.model,
            base_url=config.base_url,
            timeout=config.timeout,
            max_tokens=config.max_tokens,
            max_retries=config.max_retries,
            temperature=config.temperature,
            prompt_version=config.prompt_version,
        )


def create_llm_client(config: LLMConfig) -> LLMClient:
    """Create the configured provider adapter without changing ML-1 callers."""
    if config.provider == "openrouter":
        return OpenRouterLLMClient(config)
    raise RuntimeError(f"Unsupported LLM provider: {config.provider}")
