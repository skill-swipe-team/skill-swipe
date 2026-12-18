"""Deterministic ML-2 baseline; importance is not proficiency.

Inputs are normalized ML-1 skills. Embeddings must come from the same model.
Candidate eligibility and loading belong to the backend.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import hypot, isfinite

from backend.ml.normalization import default_dictionary, normalize_skill_key

MODEL_VERSION = "ml2-weighted-v1"


@dataclass(frozen=True)
class Skill:
    name: str
    importance: float = 1.0
    level: int | None = None

    def __post_init__(self):
        if not self.name.strip():
            raise ValueError("Skill name is empty")
        if not isfinite(self.importance) or not 0 <= self.importance <= 1:
            raise ValueError("Importance must be between zero and one")
        if self.level is not None and (
            type(self.level) is not int or not 1 <= self.level <= 3
        ):
            raise ValueError("Level must be 1 (Begin), 2 (Middle), or 3 (Senior)")


@dataclass(frozen=True)
class Profile:
    skills: tuple[Skill, ...] = ()
    embedding: tuple[float, ...] = ()
    participation: str | None = None
    hours: float | None = None

    @classmethod
    def from_skills(cls, rows: Iterable[Mapping]) -> "Profile":
        """Build from serialized ML-1 skills or project/user skill rows."""
        skills = []
        for row in rows:
            weight = row.get("importance")
            if weight is None:
                weight = row.get("weight")
            skills.append(
                Skill(
                    name=row["name"],
                    importance=1.0 if weight is None else float(weight),
                    level=row.get("level"),
                )
            )
        return cls(tuple(skills))

    def __post_init__(self):
        if any(not isfinite(x) for x in self.embedding):
            raise ValueError("Embedding must be finite")
        if self.hours is not None and (not isfinite(self.hours) or self.hours < 0):
            raise ValueError("Hours must be finite and nonnegative")
        keys = [_key(s.name) for s in self.skills]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate canonical skill")


@dataclass(frozen=True)
class History:
    liked: tuple[tuple[float, ...], ...] = ()
    skipped: tuple[tuple[float, ...], ...] = ()


_EMPTY_HISTORY = History()


def _key(name):
    return default_dictionary().normalize(name) or normalize_skill_key(name)


def cosine(left, right):
    if not left or not right:
        return None
    if len(left) != len(right) or any(not isfinite(x) for x in (*left, *right)):
        raise ValueError("Incompatible embeddings")
    a, b = hypot(*left), hypot(*right)
    if not a or not b:
        return None
    return max(0.0, min(1.0, sum((x / a) * (y / b) for x, y in zip(left, right))))


def coverage(source, target, *, levels=False):
    available = {_key(s.name): s for s in source.skills}
    total = sum(s.importance for s in target.skills)
    if not total:
        return 0.0
    score = 0.0
    for requirement in target.skills:
        skill = available.get(_key(requirement.name))
        if skill is None:
            continue
        factor = 1.0
        if levels and requirement.level is not None:
            factor = (
                0.0
                if skill.level is None
                else min(1.0, skill.level / requirement.level)
            )
        score += requirement.importance * factor
    return score / total


def _preference(vector, examples):
    if not examples:
        return 0.0
    if not vector:
        return 0.0
    for example in examples:
        if len(example) != len(vector):
            raise ValueError("Incompatible history embeddings")
        cosine(vector, example)
    centroid = tuple(
        sum(row[i] for row in examples) / len(examples) for i in range(len(vector))
    )
    return cosine(vector, centroid) or 0.0


def score_pair(
    expert, project, *, expert_history=_EMPTY_HISTORY, project_history=_EMPTY_HISTORY
):
    """Return [0,1] harmonic compatibility; missing optional signals are omitted."""
    shared = []
    similarity = cosine(expert.embedding, project.embedding)
    if similarity is not None:
        shared.append((0.2, similarity))
    if expert.participation is not None and project.participation is not None:
        shared.append((0.1, float(expert.participation == project.participation)))
    if expert.hours is not None and project.hours is not None:
        shared.append(
            (0.1, min(1.0, expert.hours / project.hours) if project.hours else 1.0)
        )

    def direction(skills, vector, history):
        components = [(0.6, skills), *shared]
        base = sum(w * v for w, v in components) / sum(w for w, _ in components)
        adjustment = 0.1 * (
            _preference(vector, history.liked) - _preference(vector, history.skipped)
        )
        return max(0.0, min(1.0, base + adjustment))

    fit = direction(
        coverage(expert, project, levels=True), expert.embedding, project_history
    )
    interest = direction(coverage(project, expert), project.embedding, expert_history)
    return 2 * fit * interest / (fit + interest) if fit + interest else 0.0


def rank(subject, candidates, *, subject_type="expert", history=_EMPTY_HISTORY):
    """Rank an ID -> Profile mapping; ties use ascending ID, independent of input order."""
    if subject_type not in {"expert", "project"}:
        raise ValueError("Invalid subject type")
    ranking = []
    for identifier, candidate in candidates.items():
        score = (
            score_pair(subject, candidate, expert_history=history)
            if subject_type == "expert"
            else score_pair(candidate, subject, project_history=history)
        )
        ranking.append({"id": identifier, "score": score})
    return {
        "ranking": sorted(ranking, key=lambda row: (-row["score"], row["id"])),
        "model_version": MODEL_VERSION,
    }
