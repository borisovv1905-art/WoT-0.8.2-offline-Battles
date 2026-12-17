import unittest
from server_bot_ai import BotPlanner


class RouteProgressTests(unittest.TestCase):
    def setUp(self):
        self.planner = BotPlanner()
        points = [(106, -403), (85, -242), (17, -70)]
        self.bot = dict(id=1, team=1, slot=1, profile={}, state=dict(x=100, z=-357),
                        route=dict(id="central_village", waypoints=[
                            dict(x=x, z=z) for x, z in points]))
        self.planner._route(self.bot, 0)

    def test_stalled_near_intermediate_point(self):
        self.bot["state"].update(x=55, z=-241)
        for t in range(1, 16):
            self.assertEqual(self.planner._route(self.bot, t)[1], 1)
        _, index, point, anchor = self.planner._route(self.bot, 16)
        self.assertEqual((index, point["z"], anchor["x"]), (2, -70, 55))
        self.assertEqual(self.planner._route(self.bot, 17)[3], anchor)

    def test_no_skip_at_spawn_or_while_making_progress(self):
        for t in range(25):
            self.assertEqual(self.planner._route(self.bot, t)[1], 1)
        for t in range(25, 55):
            self.bot["state"].update(x=85, z=-320+t)
            self.assertEqual(self.planner._route(self.bot, t)[1], 1)

    def test_deliberate_hold_resets_timer(self):
        self.bot["state"].update(x=55, z=-241)
        for t in range(1, 31):
            self.assertEqual(self.planner._route(self.bot, t, cruising=t != 15)[1], 1)
        self.assertEqual(self.planner._route(self.bot, 55)[1], 1)
