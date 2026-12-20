import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import launcher as ui
from career import BattleDetails, career, leaders, participants, trend, achievements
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

    def test_early_hangar_result(self):
        from types import SimpleNamespace
        progress = dict(self.record, player_id=1, round_id=3, winner=None, survived=False,
                        vehicle="ussr:Object252", map="06_ensk", shots=9, hits=9,
                        damage_players=0, damage_bots=2670, kills_players=0, kills_bots=1)
        client = SimpleNamespace(player_id=1, round_id=2, phase="battle", match_progress=progress)
        self.bridge.save_local_result(client, 2)
        self.assertFalse(self.folder.exists())
        client.round_id = 3
        self.bridge.save_local_result(client, 2)
        self.bridge.save_local_result(client, 2)
        records, skipped = read_matches(self.game)
        self.assertEqual((len(records), skipped), (1, 0))
        self.assertEqual((records[0]["damage"], records[0]["source"]), (2670, "local"))
        self.bridge.save_stats(dict(progress, winner=1))
        self.bridge.save_local_result(client, 2)
        records, _ = read_matches(self.game)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["winner"], 1)
        self.assertNotIn("source", records[0])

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

    def test_scoreboard_and_mvp(self):
        player = dict(id=1, name="Tank", vehicle="ussr:MS-1", damage=140,
                      kills=2, team=2, bot=False, survived=True, left=False)
        rival = dict(player, id=2, team=1, name="Other")
        bot = dict(rival, bot=True, damage=5000)
        rows = [player, rival, bot, dict(player, left=True, damage=9999, id=3)]
        self.assertEqual(leaders(rows), [player, rival])
        self.assertEqual(leaders([dict(player, damage=0)]), [])
        self.assertEqual(leaders([player, dict(rival, kills=1)]), [player])
        self.bridge.save_stats(dict(self.record, player_id=1, participants=rows))
        dialog = History(None, self.game, ui.MAP_NAMES)
        self.addCleanup(dialog.close)
        r = dialog.records[0]
        self.assertEqual(career([r])["mvp"], 1)
        self.assertEqual(participants(dict(r, player_id=[])), [])
        self.assertEqual(participants(dict(r, participants=rows + [player])), [])
        view = BattleDetails(dialog, r, "Карта")
        self.assertEqual(view.table.rowCount(), 4)
        self.assertEqual(BattleDetails(dialog, dict(r, participants=[]), "Карта").table.rowCount(), 1)

    def test_trends_and_medals(self):
        row = dict(self.record, damage=3000, kills=3, mode="white_tiger")
        rows = [row]*3 + [dict(row, winner=0)] + [row]*7
        info = career(rows)
        self.assertEqual(info["streak"], 7)
        self.assertEqual(info["favorite"], "MS-1")
        self.assertEqual(sum(a[2] for a in achievements(rows, info)), 5)
        self.assertEqual(trend(rows)[-1], (3000, 100, 90))
        self.assertEqual(trend([dict(row, shots=0, hits=0)])[0][1], None)
        self.assertEqual(trend([dict(row, hits=0, shots=9), row])[-1][1], 10)

    def test_profile_and_graph(self):
        dialog = History(None, self.game, ui.MAP_NAMES)
        self.addCleanup(dialog.close)
        dialog.select(3)
        profile = dialog.profile
        profile.name.setText("Танкист")
        profile.save()
        image = ui.QPixmap(48, 32)
        image.fill(ui.QColor("red"))
        path = str(self.game / "test.png")
        self.assertTrue(image.save(path))
        self.assertTrue(profile.set_image(path))
        self.assertEqual(ui.QPixmap(str(profile.picture)).width(), 192)
        self.bridge.save_stats(self.record)
        second = History(None, self.game, ui.MAP_NAMES)
        self.addCleanup(second.close)
        self.assertEqual(second.profile.name.text(), "Танкист")
        second.select(2)
        self.assertEqual(second.graph.points, [(140, 100, 100)])
        self.assertFalse(second.graph.grab().isNull())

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
