# База данных

Модель данных описана на русском, работа с БД и миграции (перенесено из README) на английском.

## Модель данных

> Статус на 18.12.2026. Раздел описывает реализованную схему (миграции в `migrations/changelogs/`) и целевую модель, они разнесены. Решения о том, какие персональные данные хранить и как долго, принимаются в `docs/legal/personal-data.md` (раздел 3); при расхождении приоритет у него.

СУБД: PostgreSQL 17 (образ `postgres:17` в Docker Compose), схема `skillswipe`, миграции Liquibase. Причины выбора: реляционные связи, ограничения уникальности (один свайп на пару), JSONB для результатов ML. Расширение pgvector для эмбеддингов нужно вместе с ML-2: сейчас оно не установлено и потребует образа с расширением.

### Реализовано (миграции ssk-2, ssk-4, ssk-13, ssk-22, ssk-27)

```mermaid
erDiagram
    users ||--o| resumes : "user_id"
    users ||--o{ user_skills : "user_id"
    skills ||--o{ user_skills : "skill_id"
    skills ||--o{ skill_synonyms : "skill_id"
    users |o--o{ llm_call : "user_id"

    users {
        bigint id PK
        bigint telegram_id UK
        text username
        text active_mode
        timestamptz consent_at
        timestamptz created_at
    }
    resumes {
        bigint id PK
        bigint user_id UK
        text s3_key
        text original_filename
        text extracted_text
        jsonb extracted_data
        text processing_status
        timestamptz uploaded_at
    }
    skills {
        bigint id PK
        text name UK
    }
    skill_synonyms {
        bigint id PK
        bigint skill_id FK
        text synonym
        text lang
    }
    user_skills {
        bigint id PK
        bigint user_id FK
        bigint skill_id FK
    }
    llm_call {
        bigint id PK
        bigint user_id FK
        char input_hash
        text purpose
        text model
        int tokens_in
        int tokens_out
        numeric cost
        int latency_ms
        text status
        timestamptz created_at
    }
```

| Таблица | Ключевые атрибуты | Миграция |
| --- | --- | --- |
| users | id (PK), telegram_id (уникальный), username, active_mode (expert / owner, до выбора режима NULL), consent_at (время принятия согласия `core`), created_at. Роль не хранится: права определяются наличием профиля эксперта или проекта | ssk-4 |
| resumes | id (PK), user_id (FK → users, уникальный, каскадное удаление), s3_key, original_filename, extracted_text, extracted_data (JSONB), processing_status, uploaded_at. Сейчас не используется: резюме читается в памяти, файл и текст не хранятся (решение B5 и NFR-23) | ssk-4 |
| skills | id (PK), name (уникальный). Наполнение: 140 навыков | ssk-4, ssk-13 |
| skill_synonyms | id (PK), skill_id (FK → skills, каскадное удаление), synonym, lang (`ru` или `en`) | ssk-4, ssk-13, ssk-22 |
| user_skills | id (PK), user_id (FK → users, каскадное удаление), skill_id (FK → skills), уникальность (user_id, skill_id). Без `level`, `weight`, `source` (решение B9) | ssk-4 |
| llm_call | id (PK), user_id (FK → users, при удалении пользователя обнуляется), input_hash, purpose, model, tokens_in, tokens_out, cost, latency_ms, status, created_at. Текст запроса и версия промпта не хранятся | ssk-27 |

### Запланировано (в миграциях пока нет)

| Сущность | Ключевые атрибуты и примечания |
| --- | --- |
| users (дополнение) | language (`ru` или `en`) и `CHECK` на `active_mode`: решено сделать сейчас (B1, B3). status (active / blocked): позже, вместе с блокировками. `first_name` не хранить (минимизация) |
| resumes (изменение) | `original_filename` переименовать в `file_ext`, `s3_key` сделать необязательным, добавить `CHECK` на `processing_status` (B5, B7, B8) |
| consents | id (PK), user_id (FK), consent_type (core / llm_processing, позже profile_publication / digest / username_visibility), document_version, granted_at, revoked_at; уникальность активного согласия на пару (user_id, consent_type). Целевая схема с `subject_hash` и `document_hash`: `docs/legal/personal-data.md`, раздел 6.1 |
| ExpertProfile | user_id (PK, FK), full_name, bio, experience_years, hours_per_week, participation_format. По решению B4 пока не создаётся |
| Project | id (PK), owner_id (FK), title, description, stage, participation_format, status, created_at |
| ProjectSkill | project_id (FK), skill_id (FK), weight (важность по оценке LLM, число 0–1) |
| user_skills (изменение) | level: во второй версии. weight для навыков эксперта не нужен (B9) |
| Swipe | id (PK), expert_id (FK), project_id (FK), actor_side (expert / owner), direction (right / left), created_at; уникальность (expert_id, project_id, actor_side) |
| Match | id (PK), expert_id (FK), project_id (FK), created_at, status; уникальность (expert_id, project_id) |
| Message | id (PK), match_id (FK), sender_id (FK), text, sent_at, delivered_at, tg_message_id |
| Report | id (PK), reporter_id (FK), target_user_id (FK, необязательный), target_project_id (FK, необязательный), reason, status, created_at |
| RecommendationScore | expert_id, project_id, score, model_version, computed_at (кэш результатов ML-2) |
| EventLog | id, user_id, event_type, payload (JSONB), created_at (источник продуктовых метрик) |
| Embedding | owner_type (expert / project), owner_id, vector (pgvector), model, updated_at. Предложено заменить `owner_id` двумя внешними ключами с каскадом (B10) |
| UserBlock | id (PK), blocker_id (FK), blocked_id (FK), created_at (скрытие: пользователь скрыл другого от себя) |
| BotStart | user_id (FK), bot_type (swipes / chat / reports), started_at, can_message |
| blocked_subjects | subject_hash, created_at, expires_at: до публичного запуска, вместе с блокировками |

