from backend.ml.embeddings import Embeddings
from backend.ml.rank_api import Batch, Descriptions, Profile, enrich


class Encoder:
    version = "v1"
    dimension = 2

    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(texts)
        return [[1, 0] for _ in texts]


def test_cache():
    model = Encoder()
    cache = Embeddings(model, limit=1)
    assert cache.vectors(["abc", "abc", ""]) == [(1, 0), (1, 0), ()]
    cache.vectors(["abc"])
    model.version = "v2"
    cache.vectors(["abc"])
    cache.vectors(["xyz"])
    cache.vectors(["abc"])
    assert model.calls == [["abc"], ["abc"], ["xyz"], ["abc"]]


def test_enrichment_and_fallback():
    model = Encoder()
    batch = Batch(
        Profile(),
        {1: Profile()},
        descriptions=Descriptions("A", {1: "B"}, ("C",), ("D",)),
    )
    result = enrich(batch, Embeddings(model))
    assert result.history.liked == result.history.skipped == ((1, 0),)
    assert result.subject.embedding == result.candidates[1].embedding == (1, 0)
    model.dimension = 3
    assert enrich(batch, Embeddings(model)) == Batch(Profile(), {1: Profile()})

    def fail(_):
        raise RuntimeError

    model.encode = fail
    assert enrich(batch, Embeddings(model)) == Batch(Profile(), {1: Profile()})
