"""LAN decisions must be bounded and preserve existing safety gates."""
import os
import unittest
from unittest.mock import patch

from server_bot_ai import BotPlanner, duel_action, duel_angle


class FleetTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, WOT_RL_ARMOR="fleet"):
            self.ai = BotPlanner()
        self.assertEqual(len(self.ai.duelist), 84)
        self.bot = dict(id=1, team=1, slot=1, vehicle="usa:T69",
                        state=dict(x=0, z=0, health=1200, max_health=1350, reload_left=.8),
                        profile=dict(class_tag="mediumTank", hull_armor=[102, 76]))
        self.enemy = dict(id=7, target_kind="human", visible=True, position=dict(x=0, z=150))

    def test_candidate_is_opt_in(self):
        with patch.dict(os.environ, WOT_RL_ARMOR="fleet_v2"):
            candidate = BotPlanner().duelist
        self.assertEqual(len(candidate), 84)
        self.assertNotEqual(candidate, self.ai.duelist)
        self.assertIn(duel_angle(candidate, self.bot, self.enemy, 150), range(41))

    def test_allowed_vehicles(self):
        for kind in ("heavyTank", "mediumTank", "lightTank", "AT-SPG", "SPG"):
            self.bot["profile"]["class_tag"] = kind
            action = duel_action(self.ai.duelist, self.bot, self.enemy, 150, .8)
            angle = duel_angle(self.ai.duelist, self.bot, self.enemy, 150)
            self.assertEqual(action is None, kind == "SPG")
            self.assertEqual(angle is None, kind in ("SPG", "AT-SPG"))
            if angle is not None:
                self.assertIn(angle, range(41))

    def test_no_blind_shots_or_fallback_angles(self):
        def order():
            return self.ai._order_for(self.bot, 0, 1, self.enemy, [], 1.0)
        self.assertIn("armor_angle", order())
        self.enemy["visible"] = False
        self.assertFalse(order()["fire_allowed"])
        self.assertNotIn("armor_angle", order())
        self.enemy["visible"] = True
        self.bot["white_tiger"] = True
        self.assertNotIn("armor_angle", order())
        self.bot["white_tiger"] = False
        self.bot["state"]["reload_left"] = None
        self.assertNotIn("armor_angle", order())

    def test_cover_wait_is_bounded(self):
        candidate = dict(id=1, position=dict(x=0, z=0), peek_position=dict(x=0, z=12))
        state = dict(phase="hold", phase_until=1)
        order = dict(fire_allowed=True)
        with patch.object(self.ai, "_cover_candidate", return_value=(candidate, state)), \
                patch("server_bot_ai.duel_action", return_value=(15, False)):
            def apply(now):
                self.ai._apply_cover_order(order, self.bot, self.enemy,
                                           self.ai._personality(1), now)
                return order["combat_mode"]
            self.assertEqual(apply(1.1), "cover_hold")
            self.assertEqual(apply(4.1), "cover_peek")
            self.bot["state"]["z"] = 12
            self.assertEqual(apply(5.1), "cover_return")
            self.assertEqual(order["move_position"], candidate["position"])
