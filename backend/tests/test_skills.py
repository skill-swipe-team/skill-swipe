import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_current_user
from backend.auth.jwt import issue_token
from backend.database import get_connection
from backend.main import app
from backend.repositories import skills

SEARCH = "/api/v1/skills"
ME = "/api/v1/users/me/skills"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "skills-test-fixture-" * 3)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: AsyncMock())
    client = TestClient(app)
    yield client
    client.close()


@pytest.mark.parametrize("method,path", [("get", SEARCH), ("get", ME), ("put", ME)])
@pytest.mark.parametrize("token", [None, "invalid"])
def test_requires_jwt(api, method, path, token):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    assert (
        api.request(method, path, headers=headers, json={"skill_ids": []}).status_code
        == 401
    )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"skill_ids": None},
        {"skill_ids": "1"},
        {"skill_ids": [1, 1]},
        {"skill_ids": [0]},
        {"skill_ids": [-1]},
        {"skill_ids": [True]},
        {"skill_ids": [1.5]},
        {"skill_ids": ["1"]},
        {"skill_ids": list(range(1, 102))},
        {"skill_ids": [], "user_id": 42},
    ],
)
def test_bad_selection(api, monkeypatch, body):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"id": 7})
    assert api.put(ME, json=body).status_code == 422


@pytest.fixture
def postgres_api(monkeypatch):
    if os.getenv("SSK8_TEST_POSTGRES") != "1":
        pytest.skip(
            "Set SSK8_TEST_POSTGRES=1 to test against migrated local PostgreSQL"
        )
    monkeypatch.setenv("JWT_SECRET_KEY", "skills-test-fixture-" * 3)
    with TestClient(app) as client:
        pool = app.state.db_pool
        user_ids = []
        try:
            for _ in range(2):
                user_ids.append(
                    client.portal.call(
                        pool.fetchval,
                        "INSERT INTO users(telegram_id, consent_at) VALUES ($1, now()) RETURNING id",
                        -1 - secrets.randbits(60),
                    )
                )
            headers = [
                {"Authorization": "Bearer " + issue_token(uid)[0]} for uid in user_ids
            ]
            yield client, headers, user_ids
        finally:
            client.portal.call(
                pool.execute, "DELETE FROM users WHERE id = ANY($1::bigint[])", user_ids
            )


def test_postgres_search(postgres_api):
    client, (headers, _), _ = postgres_api

    def search(**params):
        response = client.get(SEARCH, params=params, headers=headers)
        assert response.status_code == 200
        return response.json()["skills"]

    first = search()
    assert len(first) == 20
    assert search(query="  ", limit=3, offset=2) == first[2:5]
    for query in ("Python", "  pYtH  ", "Питон"):
        rows = search(query=query)
        assert "Python" in [row["name"] for row in rows]
        assert len(rows) == len({row["id"] for row in rows})
    for query in ("C++", "C#", ".NET"):
        assert any(query in row["name"] for row in search(query=query))
    for query in ("%", "_"):
        expected = client.portal.call(
            app.state.db_pool.fetch,
            """SELECT DISTINCT s.name FROM skills s LEFT JOIN skill_synonyms ss ON ss.skill_id=s.id
               WHERE position($1 in s.name)>0 OR position($1 in ss.synonym)>0 ORDER BY s.name LIMIT 100""",
            query,
        )
        assert [row["name"] for row in search(query=query, limit=100)] == [
            row["name"] for row in expected
        ]
    assert search(query="unknown-skill-SSK8") == []


def test_postgres_replace(postgres_api, monkeypatch):
    client, (headers, other), (_, other_id) = postgres_api
    catalog = client.get(SEARCH, headers=headers, params={"limit": 4}).json()["skills"]
    assert len(catalog) == 4

    def save(rows, auth=headers):
        response = client.put(
            ME, headers=auth, json={"skill_ids": [r["id"] for r in rows]}
        )
        assert response.status_code == 200
        assert response.json()["skills"] == rows

    def current(auth=headers):
        return client.get(ME, headers=auth).json()["skills"]

    assert current() == []
    save(catalog[:1], other)
    for rows in (catalog[:2], catalog[:3], catalog[1:3], catalog[1:3], []):
        save(rows)
        assert current() == rows
    client.put(
        ME, params={"user_id": other_id}, headers=headers, json={"skill_ids": []}
    )
    assert current(other) == catalog[:1]

    save(catalog[:2])
    for missing in (2**63 - 1, 2**63):
        result = client.put(
            ME, headers=headers, json={"skill_ids": [catalog[2]["id"], missing]}
        )
        assert (
            result.status_code == 400 and result.json()["detail"] == "INVALID_SKILL_IDS"
        )
        assert current() == catalog[:2]
    with monkeypatch.context() as patch:
        patch.setattr(
            skills,
            "get_user_skills",
            AsyncMock(side_effect=RuntimeError("test rollback")),
        )
        with pytest.raises(RuntimeError, match="test rollback"):
            save(catalog[2:])
    assert current() == catalog[:2]

    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(save, [catalog[:2], catalog[2:]]))
    assert current() in (catalog[:2], catalog[2:])
