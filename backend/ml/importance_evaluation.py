"""Importance calibration and run-to-run stability checks for ML-1."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from backend.ml.evaluation import ExtractedSkill
from backend.ml.extraction import normalize_extracted_skills
from backend.ml.normalization import SkillDictionary, default_dictionary

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "data" / "ml" / "importance_cases.json"
DEFAULT_RUNS = 3
DEFAULT_TOLERANCE = 0.1
REQUIRED_FIELDS = frozenset(
    {"id", "text", "required_skill", "optional_skill", "expected_skills"}
)
Extractor = Callable[[str], list[ExtractedSkill]]


@dataclass(frozen=True)
class ImportanceCase:
    id: str
    text: str
    required_skill: str
    optional_skill: str
    expected_skills: tuple[str, ...]


@dataclass(frozen=True)
class ImportanceCheck:
    case_id: str
    required_skill: str
    optional_skill: str
    values: dict[str, float]

    @property
    def required_importance(self) -> float | None:
        return self.values.get(self.required_skill)

    @property
    def optional_importance(self) -> float | None:
        return self.values.get(self.optional_skill)

    @property
    def passed(self) -> bool:
        required = self.required_importance
        optional = self.optional_importance
        return required is not None and optional is not None and required > optional

    def as_dict(self) -> dict[str, object]:
        return {
            "case": self.case_id,
            "required_skill": self.required_skill,
            "optional_skill": self.optional_skill,
            "required_importance": self.required_importance,
            "optional_importance": self.optional_importance,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class ImportanceRun:
    checks: tuple[ImportanceCheck, ...]

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "cases": [check.as_dict() for check in self.checks],
        }


@dataclass(frozen=True)
class StabilityCheck:
    case_id: str
    orders: tuple[tuple[str, ...], ...]
    max_importance_delta: float
    required_importance_delta: float
    complete: bool
    tolerance: float

    @property
    def order_stable(self) -> bool:
        return bool(self.orders) and all(
            order == self.orders[0] for order in self.orders
        )

    @property
    def within_tolerance(self) -> bool:
        return self.required_importance_delta <= self.tolerance

    @property
    def passed(self) -> bool:
        return self.complete and self.order_stable and self.within_tolerance

    def as_dict(self) -> dict[str, object]:
        return {
            "case": self.case_id,
            "orders": [list(order) for order in self.orders],
            "max_importance_delta": round(self.max_importance_delta, 4),
            "required_importance_delta": round(self.required_importance_delta, 4),
            "tolerance": self.tolerance,
            "complete": self.complete,
            "order_stable": self.order_stable,
            "within_tolerance": self.within_tolerance,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class StabilityResult:
    checks: tuple[StabilityCheck, ...]
    tolerance: float

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "tolerance": self.tolerance,
            "cases": [check.as_dict() for check in self.checks],
        }


def load_importance_cases(path: Path = DEFAULT_DATASET) -> list[ImportanceCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise TypeError(f"{path} must contain a JSON array")

    cases: list[ImportanceCase] = []
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict) or set(item) != REQUIRED_FIELDS:
            raise ValueError(
                f"Case #{index} must have exactly {sorted(REQUIRED_FIELDS)}"
            )
        expected = item["expected_skills"]
        if not isinstance(expected, list) or not all(
            isinstance(s, str) for s in expected
        ):
            raise ValueError(f"Case #{index} has invalid expected_skills")
        cases.append(
            ImportanceCase(
                id=str(item["id"]).strip(),
                text=str(item["text"]),
                required_skill=str(item["required_skill"]).strip(),
                optional_skill=str(item["optional_skill"]).strip(),
                expected_skills=tuple(skill.strip() for skill in expected),
            )
        )
    return cases


def validate_importance_cases(
    cases: Sequence[ImportanceCase],
    dictionary: SkillDictionary | None = None,
) -> None:
    index = dictionary or default_dictionary()
    errors: list[str] = []
    seen_ids: set[str] = set()

    for case in cases:
        if not case.id or case.id in seen_ids:
            errors.append(f"duplicate or empty case id: {case.id!r}")
        seen_ids.add(case.id)
        if not case.text.strip():
            errors.append(f"{case.id}: empty text")
        for skill in (case.required_skill, case.optional_skill, *case.expected_skills):
            canonical = index.normalize(skill)
            if canonical != skill:
                errors.append(
                    f"{case.id}: skill {skill!r} is not canonical "
                    f"(normalizes to {canonical!r})"
                )
        if case.required_skill not in case.expected_skills:
            errors.append(f"{case.id}: required skill is missing from expected_skills")
        if case.optional_skill not in case.expected_skills:
            errors.append(f"{case.id}: optional skill is missing from expected_skills")

    if errors:
        raise ValueError("Invalid importance dataset:\n" + "\n".join(errors))


def evaluate_importance(
    cases: Sequence[ImportanceCase],
    extractor: Extractor,
    dictionary: SkillDictionary | None = None,
) -> ImportanceRun:
    index = dictionary or default_dictionary()
    checks: list[ImportanceCheck] = []

    for case in cases:
        normalized = normalize_extracted_skills(extractor(case.text), index)
        values = {skill.name: skill.importance for skill in normalized}
        checks.append(
            ImportanceCheck(
                case_id=case.id,
                required_skill=case.required_skill,
                optional_skill=case.optional_skill,
                values=values,
            )
        )
    return ImportanceRun(tuple(checks))


def stability_summary(
    cases: Sequence[ImportanceCase],
    runs: Sequence[ImportanceRun],
    *,
    tolerance: float = DEFAULT_TOLERANCE,
) -> StabilityResult:
    """Check the order and maximum importance delta across repeated runs."""
    if not runs:
        raise ValueError("At least one run is required")
    checks: list[StabilityCheck] = []

    for index, case in enumerate(cases):
        values_per_run = [dict(run.checks[index].values) for run in runs]
        complete = all(
            all(skill in values for skill in case.expected_skills)
            for values in values_per_run
        )
        orders: list[tuple[str, ...]] = []
        for values in values_per_run:
            orders.append(
                tuple(
                    sorted(
                        (skill for skill in case.expected_skills if skill in values),
                        key=lambda skill: (-values[skill], skill),
                    )
                )
            )
        deltas = [
            abs(values[skill] - values_per_run[0][skill])
            for values in values_per_run[1:]
            for skill in case.expected_skills
            if skill in values and skill in values_per_run[0]
        ]
        required_deltas = [
            abs(values[case.required_skill] - values_per_run[0][case.required_skill])
            for values in values_per_run[1:]
            if case.required_skill in values
            and case.required_skill in values_per_run[0]
        ]
        checks.append(
            StabilityCheck(
                case_id=case.id,
                orders=tuple(orders),
                max_importance_delta=max(deltas, default=0.0),
                required_importance_delta=max(required_deltas, default=0.0),
                complete=complete,
                tolerance=tolerance,
            )
        )
    return StabilityResult(tuple(checks), tolerance)
