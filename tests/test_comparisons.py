"""The list of comparisons: who keeps the old view, what may be stored, and the lines of the chart."""
import json
import shutil
import subprocess
import unittest
from unittest import mock

from tests import ROOT, support

import comparisons
import database
import history

BOOKED = {"broker": "Beispielbank", "isin": "XX0000000001", "name": "Muster AG", "type": "BUY", "shares": 1, "price": 10,
          "total_amount": 10, "date": "02.03.2026",
          "fees": 0, "taxes": 0, "order_no": "", "source_file": ""}


class Comparisons(support.TempDb):
    def layout(self):
        return json.loads(database.get_setting("ui_config", "") or "null")

    def test_a_new_user_starts_with_an_index_and_an_interest_rate(self):
        self.assertTrue(comparisons.migrate())
        got = comparisons.config()
        self.assertFalse(got["classic"])
        self.assertEqual([i["id"] for i in got["items"]], ["msci_world", "deposit"])
        self.assertIsNone(self.layout())
        database.add_transaction(dict(BOOKED))   # what comes later doesn't turn them into an old user
        self.assertFalse(comparisons.migrate())
        self.assertFalse(comparisons.config()["classic"])

    def test_a_user_from_before_keeps_everything_also_what_was_only_the_default(self):
        database.add_transaction(dict(BOOKED))
        comparisons.migrate()
        got = comparisons.config()
        self.assertTrue(got["classic"])
        self.assertEqual([i["id"] for i in got["items"]], [i["id"] for i in comparisons.DATA["catalog"]])
        self.assertEqual([i["id"] for i in got["items"] if i["chart"]], ["dax", "sp500", "msci_world"])
        self.assertEqual(self.layout(), comparisons.DATA["classic_layout"])

    def test_a_saved_layout_stays(self):
        database.add_transaction(dict(BOOKED))
        mine = json.dumps({"version": 2, "views": [{"id": "a", "name": "Meins", "widgets": []}]})
        database.set_setting("ui_config", mine)
        comparisons.migrate()
        self.assertEqual(database.get_setting("ui_config"), mine)

    def test_save_keeps_only_what_can_be_computed(self):
        rate = {"id": "r", "name": "Festgeld", "source": {"type": "rate", "rate": 2.5}, "chart": True}
        bad = [{"id": "real", "name": "x", "source": {"type": "ecb_deposit"}}, {"id": "a", "name": "", "source": {"type": "ecb_deposit"}},
               {"id": "b", "name": "x", "source": {"type": "price", "symbol": "a b/../c"}},
               {"id": "c", "name": "x", "source": {"type": "rate", "rate": 900}}, dict(rate, name="zweimal")]
        got = comparisons.save([rate, *bad])
        self.assertEqual([i["id"] for i in got["items"]], ["r"])
        self.assertEqual(comparisons.save([])["items"], [])   # an emptied list stays empty
        self.assertEqual(comparisons.config()["items"], [])

    def test_the_newer_list_of_the_phone_wins(self):
        mine = comparisons.save(comparisons.presets(False))
        comparisons.merge({"updated_at": "", "items": []})
        self.assertEqual(len(comparisons.config()["items"]), 2)
        comparisons.merge({"updated_at": mine["updated_at"] + "z", "items": []})
        self.assertEqual(comparisons.config()["items"], [])

    def test_an_unknown_line_is_never_another_index(self):
        with mock.patch.object(history.yf, "Ticker", side_effect=AssertionError("nothing to fetch")):
            self.assertEqual(history.get_benchmark_history("s_GONE")["points"], [])
            self.assertEqual(history.get_benchmark_history("deposit")["points"], [])

    def test_a_price_in_another_currency_becomes_euros(self):
        import pandas as pd

        def frame(values):
            return pd.DataFrame({"Close": values}, index=pd.to_datetime(["2026-01-02", "2026-01-05"]))
        comparisons.save([{"id": "s_X", "name": "X", "chart": True, "source": {"type": "price", "symbol": "X", "ccy": "USD"}}])
        history._BENCHMARK_CACHE.clear()
        self.addCleanup(history._BENCHMARK_CACHE.clear)
        with mock.patch.object(history.yf, "Ticker",
                               lambda s: mock.Mock(history=lambda **k: frame([2.0, 4.0] if s == "EURUSD=X" else [10.0, 30.0]))):
            self.assertEqual([p["close"] for p in history.get_benchmark_history("s_X")["points"]], [5.0, 7.5])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_phone_logic(self):
        res = subprocess.run(["node", "--test", "tests/js/comparisons.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-4000:] + res.stderr[-2000:])
        mine = comparisons.presets(True), comparisons.presets(False)
        out = subprocess.run(["node", "tests/js/comparisons.test.mjs", "presets"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(json.loads(out.stdout.splitlines()[0]), [*mine])
