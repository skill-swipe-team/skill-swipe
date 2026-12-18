"""Normalize LLM skill names against the curated skill dictionary.

ML-1 returns names, not ``skill_id`` values. The backend must map those names
to ``skills`` rows before saving them. This module implements the deterministic
part of that mapping: exact canonical names and the aliases from
``data/database/skill_synonyms_v1.csv``.

The embedding fallback described in ``docs/architecture/ml.md`` is intentionally not implemented
here yet: it belongs to the later ML-2/search stage. Names that do not match the
dictionary are reported as unknown and must be dropped, rather than assigned to
an arbitrary skill.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SKILLS_CSV = PROJECT_ROOT / "data" / "database" / "skills_v1.csv"
SYNONYMS_CSV = PROJECT_ROOT / "data" / "database" / "skill_synonyms_v1.csv"

_TRAILING_PUNCTUATION = ".,;:!?\"'"


def normalize_skill_key(name: str) -> str:
    """Return a comparison key for a skill name.

    The key keeps characters that distinguish technical names such as ``C#``,
    ``C++``, ``.NET``, ``Node.js`` and ``1С:Предприятие``. Separators that are
    commonly written differently (slashes, hyphens, underscores, brackets) are
    collapsed to spaces, so ``Fast API``, ``Fast-API`` and ``fast_api`` compare
    equal. Case and the Russian ``ё`` are normalized.
    """
    key = unicodedata.normalize("NFKC", name).casefold()
    key = key.replace("ё", "е").replace("\u00a0", " ")
    for separator in ("/", "\\", "-", "_", "(", ")", "[", "]", "{", "}"):
        key = key.replace(separator, " ")
    key = " ".join(key.split())
    return key.rstrip(_TRAILING_PUNCTUATION).strip()


@dataclass(frozen=True)
class SkillDictionary:
    """Canonical skill names and their exact/synonym lookup index."""

    canonical_names: tuple[str, ...]
    canonical_by_key: dict[str, str]
    aliases: tuple[tuple[str, str], ...] = ()

    @classmethod
    def load(
        cls,
        skills_path: Path = SKILLS_CSV,
        synonyms_path: Path = SYNONYMS_CSV,
    ) -> SkillDictionary:
        with skills_path.open(encoding="utf-8-sig", newline="") as file:
            skill_rows = list(csv.DictReader(file))

        skill_name_by_id: dict[str, str] = {}
        canonical_names: list[str] = []
        canonical_by_key: dict[str, str] = {}
        aliases: list[tuple[str, str]] = []

        for row in skill_rows:
            skill_id = row["id"].strip()
            name = row["name"].strip()
            if not skill_id or not name:
                raise ValueError(f"Invalid skill row: {row!r}")
            if skill_id in skill_name_by_id:
                raise ValueError(f"Duplicate skill id: {skill_id}")
            if name in canonical_names:
                raise ValueError(f"Duplicate skill name: {name}")

            skill_name_by_id[skill_id] = name
            canonical_names.append(name)
            _add_alias(canonical_by_key, name, name)
            aliases.append((name, name))

        with synonyms_path.open(encoding="utf-8-sig", newline="") as file:
            synonym_rows = list(csv.DictReader(file))

        for row in synonym_rows:
            skill_id = row["skill_id"].strip()
            synonym = row["synonym"].strip()
            if not skill_id or not synonym:
                continue
            if skill_id not in skill_name_by_id:
                raise ValueError(f"Unknown skill id in synonyms: {skill_id}")
            canonical = skill_name_by_id[skill_id]
            _add_alias(canonical_by_key, synonym, canonical)
            aliases.append((synonym, canonical))

        return cls(
            tuple(canonical_names), canonical_by_key, tuple(dict.fromkeys(aliases))
        )

    def normalize(self, name: str) -> str | None:
        """Return the canonical skill name, or ``None`` for an unknown name."""
        if not isinstance(name, str):
            raise TypeError("Skill name must be a string")
        key = normalize_skill_key(name)
        if not key:
            return None
        return self.canonical_by_key.get(key)

    def find_skills(self, text: str) -> tuple[str, ...]:
        """Return canonical skills mentioned in *text* for the LLM fallback."""
        matches: list[tuple[int, int, str]] = []
        for alias, canonical in self.aliases:
            for match in _alias_pattern(alias).finditer(text):
                matches.append((match.start(), match.end(), canonical))

        # Prefer the longest alias so "C#" does not also produce "C".
        matches.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
        accepted: list[tuple[int, int, str]] = []
        for candidate in matches:
            start, end, _ = candidate
            if any(
                start < other_end and other_start < end
                for other_start, other_end, _ in accepted
            ):
                continue
            accepted.append(candidate)

        found: list[str] = []
        for _, _, canonical in sorted(accepted, key=lambda item: item[0]):
            if canonical not in found:
                found.append(canonical)
        return tuple(found)


def _add_alias(index: dict[str, str], alias: str, canonical: str) -> None:
    key = normalize_skill_key(alias)
    if not key:
        return
    existing = index.get(key)
    if existing is not None and existing != canonical:
        raise ValueError(
            f"Ambiguous skill alias {alias!r}: {existing!r} and {canonical!r}"
        )
    index[key] = canonical


@lru_cache(maxsize=4096)
def _alias_pattern(alias: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", re.IGNORECASE)


@lru_cache(maxsize=1)
def default_dictionary() -> SkillDictionary:
    """Load and cache the dictionary shipped with the repository."""
    return SkillDictionary.load()


def normalize_skill_names(
    names: list[str] | tuple[str, ...],
    dictionary: SkillDictionary | None = None,
) -> tuple[list[str], list[str]]:
    """Normalize names, returning ``(canonical_names, unknown_names)``.

    Canonical names keep their first-seen order and are de-duplicated. Unknown
    names are returned separately so callers can log gaps in the dictionary.
    """
    index = dictionary or default_dictionary()
    canonical_names: list[str] = []
    unknown_names: list[str] = []

    for name in names:
        canonical = index.normalize(name)
        if canonical is None:
            if isinstance(name, str) and name.strip():
                unknown_names.append(name)
            continue
        if canonical not in canonical_names:
            canonical_names.append(canonical)

    return canonical_names, unknown_names
