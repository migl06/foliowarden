"""Dividends in the Sim-Depot: credited on the ex-date like at a broker, only to whoever held at the close before it,
once per stock and ex-date, and only from the moment the rule is on."""
from datetime import date, datetime
from unittest import mock

import pandas as pd

import simulation
from tests.support import TempDb

TODAY = date(2026, 11, 25)


class DividendTests(TempDb):
    def setUp(self):
        super().setUp()
        self.divs = {}
        for name, fn in (("_today", lambda: TODAY),
                         ("_now", lambda: datetime(2026, 11, 25, 12, 0, tzinfo=simulation.BERLIN)),
                         ("_bars_intraday_eur", lambda *a, **k: None), ("_live", lambda *a, **k: None),
                         ("market_open", lambda *a, **k: False), ("_dividends", lambda sym: self.divs.get(sym, [])),
                         ("_fx_daily", lambda ccy, start: pd.Series({date(2026, 11, 18): 1.20, date(2026, 11, 19): 1.25}))):
            p = mock.patch.object(simulation, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def divs_in_ledger(self):
        return [r for r in self.rows() if r["kind"] == "DIV"]

    def test_only_shares_held_before_the_ex_date_get_it_once(self):
        self.start_run()
        self.buy(symbol="AAA", shares=10, date="2026-11-11")
        self.buy(symbol="AAA", shares=5, date="2026-11-20")      # bought on the ex-date: not entitled
        self.divs["AAA"] = [(date(2026, 11, 11), 1.0), (date(2026, 11, 20), 0.5)]   # first one: ex-date = buy day
        cash0 = simulation._replay(self.rows())["cash"]
        simulation.tick()
        simulation.tick()                                          # idempotent
        d = self.divs_in_ledger()
        self.assertEqual([(r["eff_date"], r["shares"], r["amount"]) for r in d], [("2026-11-20", 10.0, 5.0)])
        st = simulation._replay(self.rows())
        self.assertAlmostEqual(st["cash"], cash0 + 5.0)
        self.assertEqual(st["dividends"], 5.0)
        self.assertEqual(st["positions"]["AAA"]["dividends"], 5.0)
        self.assertTrue(simulation.verify_chain()["ok"])

    def test_sold_before_the_ex_date_gets_nothing_sold_on_it_still_does(self):
        self.start_run()
        self.buy(symbol="CCC", date="2026-11-11")
        self.sell(symbol="CCC", date="2026-11-19")
        self.buy(symbol="DDD", date="2026-11-11")
        self.sell(symbol="DDD", date="2026-11-20")                 # e.g. stopped out by the ex-date gap
        self.divs.update({"CCC": [(date(2026, 11, 20), 1.0)], "DDD": [(date(2026, 11, 20), 1.0)]})
        simulation.tick()
        self.assertEqual([r["symbol"] for r in self.divs_in_ledger()], ["DDD"])

    def test_foreign_currency_uses_the_rate_of_the_ex_date(self):
        self.start_run()
        self.ledger_add([{"run_id": 1, "kind": "BUY", "eff_date": "2026-11-11", "symbol": "USX", "name": "USX", "sector": "Tech",
                          "shares": 4.0, "price": 100.0, "amount": -400.0, "stop": 90.0, "data": {"ccy": "USD", "reason": "test"}}])
        self.divs["USX"] = [(date(2026, 11, 19), 1.0)]
        simulation.tick()
        d = self.divs_in_ledger()[0]
        self.assertEqual(d["amount"], 3.2)                         # 4 x 1 $ / 1.25 $ per EUR

    def test_runs_without_the_rule_get_none_and_switching_it_on_counts_from_that_day(self):
        R = simulation.default_rules()
        R.pop("credit_dividends")
        self.ledger_add([{"run_id": 1, "kind": "START", "eff_date": "2026-11-10", "amount": 10000.0,
                          "data": {"rules": R, "rules_text": [], "benchmark_price": 100.0}}])
        self.buy(symbol="AAA", date="2026-11-11")
        self.divs["AAA"] = [(date(2026, 11, 13), 1.0), (date(2026, 11, 19), 1.0)]
        simulation.tick()
        self.assertEqual(self.divs_in_ledger(), [])
        before = simulation._replay(self.rows())
        self.assertNotIn("dividends", before)                      # old runs replay exactly as before
        self.ledger_add([{"run_id": 1, "kind": "RULES", "eff_date": "2026-11-18",
                          "data": {"changes": {"credit_dividends": True}, "before": {"credit_dividends": None}, "reason": "Test"}}])
        simulation.tick()
        self.assertEqual([r["eff_date"] for r in self.divs_in_ledger()], ["2026-11-19"])

    def test_rule_can_be_switched_on_in_a_running_simulation(self):
        R = simulation.default_rules()
        R.pop("credit_dividends")
        self.ledger_add([{"run_id": 1, "kind": "START", "eff_date": "2026-11-10", "amount": 10000.0,
                          "data": {"rules": R, "rules_text": [], "benchmark_price": 100.0}}])
        simulation.change_rules({"credit_dividends": True, "version": 5}, "Dividenden wie beim Broker gutschreiben")
        st = simulation._replay(self.rows())
        self.assertTrue(st["rules"]["credit_dividends"])
        self.assertIn("Dividenden schreibt die App", " ".join(simulation.rules_text(st["rules"])))


class PayoffTests(TempDb):
    def test_needed_win_rate_from_closed_trades(self):
        R = simulation.default_rules()
        closed = [{"profit": 40.0, "profit_pct": 4.0}, {"profit": 20.0, "profit_pct": 2.0}, {"profit": -100.0, "profit_pct": -10.0}]
        p = simulation._payoff(closed, [], R)
        self.assertEqual(p["avg_win_pct"], 3.0)
        self.assertEqual(p["avg_loss_pct"], -10.0)
        self.assertAlmostEqual(p["needed_win_rate_pct"], 76.9, places=1)   # 10 / (10 + 3)
        self.assertAlmostEqual(p["actual_win_rate_pct"], 66.7, places=1)

    def test_without_closed_losers_the_open_stops_count(self):
        R = simulation.default_rules()
        p = simulation._payoff([], [{"stop_result_pct": -8.0}, {"stop_result_pct": -12.0}, {"stop_result_pct": 0.3}], R)
        self.assertEqual(p["avg_loss_pct"], -10.0)
        self.assertEqual(p["avg_win_pct"], R["take_profit_review_pct"])
        self.assertIsNone(p["actual_win_rate_pct"])
