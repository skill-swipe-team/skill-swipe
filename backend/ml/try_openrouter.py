"""Send a sample vacancy to OpenRouter and print extracted skills as JSON."""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Running this file directly puts backend/ml on sys.path, not the project root.
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.ml.openrouter import (
    DEFAULT_MODEL,
    OpenRouterError,
    extract_skills,
    load_prompt,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

VACANCY = """Ищем backend-разработчика для раннего стартапа в сфере онлайн-образования.
Нужно разработать REST API на Python и FastAPI, хранить данные в PostgreSQL,
упаковать сервис в Docker. Будет плюсом опыт с Redis и проектирование
асинхронных сервисов. Команда работает по Scrum.
"""


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    token = os.getenv("OPENROUTER_TOKEN")
    if not token:
        raise SystemExit(
            "Не задан OPENROUTER_TOKEN. Добавьте его в локальный .env "
            "или переменные окружения."
        )

    model = os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)
    try:
        skills = extract_skills(
            VACANCY,
            prompt=load_prompt(),
            token=token,
            model=model,
        )
    except OpenRouterError as error:
        raise SystemExit(str(error)) from error

    result = {
        "skills": [
            {"name": skill.name, "importance": skill.importance} for skill in skills
        ]
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
