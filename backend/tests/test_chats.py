from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.auth.dependencies import get_current_user
from backend.database import get_connection
from backend.main import app


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "chat-test-secret-" * 3)
    monkeypatch.setitem(app.dependency_overrides, get_connection, lambda: AsyncMock())
    client = TestClient(app)
    yield client
    client.close()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_auth(api, headers):
    assert api.get("/api/v1/chats", headers=headers).status_code == 401
    assert api.get("/openapi.json").json()["paths"][
        "/api/v1/matches/{match_id}/messages"
    ]["post"]["security"]


@pytest.mark.parametrize(
    "changes",
    [
        {"body": ""},
        {"body": "a\x00b"},
        {"body": "  "},
        {"body": "\t\n"},
        {"body": "a" * 2001},
        {"client_message_id": "bad"},
        {"sender_id": 1},
    ],
)
def test_validation(api, monkeypatch, changes):
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"id": 7})
    assert (
        api.post(
            "/api/v1/matches/1/messages",
            json={"body": "ok", "client_message_id": str(uuid4()), **changes},
        ).status_code
        == 422
    )


@pytest.fixture
def dialog(swipe_db):
    user, project, swipe, _, _ = swipe_db
    owner, expert = user("owner"), user("expert")

    def create():
        pid = project(owner)
        swipe(expert, pid)
        return pid, swipe(owner, pid, expert_id=expert).json()["match_id"]

    pid, mid = create()
    return owner, expert, pid, mid, create


def test_conversation(swipe_db, dialog):
    user, _, _, request, sql = swipe_db
    owner, expert, pid, mid, create = dialog
    outsider = user(None)
    path = f"matches/{mid}/messages"
    read = f"matches/{mid}/read"
    key = str(uuid4())
    payload = {"client_message_id": key, "body": "  Hello\nworld  "}

    def chats(uid, **params):
        return request(uid, "GET", "chats", params=params).json()["items"]

    assert chats(outsider) == []
    assert request(user(None, consent=False), "GET", "chats").status_code == 403
    assert chats(owner)[0]["last_message"] is None
    assert request(owner, "GET", path).json()["items"] == []
    _, other = create()
    sql("UPDATE projects SET status='closed' WHERE id=$1", pid)
    sql("UPDATE users SET active_mode=NULL WHERE id=$1", expert)

    first = request(expert, "POST", path, json=payload)
    assert first.status_code == 201
    msg = first.json()
    assert (
        msg["sender_id"] == expert
        and msg["body"] == payload["body"]
        and msg["read_at"] is None
    )
    assert request(expert, "POST", path, json=payload).status_code == 200
    assert (
        request(expert, "POST", path, json={**payload, "body": "different"}).json()[
            "detail"
        ]
        == "CLIENT_MESSAGE_CONFLICT"
    )
    assert request(owner, "GET", path).json()["items"][0]["is_mine"] is False
    chat = chats(owner)[0]
    assert (
        chat["role"] == "owner"
        and chat["project"]["status"] == "closed"
        and chat["unread_count"] == 1
    )
    assert chat["last_message"]["id"] == msg["id"]
    assert chats(expert)[0]["unread_count"] == 0
    reply = request(owner, "POST", path, json=payload).json()
    newer = request(
        expert, "POST", path, json={**payload, "client_message_id": str(uuid4())}
    ).json()
    assert request(expert, "GET", path).json()["items"][1]["id"] == reply["id"]
    for expected in [1, 0]:
        assert request(
            owner, "POST", read, json={"up_to_message_id": reply["id"]}
        ).json() == {"marked_read": expected}
    assert chats(owner)[0]["unread_count"] == 1
    assert request(
        owner, "POST", read, json={"up_to_message_id": newer["id"]}
    ).json() == {"marked_read": 1}
    assert (
        chats(owner)[0]["unread_count"] == 0 and chats(expert)[0]["unread_count"] == 1
    )
    assert request(owner, "GET", "chats", params={"limit": 1}).json()["has_more"]
    assert chats(owner, limit=1, offset=1)[0]["match_id"] == other
    for method, endpoint, kwargs in [
        ("GET", path, {}),
        ("POST", path, {"json": payload}),
        ("POST", read, {"json": {"up_to_message_id": msg["id"]}}),
    ]:
        response = request(outsider, method, endpoint, **kwargs)
        assert (
            response.status_code == 404
            and response.json()["detail"] == "CHAT_NOT_FOUND"
        )
    other_path = f"matches/{other}"
    assert (
        request(
            owner, "GET", other_path + "/messages", params={"after_id": msg["id"]}
        ).json()["detail"]
        == "MESSAGE_NOT_FOUND"
    )
    assert (
        request(
            owner, "POST", other_path + "/read", json={"up_to_message_id": msg["id"]}
        ).status_code
        == 404
    )
    sql("UPDATE matches SET status='closed' WHERE id=$1", mid)
    assert (
        request(owner, "POST", path, json=payload).json()["detail"] == "CHAT_NOT_ACTIVE"
    )
    assert request(expert, "GET", path).status_code == 200


def test_paging_and_concurrency(swipe_db, dialog):
    _, _, _, request, sql = swipe_db
    owner, expert, _, mid, _ = dialog
    path = f"matches/{mid}/messages"
    payload = {"client_message_id": str(uuid4()), "body": "x" * 2000}
    barrier = Barrier(2)

    def send(_):
        barrier.wait(timeout=10)
        return request(expert, "POST", path, json=payload)

    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(send, range(2)))
    assert sorted(r.status_code for r in responses) == [200, 201]
    first = responses[0].json()["id"]
    assert responses[1].json()["id"] == first
    sql(
        """INSERT INTO chat_messages(match_id,sender_id,client_message_id,body,created_at)
        SELECT $1,$2,gen_random_uuid(),'test',created_at FROM chat_messages CROSS JOIN generate_series(1,51) WHERE id=$3""",
        mid,
        expert,
        first,
    )

    def page(**params):
        return request(owner, "GET", path, params=params).json()

    latest = page()
    assert len(latest["items"]) == 50 and latest["has_more"]
    older = page(before_id=latest["next_before_id"])
    assert len(older["items"]) == 2 and older["next_before_id"] is None
    ids = [i["id"] for i in older["items"] + latest["items"]]
    assert ids == sorted(set(ids))
    batch = page(after_id=first, limit=2)
    assert batch["next_after_id"] == ids[2] and batch["next_before_id"] is None
    assert page(after_id=ids[-1])["items"] == []
    assert (
        request(
            owner, "GET", path, params={"before_id": first, "after_id": first}
        ).status_code
        == 422
    )
