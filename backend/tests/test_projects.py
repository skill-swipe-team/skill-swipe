import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_current_user
from backend.auth.jwt import issue_token
from backend.database import get_connection
from backend.main import app
from backend.repositories import projects

URL = "/api/v1/projects"
BODY = {"title": "Project", "description": "Python", "status": "active"}
SAMPLES = Path(__file__).resolve().parents[2] / "data/samples/projects"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "project-test-" * 4)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: AsyncMock())
    client = TestClient(app)
    yield client
    client.close()


@pytest.mark.parametrize(
    "method,path", [("post", ""), ("get", "/me"), ("get", "/1"), ("put", "/1")]
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_requires_auth(api, method, path, headers):
    assert (
        api.request(method, URL + path, headers=headers, json=BODY).status_code == 401
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("title", "  "),
        ("title", "x" * 121),
        ("description", "  "),
        ("description", "x" * 10001),
        ("status", "paused"),
        ("status", "unknown"),
        ("owner_id", 12),
        ("id", 1),
        ("skills", []),
        ("skill_ids", []),
        ("weight", 0.5),
        ("created_at", "now"),
    ],
)
def test_invalid_create(api, monkeypatch, field, value):
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"id": 1, "active_mode": "owner"},
    )
    assert api.post(URL, json={**BODY, field: value}).status_code == 422


def test_required_fields_and_pagination(api, monkeypatch):
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"id": 1, "active_mode": "owner"},
    )
    assert api.post(URL, json={"title": "Test"}).status_code == 422
    for field in BODY:
        assert (
            api.put(
                URL + "/1", json={k: v for k, v in BODY.items() if k != field}
            ).status_code
            == 422
        )
    for params in ({"limit": 101}, {"limit": 0}, {"offset": -1}):
        assert api.get(URL + "/me", params=params).status_code == 422


def test_swagger(api):
    assert api.get("/docs").status_code == 200
    paths = api.get("/openapi.json").json()["paths"]
    for path, methods in [
        (URL, {"post"}),
        (URL + "/me", {"get"}),
        (URL + "/{project_id}", {"get", "put"}),
    ]:
        assert set(paths[path]) == methods
        assert all(paths[path][method]["security"] for method in methods)


@pytest.fixture
def pg(monkeypatch):
    if os.getenv("SSK39_TEST_POSTGRES") != "1":
        pytest.skip("Set SSK39_TEST_POSTGRES=1 for migrated PostgreSQL")
    monkeypatch.setenv("JWT_SECRET_KEY", "project-test-" * 4)
    with TestClient(app) as client:
        pool = app.state.db_pool
        call = client.portal.call
        users = []
        try:
            for _ in range(2):
                users.append(
                    call(
                        pool.fetchval,
                        """INSERT INTO users (telegram_id,consent_at,active_mode)
                    VALUES ($1,now(),'owner') RETURNING id""",
                        -1 - secrets.randbits(60),
                    )
                )
            headers = [
                {"Authorization": "Bearer " + issue_token(uid)[0]} for uid in users
            ]
            yield client, headers, users
        finally:
            call(pool.execute, "DELETE FROM users WHERE id=ANY($1::bigint[])", users)
            assert not call(
                pool.fetchval,
                "SELECT EXISTS(SELECT FROM projects WHERE owner_id=ANY($1::bigint[]))",
                users,
            )


