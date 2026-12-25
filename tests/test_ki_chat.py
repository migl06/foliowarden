"""The question panel: what the tools hand out, and that an answer can only point at rows and places that exist."""
import unittest
from unittest import mock

import ki_chat
import ki_dashboard

POINTS = [{"date": "2026-01-02", "value": 1010.0, "profit": 10.0, "twr": 1.0},
          {"date": "2026-01-05", "value": 990.0, "profit": -10.0, "twr": -1.0},
          {"date": "2026-01-06", "value": 1040.0, "profit": 40.0, "twr": 4.0}]
SIM = {"portfolio": {"positions": [], "summary": {}}, "history": {"points": POINTS}, "sim": {"run": {"run_id": 1}}}


class Chat(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(ki_dashboard.LOADERS, {"history": lambda: {"points": POINTS}, "sim": lambda book, run=None: SIM})
        p.start()
        self.addCleanup(p.stop)
        self.s = ki_chat.Session()

    def test_worst_day_is_the_change_of_that_day(self):
        got = self.s.query("echtgeld", "tage", sortiere="tag_gewinn", absteigend=False, limit=1)
        self.assertEqual((got["zeilen"][0]["datum"], got["zeilen"][0]["tag_gewinn"]), ("2026-01-05", -20.0))
        self.assertEqual(got["summen"]["tag_gewinn"]["summe"], 40.0)
        self.assertNotIn("summe", got["summen"]["depotwert"])   # a state is not added up
        self.assertEqual(self.s.rows["z1"]["target"], {"tab": "dashboard", "sub": "", "key": "day:2026-01-05", "account": "real", "run": None})

    def test_sim_depot_loads_inside_the_query(self):
        self.assertEqual(self.s.query("ki", "tage")["treffer"], 3)

    def test_only_existing_places_are_shown(self):
        self.assertEqual(ki_chat._resolve("regeln", "ki", {})["account"], "sim")
        self.assertEqual(ki_chat._resolve("regeln@ki", "echtgeld", {})["account"], "sim")
        self.assertIsNone(ki_chat._resolve("regeln", "echtgeld", {}))
        self.assertIsNone(ki_chat._resolve("irgendwo", "ki", {}))

    def test_tool_needs_a_running_question(self):
        with self.assertRaises(ki_dashboard.AskError):
            ki_chat.tool("falsch", "daten", {})


if __name__ == "__main__":
    unittest.main()
