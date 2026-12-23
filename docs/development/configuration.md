# Configuration

Settings are read from the root `.env` file; process environment variables take priority over `.env`. The file is ignored by Git, only the template `.env.example` is versioned and its example credentials are for local development only. Frontend settings live in `frontend/.env` (template `frontend/.env.example`).

## Database

| Variable | Template value | Description |
| --- | --- | --- |
| `POSTGRES_HOST` | `127.0.0.1` | Database host used by the backend |
| `POSTGRES_PORT` | `5433` | Published Docker port (bound to loopback only); 5433 avoids a conflict with a local PostgreSQL on 5432 |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `skillswipe` | Credentials shared by the backend and Docker Compose; local development only |
| `DATABASE_URL` | not set | Optional override of the `POSTGRES_*` settings for the backend (Compose and Liquibase still use `POSTGRES_*`) |

## Telegram bot

| Variable | Template value | Description |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | `secret_token` | Bot token from BotFather; replace the placeholder |
| `TELEGRAM_PROXY_URL` | empty | Proxy for Telegram requests, if the network needs one |
| `MINI_APP_URL` | empty | HTTPS address of the Mini App; enables the **Открыть SkillSwipe** button, without it the bot shows a development notice |
| `CONSENT_URL`, `PRIVACY_POLICY_URL` | empty | Approved consent and privacy documents; with either missing, registration stays closed (unless the demo flag is on) |
| `TELEGRAM_CONSENT_DEMO` | `0` | `1` shows a clearly marked demo consent prompt; development databases only |

## ML-1 and LLM provider

| Variable | Template value | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `openrouter` | The only implemented provider; a temporary working baseline, the final choice is decision D4 in [personal-data.md](../legal/personal-data.md) |
| `OPENROUTER_TOKEN` | empty | Provider API key |
| `OPENROUTER_MODEL` | `deepseek/deepseek-chat-v3.1` | Model name |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | Provider API address |
| `LLM_TIMEOUT_SECONDS` | `60` | Request timeout (US-04 expects a result within 30 seconds, see [implementation-status.md](../requirements/implementation-status.md)) |
| `LLM_MAX_TOKENS` | `512` | Response token limit |
| `LLM_MAX_RETRIES` | `2` | Retries on invalid responses, timeouts, `429` and `5xx` |
| `LLM_DAILY_LIMIT` | `5` | Successful extractions per user per day (NFR-13) |
| `LLM_TEMPERATURE` | `0` | Sampling temperature |
| `LLM_PROMPT_VERSION` | `v2` | Prompt file version in `backend/ml/prompts` (`skill_extraction.v2.md`) |

How the pipeline uses these values: [architecture/ml.md](../architecture/ml.md).

## Authentication and CORS

| Variable | Template value | Description |
| --- | --- | --- |
| `JWT_SECRET_KEY` | empty | Secret for signing JWTs; generate it once (see [Setup and run](setup.md)) |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Access token lifetime |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated list of allowed origins |

## Frontend (`frontend/.env`)

| Variable | Template value | Description |
| --- | --- | --- |
| `VITE_API_URL` | empty | Empty means the same origin; Vite proxies local `/api/v1` requests to FastAPI |
| `VITE_BOT_URL` | `https://t.me/skillswipebot` | Link to the bot shown in the Mini App |
| `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS` | not set | Extra host allowed by the Vite preview, used with temporary HTTPS tunnels (see [Setup and run](setup.md)) |

## ML-2

- `ML2_INTERNAL_TOKEN` — серверный ключ для POST /ml/rank. Без ключа доступ закрыт.
- `ML2_MODEL_DIR` — путь к локальной MiniLM. При пустом значении и установленных зависимостях MiniLM сервер при запуске скачивает недостающие файлы в стандартную папку. Явный путь отключает скачивание. Значение `off` отключает MiniLM. Без модели работают навыки и история свайпов. [Установка и проверка модели](../architecture/ml.md#ssk-33--optional-local-text-embeddings).
- `ML2_FEED_ENABLED` — по умолчанию 1. Для возврата к правилам задайте 0. Миграция SSK-35 нужна в обоих режимах.
