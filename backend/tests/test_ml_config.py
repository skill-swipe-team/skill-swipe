import pytest

from backend.ml.config import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    LLMConfig,
    get_llm_config,
)

LLM_ENV_NAMES = (
    "LLM_PROVIDER",
    "OPENROUTER_TOKEN",
    "OPENROUTER_MODEL",
    "OPENROUTER_BASE_URL",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_TOKENS",
    "LLM_MAX_RETRIES",
    "LLM_DAILY_LIMIT",
    "LLM_TEMPERATURE",
    "LLM_PROMPT_VERSION",
)


@pytest.fixture
def env_file(monkeypatch, tmp_path):
    for name in LLM_ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    path.write_text("", encoding="utf-8")
    return path


def test_llm_config_has_safe_defaults(env_file):
    config = get_llm_config(env_file)

    assert config == LLMConfig()
    assert config.provider == "openrouter"
    assert config.model == DEFAULT_MODEL
    assert config.base_url == DEFAULT_BASE_URL
    assert config.daily_limit == 5
    assert config.max_retries == 2
    assert config.token is None


def test_llm_config_reads_file_and_environment_priority(env_file, monkeypatch):
    env_file.write_text(
        "LLM_PROVIDER=openrouter\n"
        "OPENROUTER_TOKEN=file-token\n"
        "OPENROUTER_MODEL=file-model\n"
        "OPENROUTER_BASE_URL=https://file.example/api/\n"
        "LLM_TIMEOUT_SECONDS=15\n"
        "LLM_MAX_TOKENS=128\n"
        "LLM_MAX_RETRIES=1\n"
        "LLM_DAILY_LIMIT=3\n"
        "LLM_TEMPERATURE=0.2\n"
        "LLM_PROMPT_VERSION=v3\n",
        encoding="utf-8",
    )

    config = get_llm_config(env_file)

    assert config.token == "file-token"
    assert config.model == "file-model"
    assert config.base_url == "https://file.example/api"
    assert config.timeout == 15
    assert config.max_tokens == 128
    assert config.max_retries == 1
    assert config.daily_limit == 3
    assert config.temperature == 0.2
    assert config.prompt_version == "v3"

    monkeypatch.setenv("OPENROUTER_MODEL", "env-model")
    monkeypatch.setenv("LLM_DAILY_LIMIT", "4")
    assert get_llm_config(env_file).model == "env-model"
    assert get_llm_config(env_file).daily_limit == 4


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("LLM_PROVIDER", "yandex", "Unsupported LLM_PROVIDER"),
        ("OPENROUTER_BASE_URL", "openrouter.ai", "must start with"),
        ("LLM_TEMPERATURE", "-0.1", "must not be negative"),
        ("LLM_TEMPERATURE", "2.1", "between 0 and 2"),
        ("LLM_DAILY_LIMIT", "0", "must be positive"),
        ("LLM_MAX_RETRIES", "-1", "must not be negative"),
        ("LLM_MAX_TOKENS", "0", "must be positive"),
        ("LLM_TIMEOUT_SECONDS", "0", "must be positive"),
        ("LLM_MAX_TOKENS", "many", "must be an integer"),
    ],
)
def test_llm_config_rejects_invalid_values(env_file, monkeypatch, name, value, message):
    monkeypatch.setenv(name, value)

    with pytest.raises(RuntimeError, match=message):
        get_llm_config(env_file)
