import json
from pathlib import Path

import pytest

from backend.ml.evaluation import (
    DEFAULT_DATASET,
    Example,
    ExtractedSkill,
    evaluate,
    load_examples,
    validate_examples,
)


def test_nfr07_dataset_has_30_canonical_labeled_examples():
    examples = load_examples(DEFAULT_DATASET)
    validate_examples(examples)

    assert len(examples) == 30
    assert len({example.id for example in examples}) == 30
    assert {example.source for example in examples} == {
        "resume",
        "profile",
        "project",
    }


def test_perfect_extractor_scores_one():
    examples = [
        Example("a", "resume", "Python, Docker", ("Python", "Docker")),
        Example("b", "profile", "SQL, Excel", ("SQL", "Excel")),
    ]

    def extractor(text: str) -> list[ExtractedSkill]:
        return [ExtractedSkill(name, 0.5) for name in text.split(", ")]

    result = evaluate(examples, extractor)

    assert result.metrics.as_dict() == {
        "true_positives": 4,
        "false_positives": 0,
        "false_negatives": 0,
        "precision": 1.0,
        "recall": 1.0,
        "f1": 1.0,
    }
    assert result.exact_matches == 2


def test_metrics_count_false_positives_and_false_negatives():
    examples = [
        Example("a", "resume", "Python, Docker", ("Python", "Docker")),
    ]

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [
            ExtractedSkill("Python", 0.9),
            ExtractedSkill("Redis", 0.4),
        ]

    result = evaluate(examples, extractor)

    assert result.metrics.true_positives == 1
    assert result.metrics.false_positives == 1
    assert result.metrics.false_negatives == 1
    assert result.metrics.precision == 0.5
    assert result.metrics.recall == 0.5
    assert result.metrics.f1 == 0.5


def test_normalization_is_applied_and_unknown_names_are_reported():
    examples = [
        Example("a", "resume", "python3, Postgres", ("Python", "PostgreSQL")),
    ]

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [
            ExtractedSkill("python3", 0.9),
            ExtractedSkill("Postgres", 0.8),
            ExtractedSkill("Asynchronous Programming", 0.7),
        ]

    result = evaluate(examples, extractor)

    assert result.metrics.precision == 1.0
    assert result.metrics.recall == 1.0
    assert result.unknown_skills == ("Asynchronous Programming",)
    assert result.details[0]["unknown"] == ["Asynchronous Programming"]


def test_unknown_names_do_not_become_false_positives():
    examples = [Example("a", "resume", "Python", ("Python",))]

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [
            ExtractedSkill("Python", 0.9),
            ExtractedSkill("Asynchronous Programming", 0.7),
        ]

    result = evaluate(examples, extractor)

    assert result.metrics.false_positives == 0
    assert result.metrics.precision == 1.0


def test_non_canonical_expected_skill_is_rejected():
    examples = [Example("a", "resume", "Python", ("python3",))]

    with pytest.raises(ValueError, match="not canonical"):
        validate_examples(examples, expected_count=1)


def test_dataset_loader_rejects_unknown_fields(tmp_path: Path):
    path = tmp_path / "examples.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "a",
                    "source": "resume",
                    "text": "Python",
                    "expected_skills": ["Python"],
                    "notes": "unexpected",
                }
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="exactly"):
        load_examples(path)


def test_report_contains_metrics_and_example_details():
    examples = [Example("a", "resume", "Python", ("Python",))]

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [ExtractedSkill("Python", 0.9)]

    report = evaluate(examples, extractor).as_dict(
        model="test/model",
        prompt_version="skill_extraction.v2",
        dataset=Path("data/ml/nfr07_examples.json"),
    )

    assert report["nfr"] == "NFR-07"
    assert report["examples"] == 1
    assert report["metrics"]["precision"] == 1.0
    assert report["details"][0]["id"] == "a"
