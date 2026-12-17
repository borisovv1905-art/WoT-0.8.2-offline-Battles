import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from lan_battle_server import BattleState, _wire_bot_order
from server_bot_ai import BotPlanner, armor_angle

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "rl")] + sys.path):
    from duel import shot, reward, resistance


class ArmorTests(unittest.TestCase):
    def test_rewards(self):
        self.assertEqual(shot(900, 1, 0.8, False), (0, 0))
        self.assertEqual(shot(900, 1, 0.8, True), (0, 390))
        self.assertEqual(shot(30, 1, 1.2, True), (30, 0))
        self.assertGreater(reward(0, 0, 390, 0, 0), reward(0, 0, 0, 0, 0))
        self.assertEqual(reward(0, 0, 390, 2, 0), reward(0, 0, 0, 0, 0))
        self.assertLess(resistance(.7, True, 25), resistance(.7, True, 0))
        self.assertGreater(resistance(.7, False, 25), resistance(.7, False, 0))

    def test_orders(self):
        with patch.dict(os.environ, WOT_RL_ARMOR="0"):
            self.assertIsNone(BotPlanner().armor_policy)
        with patch.dict(os.environ, WOT_RL_ARMOR="1"):
            planner = BotPlanner()
        profile = BattleState._sanitize_bot_profile(dict(
            hull_armor=[100, 70, 50], has_pike_nose=False, class_tag="heavyTank"))
        bot = dict(id=1, slot=1, team=1, profile=profile, state=dict(x=0, y=0, z=0))
        target = dict(id=2, target_kind="human", visible=True,
                      position=dict(x=150, y=0, z=0))
        def order():
            return _wire_bot_order(planner._order_for(bot, 0, 1, target, [], 1.0))
        self.assertEqual(order()["armor_angle"], 35)
        self.assertTrue(order()["fire_allowed"])
        profile["has_pike_nose"] = True
        self.assertEqual(order()["armor_angle"], 0)
        bot["white_tiger"] = True
        self.assertNotIn("armor_angle", order())
        bot["white_tiger"] = False
        target["visible"] = False
        self.assertNotIn("armor_angle", order())
        self.assertIsNone(armor_angle(planner.armor_policy, {}))

    def test_duelist(self):
        with patch.dict(os.environ, WOT_RL_ARMOR="duel"):
            planner = BotPlanner()
        self.assertEqual(len(planner.duelist), 66)
        identity = dict(id=1, slot=1, name="A", team=1, max_health=1500,
                        vehicle="ussr:IS-3", profile={"class_tag": "heavyTank"})
        state = BattleState._sanitize_bot_state(dict(health=1200, reload_left=1.5),
                                                identity, None)
        self.assertEqual(state["reload_left"], 1)
        bot = planner._alive_bots([identity], [state])[0]
        target = dict(id=2, target_kind="bot", visible=True, position=dict(x=0, y=0, z=150))

        def order():
            return _wire_bot_order(planner._order_for(bot, 0, 1, target, [], 1.0))

        for vehicle in ("ussr:IS-3", "germany:PzVIB_Tiger_II"):
            bot["vehicle"] = vehicle
            self.assertIn(order()["armor_angle"], range(41))
        bot["vehicle"] = "ussr:IS-7"
        self.assertNotIn("armor_angle", order())
        bot["vehicle"] = "ussr:IS-3"
        state["reload_left"] = None
        self.assertNotIn("armor_angle", order())
