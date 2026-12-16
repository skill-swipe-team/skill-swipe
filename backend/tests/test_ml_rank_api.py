import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.ml.rank_api import Batch, Profile, Skill


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ML2_INTERNAL_TOKEN", "test")
    monkeypatch.setenv("ML2_SOURCE", "samples")
    return TestClient(app, headers={"X-ML2-Token": "test"})


def request(client, ids, kind="expert", subject=9):
    return client.post(
        "/ml/rank",
        json={"subject": {"type": kind, "id": subject}, "candidate_ids": ids},
    )


@pytest.mark.parametrize(
    "kind,subject,expected", [("expert", 9, 10), ("project", 10, 9)]
)
def test_samples(client, kind, subject, expected):
    result = request(client, [*range(1, 11), expected, 999], kind, subject)
    assert result.status_code == 200
    data = result.json()
    assert set(data) == {"ranking", "model_version"}
    assert data["ranking"][0]["id"] == expected
    assert {row["id"] for row in data["ranking"]} == set(range(1, 11))
    assert len(data["ranking"]) == 10
    assert all(
        set(row) == {"id", "score"} and 0 <= row["score"] <= 1
        for row in data["ranking"]
    )


def test_errors(client, monkeypatch):
    assert request(client, []).json()["ranking"] == []
    assert request(client, [1], subject=999).status_code == 404
    for ids in [[True], [0], ["1"], [1] * 501]:
        assert request(client, ids).status_code == 422
    monkeypatch.setenv("ML2_SOURCE", "")
    assert request(client, [1]).status_code == 503
    client.headers.clear()
    assert request(client, [1]).status_code == 403


def test_source(client, monkeypatch):
    class Source:
        async def load(self, subject, ids):
            assert ids == (42, 43)
            profile = Profile((Skill("Python"),))
            return Batch(profile, {42: profile, 99: profile})

    monkeypatch.setattr(app.state, "ml2_source", Source(), raising=False)
    assert request(client, [42, 42, 43]).json()["ranking"] == [{"id": 42, "score": 1.0}]
