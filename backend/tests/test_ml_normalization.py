import pytest

from backend.ml.normalization import (
    default_dictionary,
    normalize_skill_key,
    normalize_skill_names,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Python", "Python"),
        ("python3", "Python"),
        ("Питон", "Python"),
        ("Postgres", "PostgreSQL"),
        ("Fast API", "FastAPI"),
        ("RESTful", "REST API"),
        ("RESTful API", "REST API"),
        ("OpenAPI", "OpenAPI/Swagger"),
        ("Dockerfile", "Docker"),
        ("NodeJS", "Node.js"),
        ("JS", "JavaScript"),
        ("ML", "Машинное обучение"),
        ("Джава", "Java"),
        ("1С:Предприятие", "1С:Предприятие"),
        ("Statistics", "Статистика"),
        ("Test Documentation", "Тест-документация"),
        ("Backlog Prioritization", "Приоритизация и тайм-менеджмент"),
        ("KPI Metrics", "KPI/метрики проекта"),
        ("Сбор требований", "Сбор и анализ требований"),
        ("Cryptography", "Криптография/PKI"),
        ("Prototyping", "Прототипирование"),
    ],
)
def test_normalize_known_names_and_synonyms(raw, expected):
    assert default_dictionary().normalize(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["Asynchronous Programming", "Неизвестный навык", "", "   "],
)
def test_unknown_names_are_not_guessed(raw):
    assert default_dictionary().normalize(raw) is None


def test_technical_names_are_not_collapsed_into_each_other():
    dictionary = default_dictionary()

    assert dictionary.normalize("C#") == "C#"
    assert dictionary.normalize("C++") == "C++"
    assert dictionary.normalize(".NET") == ".NET"
    assert dictionary.normalize("Java") == "Java"
    assert dictionary.normalize("JavaScript") == "JavaScript"


def test_key_normalization_handles_separators_and_case():
    assert normalize_skill_key("  Fast-API  ") == "fast api"
    assert normalize_skill_key("fast_api") == "fast api"
    assert normalize_skill_key("HTML / CSS") == "html css"
    assert normalize_skill_key("Python.") == "python"


def test_normalize_skill_names_deduplicates_and_reports_unknown():
    canonical, unknown = normalize_skill_names(
        ["python3", "Python", "Postgres", "Asynchronous Programming"]
    )

    assert canonical == ["Python", "PostgreSQL"]
    assert unknown == ["Asynchronous Programming"]
