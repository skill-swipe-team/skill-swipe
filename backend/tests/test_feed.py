import json
import os
import secrets
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_current_user
from backend.auth.jwt import issue_token
from backend.database import get_connection
from backend.main import app

URL = "/api/v1/feed"
SAMPLES = Path(__file__).resolve().parents[2] / "data/samples"


@pytest.mark.parametrize("direction", ["left", "right"])
def test_swiped_pairs_filtered_before_paging(swipe_db, direction, monkeypatch):
    monkeypatch.setenv("ML2_FEED_ENABLED", "0")
    user, project, swipe, request, _ = swipe_db
    owner, expert, other = user("owner"), user("expert"), user("expert")
    first, second = project(owner), project(owner)
    assert swipe(expert, second, direction).status_code == 201
    page = request(expert, "GET", "feed", params={"limit": 1}).json()
    assert [i["project"]["id"] for i in page["items"]] == [first]
    assert not page["has_more"]
    assert request(other, "GET", "feed").json()["items"][0]["project"]["id"] == second

    def experts(pid):
        return [
            i["expert"]["id"]
            for i in request(owner, "GET", "feed", params={"project_id": pid}).json()[
                "items"
            ]
        ]

    assert expert in experts(second)
    assert swipe(owner, second, direction, expert_id=expert).status_code == 201
    assert experts(second) == [other]
    assert expert in experts(first)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "feed-test-" * 5)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: AsyncMock())
    client = TestClient(app)
    yield client
    client.close()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_authentication(api, headers):
    assert api.get(URL, headers=headers).status_code == 401


@pytest.mark.parametrize(
    "mode,params,status,detail",
    [
        (None, {"active_mode": "expert", "user_id": 42}, 403, "FEED_MODE_REQUIRED"),
        ("owner", {"mode": "expert"}, 422, "PROJECT_ID_REQUIRED"),
        (
            "expert",
            {"project_id": 1, "active_mode": "owner"},
            422,
            "PROJECT_ID_NOT_ALLOWED",
        ),
    ],
)
def test_mode_errors(api, monkeypatch, mode, params, status, detail):
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"id": 7, "active_mode": mode},
    )
    response = api.get(URL, params=params)
    assert response.status_code == status and response.json()["detail"] == detail


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"project_id": 0},
        {"project_id": 2**63},
        {"project_id": "abc"},
    ],
)
def test_invalid_params(api, monkeypatch, params):
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"id": 7, "active_mode": "owner"},
    )
    assert api.get(URL, params=params).status_code == 422


def test_openapi(api):
    assert api.get("/docs").status_code == 200
    assert api.get("/openapi.json").json()["paths"][URL]["get"]["security"]


@pytest.fixture
def feed_db(monkeypatch):
    monkeypatch.setenv("ML2_FEED_ENABLED", "0")
    if os.getenv("SSK42_TEST_POSTGRES") != "1":
        pytest.skip("Set SSK42_TEST_POSTGRES=1 on a dedicated migrated test database")
    monkeypatch.setenv("JWT_SECRET_KEY", "feed-test-" * 5)
    with TestClient(app) as client:
        pool = app.state.db_pool
        call = client.portal.call
        users = []

        def user(mode, skills=(), consent=True):
            uid = call(
                pool.fetchval,
                """INSERT INTO users (telegram_id, active_mode, consent_at)
                VALUES ($1,$2,CASE WHEN $3 THEN now() END) RETURNING id""",
                -1 - secrets.randbits(60),
                mode,
                consent,
            )
            users.append(uid)
            call(
                pool.execute,
                """INSERT INTO user_skills(user_id,skill_id)
                SELECT $1,id FROM skills WHERE name=ANY($2::text[])""",
                uid,
                list(skills),
            )
            return uid

        def project(owner, skills=(), status="active"):
            pid = call(
                pool.fetchval,
                """INSERT INTO projects(owner_id,title,description,status,created_at)
                VALUES ($1,'Test project','Description',$2,'2026-01-01') RETURNING id""",
                owner,
                status,
            )
            call(
                pool.execute,
                """INSERT INTO project_skills(project_id,skill_id,weight)
                SELECT $1,id,0.1 FROM skills WHERE name=ANY($2::text[])""",
                pid,
                list(skills),
            )
            return pid

        def get(uid, **params):
            return client.get(
                URL,
                headers={"Authorization": "Bearer " + issue_token(uid)[0]},
                params=params,
            )

        try:
            yield user, project, get
        finally:
            call(pool.execute, "DELETE FROM users WHERE id=ANY($1::bigint[])", users)


