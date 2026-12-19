"""Evaluate the production overlap ordering and ML-2 on the same eligible cards."""

import argparse
import json
from pathlib import Path
from statistics import mean

from backend.ml.rank_api import Batch, Descriptions, score_batch
from backend.ml.ranking import MODEL_VERSION, Profile, Skill
from backend.ml.ranking_evaluation import ndcg

DATA = Path(__file__).resolve().parents[2] / "data/ml/ranking_cases.json"


def profile(row, rich):
    return Profile(
        tuple(
            Skill(name, 1 if not rich or name in row["core"] else 0.3)
            for name in row["core"] + row["extra"]
        ),
        hours=row["hours"] if rich else None,
    )


def overlap_key(expert, project, kind, availability=False):
    """Match ORDER BY in repositories/feed.py before pagination."""
    required = set(project["core"] + project["extra"])
    matched = len(required.intersection(expert["core"] + expert["extra"]))
    score = matched / len(required) if required else 0
    if availability and project["hours"]:
        score *= min(1, expert["hours"] / project["hours"])
    tie = (
        (-project["created_at"], -project["id"])
        if kind == "expert"
        else (expert["id"],)
    )
    return (-score, -matched, *tie)


def evaluate_query(kind, subject, cards, directory):
    ids = set(cards)
    grades = subject["grades"]
    if (
        ids != set(range(1, len(grades) + 1))
        or len(ids) <= 10
        or not any(grades)
        or any(x not in range(4) for x in grades)
    ):
        raise ValueError("Expected complete grades 0..3 for more than ten candidates")

    def metric(order):
        if len(order) != len(ids) or set(order) != ids:
            raise ValueError("Incomplete or duplicated ranking")
        return ndcg([grades[i - 1] for i in order])

    def rules(availability):
        def key(i):
            pair = (subject, cards[i]) if kind == "expert" else (cards[i], subject)
            return overlap_key(*pair, kind, availability)

        return metric(sorted(ids, key=key))

    scores = {"skills-overlap-v1": rules(False), "overlap_hours": rules(True)}

    def profiles(rich):
        return Batch(
            profile(subject, rich),
            {i: profile(card, rich) for i, card in cards.items()},
        )

    batch = profiles(True)
    for name, inputs in (("ml2_skills", profiles(False)), ("ml2_rich", batch)):
        result = score_batch(inputs, kind, None)
        scores[name] = metric([m.id for m in result.ranking])
    if directory:
        for history in (False, True):
            descriptions = Descriptions(
                subject["description"],
                {i: r["description"] for i, r in cards.items()},
                tuple(subject.get("liked", ())) if history else (),
                tuple(subject.get("skipped", ())) if history else (),
            )
            result = score_batch(
                Batch(batch.subject, batch.candidates, descriptions=descriptions),
                kind,
                directory,
            )
            if result.model_version == MODEL_VERSION:
                raise RuntimeError(
                    "Embedding fallback detected. Check ML2 dependencies and snapshot."
                )
            scores["ml2_history" if history else "ml2_text"] = metric(
                [m.id for m in result.ranking]
            )
    return scores, result.model_version


def evaluate(data, directory=None):
    report = {"dataset": data["version"], "metric": "NDCG@10", "directions": {}}
    for kind, other in (("expert", "project"), ("project", "expert")):
        cards = {c["id"]: c for c in data[other]}
        if len(cards) != len(data[other]):
            raise ValueError("Duplicate candidate ID")
        rows = []
        for subject in data[kind]:
            scores, version = evaluate_query(kind, subject, cards, directory)
            rows.append(scores)
        averages = {key: mean(row[key] for row in rows) for key in rows[0]}
        target = "ml2_history" if directory else "ml2_rich"
        delta = averages[target] - averages["skills-overlap-v1"]
        report["model_version"] = version
        report["directions"][kind] = {
            "queries": len(rows),
            "candidates": len(cards),
            "means": {key: round(value, 6) for key, value in averages.items()},
            "comparison": target,
            "delta": round(delta, 6),
            "improved": delta > 0,
            "regressions": [
                s["id"]
                for s, row in zip(data[kind], rows, strict=True)
                if row[target] < row["skills-overlap-v1"]
            ],
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model-dir", type=Path, help="Local SSK-33 snapshot. Fail on fallback."
    )
    args = parser.parse_args()
    print(
        json.dumps(
            evaluate(json.loads(DATA.read_text(encoding="utf-8")), args.model_dir),
            indent=2,
        )
    )
