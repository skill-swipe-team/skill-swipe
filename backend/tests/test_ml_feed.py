import pytest

from backend.ml import ranking
from backend.repositories import recommendations


def test_personalized_feed(swipe_db, monkeypatch):
    user, project, swipe, request, sql = swipe_db
    monkeypatch.setenv("ML2_FEED_ENABLED", "1")
    monkeypatch.setenv("ML2_MODEL_DIR", "off")
    owner, expert, other = user("owner"), user("expert"), user("expert")
    a, b = project(owner), project(owner)
    sql("DELETE FROM user_skills WHERE user_id=$1", expert)
    sql(
        "INSERT INTO user_skills(user_id,skill_id) SELECT $1,id FROM skills WHERE name='Python'",
        expert,
    )

    def page(uid, **params):
        response = request(uid, "GET", "feed", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def stamp():
        return sql(
            "SELECT computed_at FROM recommendation_scores WHERE expert_id=$1 AND project_id=$2 AND actor_side='expert'",
            expert,
            a,
        )

    first = page(expert, limit=1)
    assert first["ranking_version"] == ranking.MODEL_VERSION
    assert first["items"][0]["project"]["id"] == a and first["has_more"]
    assert first["items"][0]["score"] == 1
    assert first["items"][0]["matched_count"] == 1
    cached = stamp()
    assert cached
    assert page(expert, offset=1)["items"][0]["project"]["id"] == b
    assert stamp() == cached
    assert page(owner, project_id=a)["ranking_version"] == ranking.MODEL_VERSION
    assert (
        sql(
            "SELECT count(*) FROM recommendation_scores WHERE expert_id=$1 AND project_id=$2",
            expert,
            a,
        )
        == 2
    )
    sql("UPDATE projects SET description='Python scripting' WHERE id=$1", a)
    page(expert)
    assert stamp() > cached
    sql(
        "INSERT INTO user_skills(user_id,skill_id) SELECT $1,id FROM skills WHERE name='Docker'",
        expert,
    )
    assert page(expert)["items"][0]["score"] == pytest.approx(2 / 3, abs=1e-6)
    monkeypatch.setattr(ranking, "MODEL_VERSION", "test-v2")
    assert page(expert)["ranking_version"] == "test-v2"
    cached = stamp()
    assert swipe(expert, b, "left").status_code == 201
    result = page(expert)
    assert [i["project"]["id"] for i in result["items"]] == [a]
    assert stamp() > cached
    assert result["items"][0]["score"] < 0.66
    assert swipe(owner, a, "right", expert_id=other).status_code == 201
    assert [i["expert"]["id"] for i in page(owner, project_id=a)["items"]] == [expert]


def test_visibility_and_fallback(swipe_db, monkeypatch):
    monkeypatch.setenv("ML2_MODEL_DIR", "off")
    user, project, swipe, request, sql = swipe_db
    owner, hidden, blocked, expert = (
        user("owner"),
        user("owner"),
        user("owner"),
        user("owner"),
    )
    allowed, seen = project(owner), project(owner)
    project(expert)
    project(hidden)
    project(blocked)
    for uid in (expert, hidden, blocked):
        sql("UPDATE users SET active_mode='expert' WHERE id=$1", uid)
    sql(
        "INSERT INTO user_blocks(blocker_id,blocked_id) VALUES ($1,$2),($3,$2)",
        expert,
        hidden,
        owner,
    )
    sql("UPDATE users SET status='blocked' WHERE id=$1", blocked)
    assert request(blocked, "GET", "feed").status_code == 403
    assert swipe(expert, seen, "right").status_code == 201

    def fail(*args):
        raise RuntimeError("model offline")

    for broken in (False, True):
        if broken:
            monkeypatch.setattr(recommendations, "score_batch", fail)
            sql("DELETE FROM recommendation_scores WHERE expert_id=$1", expert)
        for uid, params, key, expected in [
            (expert, {}, "project", allowed),
            (owner, {"project_id": allowed}, "expert", expert),
        ]:
            page = request(uid, "GET", "feed", params=params).json()
            assert [i[key]["id"] for i in page["items"]] == [expected]
            assert page["ranking_version"] == (
                "skills-overlap-v1" if broken else ranking.MODEL_VERSION
            )


def test_history_is_directional():
    p = ranking.Profile((ranking.Skill("Python"),))
    q = ranking.Profile((ranking.Skill("Docker"),))
    cards, history = recommendations.skill_history(
        {1: p, 2: q}, [("left", p), ("right", q)]
    )
    target = ranking.Profile(p.skills + q.skills)
    for mode in ("expert", "project"):
        assert (
            ranking.rank(target, cards, history=history, subject_type=mode)["ranking"][
                0
            ]["id"]
            == 2
        )


def test_semantic_cold_start_and_weights(swipe_db, monkeypatch):
    from backend.ml import rank_api
    from backend.ml.embeddings import Embeddings, LocalEncoder

    class Encoder:
        version = LocalEncoder.version
        dimension = 2

        def encode(self, texts):
            assert set(texts) <= {"Python", "Python backend", "Docker"}
            return [(1, 0) if text.startswith("Python") else (0, 1) for text in texts]

    encoder = Embeddings(Encoder())
    monkeypatch.setattr(rank_api, "configured_encoder", lambda _: encoder)
    monkeypatch.setenv("ML2_MODEL_DIR", "test")
    user, project, _, request, sql = swipe_db
    owner, expert, other = user("owner"), user("expert"), user("expert")
    pid = project(owner)
    sql("UPDATE projects SET description='Python backend' WHERE id=$1", pid)
    sql("DELETE FROM user_skills WHERE user_id IN ($1,$2)", expert, other)
    for uid, name in [(expert, "Python"), (other, "Docker")]:
        sql(
            "INSERT INTO user_skills(user_id,skill_id) SELECT $1,id FROM skills WHERE name=$2",
            uid,
            name,
        )
    sql(
        "INSERT INTO project_skills(project_id,skill_id,weight) SELECT $1,id,0.5 FROM skills WHERE name='Docker'",
        pid,
    )

    def page(uid, **params):
        data = request(uid, "GET", "feed", params=params).json()
        assert (
            data["ranking_version"]
            == ranking.MODEL_VERSION + "/" + LocalEncoder.version
        )
        return data["items"]

    first, second = page(owner, project_id=pid)
    assert first["expert"]["id"] == expert
    assert first["score"] > second["score"]
    assert page(expert)[0]["score"] == first["score"]
    sql(
        "UPDATE project_skills SET weight=0 WHERE project_id=$1 AND skill_id=(SELECT id FROM skills WHERE name='Python')",
        pid,
    )
    assert page(owner, project_id=pid)[0]["expert"]["id"] == other
    assert page(expert)[0]["score"] < first["score"]
    monkeypatch.setenv("ML2_MODEL_DIR", "off")
    data = request(expert, "GET", "feed").json()
    assert data["ranking_version"] == ranking.MODEL_VERSION
    assert data["items"][0]["score"] == 0
