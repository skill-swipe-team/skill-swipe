# ML: извлечение навыков (ML-1) и ранжирование (ML-2)

Страница объединяет описание реализации ML-1 (английский текст перенесен из README) и обоснование дизайна из аналитики (русский). ML-2 пока не реализован. Переменные окружения: [development/configuration.md](../development/configuration.md), оценка качества: [development/testing.md](../development/testing.md).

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

**Текущая реализация ML-1.** Эндпоинт `POST /ml/skills/extract` реализован целиком: маскирование (телефоны, email, ссылки, `@username`, ФИО, даты рождения), клиент OpenRouter с проверкой JSON-ответа и повторами, нормализация по справочнику и запасной путь по словарю. Эндпоинт загрузки резюме `POST /api/v1/resumes/me/extract` пока использует только локальный поиск по словарю и сохраняет навыки без важности; подключение LLM к профилю остается в задаче T35.

**ML-2, двусторонний матчинг и ранжирование.**

1\. Отбор кандидатов запросом к БД: активные, непросмотренные, незаблокированные, с пересечением навыков.

2\. Оценка пары как среднее гармоническое двух оценок: «эксперт подходит проекту» и «проект подходит эксперту». Каждая оценка это взвешенная сумма: взвешенное покрытие навыков проекта (вес навыка равен важности по оценке LLM), близость эмбеддингов описаний, совпадение формата участия и доступности.

3\. Учет свайпов без обучения: прибавка за близость к усредненному эмбеддингу понравившихся карточек и штраф за близость к пропущенным.

4\. (Should) LLM-переранжирование первой десятки с короткой причиной, которая показывается как объяснение релевантности.

5\. Результаты хранятся в RecommendationScore, пересчитываются при новом свайпе или смене профиля и фоном; лента читает кэш. На холодном старте работают только шаги 1-2.

Эмбеддинги: через LLM-провайдера, если у выбранной модели есть такой метод, иначе небольшая локальная модель (sentence-transformers) в контейнере; проверить на спринте 2 \[TBD\]. Хранение: pgvector. Оценка ML-2: синтетический набор пар (профили и проекты генерирует LLM с известной эталонной разметкой), метрика NDCG@10 против правилового ранжирования.


### Риски внешнего LLM и меры

| Проблема | Мера |
| --- | --- |
| Стоимость | Бесплатные модели или лимит расходов на ключе, кэш, дедупликация по хэшу текста; учет лимита бесплатных запросов (20 в минуту, 50 или 1000 в сутки) |
| Задержки | Асинхронные вызовы, очередь, таймаут (параметр `LLM_TIMEOUT_SECONDS`, сейчас 60 секунд с повторами до 2 раз; US-04 требует результат за 30 секунд, значения нужно согласовать \[TBD с ML\]), лента из кэша |
| Нестабильный формат ответа | JSON-схема, temperature 0, до 2 повторов, валидация |
| Конфиденциальность | Согласие, маскирование контактов, отправка только нужного текста |
| Недоступность сервиса | Запасной путь: извлечение навыков по справочнику и синонимам без LLM |
| Воспроизводимость | Модель пишется в `llm_call.model`; версия промпта возвращается в `model_version` ответа ML-1, а в журнал вызовов пока не пишется (поля `prompt_version` в таблице нет) |
