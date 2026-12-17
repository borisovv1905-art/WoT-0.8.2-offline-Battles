"""Exercise the actual Python 2 client helper without importing BigWorld."""
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch


class Vec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z

    def __sub__(self, other):
        return Vec(self.x-other.x, self.y-other.y, self.z-other.z)

    def __add__(self, other):
        return Vec(self.x+other.x, self.y+other.y, self.z+other.z)

    def dot(self, other):
        return self.x*other.x + self.y*other.y + self.z*other.z

    def scale(self, value):
        return Vec(self.x*value, self.y*value, self.z*value)

    @property
    def length(self):
        return math.sqrt(self.dot(self))


class Bodies(dict):
    iteritems = dict.items


class OutlineTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "offhangar/offline_battle.py"
        source = path.read_text(encoding="utf8")
        start = source.index("def _offh_wreck_occludes(")
        end = source.index("\ndef ", start)
        scope = {}
        exec(source[start:end], scope)
        self.check = scope["_offh_wreck_occludes"]
        self.target = Obj(position=Vec(0, 0, 100), health=800)
        self.wreck = Obj(health=0, _spot_visible=False,
                         collideSegment=lambda origin, end, skip: (50,) if end.y < 2 else None)
        self.bodies = Bodies({1: self.wreck, 2: self.target})
        ctx = patch.dict(sys.modules, Math=Obj(Vector3=Vec))
        ctx.start()
        self.addCleanup(ctx.stop)

    def blocked(self, direction=None):
        return self.check(Vec(0, 1.35, 0), direction, self.target, self.bodies, 7)

    def test_reticle_and_lock(self):
        self.assertTrue(self.blocked(Vec(0, 0, 1)))
        self.assertTrue(self.blocked())
        self.assertFalse(self.blocked(Vec(0, .015, 1)))

    def test_removed_live_and_behind(self):
        self.wreck._offh_wreck_removed = True
        self.assertFalse(self.blocked())
        self.wreck._offh_wreck_removed = False
        self.wreck.health = 300
        self.assertFalse(self.blocked())
        self.wreck.health = 0
        self.wreck.collideSegment = lambda *args: (120,)
        self.assertFalse(self.blocked())
