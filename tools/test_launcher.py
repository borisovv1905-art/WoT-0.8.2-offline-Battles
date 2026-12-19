"""Run with .venv/Scripts/python -B -m unittest discover -s tools."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import launcher as ui


class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = Path(tmp.name)
        folder = self.game / "offhangar_user"
        folder.mkdir()
        self.state = folder / "lan-state.json"
        self.cmd = folder / "lan-command.json"
        settings = ui.QSettings(str(self.game / "test.ini"), ui.QSettings.IniFormat)
        with patch.object(ui, "QSettings", return_value=settings), patch.object(
                ui.lan, "locate", return_value=str(self.game)):
            self.w = ui.Launcher()
        self.w.timer.stop()
        self.addCleanup(self.w.close)
        self.w.role.setCurrentIndex(0)
        self.room = dict(session="one", phase="waiting", owner=1, me=1,
                         map_pool=list(ui.MAP_NAMES), map="01_karelia", mode="random",
                         bots=[15, 15], players=[dict(id=i, team=i, name=str(i),
                         vehicle="ussr:MS-1", ready=False) for i in (1, 2)])

    def publish(self, **options):
        data = dict(self.room, timestamp=time.time())
        data.update(options)
        self.state.write_text(json.dumps(data))
        self.w.tick()

    def test_preset(self):
        w = self.w
        self.assertTrue(w.maps.isEnabled())
        w.modes["white_tiger"].click()
        self.assertFalse(w.maps.isEnabled())
        w.apply.click()
        self.assertEqual(w.read_preset(), dict(mode="white_tiger", map="02_malinovka", bots=[0, 1]))
        self.assertFalse(self.cmd.exists())
        self.publish()
        self.assertEqual(json.loads(self.cmd.read_bytes())["mode"], "white_tiger")
        self.cmd.unlink()
        self.publish(latency={"1": 21})
        self.assertFalse(self.cmd.exists())
        self.publish(session="two", me=2)
        self.assertFalse(w.maps.isEnabled())
        self.assertFalse(self.cmd.exists())

    def test_guest_and_transfer(self):
        self.w.role.setCurrentIndex(1)
        self.assertFalse(self.w.maps.isEnabled())
        self.publish(owner=2)
        self.assertFalse(self.w.can_move())
        self.publish(owner=1, latency={"2": 35})
        self.assertTrue(self.w.can_move())
        roster = self.w.teams[1][1]
        self.assertIn("35 мс", roster.item(0).text())
        self.w.move_player(2, 1)
        msg = json.loads(self.cmd.read_bytes())
        self.assertEqual((msg["action"], msg["target"], msg["team"]), ("move", 2, 1))
        self.publish(owner=1, mode="coop")
        self.assertFalse(self.w.can_move())

    def test_drag_and_menu(self):
        self.publish()
        src, dest = [team[1] for team in self.w.teams]
        dest.setCurrentRow(0)
        event = Mock()
        event.source.return_value = dest
        src.dropEvent(event)
        event.accept.assert_called_once()
        self.assertEqual(json.loads(self.cmd.read_bytes())["action"], "move")
        self.cmd.unlink()
        with patch.object(ui, "QMenu") as menu, patch.object(
                ui.QMessageBox, "question", return_value=ui.QMessageBox.Yes):
            actions = [Mock(), Mock(), Mock()]
            menu.return_value.addAction.side_effect = actions
            menu.return_value.exec.return_value = actions[1]
            dest.menu(dest.visualItemRect(dest.item(0)).center())
            self.assertEqual(json.loads(self.cmd.read_bytes())["action"], "transfer")

    def test_return(self):
        self.publish(phase="hangar", players=[])
        self.w.launch.click()
        self.assertEqual(json.loads(self.cmd.read_bytes())["action"], "rejoin")
        with self.assertRaises(ValueError):
            ui.lan.send_command(self.game, "old", "rejoin")
        self.publish(timestamp=0)
        self.assertFalse(self.w.ready.isEnabled())

    def test_hangar_callback(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("bridge", ui.lan.CLIENT.with_name("lan_waiting_room.py"))
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        bridge._root, bridge._state, bridge._request = map(str, (self.state.parent, self.state, self.cmd))
        player = SimpleNamespace(isOffline=True)
        tasks = []
        world = SimpleNamespace(callback=lambda delay, fn: tasks.append(fn), player=lambda: player)
        manager = SimpleNamespace(window=SimpleNamespace(currentInterface="hangar"), battleWindow=object())
        gui = SimpleNamespace(WindowsManager=SimpleNamespace(g_windowsManager=manager))
        flow = Mock()
        with patch.dict(sys.modules, {"BigWorld": world, "gui": gui,
                "gui.mods.offhangar": SimpleNamespace(offline_battle=flow)}):
            bridge.watch_hangar()
            tasks.pop()()
            self.assertFalse(self.state.exists())
            manager.battleWindow = None
            tasks.pop()()
            self.w.tick()
            self.w.launch.click()
            tasks.pop()()
            flow.start_offline_random_from_hangar.assert_called_once_with(player, 0)
            self.assertFalse(self.cmd.exists())
            self.assertFalse(tasks)
