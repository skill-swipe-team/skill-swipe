import os
import secrets

import pytest
from fastapi.testclient import TestClient

from backend.auth.jwt import issue_token
from backend.main import app
from backend.ml import api as ml_api


@pytest.fixture(autouse=True)
def offline_snapshot(monkeypatch):
    monkeypatch.setenv("ML2_MODEL_DIR", "off")


@pytest.fixture
def swipe_db(monkeypatch):
    if os.getenv("SWIPES_TEST_POSTGRES") != "1":
        pytest.skip("Set SWIPES_TEST_POSTGRES=1 on a dedicated migrated test database")
    monkeypatch.setenv("JWT_SECRET_KEY", "swipe-test-" * 5)
    monkeypatch.setenv("OPENROUTER_TOKEN", "")
    monkeypatch.setitem(app.dependency_overrides, ml_api.llm_store, lambda: None)
    with TestClient(app) as client:
        pool = app.state.db_pool
        call = client.portal.call
        users = []

        def user(mode, skilled=True, consent=True):
            uid = call(
                pool.fetchval,
                """INSERT INTO users(telegram_id,active_mode,consent_at)
                VALUES ($1,$2,CASE WHEN $3 THEN now() END) RETURNING id""",
                -1 - secrets.randbits(60),
                mode,
                consent,
            )
            users.append(uid)
            if skilled:
                call(
                    pool.execute,
                    "INSERT INTO user_skills(user_id,skill_id) SELECT $1,id FROM skills ORDER BY id LIMIT 1",
                    uid,
                )
            return uid

        def request(uid, method, path, **kwargs):
            return client.request(
                method,
                "/api/v1/" + path,
                headers={"Authorization": "Bearer " + issue_token(uid)[0]},
                **kwargs,
            )

        def project(owner):
            response = request(
                owner,
                "POST",
                "projects",
                params={"llm_processing": "true"},
                json={"title": "Test", "description": "Python"},
            )
            assert response.status_code == 201
            return response.json()["id"]

        def swipe(actor, pid, direction="right", **fields):
            return request(
                actor,
                "POST",
                "swipes",
                json={"project_id": pid, "direction": direction, **fields},
            )

        try:
            yield (
                user,
                project,
                swipe,
                request,
                lambda sql, *args: call(pool.fetchval, sql, *args),
            )
        finally:
            call(pool.execute, "DELETE FROM users WHERE id=ANY($1::bigint[])", users)
