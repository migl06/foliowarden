"""Alarm limits and price targets in the currency they were typed in, on the PC and (node) on the phone, with typed_cases.json."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import date
from unittest import mock

from tests import ROOT, support

import alert_rules
import currency
import fx
import main
import market_data
import notifications
import dashboards
import quant
import watchlists

with open(os.path.join(ROOT, "tests", "typed_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)


class Typed(support.TempDb):
    def setUp(self):
        super().setUp()
        main.advisor.init_alerts_table()
        notifications.save({"alarms": {"on": True}})
        self.now, self.quote = dict(CASES["rates"]), {}
        for target, name, value in ((fx, "rates", self.rates), (market_data, "fetch_live_quote", lambda *a, **k: self.quote), (quant, "load_history", lambda s: None),
                                    (market_data, "get_earnings_date", lambda s: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def rates(self, ccy):
        return fx.Rates(ccy, [[date.today().isoformat(), self.now[ccy]]] if ccy in self.now else [])

    def fired(self):
        return [r["last_value"] for r in alert_rules.evaluate(notify=False)]

    def test_limits(self):
        for case in CASES["rules"]:
            for shown in ("EUR", "JPY"):      # what the app shows changes nothing
                with self.subTest(case["what"], shown=shown):
                    alert_rules.save({"rules": [], "removed": {}})
                    currency.save("EUR")
                    stored = alert_rules.upsert({"symbol": "AA", **case["rule"]})
                    self.assertEqual((stored["value"], list(alert_rules.limit(stored)), "currency" in stored), (case["value"], case["limit"], False))
                    currency.save(shown)
                    self.quote = case["quote"]
                    self.assertEqual(self.fired(), [] if case["now"] is None else [case["now"]])

    def test_what_cannot_be_checked_is_not_stored(self):
        for wrong in CASES["refused"]:
            with self.subTest(wrong), self.assertRaises(ValueError):
                alert_rules.upsert({"symbol": "AA", "metric": "price", "op": "above", **wrong})
        self.assertEqual(alert_rules.load()["rules"], [])

    def test_the_words(self):
        euro = {"symbol": "AA", "metric": "price", "op": "above", "value": 200.5}
        self.assertEqual(alert_rules.describe(euro), "AA: Kurs über 200.5 €")
        self.assertEqual(alert_rules.describe({**euro, "value": 1234567.0}), "AA: Kurs über 1.23457e+06 €")      # what an AI always read
        self.assertEqual(alert_rules.describe({"symbol": "DEPOT", "metric": "day_change_pct", "op": "below", "value": -3.0}), "Depot: Tagesveränderung unter -3 %")
        dollars = alert_rules.upsert({**euro, "value": 1234567.5, "currency": "USD"})
        self.assertEqual(alert_rules.describe(dollars), "AA: Kurs über 1234567.5 USD")
        for table in (None, fx.rates("CHF")):
            self.assertEqual(alert_rules.spoken(dollars, table)["limit"], {"n": 1234567.5, "c": "USD", "d": 2})

    def test_later_changes(self):
        rule = alert_rules.upsert({"symbol": "AA", "metric": "price", "op": "above", "value": 200, "currency": "USD"})
        self.assertEqual(alert_rules.limit(alert_rules.upsert({"id": rule["id"], "enabled": True})), (200, "USD"))      # armed again
        older = {**alert_rules.load()["rules"][0], "value": 150, "updated_at": "2999-01-01T00:00:00.000Z"}      # an older app knows only euros
        main._phone_sync({"alert_rules": {"rules": [older], "removed": {}}})
        self.assertEqual(alert_rules.limit(alert_rules.load()["rules"][0]), (150, "EUR"))
        self.assertEqual(alert_rules.limit(alert_rules.upsert({"id": rule["id"], "value": 300})), (300, "EUR"))      # an AI, too
        self.assertNotIn("typed", alert_rules.load()["rules"][0])

    def test_without_a_rate_it_is_not_guessed(self):
        alert_rules.upsert({"symbol": "AA", "metric": "price", "op": "above", "value": 200, "currency": "USD"})
        self.quote, self.now = {"price": 1e6}, {}
        self.assertEqual(self.fired(), [])
        self.now = {"USD": 1.25}
        self.assertEqual(self.fired(), [1.25e6])

    def test_the_whole_depot(self):
        self.seed_depot(1, 0)
        worth = alert_rules.metrics_for("DEPOT")["price"]
        for limit, want in ((worth * 1.25 - 1, [round(worth * 1.25, 2)]), (worth * 1.25 + 1, [])):
            alert_rules.save({"rules": [], "removed": {}})
            alert_rules.upsert({"symbol": "DEPOT", "metric": "price", "op": "above", "value": limit, "currency": "USD"})
            self.assertEqual(self.fired(), want)

    def test_targets(self):
        for case in CASES["targets"]:
            with self.subTest(case["what"]):
                amount, ccy = case["target"]
                watchlists.add_item("L", "AA", target_price=amount, currency=ccy)
                self.quote = case["quote"]
                item = watchlists.with_quotes(table=case["shown"] and fx.rates(case["shown"]))["lists"][0]["items"][0]
                self.assertEqual([item["target_price"], item.get("to_target_percent"), item.get("target_typed")], [case["target_price"], case["to_target_percent"], case["typed"]])

    def test_targets_are_changed_and_taken_away(self):
        add = lambda **kw: watchlists.add_item("L", "AA", **kw)["items"][0]
        add(target_price=200, currency="USD")
        self.assertEqual(add(note="x")["target_typed"], [200, "USD", 160])
        self.assertNotIn("target_typed", add(target_price=100))      # an AI, in euro
        add(target_price=200, currency="USD")
        with self.assertRaises(ValueError):
            add(target_price=5, currency="XXX")
        gone = add(target_price=0, currency="USD")
        self.assertEqual((gone["target_price"], "target_typed" in gone), (None, False))

    def test_the_rate_for_a_field(self):
        self.assertEqual(main.currency_rate(of="USD"), {"currency": "USD", "rate": 1.25, "day": date.today().isoformat()})
        self.assertEqual(main.currency_rate(of="SEK"), {"currency": "SEK", "rate": None, "day": None})
        for wrong in ("", "usd", "EUR", "XXX"):
            with self.subTest(wrong), self.assertRaises(main.HTTPException):
                main.currency_rate(of=wrong)

    def test_the_goal_keeps_its_currency_when_saved(self):
        opts = {"target": 16000, "target_typed": [20000, "USD", 16000]}
        self.assertEqual(dashboards._opts(opts), opts)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/typed.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
