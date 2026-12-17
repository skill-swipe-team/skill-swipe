import unittest
from decimal import Decimal

from backend.ml.ranking import History, Profile, Skill, rank, score_pair


class RankingTests(unittest.TestCase):
    def test_exact_and_missing(self):
        p = Profile((Skill("Python"),))
        self.assertEqual(score_pair(p, p), 1)
        self.assertEqual(score_pair(p, Profile((Skill("Docker"),))), 0)
        self.assertEqual(score_pair(Profile(), Profile()), 0)

    def test_levels_are_not_importance(self):
        expert = Profile((Skill("Python", importance=0.1, level=1),))
        project = Profile((Skill("Python", level=2),))
        self.assertAlmostEqual(score_pair(expert, project), 2 / 3)

    def test_synonyms_and_duplicates(self):
        p = Profile((Skill("Python"),))
        self.assertEqual(score_pair(p, Profile((Skill("python3"),))), 1)
        with self.assertRaises(ValueError):
            Profile((Skill("Python"), Skill("python3")))

    def test_deterministic_both_directions(self):
        p = Profile((Skill("Python"),))
        for mode in ("expert", "project"):
            self.assertEqual(
                [x["id"] for x in rank(p, {3: p, 1: p}, subject_type=mode)["ranking"]],
                [1, 3],
            )

    def test_history(self):
        p = Profile((Skill("Python"),), (1.0, 0.0))
        baseline = score_pair(p, p)
        self.assertLess(
            score_pair(p, p, expert_history=History(skipped=((1.0, 0.0),))), baseline
        )

    def test_invalid_inputs(self):
        for value in (float("nan"), -1, 2):
            with self.assertRaises(ValueError):
                Skill("Python", value)
        with self.assertRaises(ValueError):
            score_pair(Profile(embedding=(1.0,)), Profile(embedding=(1.0, 2.0)))

    def test_availability(self):
        p = Profile((Skill("Python"),), hours=40)
        self.assertLess(score_pair(Profile(p.skills, hours=10), p), score_pair(p, p))

    def test_metric(self):
        from backend.ml.ranking_evaluation import ndcg

        self.assertEqual(ndcg([3, 2, 0]), 1)
        self.assertLess(ndcg([0, 2, 3]), 1)
        self.assertEqual(ndcg([]), 0)

    def test_bad_history(self):
        p = Profile((Skill("Python"),), (1.0, 0.0))
        with self.assertRaises(ValueError):
            score_pair(p, p, expert_history=History(liked=((),)))

    def test_project_and_feed_rows(self):
        expert = Profile.from_skills([{"id": 1, "name": "Python"}])
        project = Profile.from_skills(
            [
                {"id": 1, "name": "Python", "weight": None},
                {"id": 2, "name": "Docker", "weight": Decimal("0.000")},
            ]
        )
        self.assertEqual(score_pair(expert, project), 1)
        self.assertEqual(score_pair(expert, Profile.from_skills([])), 0)

    def test_weight_changes_ranking_in_both_modes(self):
        project = Profile.from_skills(
            [
                {"name": "Python", "importance": 0.9},
                {"name": "Docker", "importance": 0.1},
            ]
        )
        python = Profile.from_skills([{"id": 1, "name": "Python"}])
        docker = Profile.from_skills([{"id": 2, "name": "Docker"}])
        other = Profile.from_skills(
            [
                {"name": "Python", "weight": Decimal("0.1")},
                {"name": "Docker", "weight": Decimal("0.9")},
            ]
        )
        for result in (
            rank(project, {1: docker, 2: python}, subject_type="project"),
            rank(python, {1: other, 2: project}),
        ):
            self.assertEqual(result["ranking"][0]["id"], 2)
            self.assertGreater(
                result["ranking"][0]["score"], result["ranking"][1]["score"]
            )

    def test_liked_history_breaks_tie_in_both_modes(self):
        subject = Profile((Skill("Python"), Skill("Docker")))
        a = Profile((Skill("Python"),), (1.0, 0.0))
        b = Profile((Skill("Python"),), (0.0, 1.0))
        for mode in ("expert", "project"):
            result = rank(
                subject,
                {1: a, 2: b},
                subject_type=mode,
                history=History(liked=(b.embedding,)),
            )
            self.assertEqual(result["ranking"][0]["id"], 2)
