# skill-swipe

Minimal FastAPI service compatible with Python 3.10.4.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path -LiteralPath ".env")) { Copy-Item .env.example .env }
```

Docker with Compose v2 is required for the local database. Start Docker Engine
(Docker Desktop on Windows) before running the service.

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

## Database

By default, the backend runs on the host and connects to PostgreSQL 17 from
Docker using the project-root `.env` file. No local PostgreSQL installation is
required. Database connection values are not hardcoded in Python or Compose.

- `POSTGRES_HOST`: the database host used by the backend.
- `POSTGRES_PORT`: the published Docker port used by the backend.
- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`: database credentials shared by backend and Compose.
- Data is persisted in the `postgres_data` Docker volume at `/var/lib/postgresql/data`.

The template uses `127.0.0.1:5433` to avoid a conflict with a local PostgreSQL on
port `5432`. Compose binds the published port to loopback only. Process environment
variables take priority over `.env` values. Missing required settings cause an
explicit error rather than falling back to hardcoded credentials.

The backend creates an asyncpg connection pool, checks the database with
`SELECT 1` during startup, and closes the pool on shutdown. Startup fails if the
database cannot be reached. Routes can use `Depends(backend.database.get_connection)`
to acquire a connection from the pool. `/health` remains a service liveness check.

To connect to another database, set `DATABASE_URL` in `.env` or the backend process
environment before starting it. This optional variable overrides the individual
`POSTGRES_*` connection settings for the backend; Compose still uses `POSTGRES_*`.

```powershell
$env:DATABASE_URL = "postgresql://user:password@host:5432/database"
python -m uvicorn backend.main:app --reload
```

To return to the `.env` connection settings in PowerShell, remove the process override
(and remove `DATABASE_URL` from `.env` if it was added there):

```powershell
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
```

### Connect from DBeaver

Create a PostgreSQL connection and use the settings from `.env`. With
`.env.example`, the host is `127.0.0.1`, the port is `5433`, and the
database, username, and password are all `skillswipe`. Select **Test Connection**.

Run these queries in the SQL editor to verify the connection and changelog:

```sql
SELECT current_database(), current_user, version();

SELECT schema_name
FROM information_schema.schemata
WHERE schema_name = 'skillswipe';

SELECT id, tag, exectype
FROM public.databasechangelog
ORDER BY orderexecuted;
```

The schema query should return `skillswipe`, and the changelog should include
the tag `SSK-2`. The initial migration creates the schema only.

### Stop PostgreSQL

Stop the database without deleting its data:

```powershell
docker compose down
```

`docker compose down -v` deletes the database volume and all its data.
The `POSTGRES_*` settings initialize an empty volume only; changing them does not
reconfigure an existing database.

## Migrations

Migrations use Liquibase Community `5.0.4`, independently of Python and asyncpg.
The migration Docker image includes the pinned PostgreSQL JDBC driver `42.7.14`;
no local Java or Liquibase installation is required. The first build downloads
the Liquibase base image and JDBC driver.

