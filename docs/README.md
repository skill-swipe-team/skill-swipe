# Документация SkillSwipe

Карта документации. Страницы для разработчиков (установка, настройка, тесты, ML, база данных) в основном на английском и перенесены из README; аналитика, требования, архитектурные решения и юридические документы на русском.

## Что где лежит

| Раздел | Страница | О чем |
| --- | --- | --- |
| Требования | [requirements/total.md](requirements/total.md) | Обоснование проекта, границы, роли, User Stories, FR и NFR, MoSCoW, RACI, риски, wireframes, метрики, бэклог и план спринтов |
| Требования | [requirements/implementation-status.md](requirements/implementation-status.md) | Что из требований реализовано, известные расхождения и долги |
| Архитектура | [architecture/overview.md](architecture/overview.md) | Компоненты, структура репозитория, вход и аккаунт, стек, языки интерфейса |
| Архитектура | [architecture/database.md](architecture/database.md) | Модель данных, миграции Liquibase, работа с PostgreSQL |
| Архитектура | [architecture/ml.md](architecture/ml.md) | ML-1 (реализован) и ML-2 (план): контракт, маскирование, LLM, лимиты |
| Архитектура | [architecture/telegram.md](architecture/telegram.md) | Боты, Mini App, чат через бота, текущая реализация |
| API | [api/overview.md](api/overview.md) | Эндпоинты (реализованные и запланированные), соглашения, контракты ML |
| Разработка | [development/setup.md](development/setup.md) | Установка и запуск на Windows, Linux и macOS, Telegram и туннели |
| Разработка | [development/configuration.md](development/configuration.md) | Переменные окружения |
| Разработка | [development/testing.md](development/testing.md) | Тесты, CI, оценка качества ML (NFR-07, важность навыков) |
| Юридическое | [legal/README.md](legal/README.md) | Согласия, политика конфиденциальности, тексты бота |
| Юридическое | [legal/personal-data.md](legal/personal-data.md) | Анализ персональных данных, решения D1–D7, реестр ПД |

Рисунки лежат в [imgs/](imgs/). Страниц про отдельные backend и frontend пока нет: структура кода описана в [architecture/overview.md](architecture/overview.md), а отдельные страницы появятся, когда в них будет что писать.

## Куда вносить изменения

| Что изменилось | Что обновить |
| --- | --- |
| Миграция БД, новая таблица | `architecture/database.md` (раздел «Модель данных») |
| Новый или измененный эндпоинт | `api/overview.md` (список в README не ведется, актуальная схема в OpenAPI) |
| Переменная окружения | `development/configuration.md` и `.env.example` |
| Функция реализована или удалена | `requirements/implementation-status.md` |
| Требования, User Stories, FR, NFR, план | `requirements/total.md` |
| Данные, согласия, сроки хранения, тексты | `legal/personal-data.md`, `legal/` |
| Запуск, тесты, CI | `development/setup.md`, `development/testing.md` |

## Соглашения

- В `requirements/total.md` сохранены номера разделов 10, 11, 16 и 17: на них ссылаются другие документы, поэтому там остались указатели на новые страницы.
- Ссылки между страницами относительные. Если переносите файл, обновите ссылки на него (в том числе комментарии в коде, например `backend/ml/schemas.py`).
- Статусы («реализовано», «запланировано») указывайте явно, чтобы целевая модель не выдавалась за существующую.
