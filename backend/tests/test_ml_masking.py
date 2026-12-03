import json

import pytest

from backend.ml import openrouter
from backend.ml.masking import mask_pii
from backend.ml.openrouter import build_payload, extract_skills

PII_TEXT = (
    "Иван Петров, телефон +7 (999) 123-45-67, почта ivan.petrov@example.com, "
    "GitHub https://github.com/ivan-petrov, Telegram @ivan_petrov. "
    "Опыт: Python, FastAPI, PostgreSQL, Docker."
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Звоните: +7 (999) 123-45-67 или 8 999 123 45 67.",
            "Звоните: [PHONE] или [PHONE].",
        ),
        (
            "Почта ivan.petrov@example.com и сайт https://example.com/cv.",
            "Почта [EMAIL] и сайт [URL].",
        ),
        (
            "Профиль @ivan_petrov и github.com/ivan-petrov.",
            "Профиль [USERNAME] и [URL].",
        ),
        (
            "Адрес: г. Тестоград, ул. Примерная, д. 1\nPython",
            "[ADDRESS]\nPython",
        ),
        (
            "Иван Петров, дата рождения: 01.02.1990.",
            "[NAME], [BIRTH_DATE].",
        ),
        (
            "Петров И.И. — автор.",
            "[NAME] — автор.",
        ),
    ],
)
def test_mask_pii_replaces_sensitive_values(text, expected):
    result = mask_pii(text)

    assert result.text == expected
    assert result.replacements >= 1


def test_mask_pii_keeps_professional_content():
    result = mask_pii("Нужен Python, FastAPI, PostgreSQL и Docker. Опыт 3 года.")

    assert result.text == "Нужен Python, FastAPI, PostgreSQL и Docker. Опыт 3 года."
    assert result.replacements == 0


def test_build_payload_masks_text_before_sending():
    payload = build_payload(PII_TEXT, prompt="prompt")
    content = payload["messages"][1]["content"]

    assert "Иван Петров" not in content
    assert "999" not in content
    assert "ivan.petrov@example.com" not in content
    assert "github.com" not in content
    assert "@ivan_petrov" not in content
    assert "[NAME]" in content
    assert "[PHONE]" in content
    assert "[EMAIL]" in content
    assert "[URL]" in content
    assert "[USERNAME]" in content
    assert "Python" in content


def test_extract_skills_sends_only_masked_payload(monkeypatch):
    sent: dict = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"choices": [{"message": {"content": '{"skills": []}'}}]}
            ).encode()

    def fake_urlopen(request, timeout):
        sent["payload"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr(openrouter, "urlopen", fake_urlopen)

    assert extract_skills(PII_TEXT, prompt="prompt", token="token") == []

    content = sent["payload"]["messages"][1]["content"]
    assert "Иван Петров" not in content
    assert "ivan.petrov@example.com" not in content
    assert "https://github.com" not in content
    assert "Python" in content
