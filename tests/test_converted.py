"""The depot in the chosen currency (backend/converted.py): cases worked out by hand, shared with the phone, and that nothing changes
in euro."""
import json
import os
import re
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from unittest import mock

from tests import ROOT, euro_answers, support

import converted
import currency
import database
import fx
import history
import main
import trade_history


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


def cases():
    with open(os.path.join(ROOT, "tests", "converted_cases.json"), encoding="utf-8") as f:
        return json.loads(re.sub(r'"@(-?\d+)"', lambda m: json.dumps(day(int(m[1]))), f.read().replace('\\"@-8\\"', "")))


class Converted(support.TempDb):
    def setUp(self):
        super().setUp()
        self.cases, self.rows = cases(), []
        for target, name, value in ((currency, "READY", True), (fx, "_renewed", lambda ccy: (self.rows, True)), (main, "position_market_closed", lambda isin: False),
                                    (main, "market_closed_today", lambda: False),
                                    (main, "get_portfolio_dividends", lambda p, table=None: {"annual_dividend_income": 0.0, "upcoming_dividends": []})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def like(self, got, want, at=""):
        """Every wanted key has the wanted value; None: it is not there."""
        if isinstance(want, dict):
            for k, v in want.items():
                self.like(got.get(k), v, f"{at}.{k}")
        elif isinstance(want, list):
            self.assertEqual(len(got), len(want), at)
            for i, w in enumerate(want):
                self.like(got[i], w, f"{at}[{i}]")
        elif isinstance(want, (int, float)) and not isinstance(want, bool):
            self.assertAlmostEqual(got, want, 6, at)
        else:
            self.assertEqual(got, want, at)

    def put(self, c):
        conn = database.get_connection()
        conn.execute("DELETE FROM transactions")
        conn.commit()
        conn.close()
        self.rows = c["rates"]
        currency.save(c["ccy"])
        database.set_setting("hist_baseline", json.dumps(c.get("first_seen", {})))
        for i, t in enumerate(c.get("transactions", [])):
            database.add_transaction({"broker": "B", "name": t["isin"], "order_no": f"n{i}", "total_amount": t["shares"] * t["price"], "source_file": None, **t})
        p = mock.patch.object(history, "known_splits", lambda position: [tuple(s) for s in c.get("splits", [])])
        p.start()
        self.addCleanup(p.stop)
        positions = [{"broker": "B", "symbol": p["isin"], "name": p["isin"], "currency": "EUR", "next_earnings_date": "2099-01-01", **p} for p in c.get("positions", [])]
        for told in (p for p in positions if "orig_rate" in p):
            database.save_position({"wkn": "", "day_change_percent": None, "day_change_amount": None, **told})
        return positions

    def test_depots(self):
        for c in self.cases["depots"]:
            with self.subTest(c["what"]):
                positions = self.put(c)
                table = converted.depot()
                self.assertEqual(converted.missing(), {"currency": c["ccy"], "day": c["missing"]} if "missing" in c else None)
                self.assertEqual(table is None, "missing" in c)
                got = main.calculate_portfolio_summary(positions, table=table)
                self.like(got["positions"], c["positions_want"])
                self.like(got["summary"], c.get("summary_want", {}))
                if "closed_want" in c:
                    self.like(sorted(trade_history.calculate_closed_trades(None, table)["closed_trades"], key=lambda x: -x["shares"]), c["closed_want"])
                if "costs_want" in c:
                    self.like(main._costs_yearly(converted.bookings(database.get_transactions(limit=None), table)), c["costs_want"])
                rate = main.currency_rate()
                self.assertEqual("missing" in rate, "missing" in c)

    def test_the_course_of_the_depot(self):
        c = self.cases["course"]
        self.put(c)
        made = {"txs": database.get_transactions(limit=None), "days": {day(-15): {"values": 1}, day(-3): {}, day(0): {}},
                "data": {"points": [{"date": d, "value": v} for d, v in c["points"]]}}
        got = history._in_currency(made, converted.depot())
        self.like(got["data"]["points"], c["want"])
        self.like([got["days"][day(-15)], got["days"][day(-3)]], [{"values": 1, "cost": 900, "cf": 900}, {"cost": 1428, "cf": 0}])
        self.assertIs(history._in_currency(made, None), made)

    def test_quotes_charts_and_comparison_lines(self):
        c = self.cases["quotes"]
        table = fx.Rates(c["ccy"], c["rates"])
        for s in c["stock"]:
            got = converted.stock(s["data"], table)
            self.like(got, s["want"], s["what"])
            self.like([p["close"] for p in got["chart_points"]], s["closes"], s["what"])
        for x in c["line"]:
            got = converted.line(x["data"], table)
            self.like([[p["close"] for p in got["points"]], got.get("currency")], [x["closes"], x["currency"]], x["what"])
        for euros, want in c["amount"]:
            self.assertEqual(converted.amount(euros, table), want)
        self.assertIs(converted.stock(c["stock"][0]["data"], None), c["stock"][0]["data"])
        self.assertIsNone(converted.stock(None, table))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_phone_calculates_the_same(self):
        res = subprocess.run(["node", "--test", "tests/js/converted.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class Euro(unittest.TestCase):
    def test_every_answer_is_what_it_was(self):
        with open(os.path.join(ROOT, "tests", "euro_answers.json"), encoding="utf-8") as f:
            want = json.load(f)
        got = euro_answers.checksums(euro_answers.answers())
        self.assertEqual({p for p in want if got.get(p) != want[p]}, set())

    def test_an_ai_gets_the_same_in_every_currency(self):
        compare = """
import currency, datetime, fx, ki_dashboard, mcp_server, re
sets = {**ki_dashboard.LOADERS, **{f.__name__: f for f in (mcp_server.depot_overview, mcp_server.depot_history, mcp_server.gains_by_stock, mcp_server.transactions,
    mcp_server.trading_behaviour, mcp_server.list_watchlists, mcp_server.list_alert_rules)}}
def told():
    out = {}
    for name, fn in sets.items():
        try: out[name] = re.sub('"updated": [0-9.]+', '', json.dumps(fn(), sort_keys=True, default=str))
        except Exception as e: out[name] = repr(e)
    return out
fx._renewed = lambda ccy: ([[str(datetime.date.today() - datetime.timedelta(days=n)), 2.0] for n in range(900, -1, -7)], True)
told()                                                                  # fills what is kept, "refreshing" is gone
euro = told()
currency.save("CHF")
assert main.get_portfolio()["summary"]["currency"] == "CHF"             # it really converts
francs = told()
wrong = [n for n in sets if euro[n] != francs[n]]
assert not wrong, wrong
assert sum(not v.startswith(("{", "[")) for v in euro.values()) <= 4, euro      # four want an argument
"""
        euro_answers.answers(prepare=compare, paths=[])


if __name__ == "__main__":
    unittest.main()
