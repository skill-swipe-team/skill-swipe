"""Mask personal data before sending text to an external LLM.

The LLM only needs professional content. Phone numbers, emails, links,
usernames and full names are replaced with stable placeholders. The original
values are never returned or logged by this module.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class MaskingResult:
    """Text with PII replaced and the number of made replacements."""

    text: str
    replacements: int


_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"(?![A-Za-z0-9.-])"
)
_URL_RE = re.compile(
    r"(?i)(?<![\w@])(?:https?://|www\.)[^\s<>\"']*[^\s<>\"'.,;:!?)]"
    r"|(?<![\w@])(?:[a-z0-9-]+\.)+(?:ru|com|io|dev|org|net|me|co|ai|tech)"
    r"(?:/[^\s<>\"']*[^\s<>\"'.,;:!?)])?"
)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+7|8)[\s\-()]*(?:\d[\s\-()]*){8,9}\d(?!\d)"
    r"|(?<!\d)\+\d[\s\-()]*(?:\d[\s\-()]*){8,13}\d(?!\d)"
)
_USERNAME_RE = re.compile(r"(?<![A-Za-z0-9_@])@[A-Za-z][A-Za-z0-9_]{1,31}")
_BIRTH_DATE_RE = re.compile(
    r"(?i)(?:дата\s+рождения|родил(?:ся|ась)|д\.\s*р\.)\s*:?\s*"
    r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}"
)
_ADDRESS_RE = re.compile(
    r"(?i)(?:"
    r"адрес\s*:?\s*[^\n]+"
    r"|г\.\s*[А-ЯЁ][а-яё-]+(?:\s*,\s*[^\n]+)?"
    r"|ул\.\s*[А-ЯЁ][а-яё-]+(?:\s*,\s*[^\n]+)?"
    r")"
)
_INITIALS_RE = re.compile(
    r"(?<![\w-])(?:"
    r"[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*(?:[А-ЯЁ]\.)?"
    r"|[А-ЯЁ]\.\s*(?:[А-ЯЁ]\.)?\s*[А-ЯЁ][а-яё-]+"
    r")(?![\w-])"
)
_NAME_RE = re.compile(
    r"(?<![\w-])"
    r"(?:[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?\s+){1,2}"
    r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
    r"(?![\w-])"
)

_FIRST_NAMES = frozenset(
    (
        "александр",
        "александра",
        "алексей",
        "алина",
        "алиса",
        "анатолий",
        "андрей",
        "анна",
        "антон",
        "аркадий",
        "арсений",
        "артем",
        "артём",
        "богдан",
        "борис",
        "вадим",
        "валентина",
        "валерий",
        "василий",
        "вера",
        "виктор",
        "виктория",
        "владимир",
        "владислав",
        "всеволод",
        "вячеслав",
        "геннадий",
        "георгий",
        "герман",
        "григорий",
        "дарья",
        "денис",
        "дмитрий",
        "евгений",
        "евгения",
        "егор",
        "екатерина",
        "елена",
        "елизавета",
        "иван",
        "игорь",
        "илья",
        "инна",
        "ирина",
        "кирилл",
        "константин",
        "ксения",
        "лев",
        "леонид",
        "лидия",
        "любовь",
        "людмила",
        "максим",
        "марина",
        "мария",
        "михаил",
        "надежда",
        "наталья",
        "никита",
        "николай",
        "олег",
        "ольга",
        "павел",
        "петр",
        "пётр",
        "полина",
        "роман",
        "ростислав",
        "руслан",
        "светлана",
        "семен",
        "семён",
        "сергей",
        "соня",
        "софья",
        "станислав",
        "степан",
        "таисия",
        "тамара",
        "татьяна",
        "тимур",
        "тимофей",
        "юлия",
        "юрий",
        "яков",
        "яна",
    )
)
_SURNAME_SUFFIXES = (
    "ов",
    "ев",
    "ёв",
    "ин",
    "ын",
    "ский",
    "ская",
    "цкий",
    "цкая",
    "енко",
    "ук",
    "юк",
    "ич",
    "ко",
    "ян",
    "дзе",
    "швили",
)
_PATRONYMIC_SUFFIXES = ("ович", "евич", "ич", "овна", "евна", "ична", "инична")


def _replace_matches(
    text: str,
    pattern: re.Pattern[str],
    placeholder: str,
    predicate: Callable[[re.Match[str]], bool] | None = None,
) -> tuple[str, int]:
    count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal count
        if predicate is not None and not predicate(match):
            return match.group(0)
        count += 1
        return placeholder

    return pattern.sub(replace, text), count


def _looks_like_name(match: re.Match[str]) -> bool:
    words = match.group(0).split()
    lowered = [word.lower() for word in words]
    if any(word in _FIRST_NAMES for word in lowered):
        return True
    if any(word.endswith(_SURNAME_SUFFIXES) for word in lowered):
        return True
    return any(word.endswith(_PATRONYMIC_SUFFIXES) for word in lowered)


def mask_pii(text: str) -> MaskingResult:
    """Replace PII in *text* with placeholders.

    The order matters: emails and URLs are masked before usernames, and birth
    dates before phone numbers, so one pattern does not partially consume
    another one.
    """
    replacements = 0
    for pattern, placeholder, predicate in (
        (_EMAIL_RE, "[EMAIL]", None),
        (_URL_RE, "[URL]", None),
        (_ADDRESS_RE, "[ADDRESS]", None),
        (_BIRTH_DATE_RE, "[BIRTH_DATE]", None),
        (_PHONE_RE, "[PHONE]", None),
        (_USERNAME_RE, "[USERNAME]", None),
        (_INITIALS_RE, "[NAME]", None),
        (_NAME_RE, "[NAME]", _looks_like_name),
    ):
        text, count = _replace_matches(text, pattern, placeholder, predicate)
        replacements += count
    return MaskingResult(text=text, replacements=replacements)
