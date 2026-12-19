import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import launcher as ui
from match_history import read_matches, summary, History


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = Path(temp.name)
        spec = importlib.util.spec_from_file_location("bridge", ui.lan.CLIENT.with_name("lan_waiting_room.py"))
        self.bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.bridge)
        self.bridge._root = str(self.game / "offhangar_user")
        self.folder = self.game / "offhangar_user/lan-stats"
        self.record = dict(match_id="a"*32, mode="random", map="01_karelia", team=2, winner=2,
                           vehicle="ussr:MS-1", damage_players=40, damage_bots=100,
                           kills_players=1, kills_bots=1, shots=1, hits=1, survived=True)

    def test_unique_local_records(self):
        save = self.bridge.save_stats
        save(dict(self.record, match_id="../../outside"))
        self.assertFalse(self.folder.exists())
        save(dict(self.record, name="Private", address="127.0.0.1"))
        save(dict(self.record, winner=1))
        self.assertEqual(len(list(self.folder.iterdir())), 1)
        self.assertNotIn("Private", next(self.folder.iterdir()).read_text())
        (self.folder / "bad.json").write_text("{")
        (self.folder / ("b"*32 + ".json")).write_text("{}")
        records, skipped = read_matches(self.game)
        self.assertEqual((len(records), skipped), (1, 2))
        self.assertEqual(records[0]["result"], "Победа")
        self.assertEqual(records[0]["damage"], 140)

    def test_weighted_accuracy(self):
        self.bridge.save_stats(self.record)
        self.bridge.save_stats(dict(self.record, match_id="b"*32, shots=9, hits=2, winner=0, survived=False))
        records, _ = read_matches(self.game)
        self.assertEqual(summary(records)[0], ("2", "50,0%", "140", "4", "30,0%", "50,0%"))
        self.assertIn("Ничья", {r["result"] for r in records})

    def test_filters_and_reload(self):
        dialog = History(None, self.game, ui.MAP_NAMES)
        self.addCleanup(dialog.close)
        self.assertTrue(dialog.table.isHidden())
        self.bridge.save_stats(self.record)
        past = time.time() - 10 * 86400
        with patch.object(self.bridge.time, "time", return_value=past):
            self.bridge.save_stats(dict(self.record, match_id="b"*32, vehicle="ussr:T-34-85",
                                        mode="white_tiger", winner=1, shots=0, hits=0))
        dialog.reload()
        self.assertEqual(dialog.table.rowCount(), 2)
        self.assertEqual(dialog.table.item(0, 1).text(), "Победа")
        dialog.select(1)
        self.assertEqual(dialog.table.rowCount(), 2)
        dialog.tank.setCurrentIndex(dialog.tank.findData("ussr:T-34-85"))
        self.assertEqual(dialog.metrics[4].text(), "—")
        self.assertEqual(dialog.metrics[1].text(), "0,0%")
        dialog.period.setCurrentIndex(2)
        self.assertEqual(dialog.table.rowCount(), 0)
        dialog.tank.setCurrentIndex(0)
        self.assertEqual(dialog.table.rowCount(), 1)
        dialog.mode.setCurrentIndex(dialog.mode.findData("coop"))
        self.assertEqual(dialog.table.rowCount(), 0)
