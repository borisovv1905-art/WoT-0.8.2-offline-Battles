import unittest

import numpy as np
from rewards import duel_rewards
from wn8 import Stats, wn8


class RatingTests(unittest.TestCase):
    def test_equal_expected_totals_across_tanks(self):
        rows = [(2, Stats(2000, 3, 0, 0, 2), Stats(500, .5, 1, .5, .5)),
                (1, Stats(1000, 0, 3, 2, 0), Stats(2000, 2, 1, 1, 1))]
        self.assertAlmostEqual(wn8(rows), 1565)

    def test_caps_and_missing_data(self):
        norms = Stats(500, 1, 1, 1, .5)
        self.assertAlmostEqual(wn8([(1, Stats(0, 20, 20, 20, 1), norms)]), 265.6)
        with self.assertRaises(ValueError):
            wn8([(1, norms, Stats(1, 1, 1, 0, .5))])

    def test_no_farming(self):
        sample = np.zeros((8, 14), dtype=np.float32)
        sample[:, 13] = 90
        sample[1, 5] = 30
        sample[2, 12] = 5000
        sample[3:, 6] = 600
        sample[3:, 10] = .5
        sample[4, 8] = 1
        sample[5, 11] = 18
        sample[6, 1] = 1
        sample[7, 2] = 1
        score = duel_rewards(sample, np.array([600., 1200.]))
        self.assertEqual(score[0], score[1])
        self.assertEqual(score[0], score[2])
        self.assertGreater(score[3], score[4])
        self.assertGreater(score[3], score[5])
        self.assertGreater(score[6], score[3])
        self.assertGreater(score[3], score[7])