def test_postgres_feed(feed_db):
    user, project, get = feed_db
    needed = ["Python", "Docker", "FastAPI", "PostgreSQL"]
    owner = user("owner", needed)
    best = user("expert", needed[:3] + ["Git"])
    partial = user("expert", ["Docker"])
    zero = user("expert", ["Git"])
    empty = user("expert")
    hidden = user("expert", needed, consent=False)
    user(None, needed)
    four = project(owner, needed)
    two = project(owner, needed[:2])
    tie = project(owner, needed[:2])
    cold = project(owner)
    project(hidden, needed)
    own = project(best, needed)
    for status in ("draft", "paused", "closed"):
        inactive = project(owner, needed, status)
        response = get(owner, project_id=inactive)
        assert (
            response.status_code == 409
            and response.json()["detail"] == "PROJECT_NOT_ACTIVE"
        )
    for pid in (own, 2**63 - 1):
        response = get(owner, project_id=pid)
        assert (
            response.status_code == 404
            and response.json()["detail"] == "PROJECT_NOT_FOUND"
        )

    page = get(best).json()
    assert page["mode"] == "expert" and page["project_id"] is None
    assert page["ranking_version"] == "skills-overlap-v1"
    assert (page["limit"], page["offset"], page["has_more"]) == (20, 0, False)
    cards = page["items"]
    assert [(i["project"]["id"], i["score"]) for i in cards] == [
        (tie, 1),
        (two, 1),
        (four, 0.75),
        (cold, 0),
    ]
    assert cards[-1]["required_count"] == 0 and cards[-1]["matching_skills"] == []
    assert set(cards[0]["project"]) == {"id", "title", "description", "skills"}
    assert get(best, limit=1).json()["has_more"]
    assert get(best, limit=1, offset=1).json()["items"] == cards[1:2]
    assert not get(best, limit=1, offset=3).json()["has_more"]
    assert all(i["score"] == 0 for i in get(empty).json()["items"])

    page = get(owner, project_id=four, limit=100).json()
    assert page["project_id"] == four and page["mode"] == "owner"
    assert [
        (i["expert"]["id"], i["matched_count"], i["score"]) for i in page["items"]
    ] == [(best, 3, 0.75), (partial, 1, 0.25), (zero, 0, 0)]
    top = page["items"][0]
    assert top["required_count"] == 4 and set(top["expert"]) == {"id", "skills"}
    assert {s["name"] for s in top["expert"]["skills"]} == set(needed[:3] + ["Git"])
    assert top["matching_skills"] == cards[2]["matching_skills"]
    assert {s["name"] for s in top["matching_skills"]} == set(needed[:3])
    cold_items = get(owner, project_id=cold).json()["items"]
    assert [i["expert"]["id"] for i in cold_items] == [best, partial, zero]
    assert all(
        i["score"] == i["required_count"] == i["matched_count"] == 0 for i in cold_items
    )
    outside = get(owner, project_id=four, offset=999).json()
    assert outside["items"] == [] and not outside["has_more"]


def test_sample_skills(feed_db):
    user, project, get = feed_db

    def names(group, key):
        sample = next((SAMPLES / group).glob("*001*.expected.json"))
        return {
            s["name"] for s in json.loads(sample.read_text(encoding="utf-8-sig"))[key]
        }

    required = names("projects", "project_skills_expected")
    known = names("resumes", "skills_expected")
    expert = user("expert", known)
    owner = user("owner")
    pid = project(owner, required)
    item = get(owner, project_id=pid).json()["items"][0]
    assert item["expert"]["id"] == expert
    assert {s["name"] for s in item["matching_skills"]} == required & known
    assert item["required_count"] == len(required)
    assert item["score"] == pytest.approx(
        len(required & known) / len(required), abs=1e-6
    )
