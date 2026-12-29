"""The values of the AI cards for the phone: in the package, limited in time and size, and nothing for an older app."""
import json
import os
import shutil
import subprocess
import threading
import time
import unittest
from unittest import mock

from tests import ROOT, support

import dashboards
import database
import ki_dashboard as ki
import ki_phone
import main
import phone_state
from tests.test_ki_dashboard import DATA, card, stored

ALL = {"hash": None, "saved_at": None, "late": False}     # what an app without values says
QUERY = {"title": "q", "kind": "bar", "source": "sql", "width": 2,
         "views": [{"name": "", "sql": "SELECT name, profit FROM positions", "columns": [{"label": "n", "type": "text"}, {"label": "p", "type": "eur"}]}]}


class PcSide(support.TempDb):
    def setUp(self):
        super().setUp()
        main.advisor.init_alerts_table()
        self.rows = dict(DATA)
        self.asked = []
        ki_phone._loading.clear()
        ki_phone._size = 0
        self.addCleanup(ki_phone._loading.clear)
        p = mock.patch.object(ki, "_reader", lambda: self.read)
        p.start()
        self.addCleanup(p.stop)

    def read(self, source):
        self.asked.append(source)
        rows = self.rows[source]
        return rows() if callable(rows) else rows

    def save(self, *cards, depot="real"):
        """Written directly: a stored card may no longer pass the check."""
        dashboards.migrate()
        store = json.loads(database.get_setting("dashboards"))
        store["depots"][depot] = [{"id": "a", "name": "A", "cards": list(cards)}]
        database.set_setting("dashboards", json.dumps(store))

    def sync(self, theirs=ALL, **request):
        return main._phone_sync({"ki_values": theirs, **request})

    def values(self, theirs=ALL):
        return {c["card"]["title"]: c["value"] for c in self.sync(theirs)["ki_values"]["cards"]}

    def test_the_package_has_the_values_of_all_depots(self):
        self.save(stored("a", title="real"), stored("b", title="real"))      # the same card twice
        self.save(stored("a", title="sim", kind="number", label=""), stored("q", title="q") | {"ki": QUERY}, depot="sim")
        before = time.time() * 1000 - 1
        part = self.sync()["ki_values"]
        self.assertEqual([c["card"]["title"] for c in part["cards"]], ["real", "sim", "q"])
        got = {c["card"]["title"]: c["value"] for c in part["cards"]}
        self.assertEqual(got["real"]["rows"][0], {"name": "Veilchen Inc.", "profit": 40.0})
        self.assertEqual(got["sim"]["rows"], [{"value": 0.0}])
        self.assertEqual(len(got["q"]["rows"]), 3)
        self.assertTrue(all(before <= c["saved_at"] <= time.time() * 1000 for c in part["cards"]))
        self.assertFalse(part["late"])

    def test_an_older_app_gets_nothing_and_costs_nothing(self):
        self.save(stored("a"))
        for reply in (main._phone_sync({}), main._phone_sync({"ki_values": "x"})):
            self.assertIn("data", reply)
            self.assertNotIn("ki_values", reply)
        self.assertEqual(self.asked, [])

    def test_a_broken_card_or_source_only_loses_its_own_value(self):
        def fail():
            raise OSError("offline")
        self.rows.update(history=fail, months=[{"month": "2026-01", "gain": float("nan"), "twr": 1.0}])
        damaged = [{"id": f"d{i}", "type": "ki", "span": 2, "ki": {"title": f"d{i}", **bad}} for i, bad in enumerate(
            ({}, {"source": []}, {"source": "sql", "views": None}, {"source": "sql", "tables": [[]], "views": [1], "kind": "bar"},
             card(title="d4", filters=[1])))]
        self.save(stored("h", title="h", kind="number", label="", source="history"), *damaged, stored("ok", title="ok"),
                  stored("nan", title="nan", source="months", label="month", kind="table", fields=["gain", "twr"]))
        got = self.values()
        self.assertTrue(got["h"]["late"])                          # may work next time: an older value stays
        for i in range(5):
            self.assertIn("error", got[f"d{i}"])
            self.assertNotIn("late", got[f"d{i}"])
        self.assertEqual(len(got["ok"]["rows"]), 3)
        self.assertIsNone(got["nan"]["rows"][0]["gain"])

    def test_a_slow_card_holds_nothing_up_and_is_asked_only_once(self):
        gate = threading.Event()
        self.addCleanup(gate.set)

        def slow():
            gate.wait(30)
            return DATA["history"]
        self.rows["history"] = slow
        self.save(stored("h", title="h", kind="number", label="", source="history"), stored("ok", title="ok"))
        with mock.patch.object(ki_phone, "BUDGET_S", 1):
            start = time.monotonic()
            first = self.sync()["ki_values"]
            again = self.sync()["ki_values"]
            self.assertLess(time.monotonic() - start, 6)
        for part in (first, again):
            self.assertTrue(part["late"])
            self.assertTrue(part["cards"][0]["value"]["late"])
            self.assertEqual(len(part["cards"][1]["value"]["rows"]), 3)
        self.assertEqual(self.asked.count("history"), 1)
        gate.set()
        ki_phone._loading["history"].result(5)
        self.assertEqual(self.values()["h"]["rows"], [{"value": 40.0}])    # what came too late serves the next sync
        self.assertEqual(self.asked.count("history"), 1)

    def test_big_cards_stay_on_the_pc(self):
        self.save(stored("a", title="a"), stored("b", title="b", kind="number", label=""), stored("c", title="c", limit=1))
        with mock.patch.object(ki_phone, "MAX_CARD", 280):
            got = self.values()
        self.assertEqual((set(got["a"]), len(got["b"]["rows"])), ({"error"}, 1))
        with mock.patch.object(ki_phone, "MAX_TOTAL", len(json.dumps(self.values()["a"])) + 10):
            got = self.values()
        self.assertEqual((len(got["a"]["rows"]), set(got["b"]), set(got["c"])), (3, {"error"}, {"error"}))

    def test_a_failure_of_all_does_not_stop_the_sync(self):
        with mock.patch.object(ki_phone, "values", side_effect=RuntimeError):
            reply = self.sync()
        self.assertIn("data", reply)
        self.assertNotIn("ki_values", reply)

    def test_new_values_alone_go_along_without_the_package(self):
        self.save(stored("a", title="a"))
        first = self.sync()
        stamp, part = first["stamp"], first["ki_values"]
        young = {k: part[k] for k in ("hash", "saved_at", "late")}
        old = {**young, "saved_at": part["saved_at"] - ki_phone.RENEW_S * 1000 - 1000}
        self.asked.clear()
        reply = self.sync(young, have=stamp)
        self.assertTrue(reply["unchanged"])
        self.assertNotIn("ki_values", reply)
        self.assertEqual(self.asked, [])
        self.assertIn("ki_values", self.sync({**young, "late": True}, have=stamp))   # something was missing: at once
        same = self.sync(old, have=stamp)["ki_values"]
        self.assertNotIn("cards", same)
        self.assertEqual(len(same["times"]), 1)
        self.rows["positions"] = [dict(p, profit=1.0) for p in DATA["positions"]]
        self.assertEqual(phone_state.stamp()[0], stamp)              # prices are no news for the depot
        reply = self.sync(old, have=stamp)
        self.assertNotIn("data", reply)
        self.assertEqual(reply["ki_values"]["cards"][0]["value"]["rows"][0]["profit"], 1.0)
        with mock.patch.object(ki_phone, "SMALL", 10):               # big: once a day, and calculated no more often
            self.asked.clear()
            self.assertNotIn("ki_values", self.sync(old, have=stamp))
            self.assertEqual(self.asked, [])
            self.assertIn("ki_values", self.sync({**old, "saved_at": old["saved_at"] - ki_phone.DAY_S * 1000}, have=stamp))
            self.assertIn("ki_values", self.sync(ALL, have=stamp))   # an app that has none yet
        self.save(stored("a", title="other"))
        self.assertIn("data", self.sync(young, have=stamp))          # a changed card: everything

    def test_values_are_in_no_backup(self):
        self.save(stored("a"))
        self.assertNotIn("ki_values", main.backup_export())


class PhoneSide(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_logic(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "ki_values.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
