# ML: извлечение навыков (ML-1) и ранжирование (ML-2)

Страница объединяет описание реализации ML-1 (английский текст перенесен из README) и обоснование дизайна из аналитики (русский). Ядро ML-2 и внутренний API реализованы. Лента использует ML-2 с резервным ранжированием skills-overlap-v1. Переменные окружения: [development/configuration.md](../development/configuration.md), оценка качества: [development/testing.md](../development/testing.md).

## Implementation (ML-1)

### ML-1 contract

`POST /ml/skills/extract` is the internal ML-1 endpoint, documented in Swagger.
It accepts `{"text": "...", "source": "resume"}` and returns
`{"skills": [{"name": "Python", "importance": 0.93}], "model_version": "..."}`.

The endpoint runs the real ML-1 pipeline: SSK-27 masking and LLM extraction,
dictionary normalization, and the NFR-09 dictionary fallback when the provider
is unavailable. The response contract remains `skills` + `model_version`; no
`skill_id`, source text or user identifiers are returned. Request and response
models live in `backend/ml/schemas.py`.

**Warning:** the endpoint currently has no authentication and no per-user daily limit (the limit needs a user ID), so do not expose it publicly with a real `OPENROUTER_TOKEN`. Securing it is tracked as a separate task.

The caller must already have the `llm_processing` consent before calling the
endpoint. Phone numbers, emails, links, usernames and full names are masked
before any external call (see `docs/legal/personal-data.md`, decision D4). If the
provider is unavailable, the endpoint returns dictionary matches with
`model_version: "dictionary-fallback-v1"` instead of a 500 response.


### LLM client, masking and limits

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



### Resume skill extraction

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

## Дизайн и обоснование

### ML на LLM без обучения

> Уточнение по персональным данным (решение D4, `docs/legal/personal-data.md`): по решению команды ML-1 единственный способ определения навыков (ручного выбора нет), поэтому согласие `llm_processing` обязательно перед первой отправкой текста. Целевой вариант: российский LLM-провайдер с маскированием идентифицирующих данных. Сейчас реализован клиент OpenRouter как временный рабочий baseline (SSK-27); реальные резюме через него не отправляются, пока не реализованы согласие `llm_processing` и выбор провайдера. Описание ниже уточняется с ML-инженерами после выбора провайдера.

**ML-1, извлечение навыков.** Текст резюме (после извлечения из PDF или DOCX), профиля или описания проекта → маскирование телефонов, email, ссылок и ФИО → запрос в LLM-провайдер с промптом и JSON-схемой → список названий навыков с оценкой важности, без идентификаторов → отдельный модуль нормализации сопоставляет названия со справочником (точное совпадение, синонимы, ближайший по эмбеддингу выше порога) → сохранение найденных навыков в профиль без подтверждения пользователем (решение команды). Важность навыка определяет LLM по промпту (решение команды). Для проекта важность сохраняется как вес навыка (`project_skills.weight`), для профиля эксперта вес не хранится (решение B9: `user_skills` без `weight`); навыки, которых нет в справочнике, отбрасываются. Качество проверяем на 30 размеченных примерах (полнота, точность и F1, см. NFR-07).

**Текущая реализация ML-1.** Эндпоинт `POST /ml/skills/extract` реализован целиком: маскирование (телефоны, email, ссылки, `@username`, ФИО, даты рождения), клиент OpenRouter с проверкой JSON-ответа и повторами, нормализация по справочнику и запасной путь по словарю. Создание и изменение проектов (`POST/PUT /api/v1/projects`) уже вызывают ML-1 при обязательном параметре `llm_processing=true`: важность сохраняется в `project_skills.weight`, а при недоступности провайдера используется локальный словарь (важность 0.5). Согласие пока передается параметром запроса и не сохраняется в БД. В Mini App согласие запрашивается обязательным чекбоксом в форме проекта; без него сохранение не отправляется. Эндпоинт загрузки резюме `POST /api/v1/resumes/me/extract` пока использует только локальный поиск по словарю и сохраняет навыки без важности; подключение LLM к профилю остается в задаче T35.

**ML-2, двусторонний матчинг и ранжирование.**

1\. Отбор кандидатов запросом к БД: активные, непросмотренные, незаблокированные, с пересечением навыков.

2\. Оценка пары как среднее гармоническое двух оценок: «эксперт подходит проекту» и «проект подходит эксперту». Каждая оценка это взвешенная сумма: взвешенное покрытие навыков проекта (вес навыка равен важности по оценке LLM), близость эмбеддингов описаний, совпадение формата участия и доступности.

3\. Учет свайпов без обучения: прибавка за близость к усредненному эмбеддингу понравившихся карточек и штраф за близость к пропущенным.

4\. (Should) LLM-переранжирование первой десятки с короткой причиной, которая показывается как объяснение релевантности.

5\. Результаты хранятся в RecommendationScore, пересчитываются по запросу после изменения данных; лента читает кэш. На холодном старте работают только шаги 1-2.

Для SSK-33 выбрана локальная MiniLM с кэшем в памяти. Хранение в pgvector не требуется для текущей реализации. Результаты SSK-34 приведены в development/testing.md.



### Риски внешнего LLM и меры

