"""Shared PostgreSQL inputs for the internal rank API and the authenticated feed."""

from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
from itertools import chain

from starlette.concurrency import run_in_threadpool

from backend.ml import ranking
from backend.ml.embeddings import LocalEncoder
from backend.ml.rank_api import Batch, Descriptions, score_batch
from backend.ml.ranking import History, Profile


async def profiles(connection, kind, ids):
    query = (
        """
        SELECT us.user_id AS id,s.name FROM user_skills us
        JOIN skills s ON s.id=us.skill_id WHERE us.user_id=ANY($1::bigint[])
        ORDER BY us.user_id,s.id
    """
        if kind == "expert"
        else """
        SELECT ps.project_id AS id,s.name,ps.weight FROM project_skills ps
        JOIN skills s ON s.id=ps.skill_id WHERE ps.project_id=ANY($1::bigint[])
        ORDER BY ps.project_id,s.id
    """
    )
    skills = defaultdict(list)
    for row in await connection.fetch(query, ids):
        skills[row["id"]].append(dict(row))
    return {i: Profile.from_skills(skills[i]) for i in ids}


def skill_history(candidates, previous):
    """Only candidate vectors are set, so this affects preferences, not base similarity."""
    names = sorted(
        {
            s.name
            for p in chain(candidates.values(), (p for _, p in previous))
            for s in p.skills
        }
    )

    def vector(profile):
        present = {s.name for s in profile.skills}
        return tuple(float(name in present) for name in names)

    def centroid(direction):
        vectors = [vector(p) for d, p in previous if d == direction]
        return (
            (tuple(sum(col) / len(vectors) for col in zip(*vectors, strict=True)),)
            if vectors
            else ()
        )

    return {i: replace(p, embedding=vector(p)) for i, p in candidates.items()}, History(
        centroid("right"), centroid("left")
    )


def skill_text(profile):
    """Only dictionary skills from the current profile, never resume contents."""
    return ", ".join(skill.name for skill in profile.skills)


async def load_batch(connection, kind, subject_id, rows, project):
    target = (await profiles(connection, kind, [subject_id]))[subject_id]
    other = "project" if kind == "expert" else "expert"
    cards = await profiles(connection, other, [r["id"] for r in rows])
    candidates = {r["id"]: cards[r["id"]] for r in rows if not r["direction"]}
    past = [r for r in rows if r["direction"]]
    history = History()
    if past:
        candidates, history = skill_history(
            candidates, [(r["direction"], cards[r["id"]]) for r in past]
        )
    if kind == "expert":
        subject_text = skill_text(target)
        descriptions = {r["id"]: r["description"] for r in rows}
    else:
        subject_text = project["description"]
        descriptions = {i: skill_text(profile) for i, profile in cards.items()}

    def history_text(direction):
        return tuple(descriptions[r["id"]] for r in past if r["direction"] == direction)

    texts = Descriptions(
        subject=subject_text,
        candidates={i: descriptions[i] for i in candidates},
        liked=history_text("right"),
        skipped=history_text("left"),
    )
    if not (texts.subject or texts.liked or texts.skipped) or not any(
        texts.candidates.values()
    ):
        texts = None
    return Batch(target, candidates, history, texts)


async def cached_scores(connection, kind, subject_id, rows, directory, project):
    batch = await load_batch(connection, kind, subject_id, rows, project)
    side = "expert" if kind == "expert" else "owner"
    version = ranking.MODEL_VERSION
    if directory and batch.descriptions:
        version += "/" + LocalEncoder.version
    # Fingerprint the complete eligible snapshot, including decisions and project edits.
    key = sha256(
        repr((project, batch, [tuple(r.values()) for r in rows])).encode()
    ).hexdigest()
    cached = await connection.fetch(
        """
        SELECT expert_id,project_id,score FROM recommendation_scores
        WHERE actor_side=$1 AND model_version=$2 AND input_hash=$3
          AND (($1='expert' AND expert_id=$4) OR ($1='owner' AND project_id=$4))
    """,
        side,
        version,
        key,
        subject_id,
    )
    scores = {
        r["project_id" if kind == "expert" else "expert_id"]: r["score"] for r in cached
    }
    if scores.keys() == batch.candidates.keys():
        return scores, version
    result = await run_in_threadpool(score_batch, batch, kind, directory)
    scores = {item.id: item.score for item in result.ranking}
    if scores.keys() != batch.candidates.keys():
        raise ValueError("Incomplete ranking")
    await connection.executemany(
        """
        INSERT INTO recommendation_scores(expert_id,project_id,actor_side,score,model_version,input_hash)
        VALUES ($1,$2,$3,$4,$5,$6)
        ON CONFLICT (expert_id,project_id,actor_side) DO UPDATE SET
            score=excluded.score,model_version=excluded.model_version,
            input_hash=excluded.input_hash,computed_at=now()
    """,
        [
            (
                subject_id if kind == "expert" else i,
                i if kind == "expert" else subject_id,
                side,
                scores[i],
                result.model_version,
                key,
            )
            for i in sorted(scores)
        ],
    )
    return scores, result.model_version
