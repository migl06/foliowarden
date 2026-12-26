"""Sim-Depot "today": empty when nothing trades, otherwise only today's movement, also when the value history misses days."""
import os
import subprocess
from datetime import date
from unittest import mock

import ki_dashboard
import sim_account
import simulation
from tests import support

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPED = {"AAA": "USXXXXXXXXX1"}  # invented: a US stock listed on Tradegate
UNIVERSE = [{"symbol": "AAA", "ccy": "EUR"}, {"symbol": "BBB", "ccy": "EUR"}]


def pos(symbol, shares, price, day_pct):
    return {"symbol": symbol, "name": symbol, "shares": shares, "price": price, "day_pct": day_pct, "avg_price": 90.0,
            "cost": shares * 90.0, "weight_pct": 50.0, "sector": "Tech", "opened_date": "2026-12-01"}


def entry(kind, symbol, shares, price, day, amount=None):
    amount = shares * price * (-1 if kind == "BUY" else 1) if amount is None else amount
    return {"kind": kind, "symbol": symbol, "shares": shares, "price": price, "amount": amount, "date": day}


class SimDayChange(support.TempDb):
    def setUp(self):
        super().setUp()
        for target, name, value in ((sim_account.rulebook, "tradegate_isin", lambda: MAPPED), (sim_account, "_earnings", lambda s: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def on(self, day, positions, entries=()):
        view = {"positions": positions, "summary": {k: 0.0 for k in (
            "cash", "invested_value", "start_capital", "realized", "return_eur", "return_pct", "benchmark_return_pct", "vs_benchmark_pct")}
            | {"benchmark_name": "Index", "total_value": 10000.0}}
        with mock.patch.object(simulation, "_today", lambda: day):
            shown = sim_account._portfolio(view, list(entries))["positions"]
            return shown, sim_account._day_change(view, list(entries), UNIVERSE, day)

    def test_christmas_eve_counts_for_the_us_stock_only(self):
        shown, change = self.on(date(2026, 12, 24), [pos("AAA", 10, 102.0, 2.0), pos("BBB.DE", 5, 50.0, 3.0)])
        self.assertEqual(shown[0]["day_change_total"], 20.0)
        self.assertIsNone(shown[1]["day_change_total"])
        self.assertAlmostEqual(change, 20.0)

    def test_no_day_change_on_closed_days(self):
        for day in (date(2026, 12, 25), date(2026, 12, 26)):
            positions = [pos("AAA", 10, 102.0, 2.0), pos("CCC", 1, 10.0, 1.0)]
            shown, change = self.on(day, positions)
            self.assertIsNone(change, day)
            for p in shown:
                self.assertEqual((p["day_change_amount"], p["day_change_percent"], p["day_change_total"], p["sim"]["day_pct"]),
                                 (None, None, None, None), day)
            self.assertEqual(positions[0]["day_pct"], 2.0)  # the view itself is not changed
            self.assertIsNone(self.on(day, [])[1])

    def test_buys_sells_and_dividends_of_today(self):
        day = date(2026, 12, 28)
        entries = [entry("DIV", "AAA", 10, 0.5, "2026-12-28"), entry("SELL", "BBB", 4, 55.0, "2026-12-28"),
                   entry("BUY", "AAA", 2, 101.0, "2026-12-28"), entry("BUY", "AAA", 8, 80.0, "2026-12-01")]
        with mock.patch.object(simulation, "_live", lambda sym, ccy, **kw: {"prev_close": 50.0}):
            shown, change = self.on(day, [pos("AAA", 10, 102.0, 2.0)], entries)
        self.assertEqual(shown[0]["day_change_total"], 8 * 2.0 + 2 * 1.0)
        self.assertAlmostEqual(change, 16.0 + 2.0 + 4 * 5.0 + 5.0)

    def test_account_after_a_gap_in_the_history(self):
        self.start_run()
        self.buy(symbol="AAA", shares=10, price=100.0)
        quote = {"price": 120.0, "prev_close": 118.0, "day_pct": (120 / 118 - 1) * 100, "time": 4e9}
        history = {"points": [{"date": "2026-12-23", "value": 9000.0, "benchmark": None}]}  # 24.12. is missing
        with mock.patch.object(simulation, "_today", lambda: date(2026, 12, 28)), \
                mock.patch.object(simulation, "_live", lambda *a, **kw: quote), \
                mock.patch.dict(simulation._QUOTE_CACHE, {"AAA": quote}), \
                mock.patch.object(simulation, "equity_curve", lambda rid: history):
            s = sim_account.account(with_tick=False)["portfolio"]["summary"]
        self.assertEqual(s["day_change_amount"], 20.0)
        self.assertEqual(s["day_change_percent"], round(20 / (s["total_value"] - 20) * 100, 2))

    def test_dashboard_number_shows_a_dash(self):
        card = ki_dashboard.check(ki_dashboard._block_card("sim_heute"))
        out = ki_dashboard.calculate(card, lambda source: [{"name": "AAA", "day_change": None}])
        self.assertEqual(out["rows"], [{"value": None}])

    def test_phone_copy(self):
        res = subprocess.run(["node", "--test", "tests/js/sim_day.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
