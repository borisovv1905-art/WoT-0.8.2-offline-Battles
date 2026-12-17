"""Run the actual network adapter with stand-ins for BigWorld modules."""
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import patch, MagicMock


class OrderTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "offhangar/network/network_battle.py"
        self.mocks = {i: Obj(id=i, health=100, position=Obj(x=i, y=0, z=20))
                      for i in (101, 1002, 1003, 1004)}
        self.mocks[1002]._network_server_id = 7
        self.mocks[1003]._network_bot_id = 7
        self.bot = self.mocks[1004]
        self.bot._network_bot_id = 9
        modules = {name: MagicMock() for name in (
            "BigWorld", "gui.mods.offhangar", "gui.mods.offhangar.logging")}
        modules["gui.mods.offhangar.offline_battle"] = Obj(G_MOCK_VEHICLES=self.mocks)
        context = patch.dict(sys.modules, modules)
        context.start()
        self.addCleanup(context.stop)
        net = runpy.run_path(str(path))
        self.convert = net["authoritative_bot_order"]
        self.current = net["current_network_order"]
        self.client = Obj(ready=True, phase="battle", bot_orders={})
        self.player = Obj(playerVehicleID=101, _offhangar_network_id=2,
                          _offhangar_network_client=self.client,
                          _offhangar_network_is_authority=True)

    def test_identity(self):
        for kind, number, local in (("human", 2, 101), ("human", 7, 1002), ("bot", 7, 1003)):
            raw = dict(target_kind=kind, target_id=number, fire_allowed=True)
            self.client.bot_orders[9] = raw
            order = self.convert(self.player, self.bot)
            self.assertEqual(order["target_id"], local)
            self.assertEqual(raw["target_id"], number)
            self.assertTrue(order["fire_allowed"])
            self.assertTrue(self.current(self.player, self.bot, order))

    def test_invalidations(self):
        raw = dict(target_kind="bot", target_id=7, fire_allowed=True)
        self.client.bot_orders[9] = raw
        order = self.convert(self.player, self.bot)
        self.player._offhangar_network_is_authority = False
        self.assertFalse(self.current(self.player, self.bot, order))
        self.player._offhangar_network_is_authority = True
        self.client.bot_orders[9] = dict(raw)
        self.assertFalse(self.current(self.player, self.bot, order))
        del self.mocks[1003]
        missing = self.convert(self.player, self.bot)
        self.assertFalse(missing["fire_allowed"])
        self.assertIsNone(missing["target_id"])
