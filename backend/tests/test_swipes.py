from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import AsyncMock

import asyncpg
import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_current_user
from backend.database import get_connection
from backend.main import app


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "swipe-test-fixture-" * 3)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: AsyncMock())
    client = TestClient(app)
    yield client
    client.close()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_authentication(api, headers):
    assert (
        api.post(
            "/api/v1/swipes",
            headers=headers,
            json={"project_id": 1, "direction": "left"},
        ).status_code
        == 401
    )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"project_id": 0},
        {"expert_id": -2},
        {"project_id": 2**63},
        {"direction": "down"},
        {"actor_side": "owner"},
    ],
)
def test_validation(api, monkeypatch, body):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"id": 7})
    payload = {"project_id": 1, "direction": "right", **body} if body else {}
    assert api.post("/api/v1/swipes", json=payload).status_code == 422
    assert api.get("/openapi.json").json()["paths"]["/api/v1/swipes"]["post"][
        "security"
    ]


@pytest.mark.parametrize(
    "owner_first,expert_vote,owner_vote",
    [
        (False, "right", "right"),
        (True, "right", "right"),
        (True, "left", "right"),
        (False, "right", "left"),
        (False, "left", "left"),
    ],
)
def test_decisions(swipe_db, owner_first, expert_vote, owner_vote):
    user, project, swipe, _, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)
    votes = [
        lambda: swipe(expert, pid, expert_vote),
        lambda: swipe(owner, pid, owner_vote, expert_id=expert),
    ]
    if owner_first:
        votes.reverse()
    first, second = [v() for v in votes]
    assert first.status_code == second.status_code == 201
    assert first.json()["match_id"] is None
    matched = expert_vote == owner_vote == "right"
    assert second.json()["matched"] is matched
    repeat = votes[0]()
    assert repeat.status_code == 200
    assert repeat.json()["swipe_id"] == first.json()["swipe_id"]
    assert repeat.json()["match_id"] == second.json()["match_id"]
    assert sql("SELECT count(*) FROM matches WHERE project_id=$1", pid) == int(matched)
    assert sql("SELECT count(*) FROM swipes WHERE project_id=$1", pid) == 2
    assert (
        swipe(expert, pid, "left" if expert_vote == "right" else "right").json()[
            "detail"
        ]
        == "SWIPE_ALREADY_EXISTS"
    )


def test_mode_switch_never_enables_self_match(swipe_db):
    user, project, swipe, request, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)
    assert (
        swipe(owner, pid, expert_id=owner).json()["detail"] == "SELF_MATCH_NOT_ALLOWED"
    )
    assert swipe(owner, pid, expert_id=expert).status_code == 201
    sql("UPDATE users SET active_mode='expert' WHERE id=$1", owner)
    cards = request(owner, "GET", "feed").json()["items"]
    assert all(c["project"]["id"] != pid for c in cards)
    response = swipe(owner, pid)
    assert (
        response.status_code == 403
        and response.json()["detail"] == "SELF_MATCH_NOT_ALLOWED"
    )
    assert swipe(owner, pid, expert_id=expert).json()["detail"] == "SWIPE_ACCESS_DENIED"
    assert sql("SELECT count(*) FROM swipes WHERE project_id=$1", pid) == 1
    assert sql("SELECT count(*) FROM matches WHERE project_id=$1", pid) == 0
    assert swipe(expert, pid).json()["matched"]
    assert not sql(
        "SELECT EXISTS(SELECT FROM matches m JOIN projects p ON p.id=m.project_id WHERE m.expert_id=p.owner_id)"
    )
    assert sql("SELECT owner_id FROM projects WHERE id=$1", pid) == owner


def test_access(swipe_db):
    user, project, swipe, _, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)

    def denied(response, status, detail):
        assert (response.status_code, response.json()["detail"]) == (status, detail)

    denied(swipe(user(None), pid), 403, "SWIPE_MODE_REQUIRED")
    denied(swipe(owner, pid), 422, "EXPERT_ID_REQUIRED")
    denied(swipe(user("owner"), pid, expert_id=expert), 403, "SWIPE_ACCESS_DENIED")
    denied(swipe(expert, 2**63 - 1), 404, "PROJECT_NOT_FOUND")
    for target in [
        user("expert", False),
        user("owner"),
        user("expert", consent=False),
        2**63 - 1,
    ]:
        denied(swipe(owner, pid, expert_id=target), 404, "EXPERT_NOT_AVAILABLE")
    for status in ["draft", "closed", "paused"]:
        sql("UPDATE projects SET status=$2 WHERE id=$1", pid, status)
        denied(swipe(owner, pid, expert_id=expert), 409, "PROJECT_NOT_ACTIVE")
        denied(swipe(expert, pid), 409, "PROJECT_NOT_ACTIVE")


@pytest.mark.parametrize("identical", [True, False])
def test_concurrent_requests(swipe_db, identical):
    user, project, swipe, _, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)
    barrier = Barrier(2)

    def send(i):
        barrier.wait(timeout=10)
        return (
            swipe(expert, pid)
            if identical or i == 0
            else swipe(owner, pid, expert_id=expert)
        )

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(send, range(2)))
    assert sorted(r.status_code for r in results) == (
        [200, 201] if identical else [201, 201]
    )
    assert sql("SELECT count(*) FROM matches WHERE project_id=$1", pid) == int(
        not identical
    )
    assert sql("SELECT count(*) FROM swipes WHERE project_id=$1", pid) == (
        1 if identical else 2
    )
    assert swipe(expert, pid).json()["matched"] is (not identical)


def test_constraints_and_cascade(swipe_db):
    user, project, swipe, _, sql = swipe_db
    owner, expert = user("owner"), user("expert")
    pid = project(owner)
    swipe(owner, pid, expert_id=expert)
    swipe(expert, pid)
    insert = "INSERT INTO swipes(expert_id,project_id,actor_side,direction) VALUES ($1,$2,$3,$4)"
    for side, direction in [("invalid", "left"), ("expert", "up")]:
        with pytest.raises(asyncpg.CheckViolationError):
            sql(insert, expert, pid, side, direction)
    for statement, args in [
        (insert, (expert, pid, "expert", "left")),
        ("INSERT INTO matches(expert_id,project_id) VALUES ($1,$2)", (expert, pid)),
    ]:
        with pytest.raises(asyncpg.UniqueViolationError):
            sql(statement, *args)
        for pos in (0, 1):
            invalid = list(args)
            invalid[pos] = -1
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                sql(statement, *invalid)
    sql("DELETE FROM projects WHERE id=$1", pid)
    for table in ("swipes", "matches"):
        assert not sql(f"SELECT EXISTS(SELECT FROM {table} WHERE project_id=$1)", pid)


def test_pairs_are_independent(swipe_db):
    user, project, swipe, _, _ = swipe_db
    owner, a, b = user("owner"), user("expert"), user("expert")
    x, y = project(owner), project(owner)
    matches = set()
    for expert, pid in [(a, x), (a, y), (b, x)]:
        assert swipe(owner, pid, expert_id=expert).json()["match_id"] is None
        result = swipe(expert, pid)
        assert result.status_code == 201 and result.json()["matched"]
        matches.add(result.json()["match_id"])
    assert len(matches) == 3