Liquibase Community 5 uses [FSL-1.1-ALv2](https://github.com/liquibase/liquibase/blob/v5.0.4/LICENSE.txt).
Internal use for migrations of this application is free; the license restricts
competing commercial migration products and services.

- `migrations/master.yaml`: the ordered list of XML changelogs.
- `migrations/changelogs/ssk-2.xml`: tags the database as `SSK-2`, then creates the `skillswipe` schema.
- `migrations/Dockerfile`: the Liquibase image with the PostgreSQL JDBC driver.

The `migrate` service runs automatically with `docker compose up`. It connects to
the Docker database using the `POSTGRES_*` credentials from `.env` and exits
after applying pending changesets.
Liquibase stores `databasechangelog` and `databasechangeloglock` in `public`,
which already exists before the first migration creates `skillswipe`.
Repeating the update does not execute already applied changesets again.

Validate migrations and check pending changes:

```powershell
docker compose run --rm migrate validate
docker compose run --rm migrate status --verbose
```

For each new task, add an XML changelog to `migrations/changelogs/` and append its
`include` to `master.yaml`. Start with a dedicated `tagDatabase` changeset whose
tag matches the task ID, followed by changesets with inline `<sql>` and explicit
rollback SQL. Name changesets in the action-object style, for example
`create-skillswipe-schema`. Do not edit or rename already applied changesets.

If a database already ran the original `ssk-2.sql`, Liquibase treats the XML
schema changeset as new. `CREATE SCHEMA IF NOT EXISTS skillswipe` keeps the
existing schema and Liquibase records the XML changeset as executed. Rolling
back this changeset attempts to drop the schema even if it already existed.

Schema prefixes such as
`skillswipe.users` are optional for application tables. Liquibase uses `skillswipe`
as its default schema, and its
JDBC URL sets `currentSchema=skillswipe` for raw SQL. The backend pool also sets
`search_path=skillswipe`, so both migrations and application queries can use
unqualified names such as `users`.

The first migration creates `skillswipe` before later changesets create tables.
Liquibase's tracking tables remain explicitly in `public`, so bootstrapping does
not require the application schema to exist before the first changeset. For
example, a subsequent SQL migration can create a table without a schema prefix:

```sql
CREATE TABLE users (id bigint PRIMARY KEY);
```

The schema changeset's rollback uses `DROP SCHEMA skillswipe` without `CASCADE`,
so it cannot silently remove tables added later. The migration service targets
the Docker database; a backend `DATABASE_URL` override does not automatically
change the Liquibase JDBC connection URL.

## API

- Health check: [`GET /health`](http://127.0.0.1:8000/health)
- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- OpenAPI schema: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)
- ReDoc: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

## ML-1 contract

`POST /ml/skills/extract` is the internal ML-1 endpoint, documented in Swagger.
It accepts `{"text": "...", "source": "resume"}` and returns
`{"skills": [{"name": "Python", "importance": 0.93}], "model_version": "..."}`.

The endpoint runs the real ML-1 pipeline: SSK-27 masking and LLM extraction,
dictionary normalization, and the NFR-09 dictionary fallback when the provider
is unavailable. The response contract remains `skills` + `model_version`; no
`skill_id`, source text or user identifiers are returned. Request and response
models live in `backend/ml/schemas.py`.

The caller must already have the `llm_processing` consent before calling the
endpoint. Phone numbers, emails, links, usernames and full names are masked
before any external call (see `docs/personal-data.md`, decision D4). If the
provider is unavailable, the endpoint returns dictionary matches with
`model_version: "dictionary-fallback-v1"` instead of a 500 response.

## LLM client, masking and limits

`backend/ml/masking.py` replaces PII with stable placeholders (`[PHONE]`,
`[EMAIL]`, `[URL]`, `[USERNAME]`, `[NAME]`, `[BIRTH_DATE]`) while preserving
professional text. `backend/ml/openrouter.py` sends only the masked text,
validates the JSON response, and retries invalid responses, timeouts, `429` and
`5xx` up to `LLM_MAX_RETRIES` times (default 2).

`backend/ml/service.py` combines extraction with the `llm_call` journal and the
per-user daily limit (NFR-13, default 5 successful extractions). The journal
stores only `input_hash`, purpose, model, token counts, cost, latency and status:
no prompt or user text. The database table is created by
`migrations/changelogs/ssk-27.xml`.

Configuration is read from `.env` with the process environment taking priority:

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_TOKEN=
OPENROUTER_MODEL=deepseek/deepseek-chat-v3.1
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
LLM_TIMEOUT_SECONDS=60
LLM_MAX_TOKENS=512
LLM_MAX_RETRIES=2
LLM_DAILY_LIMIT=5
LLM_TEMPERATURE=0
LLM_PROMPT_VERSION=v2
```

OpenRouter is the temporary working baseline, not the final D4 provider choice.
Do not send real resumes until the `llm_processing` consent and the provider
decision are implemented.

`data/ml/masking_examples.json` is a separate 24-text synthetic dataset with
frozen masking expectations and expected skills. It covers RU/EN mixed resumes,
repeated contacts, phone formats, emails, URLs, `@username`, full names,
addresses and birth dates; `data/ml/README.md` documents its schema. Tests use
only reserved `.test` contacts and never call a real provider.


## Tests

```powershell
python -m pip install pytest httpx2 ruff
ruff check backend
ruff format --check backend
python -m pytest backend/tests/ -v
```

Unit tests mock the database pool and use temporary env files; they do not require
local credentials, a running PostgreSQL, or Docker. The separate `database-checks`
CI job starts a fresh PostgreSQL database with Compose, applies Liquibase
migrations, and checks the schema and changelog through the FastAPI connection pool.

## ML prompt smoke test

`backend/ml/prompts/` contains numbered skill-extraction prompts and the
response JSON schema. `skill_extraction.v2.md` is the current version; the
`model_version` returned by the real extractor must include the model and
prompt version that produced the result.

`backend/ml/try_openrouter.py` is a local smoke test for prompts. It accepts
only the built-in synthetic vacancy: do not send real resumes until the LLM
provider is chosen and the consent flow is implemented (decision D4 in
`docs/personal-data.md`). Set `OPENROUTER_TOKEN` and `OPENROUTER_MODEL` in the
local `.env`, then run:

```bash
python backend/ml/try_openrouter.py
```

## NFR-07 quality evaluation

`data/ml/nfr07_examples.json` contains 30 synthetic, manually labeled texts.
Every expected skill is a canonical name from
`data/database/skills_v1.csv`; precision, recall and F1 are micro-averaged
across all examples. The current threshold is precision and recall at least
`0.7`. The evaluator maps model output through the same alias dictionary as the
future backend (`Python 3` → `Python`, `Postgres` → `PostgreSQL`); names that
are not in the dictionary are dropped and listed in the report.

Validate the dataset without spending an LLM request:

```bash
python -m backend.ml.evaluate_extraction --check-dataset
```

Run a few examples for a smoke check, then the full NFR-07 measurement:

```bash
python -m backend.ml.evaluate_extraction --limit 3
python -m backend.ml.evaluate_extraction
```

The full run exits with a non-zero status if precision or recall is below the
threshold and writes `data/ml/nfr07_report.json` with aggregate metrics and
per-example `missing`, `extra`, and `unknown` skills.

The committed report from the current `deepseek/deepseek-chat-v3.1` /
`skill_extraction.v2` run is precision `1.000`, recall `0.933`, F1 `0.965` on
all 30 examples; `generated_at` is `2026-12-03`. Unknown names returned by the
model are listed in the report and do not become false positives.

## Resume skill extraction

Start the backend against the migrated PostgreSQL database and authorize in
Swagger at `/docs` with a user JWT. Under **Resumes**, select
`POST /api/v1/resumes/me/extract` and upload your PDF or DOCX resume in the
multipart field `file`. The limits are 5 MiB per file, 30 PDF pages and
50,000 extracted characters. Image-only PDFs require a text layer.

The endpoint runs ML-1 dictionary extraction locally using the current
PostgreSQL skills and synonyms. A successful response contains
`skills` (database IDs and names) and `model_version: dictionary-fallback-v1`.
It replaces the authenticated user's skills atomically. Read the resulting
selection with `GET /api/v1/users/me/skills`. Files and text exist only in
memory during processing. No OpenRouter key is needed.

An oversized file returns 413, an unsupported extension returns 415, and a
missing, unreadable or textless document returns 422. A document without a
recognized skill returns 422 with `detail: NO_SKILLS_FOUND`. Failed uploads
preserve the prior selection. Set `SSK7_TEST_POSTGRES=1` when running
`python -m pytest backend/tests/test_resumes_api.py` to include the database test.

## Importance and stability evaluation

`data/ml/importance_cases.json` covers required versus optional wording, for
example “Python обязателен, Docker — плюс”. The SSK-30 evaluator checks that the
required skill always has higher importance, runs the same cases three times at
`temperature=0`, compares importance order, and records the maximum importance
delta. The accepted repeatability tolerance is `0.1`.

```bash
python -m backend.ml.evaluate_importance
```

The command writes `data/ml/importance_report.json` with model, prompt version,
`model_version`, `generated_at`, all runs, ordering checks and importance deltas.
Unit tests use a fake extractor, so they do not require a real token.

The committed live run (`2026-12-03`, DeepSeek v3.1, prompt v2, 3 runs) passes:
required importance is always higher, the order is stable in every case, and
the required-skill delta is `0.0`. Optional Docker importance varied by up to
`0.3` between runs; the report records it as `max_importance_delta`, while the
`0.1` tolerance applies to the required skill.

## ML-2 ranking baseline

`backend.ml.ranking.rank(subject, candidates, subject_type="expert")` ranks an
ID-to-Profile mapping and returns `ranking[{id, score}]` plus `model_version`.
Use `subject_type="project"` to rank experts for a project. Candidates must be
filtered by the backend (active, unseen, not blocked, not self-owned).

Skills accept the ML-1 `name` and `importance` fields. Importance is a weight,
not proficiency. Optional `level` values are 1=Begin, 2=Middle, 3=Senior;
missing proficiency cannot satisfy an explicit level requirement. Current ML-1
does not produce levels. Names use the existing dictionary and synonyms.
Unknown names only match identical normalized names; duplicate skills are rejected.

Each direction uses weights 0.6 skills, 0.2 embedding cosine, 0.1 participation,
0.1 weekly hours. Missing optional signals are omitted and weights renormalized.
The final score is the harmonic mean of project coverage and expert interest.
Skill-only empty profiles score zero. Levels affect project coverage only;
additional expert skills affect the reverse coverage. Ties use ascending ID.
History adds up to 0.1 similarity to the liked centroid and subtracts up to 0.1
similarity to the skipped centroid, clipping each direction to [0,1].

Embeddings are optional precomputed vectors from one shared model/version.
This baseline does not download models or send profile text to an external API.
Zero vectors omit the semantic signal; invalid vectors fail explicitly.
`backend.ml.ranking_evaluation.ndcg` provides NDCG@10 for offline evaluation.
No improvement over the rules baseline is claimed without an independent labeled set.

Run the isolated tests from the repository root:

```sh
python -m unittest backend.tests.test_ml_ranking -v
```

### Compatibility with the SSK-41 feed

`GET /api/v1/feed` still uses `skills-overlap-v1` (matched skills divided
by required project skills). That SQL ranking and its pagination are unchanged.
The ML-2 scorer accepts the serialized skills from SSK-39 and SSK-41:

```python
from backend.ml.ranking import Profile, rank

expert = Profile.from_skills([{"id": 1, "name": "Python"}])
project = Profile.from_skills([{"id": 1, "name": "Python", "weight": None}])
projects = rank(expert, {42: project})
experts = rank(project, {7: expert}, subject_type="project")
```

Pass the complete skills array, not just matching_skills. ML-1 importance takes
precedence over project_skills.weight. Missing or null weights default to 1.
Zero stays zero. The current local extractor stores only skill IDs, so retrieve
names from skills. Do not infer levels, availability or swipe history from IDs.

For owner mode the subject is the selected project after ownership checks.
Apply eligibility filters before scoring, then paginate the global ranking.
Reordering one SQL page would miss relevant cards on later pages.

### SSK-32 — internal POST /ml/rank

Only backend services send the X-ML2-Token header (ML2_INTERNAL_TOKEN).
The Mini App keeps calling GET /api/v1/feed. The backend checks ownership,
project status and eligibility before ranking. Use subject type `expert`
for a user or `project` for the owner's selected project.

Install a RankSource on `app.state.ml2_source`. Its async load(subject, ids)
returns a Batch of profiles built with Profile.from_skills and optional history.
Use None for a missing subject. Translate provider outages into OSError or
RuntimeError. The production database adapter and feed wiring belong to #62.

Send at most 500 positive bigint candidate IDs per request. Duplicate IDs
are collapsed. Unknown candidates are omitted. An empty list for a known
subject returns an empty ranking. Scores are in [0, 1], descending, then ID
ascending. Errors are 403 for missing or incorrect credentials (including
an unset service key), 404 for an unknown subject, 422 for invalid input
and 503 for a missing or unavailable source.

Run the standalone demo from the repository root with requirements installed
(no database, uses only expected skill names from data/samples):

```bash
ML2_INTERNAL_TOKEN=demo-only python -m uvicorn backend.ml.rank_api:create_demo --factory --host 127.0.0.1 --port 8012
```

From another terminal:

```bash
curl -s http://127.0.0.1:8012/ml/rank -H 'Content-Type: application/json' -H 'X-ML2-Token: demo-only' -d '{"subject":{"type":"expert","id":9},"candidate_ids":[1,2,9,10]}'
```

Expected first item: `{"id":10,"score":0.7142857142857143}` in `ranking`,
with `model_version` set to `ml2-weighted-v1`. Switch the subject to
`{"type":"project","id":10}` to rank experts instead.
