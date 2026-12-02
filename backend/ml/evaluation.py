"""Offline evaluation of ML-1 skill extraction for NFR-07.

The evaluator is deliberately independent of OpenRouter: any callable that
turns a text into ``list[ExtractedSkill]`` can be used. The CLI in
``evaluate_extraction.py`` supplies the OpenRouter extractor, while unit tests
use a fake extractor.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from backend.ml.normalization import (
    SkillDictionary,
    default_dictionary,
    normalize_skill_names,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "data" / "ml" / "nfr07_examples.json"
EXPECTED_EXAMPLE_COUNT = 30
ALLOWED_SOURCES = frozenset({"resume", "profile", "project"})
REQUIRED_FIELDS = frozenset({"id", "source", "text", "expected_skills"})


@dataclass(frozen=True)
class Example:
    """One manually labeled text from the NFR-07 sample."""

    id: str
    source: str
    text: str
    expected_skills: tuple[str, ...]


@dataclass(frozen=True)
class ExtractedSkill:
    """A skill returned by the extractor before dictionary normalization."""

    name: str
    importance: float


Extractor = Callable[[str], list[ExtractedSkill]]


@dataclass(frozen=True)
class Metrics:
    """Micro-averaged precision, recall and F1 over all examples."""

    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float:
        denominator = self.true_positives + self.false_positives
        return self.true_positives / denominator if denominator else 0.0

    @property
    def recall(self) -> float:
        denominator = self.true_positives + self.false_negatives
        return self.true_positives / denominator if denominator else 0.0

    @property
    def f1(self) -> float:
        precision, recall = self.precision, self.recall
        denominator = precision + recall
        return 2 * precision * recall / denominator if denominator else 0.0

    def as_dict(self) -> dict[str, int | float]:
        return {
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
        }


@dataclass(frozen=True)
class EvaluationResult:
    """Metrics plus per-example diagnostics suitable for a JSON report."""

    metrics: Metrics
    details: tuple[dict[str, object], ...]
    exact_matches: int
    unknown_skills: tuple[str, ...]

    def as_dict(
        self,
        *,
        model: str,
        prompt_version: str,
        dataset: Path | str,
        generated_at: str | None = None,
    ) -> dict[str, object]:
        report: dict[str, object] = {
            "nfr": "NFR-07",
            "model": model,
            "prompt_version": prompt_version,
            "dataset": str(dataset),
            "examples": len(self.details),
            "exact_matches": self.exact_matches,
            "unknown_skills": list(self.unknown_skills),
            "metrics": self.metrics.as_dict(),
            "details": list(self.details),
        }
        if generated_at is not None:
            report["generated_at"] = generated_at
        return report


def load_examples(path: Path = DEFAULT_DATASET) -> list[Example]:
    """Load examples from a JSON array and reject malformed objects."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"{path} must contain a JSON array")

    examples: list[Example] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise TypeError(f"Example #{index} must be a JSON object")
        if set(item) != REQUIRED_FIELDS:
            raise ValueError(
                f"Example #{index} must have exactly {sorted(REQUIRED_FIELDS)}"
            )

        example_id = item["id"]
        source = item["source"]
        text = item["text"]
        expected = item["expected_skills"]
        if not isinstance(example_id, str) or not example_id.strip():
            raise ValueError(f"Example #{index} has an empty id")
        if source not in ALLOWED_SOURCES:
            raise ValueError(f"Example {example_id!r} has unknown source {source!r}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"Example {example_id!r} has an empty text")
        if not isinstance(expected, list) or not all(
            isinstance(skill, str) and skill.strip() for skill in expected
        ):
            raise ValueError(f"Example {example_id!r} has invalid expected_skills")

        examples.append(
            Example(
                id=example_id.strip(),
                source=source,
                text=text,
                expected_skills=tuple(skill.strip() for skill in expected),
            )
        )
    return examples


def validate_examples(
    examples: Sequence[Example],
    dictionary: SkillDictionary | None = None,
    *,
    expected_count: int | None = EXPECTED_EXAMPLE_COUNT,
) -> None:
    """Check NFR-07 invariants before spending money on LLM calls."""
    index = dictionary or default_dictionary()
    errors: list[str] = []

    if expected_count is not None and len(examples) != expected_count:
        errors.append(f"expected {expected_count} examples, got {len(examples)}")

    seen_ids: set[str] = set()
    for example in examples:
        if example.id in seen_ids:
            errors.append(f"duplicate example id: {example.id}")
        seen_ids.add(example.id)

        if example.source not in ALLOWED_SOURCES:
            errors.append(f"{example.id}: unknown source {example.source!r}")
        if not example.text.strip():
            errors.append(f"{example.id}: empty text")

        if len(set(example.expected_skills)) != len(example.expected_skills):
            errors.append(f"{example.id}: duplicate expected skills")
        for skill in example.expected_skills:
            canonical = index.normalize(skill)
            if canonical != skill:
                errors.append(
                    f"{example.id}: expected skill {skill!r} is not canonical "
                    f"(normalizes to {canonical!r})"
                )

    if errors:
        raise ValueError("Invalid NFR-07 dataset:\n" + "\n".join(errors))


def evaluate(
    examples: Sequence[Example],
    extractor: Extractor,
    dictionary: SkillDictionary | None = None,
) -> EvaluationResult:
    """Run the extractor and compute micro precision/recall/F1."""
    index = dictionary or default_dictionary()
    true_positives = 0
    false_positives = 0
    false_negatives = 0
    exact_matches = 0
    unknown: list[str] = []
    details: list[dict[str, object]] = []

    for example in examples:
        extracted = extractor(example.text)
        predicted, unknown_names = normalize_skill_names(
            [skill.name for skill in extracted],
            index,
        )
        expected = set(example.expected_skills)
        predicted_set = set(predicted)
        matched = expected & predicted_set
        missing = expected - predicted_set
        extra = predicted_set - expected

        true_positives += len(matched)
        false_positives += len(extra)
        false_negatives += len(missing)
        exact_matches += int(predicted_set == expected)
        unknown.extend(name for name in unknown_names if name not in unknown)
        details.append(
            {
                "id": example.id,
                "source": example.source,
                "expected": sorted(expected),
                "predicted": predicted,
                "matched": sorted(matched),
                "missing": sorted(missing),
                "extra": sorted(extra),
                "unknown": unknown_names,
            }
        )

    return EvaluationResult(
        metrics=Metrics(true_positives, false_positives, false_negatives),
        details=tuple(details),
        exact_matches=exact_matches,
        unknown_skills=tuple(unknown),
    )