| Проблема | Мера |
| --- | --- |
| Стоимость | Бесплатные модели или лимит расходов на ключе, кэш, дедупликация по хэшу текста; учет лимита бесплатных запросов (20 в минуту, 50 или 1000 в сутки) |
| Задержки | Асинхронные вызовы, очередь, таймаут (параметр `LLM_TIMEOUT_SECONDS`, сейчас 60 секунд с повторами до 2 раз; US-04 требует результат за 30 секунд, значения нужно согласовать \[TBD с ML\]), лента из кэша |
| Нестабильный формат ответа | JSON-схема, temperature 0, до 2 повторов, валидация |
| Конфиденциальность | Согласие, маскирование контактов, отправка только нужного текста |
| Недоступность сервиса | Запасной путь: извлечение навыков по справочнику и синонимам без LLM |
| Воспроизводимость | Модель пишется в `llm_call.model`; версия промпта возвращается в `model_version` ответа ML-1, а в журнал вызовов пока не пишется (поля `prompt_version` в таблице нет) |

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

`GET /api/v1/feed` uses ML-2 by default. Its fallback is `skills-overlap-v1`
(matched skills divided by required project skills).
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
RuntimeError. The application lifespan installs PostgresRankSource.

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

### SSK-33 — optional local text embeddings

The internal API uses the CPU AVX2 quantized ONNX export of
[sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42).
The revision is pinned below. Output is 384-dimensional, with attention-mask
mean pooling and L2 normalization. Input is truncated at 128 tokens.
Install on an x86-64 AVX2 host (tested with Python 3.11):

```bash
python -m pip install -r requirements-ml2.txt
```

With ML2_MODEL_DIR empty, the backend downloads missing files from Hugging Face
(about 128 MB) in the background on startup. It checks SHA-256 before publishing
each file. Both feeds use skill ranking while the files are missing and pick
up the model on the next request once ready. Failed downloads are retried on
the next startup. Setting ML2_MODEL_DIR to `off` or to an explicit directory
prevents downloads, as does ML2_FEED_ENABLED=0. No user data is sent.

For manual installation on an offline host, stage these files in advance:

```bash
export ML2_MODEL_DIR="$HOME/.cache/skillswipe/minilm-e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
mkdir -p "$ML2_MODEL_DIR"
base=https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42
curl -fL "$base/tokenizer.json" -o "$ML2_MODEL_DIR/tokenizer.json"
curl -fL "$base/onnx/model_quint8_avx2.onnx" -o "$ML2_MODEL_DIR/model_quint8_avx2.onnx"
```

With ML2_MODEL_DIR unset or empty, both the feed and the internal rank API
look for the two files in the directory shown above. Set ML2_MODEL_DIR to
a different local directory to override it, or to `off` to disable MiniLM. The worker verifies SHA-256
before loading either file. Restart after changing or repairing the snapshot.
No model download or external inference is performed during requests.
The per-worker LRU holds up to 1024 vectors keyed by revision and SHA-256
of the text. Text changes trigger a cache miss. Restarting clears the cache.

The request remains ID-only. RankSource can return a Batch with
`descriptions=Descriptions(subject=about, candidates={42: description},
liked=(previous_like,), skipped=(previous_skip,))`. Supply only eligible
descriptions. Pass empty strings for missing text, never raw resumes or
invented biographies. The current ExpertCard contains skills only. The demo
uses only skills.

Descriptions are encoded together in batches of up to 16 outside the event
loop. When used, the encoder revision is appended to model_version. With no
installed model or no usable texts the existing scorer runs unchanged.
Unavailable weights, missing packages or invalid model output leave the
original profiles available. Incompatible supplied vectors are dropped
for the batch. The API does not expose texts or vectors.

### SSK-35 — подбор в ленте

После миграции SSK-35 лента вызывает ранжирование внутри backend. Внутренний
POST /ml/rank использует тот же источник PostgreSQL и требует серверный ключ.
Ключ не нужен Mini App. Проект проверяется на принадлежность владельцу и
активность. Учитываются согласие, статус пользователя и личные скрытия.
Собственные проекты и решения текущей стороны исключены из кандидатов.
Нулевые совпадения остаются в выдаче для холодного старта.

История владельца ограничена выбранным проектом. Без MiniLM для сравнения
с понравившимися и пропущенными карточками используются векторы наличия навыков.

С SSK-52 локальная MiniLM сравнивает описание проекта со списком словарных
навыков эксперта в обеих лентах с первой карточки. Веса требований ML-1
учитываются отдельно при расчёте покрытия навыков. В истории эксперта модель
сравнивает описания проектов, в истории владельца — списки навыков кандидатов.
При отсутствии текста профиля попарная близость не учитывается. Исходные
резюме и контакты не используются. Версия модели видна в `ranking_version`.

Один запрос читает весь доступный набор в repeatable read. Кэш оценок проверяется
по направлению, версии модели и хэшу входных данных. При изменениях весь набор
пересчитывается при следующем чтении. Только затем применяются offset и limit.
Такой подход рассчитан на небольшие каталоги. Ошибка расчёта или кэша откатывает
вложенную транзакцию и сохраняет SQL-порядок с теми же фильтрами.
