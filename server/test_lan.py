import json
import socket
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import lan_battle_server as lan


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.s = lan.BattleState()
        sender = patch.object(lan.Player, "start_sender")
        sender.start()
        self.addCleanup(sender.stop)

    def join(self, n):
        for i in range(n):
            player, error, _ = self.s.add_player(Mock(), ("127.0.0.1", i),
                dict(name="User%d" % i, vehicle="ussr:MS-1", event_hp=720))
            self.assertIsNone(error)
            self.assertIsNotNone(player)

    def ready(self):
        for pid in self.s.players:
            self.assertIsNone(self.s.change_room(pid, dict(action="ready", ready=True)))

    def settings(self, mode, bots, pid=1):
        return self.s.change_room(pid, dict(action="settings", mode=mode, bots=bots))

    def tiger(self, n=2):
        self.join(n)
        self.assertIsNone(self.settings("white_tiger", [5, 5]))
        self.ready()
        data, err = self.s.request_start(1)
        self.assertIsNone(err)
        self.assertEqual(data["map"], "02_malinovka")
        self.assertEqual(len(data["bots"]), 1)
        self.assertEqual({p["vehicle"] for p in data["players"]}, {"ussr:T-34-85"})
        self.assertEqual({p["team"] for p in data["players"]}, {1})
        bot = dict(data["bots"][0], x=0, y=0, z=100, yaw=0, world_pose=True)
        self.assertEqual(bot["max_health"], 15000)
        self.assertEqual(bot["vehicle"], "germany:PzVI_Tiger_P")
        self.assertTrue(self.s.update_bot_manifest(1, dict(round_id=self.s.round_id,
            manifest_nonce="test", bots=[bot], map_frame=dict(origin=[0, 0], axis=[0, 1]))))
        return bot

    def test_permissions(self):
        self.join(5)
        self.assertEqual(self.settings("coop", [1, 2], 2), "owner_only")
        self.assertEqual(self.s.request_start(2)[1], "owner_only")
        self.assertEqual(self.s.request_start(1)[1], "not_ready")
        self.assertEqual(self.settings("training", [-1, 3]), "invalid_bot_count")
        self.ready()
        self.s.remove_player(1)
        self.assertEqual(self.s.lobby_message()["owner"], 2)
        self.assertEqual(self.s.request_start(2)[1], "not_ready")

    def test_moderation(self):
        self.join(3)
        room = self.s.change_room
        for action in ("move", "kick", "transfer"):
            self.assertEqual(room(2, dict(action=action, target=1)), "owner_only")
            for target in (1, 99, True, [], None):
                self.assertEqual(room(1, dict(action=action, target=target)), "invalid_target")
        self.ready()
        team = 3 - self.s.players[2].team
        self.assertIsNone(room(1, dict(action="move", target=2, team=team)))
        self.assertEqual(self.s.players[2].team, team)
        self.assertFalse(any(p.lobby_ready for p in self.s.players.values()))
        self.assertIsNone(room(1, dict(action="transfer", target=2)))
        self.assertEqual(self.s.lobby_message()["owner"], 2)
        self.assertEqual(self.s.request_start(1)[1], "owner_only")
        self.assertEqual(self.settings("training", [0, 0]), "owner_only")
        self.assertIsNone(self.settings("coop", [0, 2], 2))
        self.assertEqual(room(2, dict(action="move", target=1, team=2)), "teams_locked")
        old = self.s.players[3]
        self.assertIsNone(room(2, dict(action="kick", target=3)))
        old.conn.shutdown.assert_called_once()
        self.assertNotIn(3, self.s.players)
        self.ready()
        self.assertIsNone(self.s.request_start(2)[1])
        self.assertEqual(room(2, dict(action="kick", target=1)), "not_waiting")

    def test_latency(self):
        self.join(2)
        with patch.object(self.s, "broadcast") as send:
            for invalid in (None, True, -1, 999999, "12"):
                self.s.report_latency(self.s.players[1], invalid)
            send.assert_not_called()
            self.s.report_latency(self.s.players[1], 25)
            self.s.report_latency(self.s.players[2], 0)
            send.assert_called_once_with(dict(type="latency", samples={"1": 25}))
            self.s.next_latency = 0
            self.s.report_latency(self.s.players[1], 20)
            send.assert_called_with(dict(type="latency", samples={"1": 20, "2": 0}))

    def test_training(self):
        self.join(2)
        self.settings("training", [0, 0])
        self.s.change_room(1, dict(action="team", team=2))
        self.s.change_room(2, dict(action="team", team=1))
        self.ready()
        self.assertEqual(self.s.request_start(1)[0]["bots"], [])

    def test_coop(self):
        self.join(10)
        self.settings("white_tiger", [0, 1])
        self.settings("coop", [6, 10])
        self.ready()
        self.assertEqual(self.s.request_start(1)[1], "team_full")
        self.settings("coop", [0, 10])
        self.ready()
        data, err = self.s.request_start(1)
        self.assertIsNone(err)
        self.assertEqual(len(data["bots"]), 10)
        self.assertEqual({p["vehicle"] for p in data["players"]}, {"ussr:MS-1"})

    def test_checkpoint_before_early_exit(self):
        self.join(2)
        self.ready()
        self.s.request_start(1)
        a, b = self.s.players.values()
        b.send = Mock()
        self.s._checkpoint(1)
        self.s._checkpoint(2)
        b.send.assert_called_once()
        self.s.update_input(1, dict(fire_seq=1))
        self.assertTrue(self.s.report_hit(1, dict(target=2, shot_seq=1, damage=1000)))
        self.s._checkpoint(3)
        checkpoint = b.send.call_args[0][0]
        self.assertEqual(checkpoint["type"], "match_progress")
        self.assertIsNone(checkpoint["winner"])
        self.assertFalse(checkpoint["survived"])
        self.assertEqual(checkpoint["participants"][0]["damage"], 1000)
        self.assertTrue(self.s.report_battle_result(1, dict(winner=a.team)))
        self.s._checkpoint(10)
        final = b.send.call_args[0][0]
        self.assertEqual(final["type"], "match_stats")
        self.assertEqual(final["match_id"], checkpoint["match_id"])

    def test_personal_stats(self):
        self.join(2)
        self.ready()
        self.s.request_start(1)
        a, b = self.s.players.values()
        a.send, b.send = Mock(), Mock()
        self.s.update_input(1, dict(fire_seq=3))
        hit = dict(target=2, shot_seq=1, damage=400)
        self.assertTrue(self.s.report_hit(1, hit))
        self.assertFalse(self.s.report_hit(1, hit))
        self.assertTrue(self.s.report_hit(1, dict(target=2, shot_seq=3, damage=4000)))
        self.assertFalse(self.s.report_battle_result(2, dict(winner=b.team)))
        self.assertTrue(self.s.report_battle_result(1, dict(winner=a.team)))
        self.assertFalse(self.s.report_battle_result(1, dict(winner=a.team)))
        a.send.assert_called_once()
        one, two = (p.send.call_args[0][0] for p in (a, b))
        self.assertEqual(one["match_id"], two["match_id"])
        self.assertEqual(one["team"], one["winner"])
        self.assertEqual((one["damage_players"], one["kills_players"]), (1000, 1))
        self.assertEqual((one["shots"], one["hits"]), (3, 2))
        self.assertEqual(two["damage_players"], 0)
        self.assertFalse(two["survived"])

    def test_scoreboard(self):
        bot = self.tiger(3)
        self.s.players[3].damage_bots = 200
        self.s.remove_player(3)
        self.s.update_bot_states(1, {"bots": [dict(bot, fire_seq=1, damage_dealt=720)]})
        self.assertTrue(self.s.report_bot_human_hit(1, dict(attacker_bot=bot["id"],
            target=2, shot_seq=1, damage=750, shot_result=2)))
        self.s.players[1].send = Mock()
        self.assertTrue(self.s.report_battle_result(1, dict(winner=2)))
        rows = self.s.players[1].send.call_args[0][0]["participants"]
        self.assertEqual(len(rows), 4)
        self.assertTrue(rows[0]["left"])
        self.assertEqual(rows[0]["damage"], 200)
        self.assertIsNone(rows[0]["survived"])
        self.assertEqual((rows[-1]["damage"], rows[-1]["kills"]), (720, 1))
        self.assertTrue(rows[-1]["bot"])
        for pid in (1, 2):
            self.s.remove_player(pid)
        self.assertFalse(self.s.left_results or self.s.bot_totals or self.s.bot_player_damage)

    def test_tiger_killed(self):
        bot = self.tiger(10)
        for i in (1, 2, 3):
            self.s.players[i].fire_seq = 1
            hit = dict(target=bot["id"], shot_seq=1, damage=5000)
            self.assertTrue(self.s.report_bot_hit(i, hit))
            self.assertFalse(self.s.report_bot_hit(i, hit))
        self.s.tick_once(1/30)
        self.assertEqual(self.s.battle_result["winner"], 1)
        self.assertEqual(sum(self.s.tiger_damage.values()), 15000)
        self.assertEqual(self.s.players[3].kills_bots, 1)
        self.assertEqual(self.s.players[1].kills_bots, 0)
        self.assertEqual(self.s.players[1].damage_bots, 5000)
        self.assertEqual(self.s.players[3].kills_players, 0)

    def test_tiger_reload_handoff(self):
        bot = self.tiger()
        def fire(pid, seq):
            self.s.update_bot_states(pid, {"bots": [dict(bot, fire_seq=seq)]})
            return self.s.bot_states[bot["id"]]["fire_seq"]
        self.assertEqual(fire(1, 1), 1)
        self.s.remove_player(1)
        self.assertEqual(fire(2, 2), 1)
        self.s.tiger_shot_at -= 15
        self.assertEqual(fire(2, 2), 2)
        self.s.players[2].health = 1000
        self.assertTrue(self.s.report_bot_human_hit(2, dict(attacker_bot=bot["id"],
            target=2, shot_seq=2, damage=170, shot_result=2)))
        self.assertEqual(self.s.players[2].health, 250)

    def test_timer(self):
        self.tiger(1)
        self.s.combat_end_at = time.monotonic() - 1
        self.s.tick_once(1/30)
        self.assertEqual(self.s.battle_result["winner"], 2)

    def test_rounds(self):
        for n in (2, 5, 10, 5, 2):
            self.join(n)
            self.ready()
            start, err = self.s.request_start(1)
            self.assertIsNone(err)
            lineup = start["bots"] + start["players"]
            self.assertEqual(len({(p["team"], p["slot"]) for p in lineup}), 30)
            self.assertEqual(self.s.add_player(Mock(), ("127.0.0.1", 0), {})[1], "battle_in_progress")
            for pid in list(self.s.players):
                self.s.remove_player(pid)
            self.assertEqual(self.s.phase, "waiting")


