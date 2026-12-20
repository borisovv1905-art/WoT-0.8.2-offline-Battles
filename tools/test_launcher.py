"""Run with .venv/Scripts/python -B -m unittest discover -s tools."""
import json
import socket
import subprocess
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

    def finish_job(self):
        self.w.job[0].result(timeout=12)
        self.w.tick()

    def test_server_controls(self):
        w = self.w
        w.discovery.stop()
        w.network.setCurrentIndex(0)
        host = "127.0.0.1"
        with socket.socket() as s:
            s.bind((host, 0))
            port = s.getsockname()[1]
        start = ui.lan.start_server
        with patch.object(ui.lan, "start_server", side_effect=lambda addr: start(addr, port)), \
                patch.object(ui.QMessageBox, "question", return_value=ui.QMessageBox.Yes) as confirm:
            w.serve.click()
            self.finish_job()
            first = w.server
            self.addCleanup(ui.lan.stop_server, first)
            self.assertFalse(w.restart.isHidden())
            status = ui.lan.existing_server(host, port)
            self.assertIn(status["client_build"], w.versions.text())
            with self.assertRaisesRegex(ValueError, "уже работает"):
                start(host, port)
            confirm.return_value = ui.QMessageBox.No
            w.restart.click()
            self.assertIsNone(w.job)
            self.assertIsNone(first.poll())
            confirm.return_value = ui.QMessageBox.Yes
            with socket.create_connection((host, port), timeout=3) as client:
                hello = dict(type="hello", protocol=status["protocol"], client_build=status["client_build"])
                client.sendall((json.dumps(hello) + "\n").encode())
                with client.makefile("rb") as stream:
                    self.assertEqual(json.loads(stream.readline())["type"], "welcome")
                    w.restart.click()
                    self.finish_job()
                    self.addCleanup(ui.lan.stop_server, w.server)
                    self.assertEqual(first.returncode, 0)
                    second = ui.lan.probe(host, port)[1]
                    self.assertNotEqual(second["instance"], status["instance"])
                    self.assertEqual(second["players"], 0)
            w.serve.click()
            self.finish_job()
            self.assertIsNone(w.server)
            self.assertTrue(ui.lan.port_available(host, port))
            self.assertTrue(w.network.isEnabled())

    def test_close_with_server(self):
        w = self.w
        w.discovery.stop()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        process, _, _ = ui.lan.start_server("127.0.0.1", port)
        self.addCleanup(ui.lan.stop_server, process)
        w.server = process
        w.server_controls()
        event = Mock()
        with patch.object(ui.QMessageBox, "question", return_value=ui.QMessageBox.No) as confirm:
            w.closeEvent(event)
            event.ignore.assert_called_once()
            self.assertIsNone(process.poll())
            confirm.return_value = ui.QMessageBox.Yes
            with patch.object(ui.QTimer, "singleShot") as again:
                w.closeEvent(event)
                self.finish_job()
                again.assert_called_once_with(0, w.close)
        self.assertEqual(process.returncode, 0)
        self.assertTrue(ui.lan.port_available("127.0.0.1", port))
        self.assertIsNone(w.server)

    def test_unknown_listener(self):
        import threading
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            other.settimeout(3)
            def reply():
                conn, _ = other.accept()
                with conn:
                    conn.settimeout(3)
                    conn.recv(100)
                    conn.sendall(b"other service\n")
            thread = threading.Thread(target=reply, daemon=True)
            thread.start()
            with self.assertRaisesRegex(ValueError, "не распознан"):
                ui.lan.start_server(*other.getsockname())
            thread.join(4)
            self.assertFalse(thread.is_alive())
            self.assertFalse(ui.lan.port_available(*other.getsockname()))

    def test_existing_server_on_start(self):
        w = self.w
        w.network.setCurrentIndex(0)
        protocol, build = ui.lan.version(ui.lan.CLIENT)
        reply = dict(client_build=build, protocol=protocol, phase="waiting", players=0)
        with patch.object(ui.lan, "existing_server", return_value=reply), \
                patch.object(ui.lan, "installed_version", return_value=build):
            w.serve.click()
            self.finish_job()
        self.assertIsNone(w.server)
        self.assertIn("Запустить игру", w.note.text())
        self.assertIn("Сервер   " + build, w.versions.text())
        self.assertTrue(w.restart.isHidden())

    def test_detect_external(self):
        w = self.w
        w.network.setCurrentIndex(0)
        reply = dict(client_build="old-test-build", protocol=9)
        with patch.object(ui.lan, "port_available", return_value=False), \
                patch.object(ui.lan, "existing_server", return_value=reply):
            w.discover()
            self.finish_job()
        self.assertIn("old-test-build", w.versions.text())
        self.assertIn(ui.lan.version(ui.lan.CLIENT)[1], w.note.text())
        self.assertIsNone(w.server)
        self.assertTrue(w.restart.isHidden())

    def test_launcher_process_exit(self):
        host = "127.0.0.1"
        with socket.socket() as s:
            s.bind((host, 0))
            port = s.getsockname()[1]
        script = ("import os,lan_support as lan; "
                  f"p,_,_=lan.start_server('127.0.0.1',{port}); "
                  "os._exit(0)")
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ui.lan.ROOT / "tools",
                       timeout=15, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + 5
        while not ui.lan.port_available(host, port) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertTrue(ui.lan.port_available(host, port))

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
