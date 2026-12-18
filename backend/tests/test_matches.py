from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from backend.auth.dependencies import get_current_user
from backend.database import get_connection
from backend.main import app

URL = "/api/v1/matches"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "matches-test-" * 4)
    db = MagicMock()
    db.fetch = AsyncMock()
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: db)
    client = TestClient(app)
    yield client, db
    client.close()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_authentication(api, headers):
    client, _ = api
    assert client.get(URL, headers=headers).status_code == 401


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"role": "other"}]
)
def test_validation(api, monkeypatch, params):
    client, _ = api
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"id": 7})
    assert client.get(URL, params=params).status_code == 422


def test_single_snapshot_and_batched_skills(api, monkeypatch):
    client, db = api
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"id": 7})
    rows = [
        {
            "id": i,
            "project_id": i,
            "expert_id": 7,
            "title": "Test",
            "description": "Test",
            "project_status": "active",
            "status": "active",
            "created_at": "2026-12-18T18:00:00Z",
            "role": "expert",
        }
        for i in [3, 2, 1]
    ]
    db.fetch.side_effect = [rows, [], []]
    page = client.get(URL, params={"limit": 2}).json()
    assert [i["id"] for i in page["items"]] == [3, 2] and page["has_more"]
    assert db.fetch.await_count == 3
    db.transaction.assert_called_once_with(isolation="repeatable_read", readonly=True)
    assert set(db.fetch.await_args_list[1].args[1]) == {3, 2}
    assert db.fetch.await_args_list[2].args[1] == [7]
    assert client.get("/openapi.json").json()["paths"][URL]["get"]["security"]
    assert client.get("/docs").status_code == 200


def test_history_privacy_and_paging(swipe_db):
    user, project, swipe, request, sql = swipe_db
    owner, expert, other = user("owner"), user("expert"), user("expert")
    outsider = user(None)

    def page(uid, **params):
        response = request(uid, "GET", "matches", params=params)
        assert response.status_code == 200
        return response.json()

    empty = {"items": [], "limit": 20, "offset": 0, "has_more": False}
    first, second = project(owner), project(owner)
    assert page(owner) == empty
    assert swipe(expert, first).status_code == 201
    assert page(expert) == empty
    assert swipe(other, first, "left").status_code == 201
    assert swipe(owner, first, expert_id=other).json()["matched"] is False
    assert page(other) == empty
    m1 = swipe(owner, first, expert_id=expert).json()["match_id"]
    swipe(expert, second)
    m2 = swipe(owner, second, expert_id=expert).json()["match_id"]
    sql("UPDATE users SET active_mode='owner' WHERE id=$1", expert)
    own_project = project(expert)
    swipe(other, own_project)
    m3 = swipe(expert, own_project, expert_id=other).json()["match_id"]
    sql("UPDATE users SET active_mode=NULL WHERE id=$1", expert)
    sql(
        "UPDATE matches SET created_at='2026-01-02' WHERE id=ANY($1::bigint[])",
        [m1, m2],
    )
    sql("UPDATE matches SET created_at='2026-01-01' WHERE id=$1", m3)
    history = page(expert, role="all", limit=100)["items"]
    assert [(i["id"], i["role"]) for i in history] == [
        (m2, "expert"),
        (m1, "expert"),
        (m3, "owner"),
    ]
    assert page(expert, role="expert")["items"] == history[:2]
    assert page(expert, role="owner")["items"] == history[2:]
    assert page(owner, role="owner")["items"] == [
        dict(i, role="owner") for i in history[:2]
    ]
    assert page(expert, limit=1, offset=1) == {
        "items": history[1:2],
        "has_more": True,
        "limit": 1,
        "offset": 1,
    }
    assert not page(expert, limit=1, offset=2)["has_more"]
    assert page(expert, offset=10) == dict(empty, offset=10)
    for role in ["all", "owner", "expert"]:
        assert page(outsider, role=role, user_id=expert) == empty
    assert request(user("expert", consent=False), "GET", "matches").status_code == 403


def test_live_cards_and_cascade(swipe_db):
    user, project, swipe, request, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)
    swipe(expert, pid)
    mid = swipe(owner, pid, expert_id=expert).json()["match_id"]

    def items(uid):
        return request(uid, "GET", "matches").json()["items"]

    def counts():
        return (
            sql("SELECT count(*) FROM swipes WHERE project_id=$1", pid),
            sql("SELECT count(*) FROM matches WHERE project_id=$1", pid),
        )

    assert counts() == (2, 1)
    for status in ("paused", "closed", "draft"):
        sql("UPDATE projects SET status=$2 WHERE id=$1", pid, status)
        (item,) = items(expert)
        assert item["id"] == mid and item["status"] == sql(
            "SELECT status FROM matches WHERE id=$1", mid
        )
        assert TypeAdapter(datetime).validate_python(item["created_at"]) == sql(
            "SELECT created_at FROM matches WHERE id=$1", mid
        )
        assert set(item) == {"id", "status", "role", "created_at", "project", "expert"}
        assert (
            set(item["expert"]) == {"id", "skills"} and item["expert"]["id"] == expert
        )
        python = sql("SELECT id FROM skills WHERE name='Python'")
        assert item["project"] == {
            "id": pid,
            "title": "Test",
            "description": "Python",
            "status": status,
            "skills": [{"id": python, "name": "Python"}],
        }
        assert items(owner) == [dict(item, role="owner")]
    sql("DELETE FROM user_skills WHERE user_id=$1", expert)
    sql("DELETE FROM project_skills WHERE project_id=$1", pid)
    assert (
        items(owner)[0]["expert"]["skills"]
        == items(owner)[0]["project"]["skills"]
        == []
    )
    for name in ("Python", "Docker"):
        sql(
            "INSERT INTO user_skills(user_id,skill_id) SELECT $1,id FROM skills WHERE name=$2",
            expert,
            name,
        )
        sql(
            "INSERT INTO project_skills(project_id,skill_id) SELECT $1,id FROM skills WHERE name=$2",
            pid,
            name,
        )
    (item,) = items(owner)
    assert [s["name"] for s in item["expert"]["skills"]] == ["Docker", "Python"]
    assert item["project"]["skills"] == item["expert"]["skills"]
    assert counts() == (2, 1)
    pid2 = project(owner)
    swipe(expert, pid2)
    swipe(owner, pid2, expert_id=expert)
    sql("DELETE FROM projects WHERE id=$1", pid)
    assert [i["project"]["id"] for i in items(expert)] == [pid2]
    sql("DELETE FROM users WHERE id=$1", expert)
    assert items(owner) == []