В запланированных таблицах идентификатор эксперта (`expert_id`) равен `users.id`: пока профиль эксперта не вынесен в отдельную таблицу, внешние ключи ведут на `users`.

### Связи

**Реализованные**

| № | Дочерняя таблица.поле | Родительская таблица.поле | Тип связи | Комментарий |
| --- | --- | --- | --- | --- |
| 1 | resumes.user_id | users.id | 1 : 0..1 | Одно резюме на пользователя, каскадное удаление |
| 2 | user_skills.user_id | users.id | N : 1 | Каскадное удаление |
| 3 | user_skills.skill_id | skills.id | N : 1 | Вместе с п. 2 реализует связь «многие ко многим» между пользователями и навыками |
| 4 | skill_synonyms.skill_id | skills.id | N : 1 | Каскадное удаление |
| 5 | llm_call.user_id | users.id | N : 1 (необязательная) | При удалении пользователя обнуляется; нужна для суточного лимита (NFR-13) |

**Запланированные**

| № | Дочерняя таблица.поле | Родительская таблица.поле | Тип связи | Комментарий |
| --- | --- | --- | --- | --- |
| 6 | consents.user_id | users.id | N : 1 | Сейчас каскадное удаление, до публичного запуска обнуление (`docs/legal/personal-data.md`, раздел 6.1) |
| 7 | Project.owner_id | users.id | N : 1 | Один пользователь может владеть несколькими проектами |
| 8 | ProjectSkill.project_id, ProjectSkill.skill_id | Project.id, skills.id | N : 1 каждая | Составной ключ, связь «многие ко многим» между проектами и навыками |
| 9 | Swipe.expert_id, Swipe.project_id | users.id, Project.id | N : 1 каждая | actor_side показывает, кто выполнил свайп; уникальность (expert_id, project_id, actor_side) |
| 10 | Match.expert_id, Match.project_id | users.id, Project.id | N : 1 каждая | Уникальность (expert_id, project_id). Внешнего ключа между Swipe и Match нет: мэтч возникает логически из двух свайпов вправо (связь 2 : 1) |
| 11 | Message.match_id | Match.id | N : 1 | Сообщения принадлежат одному мэтчу |
| 12 | Message.sender_id | users.id | N : 1 | Отправитель: эксперт или владелец проекта из этого мэтча |
| 13 | Report.reporter_id, Report.target_user_id | users.id | N : 1 каждая | Кто пожаловался и на кого |
| 14 | Report.target_project_id | Project.id | N : 1 (необязательная) | Жалоба на проект |
| 15 | UserBlock.blocker_id, UserBlock.blocked_id | users.id | N : 1 каждая | Кто скрыл и кого скрыли |
| 16 | BotStart.user_id | users.id | N : 1 | По одной записи на каждого бота (первичный ключ user_id + bot_type) |
| 17 | EventLog.user_id | users.id | N : 1 (необязательная) | Событие может быть без пользователя |
| 18 | RecommendationScore.expert_id, RecommendationScore.project_id | users.id, Project.id | N : 1 каждая | Кэш оценок ML-2 |
| 19 | Embedding.owner_id | users.id или Project.id (по owner_type) | N : 1 | Внешний ключ не создаётся (ссылка на две таблицы), целостность проверяет приложение. Предложено два внешних ключа с каскадом (B10) |

**Правило мэтча.** Match создаётся, когда для пары (expert_id, project_id) есть Swipe от эксперта и Swipe от владельца, оба с direction = right.

**Правила целостности, которые не выражаются внешним ключом (для запланированных таблиц):**

1. Самоматч запрещён: владелец проекта (Project.owner_id) не может быть экспертом в паре для того же проекта.
2. Отправитель сообщения должен быть участником мэтча: Message.sender_id равен expert_id мэтча или владельцу его проекта.
3. Мэтч создаётся только при двух свайпах вправо по паре; при отмене свайпа до мэтча (US-23) запись Swipe удаляется.
4. Скрытие: blocker_id не равен blocked_id.
5. В жалобе заполнено хотя бы одно из полей target_user_id и target_project_id.
6. При удалении аккаунта (US-17) каскадно удаляются resumes, user_skills и consents (сейчас) и в будущем ExpertProfile, Project, ProjectSkill, Swipe, Match, BotStart, UserBlock и Embedding. В Report, EventLog и llm_call ссылка на пользователя обнуляется, чтобы история осталась обезличенной. Судьба сообщений **[TBD: решение D6 и вопрос B11 в `docs/legal/personal-data.md`]**: каскадное удаление Match противоречит замене текста удалившегося пользователя на «[удалено]» с сохранением истории у собеседника. До решения считается, что мэтч удаляется каскадом вместе с перепиской.

### Диаграмма целевой модели

Рисунок ниже показывает целевую модель на момент спринта 2: в нём есть ExpertProfile, Project, Swipe, Match и другие сущности, которых нет в миграциях, и нет таблиц `skill_synonyms`, `consents`. Он не обновлён после изменений по SSK-18 и решению B9, поэтому ориентироваться стоит на таблицы выше. **[TBD: перерисовать после появления таблиц проектов, свайпов, мэтчей и сообщений.]**

![ER-диаграмма](../imgs/ER-диаграмма.png)

## Database and migrations

### Database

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

#### Connect from DBeaver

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

#### Stop PostgreSQL

Stop the database without deleting its data:

```powershell
docker compose down
```

`docker compose down -v` deletes the database volume and all its data.
The `POSTGRES_*` settings initialize an empty volume only; changing them does not
reconfigure an existing database.

### Migrations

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
