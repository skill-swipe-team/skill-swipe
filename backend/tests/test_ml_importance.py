import pytest

from backend.ml.evaluation import ExtractedSkill
from backend.ml.importance_evaluation import (
    DEFAULT_DATASET,
    evaluate_importance,
    load_importance_cases,
    stability_summary,
    validate_importance_cases,
)


def test_importance_dataset_is_valid_and_canonical():
    cases = load_importance_cases(DEFAULT_DATASET)

    validate_importance_cases(cases)

    assert len(cases) == 5
    assert {case.required_skill for case in cases} == {"Python", "Docker"}
    assert all(case.optional_skill in case.expected_skills for case in cases)


def test_importance_check_passes_when_required_is_higher():
    cases = load_importance_cases(DEFAULT_DATASET)

    def extractor(text: str) -> list[ExtractedSkill]:
        if "Docker обязателен" in text:
            return [ExtractedSkill("Docker", 0.9), ExtractedSkill("Python", 0.4)]
        return [
            ExtractedSkill("Python", 0.9),
            ExtractedSkill("Docker", 0.4),
        ]

    result = evaluate_importance(cases, extractor)

    assert result.passed is True
    assert all(check.required_importance == 0.9 for check in result.checks)
    assert all(check.optional_importance == 0.4 for check in result.checks)


def test_importance_check_fails_when_optional_is_equal_or_higher():
    cases = load_importance_cases(DEFAULT_DATASET)

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [
            ExtractedSkill("Python", 0.9),
            ExtractedSkill("Docker", 0.9),
        ]

    assert evaluate_importance(cases, extractor).passed is False


def _values_for_text(
    text: str, required: float, optional: float
) -> list[ExtractedSkill]:
    if "Docker обязателен" in text:
        return [ExtractedSkill("Docker", required), ExtractedSkill("Python", optional)]
    return [ExtractedSkill("Python", required), ExtractedSkill("Docker", optional)]


def test_stability_accepts_three_stable_runs_within_tolerance():
    cases = load_importance_cases(DEFAULT_DATASET)
    runs = [
        evaluate_importance(
            cases,
            lambda text, a=0.90, b=0.40: _values_for_text(text, a, b),
        )
        for a, b in ((0.90, 0.40), (0.86, 0.43), (0.88, 0.41))
    ]

    result = stability_summary(cases, runs, tolerance=0.1)

    assert result.passed is True
    assert all(check.order_stable for check in result.checks)
    assert all(check.max_importance_delta <= 0.1 for check in result.checks)


def test_stability_documents_optional_variance_without_failing_order():
    cases = load_importance_cases(DEFAULT_DATASET)
    runs = [
        evaluate_importance(
            cases,
            lambda text, a=a, b=b: _values_for_text(text, a, b),
        )
        for a, b in ((0.90, 0.20), (0.90, 0.60), (0.90, 0.40))
    ]

    result = stability_summary(cases, runs, tolerance=0.1)

    assert result.passed is True
    assert any(check.max_importance_delta > 0.1 for check in result.checks)
    assert all(check.required_importance_delta <= 0.1 for check in result.checks)


def test_stability_detects_order_change_between_runs():
    cases = load_importance_cases(DEFAULT_DATASET)
    runs = [
        evaluate_importance(
            cases,
            lambda text, a=a, b=b: _values_for_text(text, a, b),
        )
        for a, b in ((0.90, 0.40), (0.40, 0.90), (0.90, 0.40))
    ]

    result = stability_summary(cases, runs, tolerance=0.1)

    assert result.passed is False
    assert any(not check.order_stable for check in result.checks)


def test_stability_marks_missing_skill_as_incomplete():
    cases = load_importance_cases(DEFAULT_DATASET)

    def extractor(text: str) -> list[ExtractedSkill]:
        del text
        return [ExtractedSkill("Python", 0.9)]

    runs = [evaluate_importance(cases, extractor) for _ in range(3)]

    result = stability_summary(cases, runs)

    assert result.passed is False
    assert all(check.complete is False for check in result.checks)


def test_stability_requires_at_least_one_run():
    cases = load_importance_cases(DEFAULT_DATASET)

    with pytest.raises(ValueError, match="At least one run"):
        stability_summary(cases, [])