class TcpTests(unittest.TestCase):
    def test_exclusive_listener(self):
        with lan.ThreadedTCPServer(("127.0.0.1", 0), lan.ClientHandler) as first:
            with self.assertRaises(OSError):
                with lan.ThreadedTCPServer(first.server_address, lan.ClientHandler):
                    pass
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                with socket.socket() as legacy:
                    legacy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    with self.assertRaises(OSError):
                        legacy.bind(first.server_address)
        with lan.ThreadedTCPServer(first.server_address, lan.ClientHandler):
            pass

    def test_real_connections(self):
        for count in (2, 5, 10):
            with self.subTest(count=count), lan.ThreadedTCPServer(("127.0.0.1", 0), lan.ClientHandler) as server:
                state = lan.BattleState()
                server.game_server = SimpleNamespace(state=state)
                thread = threading.Thread(target=server.serve_forever, args=(0.03,), daemon=True)
                thread.start()
                clients = []
                def send(f, **data):
                    f.write((json.dumps(data) + "\n").encode())
                def receive(f, kind):
                    for _ in range(100):
                        obj = json.loads(f.readline())
                        if obj["type"] == kind:
                            return obj
                    self.fail(kind)
                try:
                    with socket.create_connection(server.server_address, timeout=3) as probe:
                        with probe.makefile("rwb", buffering=0) as stream:
                            send(stream, type="status")
                            status = receive(stream, "status")
                            self.assertEqual(status["protocol"], lan.PROTOCOL_VERSION)
                            self.assertEqual(status["client_build"], lan.CLIENT_BUILD)
                            self.assertEqual(status["players"], 0)
                            self.assertEqual(state.next_id, 1)
                    for i in range(count):
                        sock = socket.create_connection(server.server_address, timeout=3)
                        f = sock.makefile("rwb", buffering=0)
                        clients.append((sock, f))
                        send(f, type="hello", protocol=9, client_build=lan.CLIENT_BUILD, name="P%d" % i)
                        self.assertEqual(receive(f, "welcome")["player_id"], i+1)
                    if count == 2:
                        first, second = (pair[1] for pair in clients)
                        send(first, type="ping", seq=1, rtt_ms=23)
                        self.assertEqual(receive(second, "latency")["samples"], {"1": 23})
                        send(first, type="room", action="transfer", target=2)
                        self.assertEqual(receive(second, "roster")["owner"], 2)
                        send(second, type="room", action="kick", target=1)
                        self.assertEqual(len(receive(second, "roster")["players"]), 1)
                        while first.readline():
                            pass
                        # Reconnect and play with the new owner.
                        sock = socket.create_connection(server.server_address, timeout=3)
                        f = sock.makefile("rwb", buffering=0)
                        clients.append((sock, f))
                        send(f, type="hello", protocol=9, client_build=lan.CLIENT_BUILD, name="back")
                        self.assertEqual(receive(f, "welcome")["player_id"], 3)
                        old_sock, old_stream = clients.pop(0)
                        old_stream.close()
                        old_sock.close()
                    for _, f in clients:
                        send(f, type="room", action="ready", ready=True)
                    first = clients[0][1]
                    for _ in range(2 * count + 1):
                        roster = receive(first, "roster")["players"]
                        if len(roster) == count and all(p["ready"] for p in roster):
                            break
                    send(first, type="start_battle")
                    for _, f in clients:
                        self.assertEqual(len(receive(f, "battle_start")["players"]), count)
                    state.tick_once(1/30)
                    for _, f in clients:
                        self.assertEqual(len(receive(f, "snapshot")["players"]), count)
                    self.assertTrue(state.report_battle_result(state.bot_authority_id, dict(winner=0)))
                    records = [receive(f, "match_stats") for _, f in clients]
                    self.assertEqual(len({r["match_id"] for r in records}), 1)
                    self.assertEqual(len({r["player_id"] for r in records}), count)
                    self.assertTrue(all(r["winner"] == 0 for r in records))
                finally:
                    for sock, f in clients:
                        f.close()
                        sock.close()
                    server.shutdown()
                    thread.join()


if __name__ == "__main__":
    unittest.main()
