import os
import unittest
from unittest.mock import Mock, patch

import lan_battle_server as lan


class TeamLanTests(unittest.TestCase):
    @patch.dict(os.environ, WOT_TEAM_TEST="")
    def test_default_room(self):
        room = lan.BattleState()
        self.assertEqual(room.bot_counts, [15, 15])
        self.assertFalse(room.bot_planner.team_routes)

    @patch.dict(os.environ, WOT_TEAM_TEST="1")
    def test_team_opening(self):
        self.check_opening(3)

    @patch.dict(os.environ, WOT_TEAM_TEST="15")
    def test_large_opening(self):
        self.check_opening(15)

    @patch.object(lan.Player, "start_sender")
    def check_opening(self, size, sender):
        room = lan.BattleState("04_himmelsdorf")
        player, error, _ = room.add_player(Mock(), ("127.0.0.1", 1212),
            dict(name="User", vehicle="ussr:IS-3", event_hp=720))
        self.assertIsNone(error)
        self.assertIsNone(room.change_room(1, dict(action="ready", ready=True)))
        data, error = room.request_start(1)
        self.assertIsNone(error)
        self.assertEqual(len(data["bots"]), 2*size-1)
        classes = ("heavyTank", "mediumTank", "lightTank")
        if size == 15:
            classes = (classes[0],)*6 + (classes[1],)*6 + (classes[2],)*3
        bots = [dict(b, x=0, y=0, z=30 if b["team"] == 1 else 550,
                     yaw=0, world_pose=True, vehicle="ussr:IS-3",
                     health=1500, max_health=1500,
                     profile=dict(class_tag=classes[b["slot"]]))
                for b in data["bots"]]
        self.assertTrue(room.update_bot_manifest(1, dict(round_id=room.round_id,
            manifest_nonce="test", bots=bots,
            map_frame=dict(origin=[2.5, -252.6], axis=[0, 1]))))
        planner = room.bot_planner
        states = list(room.bot_states.values())
        orders = planner.build_orders(room.bot_manifest, states, [], 1.0)["orders"]
        routes = {o["id"]: o["route_id"] for o in orders}
        self.assertEqual(len(planner.team_routes), 2*size-1)
        if size == 3:
            self.assertEqual([routes[b["id"]] for b in bots if b["team"] != player.team],
                             ["banana", "banana", "station_street"])
        nav = room.bot_navigation.resolve(orders, states, planner.revision, 1.0)
        self.assertEqual(set(nav), set(routes))
        bot = planner._alive_bots(room.bot_manifest, states)[0]
        contact = dict(id=30, visible=True, target_kind="bot", health=900,
                       max_health=1000, position=dict(x=100, y=0, z=bot["state"]["z"]))
        wounded = dict(contact, id=31, health=100)
        hidden = dict(contact, id=32, health=1, shootable_by_bot_ids=[])
        targets = planner._assign_targets([bot], [contact, wounded, hidden], 2.0)
        self.assertEqual(targets[bot["id"]]["id"], 31)
        planner.reset()
        self.assertFalse(planner.team_routes)