def test_lifecycle(pg, monkeypatch):
    client, (owner, other), (uid, _) = pg

    def create(body, auth=owner):
        response = client.post(URL, headers=auth, json=body)
        assert response.status_code == 201, response.text
        return response.json()

    def mine(**params):
        return client.get(URL + "/me", headers=owner, params=params).json()["projects"]

    assert mine() == []
    project = create(
        {"title": "  Project  ", "description": " Питон, Python, UnknownTechnology39 "}
    )
    assert project["status"] == "active" and project["title"] == "Project"
    assert project["description"] == "Питон, Python, UnknownTechnology39"
    assert project["owner_id"] == uid
    skills = project["skills"]
    assert [(s["name"], s["weight"]) for s in skills] == [("Python", None)]
    stored = client.portal.call(
        app.state.db_pool.fetch,
        """SELECT ps.skill_id,s.name,ps.weight FROM project_skills ps
           JOIN skills s ON s.id=ps.skill_id WHERE project_id=$1""",
        project["id"],
    )
    assert [tuple(row) for row in stored] == [(skills[0]["id"], "Python", None)]
    path = f"{URL}/{project['id']}"
    assert client.get(path, headers=other).json() == project
    assert (
        client.put(path, headers=other, json=BODY).json()["detail"]
        == "PROJECT_ACCESS_DENIED"
    )
    assert client.get(URL + "/9223372036854775807", headers=owner).status_code == 404
    assert (
        client.put(URL + "/9223372036854775807", headers=owner, json=BODY).status_code
        == 404
    )
    with monkeypatch.context() as patch:
        extract = AsyncMock(side_effect=AssertionError("unexpected extraction"))
        patch.setattr(projects, "extract_skill_ids", extract)
        for status in ("draft", "paused", "closed"):
            body = {
                **BODY,
                "title": "Updated",
                "description": project["description"],
                "status": status,
            }
            updated = client.put(path, headers=owner, json=body).json()
            assert (
                updated["skills"] == skills
                and updated["status"] == status
                and updated["title"] == "Updated"
            )
            assert client.get(path, headers=other).status_code == 404
        extract.assert_not_awaited()
    empty = create({**BODY, "description": "No matching technology here"})
    assert empty["skills"] == []
    create(BODY, other)
    assert [p["id"] for p in mine()] == [empty["id"], project["id"]]
    assert mine(limit=1, offset=1) == [updated]
    sample = next(SAMPLES.glob("project_001*.txt")).read_text(encoding="utf-8-sig")
    result = client.put(
        path, headers=owner, json={**BODY, "description": sample}
    ).json()
    assert "Docker" in [s["name"] for s in result["skills"]]
    assert (
        client.put(
            path,
            headers=owner,
            json={**BODY, "description": "unknown39", "status": "closed"},
        ).json()["skills"]
        == []
    )
    client.portal.call(
        app.state.db_pool.execute,
        "UPDATE users SET active_mode='expert' WHERE id=$1",
        uid,
    )
    assert client.get(path, headers=owner).status_code == 200 and len(mine()) == 2
    for method, endpoint in [("post", URL), ("put", path)]:
        response = client.request(method, endpoint, headers=owner, json=BODY)
        assert (
            response.status_code == 403
            and response.json()["detail"] == "OWNER_MODE_REQUIRED"
        )


def test_atomic_writes(pg, monkeypatch):
    client, (owner, _), _ = pg
    original = client.post(URL, headers=owner, json=BODY).json()
    path = f"{URL}/{original['id']}"
    monkeypatch.setattr(projects, "extract_skill_ids", AsyncMock(return_value=[-1]))
    for method, endpoint in [("post", URL), ("put", path)]:
        response = client.request(
            method, endpoint, headers=owner, json={**BODY, "description": "Docker"}
        )
        assert (
            response.status_code == 409
            and response.json()["detail"] == "SKILL_DICTIONARY_CHANGED"
        )
    assert client.get(URL + "/me", headers=owner).json()["projects"] == [original]


def test_parallel_updates(pg):
    client, (owner, _), _ = pg
    project = client.post(URL, headers=owner, json=BODY).json()
    path = f"{URL}/{project['id']}"

    def update(description):
        response = client.put(
            path, headers=owner, json={**BODY, "description": description}
        )
        assert response.status_code == 200
        assert [s["name"] for s in response.json()["skills"]] == [description]

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(update, ["Docker", "Python"]))
    result = client.get(path, headers=owner).json()
    assert [s["name"] for s in result["skills"]] == [result["description"]]
