import itertools
import json
import math
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1] / 'offhangar'
with patch.dict(sys.modules, {'gui.mods.offhangar.paths': Mock()}):
    nav = runpy.run_path(str(ROOT / 'ai/prebaked_navigation.py'))


class SpawnLayoutTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads((ROOT / 'navgraphs/04_himmelsdorf.json').read_text())

    def test_both_bases(self):
        g = self.graph
        for team, base in enumerate(g['bases'], 1):
            poses = [nav['spawn_pose'](g, team, i, 'ctf') for i in range(15)]
            self.assertEqual(len(set(poses)), 15)
            self.assertEqual([sum(p[2] == poses[i][2] for p in poses)
                              for i in (0, 5, 11)], [5, 6, 4])
            for a, b in itertools.combinations(poses, 2):
                self.assertGreaterEqual(math.dist(a[::2], b[::2]), 12)
            for i, (x, y, z, yaw) in enumerate(poses):
                self.assertEqual(nav['spawn_pose'](g, team, i), poses[i])
                self.assertEqual(yaw, 0 if team == 1 else math.pi)
                self.assertGreater(math.dist((x, z), base), 10)
                for dx, dz in itertools.product((-4, 0, 4), repeat=2):
                    point = (x+dx, z+dz)
                    self.assertLess(math.dist(point, base), 50)
                    ground = nav['nearest_ground_point'](g, *point, max_radius=0)
                    self.assertIsNotNone(ground, point)
                    self.assertLess(abs(ground[1]-y), .5)
                if i < 5:
                    for step in (8, 12):
                        self.assertIsNotNone(nav['nearest_ground_point'](
                            g, x, z + (step if team == 1 else -step), max_radius=0))

    def test_fallback(self):
        g = self.graph
        original = tuple(g['spawn_formations']['1'][0])
        self.assertEqual(nav['spawn_pose'](g, 1, 0, 'unknown'), original)
        g['links'] = [0]*len(g['links'])
        self.assertEqual(nav['spawn_pose'](g, 1, 0), original)
        self.assertIsNone(nav['spawn_pose'](g, 1, 15))
