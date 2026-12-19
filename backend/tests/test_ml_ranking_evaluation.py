import json
from math import log2

import pytest

from backend.ml.evaluate_ranking import DATA, evaluate, overlap_key
from backend.ml.ranking_evaluation import ndcg


def test_cutoff_uses_ideal_from_all_candidates():
    assert ndcg([0] * 10 + [3]) == 0
    assert ndcg([0, 3]) == pytest.approx(1 / log2(3))


def test_feed_ties():
    expert = {"core": ["Python", "SQL"], "extra": [], "id": 2}
    project = {"core": ["Python"], "extra": [], "id": 3, "created_at": 2}

    def key(**changes):
        return overlap_key(expert, project | changes, "expert")

    assert key(core=["Python", "SQL"], created_at=1) < key()
    assert key(created_at=3, id=1) < key()
    assert key(id=4) < key()
    assert key(core=[])[0] == 0
    assert overlap_key(expert, project, "project") < overlap_key(
        expert | {"id": 3}, project, "project"
    )


def test_complete_dataset_and_missing_labels():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    report = evaluate(data)
    for result in report["directions"].values():
        assert result["queries"] == result["candidates"] == 12
        assert all(0 <= v <= 1 for v in result["means"].values())
    data["project"][0]["grades"].pop()
    with pytest.raises(ValueError, match="grades"):
        evaluate(data)


def test_no_silent_fallback(tmp_path):
    with pytest.raises(RuntimeError, match="fallback"):
        evaluate(json.loads(DATA.read_text(encoding="utf-8")), tmp_path)
