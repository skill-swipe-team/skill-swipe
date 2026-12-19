# Testing and quality evaluation

## Current state

- **Backend:** pytest, 18 files in `backend/tests/` (99 test functions). No test calls a real LLM provider.
- **Frontend:** Playwright, 2 specs in `frontend/tests/` (`auth.spec.ts`, `resume.spec.ts`), run with `npm test` in `frontend/`. They are not part of CI.
- **CI** (`.github/workflows/backend-ci.yml`): job `backend-checks` runs Ruff (`ruff check`, `ruff format --check`) and pytest; job `database-checks` starts PostgreSQL, applies the Liquibase migrations and checks the FastAPI connection.
- **Coverage** is not measured, although NFR-10 asks for a coverage report in CI (see [implementation-status.md](../requirements/implementation-status.md)).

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
`docs/legal/personal-data.md`). Set `OPENROUTER_TOKEN` and `OPENROUTER_MODEL` in the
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

## SSK-34. Оценка ML-2 по NDCG@10

Из корня проекта после [установки локальной MiniLM](../architecture/ml.md#ssk-33--optional-local-text-embeddings):

```bash
python -m backend.ml.evaluate_ranking --model-dir "$ML2_MODEL_DIR"
```

Без аргумента запускается только сравнение без текстов и свайпов. При явном
указании модели переход на резервные правила прерывает прогон.

В [ssk34-v1](../../data/ml/ranking_cases.json) 12 экспертов и 12 проектов.
Для каждого субъекта все 12 карточек другой стороны считаются доступными.
В grades позиция i−1 соответствует ID i. Оценки заданы отдельно для каждого
направления до запуска алгоритмов, без вычисления из скоров. Шкала учитывает
задачу, специализацию и нагрузку от 0 (не подходит) через 1 (смежная область)
и 2 (полезное частичное совпадение) до 3 (прямое соответствие). Это синтетические
суждения, без проверки независимыми экспертами. У половины субъектов каждой
стороны есть по одной понравившейся и пропущенной карточке вне выдачи.

Метрика усредняется по запросам, идеальная сортировка строится по всем 12
оценкам до отсечения на 10. У skills-overlap-v1 порядок как в feed.py,
created_at задаёт относительное время создания. Отдельное правило умножает
покрытие на min(1, доступные часы / требуемые часы). В ML-2 на одних навыках
веса равны. В расширенном варианте core получает 1, extra — 0,3 и учитываются
часы. Это допущения для эксперимента. Описания экспертов, часы и такие веса
сейчас не гарантированы в рабочей ленте.

| Метод | Эксперт ищет проект | Проект ищет эксперта |
| --- | ---: | ---: |
| skills-overlap-v1 | 0,953519 | 0,947576 |
| Правила с часами | 0,986389 | 0,950378 |
| ml2-weighted-v1, только навыки | 0,955405 | 0,971047 |
| + веса и часы | 0,971226 | 0,985871 |
| + описания MiniLM quint8 (e8f8c211) | 0,968982 | 0,989132 |
| + история там, где она есть | 0,968351 | 0,986069 |

На этой выборке полный вариант выше текущих правил на 0,014832 и 0,038493
(NFR-08). В первом направлении правила с часами лучше полного ML-2.
История немного ухудшила оба средних относительно варианта с текстом.
Просадки относительно исходных правил есть у экспертов 8 и 11 и проектов
7 и 11. Например, у эксперта 11 прототип интерфейса без общих навыков
обошёл проект с Java. Для проекта 7 новичок с пятью свободными часами
вышел на третье место при требовании 20 часов. У эксперта 8 и проекта 11
изменилась очередность релевантных карточек ниже первой позиции.
Выборка мала для вывода о поведении реальных пользователей.
