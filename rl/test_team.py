import json
import unittest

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


def check_context(ctx):
    check(cu.cuCtxDestroy(ctx))
