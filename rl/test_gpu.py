"""Run with the local client data and the CUDA environment."""
import unittest
import numpy as np
from gpu import Arena, check, cu, ROOT
from fleet_train import split, previous, OUTPUT
import json


class GPUChecks(unittest.TestCase):
    def test_batch(self):
        sim = Arena(ROOT)
        try:
            self.assertEqual(sim.tanks[:, 0].tolist(), [1500, 1600])
            self.assertEqual(sim.tanks[:, 9].tolist(), [390, 320])
            pop = np.zeros((3, 66))
            a = sim.play(pop, [0, 0, 2], 1024, 17)
            b = sim.play(pop, [0, 0, 2], 1024, 17)
            np.testing.assert_array_equal(a, b)
            np.testing.assert_array_equal(a[0], a[1])
            self.assertTrue((a[:, :, 3] <= a[:, :, 4]).all())
            self.assertTrue((a[:, :, 1]+a[:, :, 2] <= 1).all())
            self.assertTrue((a[:, :, 6] <= 1600.01).all())
            self.assertTrue((a[0, :, 7] == 0).all())
            self.assertGreater(a[2, :, 7].mean(), 0)
            train, test = split(ROOT)
            self.assertEqual((len(train), len(test)), (118, 30))
            self.assertTrue(set(x[0] for x in train).isdisjoint(x[0] for x in test))
            sim.set_tanks([row[2] for row in test])
            network = json.loads(OUTPUT.read_text())["weights"]
            result = sim.play([network, network], [-1, -1], 2048, 157, [previous()])
            np.testing.assert_array_equal(result[0], result[1])
            self.assertTrue((result[:, :, 3] <= result[:, :, 4]).all())
            self.assertGreater(result[0, :, 6].mean(), 0)
            full = sim.play([network], [-1], 2048, 157, [previous()], details=True)[0]
            np.testing.assert_array_equal(full[:, :8], result[0])
            self.assertTrue(((full[:, 8] >= 0) & (full[:, 8] < len(test))).all())
            self.assertTrue(((full[:, 9:11] >= 0) & (full[:, 9:11] <= 1)).all())
            self.assertTrue((full[:, 11] <= full[:, 13]).all())
            self.assertTrue((full[:, 12] >= 0).all())
        finally:
            check(cu.cuCtxDestroy(sim.ctx))


if __name__ == "__main__":
    unittest.main()
