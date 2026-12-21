# Setup and run

How to install the project, start PostgreSQL, the backend, the Telegram bot and the Mini App. Environment variables are described in [configuration.md](configuration.md), tests in [testing.md](testing.md), the database and migrations in [../architecture/database.md](../architecture/database.md).

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath ".env")) { Copy-Item .env.example .env }
```

Docker with Compose v2 is required for the local database. Start Docker Engine
(Docker Desktop on Windows) before running the service. Docker Compose starts only PostgreSQL and the Liquibase migrations; the backend and the Mini App run on the host. A one-command launch of the whole stack in Docker (NFR-12 in `docs/requirements/total.md`) is not implemented yet.

The commands below are for Windows PowerShell. For Linux and macOS see [Linux and macOS](#linux-and-macos).

Configure the database in `.env`. This file is ignored by Git; only the
`.env.example` template is versioned. Its example credentials are for local
development only.

## Run

For one-click development in VS Code, start Docker Desktop, open **Run and Debug**
and select **SkillSwipe: всё локально**. Press **F5** or the green **▶** beside
the configuration selector. VS Code starts PostgreSQL in Docker, waits for it
to become healthy, then launches FastAPI, Telegram polling and the Vite frontend
locally. Open [the Mini App preview](http://localhost:5173) and
[the API docs](http://127.0.0.1:8000/docs). Install the Python and frontend
dependencies first on a new checkout. **Shift+F5** stops the application sessions.
Stop the database separately with `docker compose stop postgres`.

For Telegram and Telegram Web on this workstation, stop the current profile
with **Shift+F5**. Select **SkillSwipe: в Telegram (HTTPS TunnelHunt)** or
**SkillSwipe: в Telegram (HTTPS localhost.run)** and press **F5**. Both
profiles require OpenSSH. They build the Mini App, expose the preview and
its API proxy through a temporary public HTTPS URL and pass it to the bot.
Send a fresh `/menu` after startup. Older buttons keep the previous URL.
Open the button inside Telegram or Telegram Web to get signed login data.

Use a test bot, a development database and test files. The tunnel provider
terminates HTTPS and can see API requests, including Telegram login data
and uploads. Never use these profiles for production or real resumes.

[TunnelHunt](https://tunnelhunt.ru/) uses SSH port 2222 and limits anonymous
sessions to 15 minutes and 100 MB. On first use the profile creates a dedicated
key in the ignored `.tools/tunnelhunt/` folder. For longer sessions register
only the public `id_ed25519.pub` with the provider. Keep `id_ed25519` private.
If the provider refuses the connection, the localhost.run profile works
independently without this key.

For daily development, start PostgreSQL from the project root:

```powershell
docker compose up -d --wait postgres
```

Set `TELEGRAM_BOT_TOKEN` in the root `.env`. If your network uses a proxy for
Telegram, set `TELEGRAM_PROXY_URL` there as well. Start FastAPI and the bot
together in one local Python process:

```powershell
.\.venv\Scripts\python.exe backend\main.py
```

In VS Code, select the project interpreter, open `backend/main.py` and click
**Run Python File**, or choose **SkillSwipe: FastAPI + Telegram** and press **F5**.
Ctrl+C in the terminal stops both the API and polling. PostgreSQL can be stopped
separately with `docker compose stop postgres`.

The standalone bot (`python -m backend.bot`) also needs PostgreSQL. Apply the
project migrations before testing registration. In a private chat, `/start`
offers registration and writes to `users` only after acceptance.

Set `CONSENT_URL` and `PRIVACY_POLICY_URL` to the team's approved documents
before enabling registration for real users. For local testing with a development
database, set `TELEGRAM_CONSENT_DEMO=1` in `.env` and restart the bot. This
shows a clearly marked demo prompt and exercises the same database writes.
Keep demo records in the development database. With the demo flag off and
either document missing, the bot keeps new registration closed.

After acceptance, choose **Ищу проект** (expert) or **Ищу экспертов** (owner).
Both modes use the same account. Use **Сменить режим** in the menu to switch.
`/start` and `/menu` resume at the first incomplete step or open the main menu.
`/help` explains the available actions.

Set `MINI_APP_URL` to the deployed HTTPS address and restart the bot to enable
the **Открыть SkillSwipe** Web App button. With no HTTPS address configured,
the bot displays a development notice. The commands `/profile`, `/feed` and
`/matches` use the same URL with a `section` query parameter for the frontend.

### Telegram Mini App

The Mini App uses React, TypeScript, Vite and the official Telegram Web App
JavaScript SDK. **Загрузить резюме** submits a PDF or DOCX (up to 5 MiB) to
`POST /api/v1/resumes/me/extract`. Successful processing replaces the user's
skills. **Мои навыки** displays the saved selection from
`GET /api/v1/users/me/skills`. The Mini App uses local dictionary extraction.

**Мои проекты** creates and edits projects through `POST/PUT /api/v1/projects`.
The project form requires explicit consent to send the project text to the LLM
and adds `llm_processing=true` to the request. ML-1 extracts project skills
automatically; if the description is unchanged during an edit, the API keeps the
existing skills without calling the LLM. Errors `LLM_PROCESSING_CONSENT_REQUIRED`,
`DAILY_LLM_LIMIT_EXCEEDED` and `SKILL_DICTIONARY_CHANGED` appear above the form
without clearing its fields.

The Vite development server offers an offline demo in a browser. Open
`/?demo=empty` to start with an empty skill list or `/?demo=error` to simulate
a failed upload and retry it. Demo files stay in the browser and reloading
resets the demo. In Telegram, the profile link opens the saved skills or the
upload form for a user with no skills.

From the project root, with Node.js 24 LTS and npm on PATH:

```powershell
cd frontend
npm.cmd ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
npm.cmd run dev
```

Open the local address printed by Vite. In `frontend/.env`, `VITE_BOT_URL`
points to the registration bot and `VITE_API_URL` optionally sets the API origin.
Both settings are public and are read at build time. An empty API URL uses the
frontend origin. The local Vite server and its preview proxy `/api/v1/` to
FastAPI at `127.0.0.1:8000`.

For Telegram login, set an independent random `JWT_SECRET_KEY` of at least
32 bytes in the **root** `.env`. To initialize an empty key locally, run from
the project root with the Python environment active:

```powershell
@'
import secrets
from dotenv import dotenv_values, set_key

