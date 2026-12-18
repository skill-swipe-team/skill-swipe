# skill-swipe

SkillSwipe is a Telegram bot and Mini App that matches experts with startup projects. Users swipe through cards, mutual interest creates a match and opens a chat, and skills are extracted from resumes and project descriptions by an LLM-based pipeline (ML-1) without training any models.

The backend is a FastAPI service (Python 3.10.4 compatible) with PostgreSQL 17 and Liquibase migrations. The frontend is a React, TypeScript and Vite Telegram Mini App.

## Status

Implemented: Telegram login (`init_data` and JWT), consent and registration in the bot, expert and owner modes, resume upload (PDF, DOCX) with skill extraction from the skill dictionary, the ML-1 pipeline (masking, LLM client, quality evaluation) and the CI.

Not implemented yet: expert profile, projects, feed, swipes, matches, chat, complaints, notifications, localization, account deletion and data export. The `/profile`, `/feed` and `/matches` bot commands only open the Mini App, which has no feed or matches screens yet. The status per requirement is in [`docs/requirements/implementation-status.md`](docs/requirements/implementation-status.md).

## Quick start

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath ".env")) { Copy-Item .env.example .env }
docker compose up -d --wait postgres
.\.venv\Scripts\python.exe backend\main.py
```

Linux and macOS:

```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
docker compose up -d --wait postgres
python backend/main.py
```

Set `TELEGRAM_BOT_TOKEN` and `JWT_SECRET_KEY` in `.env` first (see [configuration](docs/development/configuration.md)). Docker is needed only for PostgreSQL and migrations; the backend and the Mini App run on the host. The API documentation is then at http://127.0.0.1:8000/docs. Mini App, Telegram tunnels, VS Code profiles and other details: [`docs/development/setup.md`](docs/development/setup.md).

## Documentation

The full map is in [`docs/README.md`](docs/README.md).

- [Setup and run](docs/development/setup.md), [configuration](docs/development/configuration.md), [testing](docs/development/testing.md)
- [Architecture overview](docs/architecture/overview.md), [database](docs/architecture/database.md), [ML](docs/architecture/ml.md), [Telegram](docs/architecture/telegram.md)
- [API](docs/api/overview.md) and the interactive Swagger UI at `/docs` of the running backend
- [Requirements](docs/requirements/total.md) and [implementation status](docs/requirements/implementation-status.md) (Russian)
- [Personal data analysis](docs/legal/personal-data.md) and [legal documents](docs/legal/README.md) (Russian)
- [`data/ml/README.md`](data/ml/README.md): ML datasets

## License

GPL-3.0, see [`LICENSE`](LICENSE).
