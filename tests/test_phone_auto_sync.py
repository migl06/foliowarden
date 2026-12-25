"""The automatic phone sync: the PC's "has anything changed" answer, and the phone's side (node, tests/js/)."""
import os
import shutil
import subprocess
import unittest

from tests import ROOT

import database
import main
import watchlists


class PcSide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database.init_db()
        main.advisor.init_alerts_table()
        main.simulation.init_sim_tables()

    def test_full_package_only_when_something_changed(self):
        first = main._phone_sync({})   # an older app: no "have", gets everything
        self.assertEqual(first["data"]["app"], "DepotLive")
        stamp = first["stamp"]
        self.assertIn("data", main._phone_sync({}))
        again = main._phone_sync({"have": stamp})
        self.assertTrue(again["unchanged"])
        self.assertNotIn("data", again)

        database.set_setting("fx_last_USD", 1.1)   # a cache of the PC, not news for the phone
        self.assertTrue(main._phone_sync({"have": stamp}).get("unchanged"))

        database.set_setting("broker_last_sync", '{"Musterbroker": "24.12.2026 12:00"}')   # a broker fetch
        news = main._phone_sync({"have": stamp})
        self.assertIn("data", news)
        self.assertGreater(news["depot_at"], 0)

        stamp = news["stamp"]
        watchlists.add_item("Test", "ABC.DEMO")   # edited on the PC
        news = main._phone_sync({"have": stamp})
        self.assertIn("data", news)

        stamp = news["stamp"]   # edited on the phone: merged, and the phone gets the result
        theirs = {"lists": [{"id": "handy", "name": "Handy", "updated_at": "2026-12-24T10:00:00.000Z", "items": []}]}
        news = main._phone_sync({"have": stamp, "watchlists": theirs})
        self.assertIn("handy", [w["id"] for w in news["data"]["watchlists"]["lists"]])
        self.assertTrue(main._phone_sync({"have": news["stamp"], "watchlists": theirs}).get("unchanged"))


class PhoneSide(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_widget_holidays(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "trading_calendar.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_logic(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "auto_sync.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
