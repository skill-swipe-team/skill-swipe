import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.ml.rank_api import Batch, create_demo
from backend.ml.ranking import Profile


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ML2_INTERNAL_TOKEN", "test")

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
    client = TestClient(create_demo(), headers=client.headers)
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


def test_errors(client):
    assert request(client, [1]).status_code == 503
    client = TestClient(create_demo(), headers=client.headers)
    assert request(client, []).json()["ranking"] == []
    assert request(client, [1], subject=999).status_code == 404
    for ids in [[True], [0], ["1"], [1] * 501]:
        assert request(client, ids).status_code == 422
    client.headers.clear()
    assert request(client, [1]).status_code == 403


def test_source(client, monkeypatch):
    class Source:
        async def load(self, subject, ids):
            assert ids == (42, 43)
            profile = Profile.from_skills([{"id": 1, "name": "Python", "weight": None}])
            return Batch(profile, {42: profile, 99: profile})

    monkeypatch.setattr(app.state, "ml2_source", Source(), raising=False)
    assert request(client, [42, 42, 43]).json()["ranking"] == [{"id": 42, "score": 1.0}]


def test_openapi():
    schema = app.openapi()
    operation = schema["paths"]["/ml/rank"]["post"]
    assert operation["security"] == [{"ML2Internal": []}]
    assert (
        schema["components"]["securitySchemes"]["ML2Internal"]["name"] == "X-ML2-Token"
    )
    assert operation["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/RankResponse")


def test_source_failure(client, monkeypatch):
    class Source:
        async def load(self, subject, ids):
            raise TimeoutError("sensitive source details")

    monkeypatch.setattr(app.state, "ml2_source", Source(), raising=False)
    response = request(client, [1])
    assert response.status_code == 503
    assert "sensitive" not in response.text


def test_access_denied_before_load(client, monkeypatch):
    class Source:
        async def load(self, subject, ids):
            pytest.fail("Unauthorized source read")

    monkeypatch.setattr(app.state, "ml2_source", Source(), raising=False)
    client.headers["X-ML2-Token"] = "wrong"
    assert request(client, [1]).status_code == 403
    monkeypatch.setenv("ML2_INTERNAL_TOKEN", "")
    assert request(client, [1]).status_code == 403
