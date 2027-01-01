"""Tax in the currency of its rules (tax_currency_cases.json, worked out by hand): the same whatever currency the app shows, nothing
guessed where a rate is missing, euro as before, and the phone comes to the same."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from unittest import mock

from tests import ROOT, support

import ai_cli
import ai_provider
import currency
import database
import fx
import main
import mcp_data
import mcp_server
import tax_own
import tax_profiles
import tax_settings

with open(os.path.join(ROOT, "tests", "tax_currency_cases.json"), encoding="utf-8") as f:
    CASES = json.loads(f.read().replace("{y}", str(date.today().year)).replace("{p}", str(date.today().year - 1)))
SETTINGS = ("tax_own", "tax_config", "sparerpauschbetrag", "currency_config")


def pick(got, want):
    return {k: got.get(k) for k in want}


def hint(isin):
    p = next(p for p in database.get_positions() if p["isin"] == isin)
    due, gain = tax_settings.sale_estimate(p["shares"], p["buy_price"], p["current_price"], p)
    return [due and round(due, 2), round(gain, 2)]


class TaxCurrency(support.TempDb):
    def setUp(self):
        super().setUp()
        self.asked = []

        def renewed(ccy):
            self.asked.append(ccy)
            return CASES["rates"][ccy], True
        for target, name, value in ((currency, "READY", True), (fx, "_renewed", renewed), (ai_cli, "active", lambda: None), (ai_provider, "active", lambda: True)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def rules(self, **changes):
        with mock.patch.object(ai_provider, "complete", return_value={**CASES["answer"], **changes}):
            draft = main.draft_tax_rules(main.TaxRulesText(text="Erfundene Regeln"))
        main.save_tax_rules({"code": draft["code"]})
        return draft

    def book(self, transactions):
        for i, t in enumerate(transactions):
            database.add_transaction({"broker": "A", "order_no": f"n{i}", "source_file": "test", **t})
        for p in CASES["positions"]:
            database.save_position({"broker": "A", "symbol": p["isin"], "wkn": "", "day_change_percent": 0, "day_change_amount": 0, "currency": "EUR", **p})

    def answers(self):
        summary = main.get_tax_summary()
        summary.pop("closed_trades_ytd")
        return {"summary": summary, "yearly": main.get_tax_yearly(), "sales": {p["isin"]: main.simulate_tax(main.TaxSimulateRequest(isin=p["isin"])) for p in CASES["positions"]},
                "settings": main.get_tax_settings(), "hints": {p["isin"]: hint(p["isin"]) for p in CASES["positions"]}}

    def check(self, got):
        self.assertEqual(pick(got["summary"], CASES["summary"]["want"]), CASES["summary"]["want"])
        years = {y["year"]: y for y in got["yearly"]["years"]}
        for year, want in CASES["years"]["want"].items():
            self.assertEqual(pick(years[year], want), want, year)
        for case in CASES["sales"]:
            self.assertEqual(pick(got["sales"][case["isin"]], case["want"]), case["want"], case["by_hand"])
            self.assertEqual("estimated_tax" in got["sales"][case["isin"]], "no_rate" not in case["want"])
        self.assertEqual(got["hints"], CASES["hints"]["want"])
        json.dumps(got, allow_nan=False)      # no NaN on the way to the interface

    def test_by_hand_and_the_same_in_every_display_currency(self):
        self.rules()
        self.book(CASES["transactions"])
        shown = []
        for code in ("EUR", "CHF", "JPY", "GBP"):
            with self.subTest(code):
                currency.save(code)
                shown.append(self.answers())
                self.check(shown[-1])
                self.assertEqual(shown[-1], shown[0])

    def test_simulated_trades_of_the_ai_have_the_tax_of_the_hints(self):
        self.rules()
        self.book(CASES["transactions"])
        known = {p["isin"] for p in CASES["positions"]}
        with mock.patch.object(mcp_server, "fundamentals_for", lambda symbol: {}), mock.patch.object(mcp_server, "_resolve", lambda symbol: symbol):
            sold = mcp_server.what_if(sell=[{"symbol": isin} for isin in sorted(known)])["orders"]
        self.assertEqual({s["symbol"]: [None if "note" in s else s["tax_eur"], s["gain_eur"]] for s in sold}, CASES["hints"]["want"])
        self.assertTrue(any(s["tax_eur"] for s in sold))

    def test_an_average_price_with_a_missing_rate(self):
        self.rules(sale_order="average")
        self.book(CASES["average"]["transactions"])
        self.assertEqual(pick(main.get_tax_summary(), CASES["average"]["want"]), CASES["average"]["want"])

    def test_without_any_rate_nothing_is_calculated_with_a_guess(self):
        self.rules()
        self.book(CASES["transactions"])
        with mock.patch.object(fx, "_renewed", side_effect=OSError("offline")):
            got = main.get_tax_summary()
            self.assertEqual((got["currency"], got["ecb"], got["net_realized_ytd"], got["estimated_tax_paid"]), ("GBP", None, 0, 0))
            self.assertEqual(len(got["no_rate"]), 4)
            sale = main.simulate_tax(main.TaxSimulateRequest(isin="XXP"))
            self.assertEqual((sale["proceeds"], "estimated_tax" in sale, len(sale["no_rate"])), (None, False, 1))
            self.assertEqual(hint("XXP"), [None, 100])

    def test_euro_asks_nobody_and_names_no_currency(self):
        self.rules(currency="EUR", tax_year_starts_in_january=True)
        self.book(CASES["transactions"])
        got = self.answers()
        self.assertEqual((self.asked, "currency" in got["summary"], "currency" in got["settings"], got["summary"]["net_realized_ytd"]), ([], False, False, 369.99))
        self.assertEqual(tax_own.stored()[0]["profile"]["format"], 1)      # older apps read it too

    def test_an_allowance_keeps_its_value_and_its_currency(self):
        tax_settings.save({"country": "de", "allowance": 801})
        self.rules()
        self.assertEqual((main.get_tax_settings()["allowance"], main.get_tax_settings()["currency"]), (500, "GBP"))      # not 801 pounds
        self.assertEqual(main.update_tax_settings({"allowance": 300})["allowance"], 300)
        with self.assertRaises(main.HTTPException):
            main.update_tax_settings({"allowance": "viel"})
        self.assertEqual(database.get_setting("sparerpauschbetrag"), "801.0")      # what an older phone reads is in euro
        self.assertEqual(main.update_tax_settings({"country": "de"})["allowance"], 801)
        tax_settings.merge({"updated_at": "2999-01-01T00:00:00.000Z", "country": "xa", "allowance": 900})      # an older app on the phone
        self.assertEqual(main.get_tax_settings()["allowance"], 300)
        for broken in (None, [], {"GBP": "x"}, {"XXX": 5}, {"GBP": None}):
            database.set_setting("tax_config", json.dumps({"country": "xa", "allowances": broken}))
            self.assertEqual(main.get_tax_settings()["allowance"], 500, broken)

    def test_the_ai_has_to_name_a_currency_the_user_sees(self):
        for ccy in (None, "", "XXX", "gbp", 5, ["GBP"]):
            with self.subTest(ccy), self.assertRaises(main.HTTPException) as e:
                self.rules(currency=ccy)
            self.assertEqual((e.exception.status_code, tax_own.stored()), (400, []))
        for ccy in ("GBP", "EUR"):
            draft = self.rules(currency=ccy)
            self.assertIn({"path": "currency", "new": ccy}, draft["values"])
            self.assertIn({"path": "missing", "new": ["tax_year"]}, draft["values"])
            self.assertNotIn("currency_unsaid", main.get_tax_settings())
        self.rules(currency="JPY", allowance_single=2_500_000)
        with self.assertRaises(tax_profiles.Refused):
            tax_own.profile_of({**CASES["answer"], "currency": "EUR", "allowance_single": 2_500_000}, "xz", 2026)

    def test_rules_from_before_stay_euro_until_the_user_says_otherwise(self):
        self.rules(currency="EUR")
        entry, = tax_own.stored()
        del entry["currency"]
        tax_own._write([entry])
        self.book(CASES["transactions"])
        self.assertTrue(main.get_tax_settings()["currency_unsaid"])
        self.assertNotIn("currency", main.get_tax_summary())
        for wrong in ({}, {"code": "xa"}, {"code": "xa", "currency": "XXX"}, {"code": "xb", "currency": "GBP"}, {"code": "xa", "currency": ["GBP"]}):
            with self.subTest(wrong), self.assertRaises(main.HTTPException):
                main.set_tax_rules_currency(wrong)
        view = main.set_tax_rules_currency({"code": "xa", "currency": "GBP"})
        self.assertEqual((view["currency"], "currency_unsaid" in view), ("GBP", False))
        self.check(self.answers())
        with self.assertRaises(main.HTTPException):
            main.set_tax_rules_currency({"code": "xa", "currency": "EUR"})      # said once

    def test_an_ai_never_gets_pounds_as_euros(self):
        self.rules()
        self.book(CASES["transactions"])
        read = main.ki_dashboard.READERS
        for source in ("tax_years", "tax_brokers", "tax_now"):
            self.assertEqual(read[source](), [], source)
        self.assertEqual(mcp_data.taxes(True)["currency"], "GBP")
        self.assertNotIn("currency", mcp_data.taxes(False))
        tax_settings.save({"country": "de"})
        self.assertEqual(mcp_data.taxes(True)["currency"], "EUR")
        self.assertTrue(read["tax_years"]())

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_the_phone_comes_to_the_same(self):
        self.rules()
        self.book(CASES["transactions"])
        data = {"transactions": database.get_transactions(limit=None), "positions": database.get_positions(), "rates": CASES["rates"], "shown": {}}
        for code in ("EUR", "JPY"):
            currency.save(code)
            data["shown"][code] = {"settings": {k: database.get_setting(k) for k in SETTINGS}, "want": self.answers()}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "case.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({**data, "average": CASES["average"]}, f)
            res = subprocess.run(["node", "--test", "tests/js/tax_currency.test.mjs"], cwd=ROOT, env={**os.environ, "TAX_CASE": path},
                                 capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
