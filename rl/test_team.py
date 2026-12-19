import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import team_train

import numpy as np
from team_train import MODEL, ROOT, RUSH, TEST, TRAIN, Team, check, cu


class TeamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sim = Team(ROOT)
        cls.addClassCleanup(check_context, cls.sim.ctx)
        cls.policy = json.loads(MODEL.read_text())["weights"]

    def test_map(self):
        sim = self.sim
        self.assertTrue(set(TEST).isdisjoint(TRAIN))
        self.assertEqual(len(sim.lengths), 10)
        self.assertTrue((sim.lengths > 600).all())
        np.testing.assert_array_equal(sim.los, sim.los.T)
        self.assertGreater((sim.los >= 0).sum(), 100)
        self.assertLessEqual(sim.los.max(), 400)

    def test_paired_results(self):
        args = ([self.policy, self.policy], 1024, 1146, [RUSH])
        a = self.sim.play(*args)
        np.testing.assert_array_equal(a, self.sim.play(*args))
        np.testing.assert_array_equal(a[0], a[1])
        self.assertTrue((a[:, :, 1]+a[:, :, 2] <= 1).all())
        self.assertTrue((a[:, :, 5] <= a[:, :, 1]).all())
        self.assertTrue((a[:, :, 4] <= 3).all())
        self.assertTrue((a[:, :, 7] <= 1.00001).all())
        self.assertTrue((a[:, :, 3] <= 4200).all())
        self.assertTrue((a[:, :, 3] >= 0).all())

    def test_capture_disabled(self):
        out = self.sim.play([RUSH], 1024, 321, fixed=0, capture=0)
        self.assertFalse(out[:, :, 5].any())
        self.assertGreater(out[:, :, 4].mean(), 1)
        with self.assertRaises(ValueError):
            self.sim.play([RUSH], 32, 321, fixed=3)


class LargeTeamTests(unittest.TestCase):
    def test_resume_large(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'team15.json'
            original = team_train.LARGE.read_bytes()
            path.write_bytes(original)
            sim = Team(ROOT, 15)
            self.addCleanup(check_context, sim.ctx)
            with patch.multiple(team_train, HERE=Path(folder), LARGE=path):
                team_train.train(sim, 1, resume=True, seed=123)
                candidate = json.loads(team_train.continuation(123, 15).read_text())
                self.assertEqual(candidate['parent_generation'], json.loads(original)['generation'])
                self.assertEqual(candidate['team_size'], 15)
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(team_train.continuation(123, 3).exists())

    def test_large_team(self):
        sim = Team(ROOT, 15)
        self.addCleanup(check_context, sim.ctx)
        args = ([RUSH, RUSH], 512, 8001, [RUSH])
        a = sim.play(*args, capture=0)
        np.testing.assert_array_equal(a[0], a[1])
        np.testing.assert_array_equal(a, sim.play(*args, capture=0))
        self.assertTrue(np.isfinite(a).all())
        self.assertFalse(a[:, :, 5].any())
        self.assertLessEqual(a[:, :, 4].max(), 15)
        self.assertGreater(a[:, :, 4].mean(), 10)
        self.assertTrue((a[:, :, 7] <= 1.00001).all())
        self.assertTrue((a[:, :, 1]+a[:, :, 2] <= 1).all())


def check_context(ctx):
    check(cu.cuCtxDestroy(ctx))