if not dotenv_values(".env").get("JWT_SECRET_KEY"):
    set_key(".env", "JWT_SECRET_KEY", secrets.token_urlsafe(48), quote_mode="never")
'@ | python -
```

`POST /api/v1/auth/telegram` verifies Telegram's signed `init_data`, allows a
24-hour age and five minutes of clock skew, and looks up the existing user and
consent. A successful response contains an HS256 access token with the internal
user ID, issue time and expiry. `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` defaults to
60. The frontend keeps the token in memory and renders the user summary from
the login response. Older responses without a summary trigger a protected
`GET /api/v1/users/me` request. Unknown users and users without consent return to
the bot. The API-only Uvicorn command supports the same endpoints.

#### Mini App startup timing

The Telegram launch profile and `npm run preview` log `[MiniApp] requested`
when Vite receives the HTML request. Match its random `id` to the
`[MiniApp] startup` line. The WebView reports UTC timestamps and `total_ms`
from navigation start until the first interactive screen has had a chance to
paint. A profile link includes the initial skills request. Check `outcome`
for the screen, registration or the stage that failed. Retries have a new
`attempt` number and measure time from the retry.

`html_ms` and `app_ms` are elapsed times to receiving HTML and starting login.
`js_ms` and `css_ms` are the longest same-origin bundle downloads of each type
when Resource Timing is available. These times can overlap and are already
included in `app_ms`. `js_bytes` and `css_bytes` report browser transfer sizes.
Zero usually indicates a cache hit. The preview caches versioned JS and CSS
for one year. Reopening on a different tunnel hostname starts a fresh cache.
`sdk_wait_ms` measures the remaining wait for the preloaded Telegram SDK.
`auth_ms` and `skills_ms` measure the corresponding API calls. Compare
`total_ms` against the 3,000 ms target in NFR-01. The WebView console also
logs these diagnostics when the host or browser lacks Server-Timing support.

To test in Telegram:

1. Start PostgreSQL and apply the existing migrations. Set `VITE_BOT_URL` and
   build in `frontend/` with `npm.cmd run build`.
2. Point a temporary HTTPS tunnel at `127.0.0.1:4173`. In the terminal used for
   preview, set `$env:__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS` to the tunnel
   hostname, then run `npm.cmd run preview -- --host 127.0.0.1 --port 4173 --strictPort`.
   The same-origin proxy allows a single HTTPS address for the page and API.
   For separate hosting, set `VITE_API_URL` to the public HTTPS API origin
   **before building** and add the exact frontend origin to the root
   `CORS_ORIGINS` (comma-separated).
3. Set `MINI_APP_URL` in the root `.env` to the frontend HTTPS URL and restart
   `python backend/main.py`. Complete registration in the bot, send `/menu`,
   and tap **Открыть SkillSwipe** on the newest keyboard. The home screen should
   show the same username and mode as the database. Repeat after changing mode.
4. When a temporary tunnel closes or rotates, update `MINI_APP_URL`, restart
   the bot and request a new keyboard. Clear the variable when taking the test
   frontend offline.

Run backend tests with `python -m pytest backend/tests`. For browser tests run
`npm.cmd exec -- playwright install chromium` and `npm.cmd test` in `frontend/`,
or set `CHROME_PATH` to an installed Chrome executable. Playwright starts its
own Vite servers and uses synthetic Telegram responses.

For a new database or after schema changes, start PostgreSQL and apply migrations:

```powershell
docker compose up -d
docker compose ps -a
```

Compose starts Liquibase once PostgreSQL accepts TCP connections. Wait until
`postgres` is `healthy` and `migrate` shows `Exited (0)`. If the migration fails,
inspect `docker compose logs migrate`. Use `docker compose up` to follow both
services' logs in the foreground.

On first run, Compose pulls PostgreSQL and builds the Liquibase image if needed.
Use `docker compose up -d --build` after changing `migrations/Dockerfile`.
Changes to XML changelogs are picked up on the next run because Compose mounts
the `migrations/` directory into the container.

Start FastAPI on Windows with the virtual environment active:

```powershell
python -m uvicorn backend.main:app --reload
```

In VS Code, select `.venv\Scripts\python.exe` as the Python interpreter, then
choose **FastAPI: backend** in **Run and Debug** and press **F5**.
Open [Swagger UI](http://127.0.0.1:8000/docs) or check
[`GET /health`](http://127.0.0.1:8000/health) for `{"status":"ok"}`.

## Linux and macOS

The Setup and Run sections show Windows PowerShell commands. The equivalents for Linux and macOS (not verified on every distribution) are below; Docker Compose, Liquibase and the Vite scripts work the same way.

```
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
docker compose up -d --wait postgres
python backend/main.py
```

`python backend/main.py` starts FastAPI and the bot (polling) in one process. API only: `python -m uvicorn backend.main:app --reload`. Standalone bot: `python -m backend.bot`.

Mini App (Node.js 24 LTS):

```
cd frontend
npm ci
[ -f .env ] || cp .env.example .env
npm run dev
```

Generate an empty `JWT_SECRET_KEY` in the root `.env`, with the virtual environment active:

```
python - <<'PY'
import secrets
from dotenv import dotenv_values, set_key

if not dotenv_values(".env").get("JWT_SECRET_KEY"):
    set_key(".env", "JWT_SECRET_KEY", secrets.token_urlsafe(48), quote_mode="never")
PY
```

Preview behind a temporary HTTPS tunnel (replace the host):

```
cd frontend
npm run build
__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS=<tunnel-host> npm run preview -- --host 127.0.0.1 --port 4173 --strictPort
```

Use `export DATABASE_URL="postgresql://user:password@host:5432/database"` to override the database connection and `unset DATABASE_URL` to return to `.env`. Browser tests: `npm exec -- playwright install chromium`, then `npm test` in `frontend/`. In VS Code select `.venv/bin/python` as the Python interpreter; the launch profiles in `.vscode/` include Windows-specific overrides and may need small changes on other systems.
