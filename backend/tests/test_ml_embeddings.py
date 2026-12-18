import pytest

from backend.ml import rank_api as api
from backend.ml.embeddings import Embeddings
from backend.ml.ranking import MODEL_VERSION, Profile, Skill


class Encoder:
    version = "v1"
    dimension = 2

    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(texts)
        return [[1, 0] if t == "api" else [0, 1] for t in texts]


def test_cache():
    model = Encoder()
    cache = Embeddings(model, limit=1)
    assert cache.vectors(["api", "api", " "]) == [(1, 0), (1, 0), ()]
    cache.vectors(["api"])
    model.version = "v2"
    cache.vectors(["api"])
    cache.vectors(["ui"])
    cache.vectors(["api"])
    assert model.calls == [["api"], ["api"], ["ui"], ["api"]]


@pytest.fixture
def batch():
    p = Profile((Skill("Python"),))
    return api.Batch(
        p,
        {1: p, 2: p},
        descriptions=api.Descriptions("api", {1: "ui", 2: "api"}, ("api",), ("ui",)),
    )


def test_semantic_order(monkeypatch, batch):
    model = Encoder()
    cache = Embeddings(model)
    monkeypatch.setattr(api, "configured_encoder", lambda _: cache)
    for mode in ("expert", "project"):
        result = api.score_batch(batch, mode, "local")
        assert result.ranking[0].id == 2
        assert result.model_version == MODEL_VERSION + "/v1"
    assert model.calls == [["api", "ui"]]


@pytest.mark.parametrize(
    "output", [[], [[1], [2]], [[0, 0], [1, 1]], [[float("nan"), 1], [0, 1]], None]
)
def test_failure(monkeypatch, batch, output):
    model = Encoder()

    def encode(texts):
        if output is None:
            raise RuntimeError
        return output

    model.encode = encode
    cache = Embeddings(model)
    monkeypatch.setattr(api, "configured_encoder", lambda _: cache)
    assert api.score_batch(batch, "expert", "local") == api.score_batch(
        batch, "expert", None
    )
    assert not cache.cache


def test_missing_model(batch, tmp_path):
    assert api.score_batch(batch, "expert", str(tmp_path)) == api.score_batch(
        batch, "expert", None
    )


def test_missing_text(batch):
    result = api.with_embeddings(
        api.Batch(
            batch.subject,
            batch.candidates,
            descriptions=api.Descriptions("", {1: "ui"}),
        ),
        Embeddings(Encoder()),
    )
    assert not result.subject.embedding
    assert not result.candidates[2].embedding


def test_incompatible_source_vectors():
    p = Profile((Skill("Python"),), (1, 0))
    q = Profile(p.skills, (1,))
    assert api.score_batch(api.Batch(p, {2: q}), "project", None).ranking[0].score == 1
