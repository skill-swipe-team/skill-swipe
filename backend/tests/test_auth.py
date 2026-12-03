import hashlib
import hmac
import json
import time
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import jwt
import pytest
from fastapi.testclient import TestClient

from backend.database import get_connection
from backend.main import app

BOT = "123:fixture"
KEY = "test-fixture-" * 4
ROW = {
    "id": 7,
    "telegram_id": 88,
    "username": None,
    "active_mode": None,
    "consent_at": 1,
}
AUTH = "/api/v1/auth/telegram"
ME = "/api/v1/users/me"


def signed_data(offset=0, user_id=88, token=BOT):
    fields = {"auth_date": str(int(time.time()) + offset)}
    if user_id is not None:
        fields["user"] = json.dumps({"id": user_id, "first_name": "Test"})
    secret = hmac.digest(b"WebAppData", token.encode(), hashlib.sha256)
    message = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    fields["hash"] = hmac.digest(secret, message.encode(), hashlib.sha256).hex()
    return urlencode(fields)


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", BOT)
    monkeypatch.setenv("JWT_SECRET_KEY", KEY)
    monkeypatch.setenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "60")
    connection = AsyncMock()
    connection.fetchrow.return_value = ROW
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: connection)
    client = TestClient(app)
    yield client, connection
    client.close()


def test_login_and_me(api):
    client, db = api
    for _ in range(2):
        response = client.post(AUTH, json={"init_data": signed_data()})
        assert response.status_code == 200
        data = response.json()
        assert data["user"] == {"id": 7, "username": None, "active_mode": None}
        assert data["expires_in"] == 3600 and data["token_type"] == "bearer"
        token = data["access_token"]
        claims = jwt.decode(token, KEY, algorithms=["HS256"])
        assert set(claims) == {"sub", "iat", "exp"}
        assert claims["sub"] == "7" and claims["exp"] - claims["iat"] == 3600
        assert db.fetchrow.await_args.args[1] == 88
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(ME, headers=headers).json() == {**data["user"], "telegram_id": 88}
    assert db.fetchrow.await_args.args[1] == 7
    db.fetchrow.return_value = None
    assert client.get(ME, headers=headers).status_code == 401
    db.fetchrow.return_value = {**ROW, "consent_at": None}
    assert client.get(ME, headers=headers).status_code == 403
    db.execute.assert_not_awaited()


@pytest.mark.parametrize(
    "kwargs",
    [{"token": "incorrect"}, {"offset": -86401}, {"offset": 301}, {"user_id": None}],
)
def test_invalid_telegram(api, kwargs):
    client, db = api
    assert (
        client.post(AUTH, json={"init_data": signed_data(**kwargs)}).status_code == 401
    )
    db.fetchrow.assert_not_awaited()


@pytest.mark.parametrize(
    ("row", "code"),
    [
        (None, "REGISTRATION_REQUIRED"),
        ({**ROW, "consent_at": None}, "CONSENT_REQUIRED"),
    ],
)
def test_registration_required(api, row, code):
    client, db = api
    db.fetchrow.return_value = row
    response = client.post(AUTH, json={"init_data": signed_data()})
    assert response.status_code == 403 and response.json()["detail"] == code
    db.execute.assert_not_awaited()


@pytest.mark.parametrize(
    ("key", "offset", "alg"),
    [(KEY, -1, "HS256"), ("wrong" * 10, 60, "HS256"), (KEY * 2, 60, "HS384")],
)
def test_invalid_access_token(api, key, offset, alg):
    client, db = api
    now = int(time.time())
    token = jwt.encode(
        {"sub": "7", "iat": now - 60, "exp": now + offset}, key, algorithm=alg
    )
    assert (
        client.get(ME, headers={"Authorization": f"Bearer {token}"}).status_code == 401
    )
    db.fetchrow.assert_not_awaited()


def test_no_credentials_or_signing_secret(api, monkeypatch):
    client, _ = api
    assert client.get(ME).status_code == 401
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    assert client.post(AUTH, json={"init_data": signed_data()}).status_code == 500
