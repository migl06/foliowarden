"""Losses of earlier years: overview, yearly view and sale calculator agree on the PC and on the phone (tax_cases.json)."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import date

from tests import ROOT, support

import database
import main
import phone_state
import tax_settings

with open(os.path.join(ROOT, "tests", "tax_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)


def book(i, kind, total, day):
    database.add_transaction({"broker": "Musterbroker", "isin": f"XXT{i}", "name": f"T{i}", "type": kind, "shares": 1.0, "price": total,
                              "total_amount": total, "date": day, "fees": 0.0, "taxes": 0.0, "order_no": f"{kind}{i}", "source_file": "test"})


class Tax(support.TempDb):
    def test_cases(self):
        year = date.today().year
        for case in CASES:
            with self.subTest(case["what"]):
                database.clear_all_positions(confirm=True)
                database.set_setting("sparerpauschbetrag", str(case["allowance"]))
                database.save_position({"broker": "Musterbroker", "symbol": "S", "isin": "XXPOS", "wkn": "", "name": "P", "shares": 100,
                                        "buy_price": 10.0, "current_price": 40.0, "day_change_percent": 0, "day_change_amount": 0,
                                        "currency": "EUR"})
                for i, (ago, profit) in enumerate(case["sales"]):
                    book(i, "BUY", 20_000_000.0, f"{year - ago}-01-01")
                    book(i, "SELL", 20_000_000.0 + profit, f"{year - ago}-01-01")
                book(99, "SELL", 500.0, f"{year}-01-01")     # no purchase known: counts for nothing
                got = main.get_tax_summary()
                self.assertEqual({k: got[k] for k in case["want"]}, case["want"])
                row = next((y for y in main.get_tax_yearly()["years"] if y["year"] == str(year)), None)
                self.assertEqual(row["tax_due"] if row else 0.0, got["estimated_tax_paid"])     # a year without a sale has no row
                sale = main.simulate_tax(main.TaxSimulateRequest(isin="XXPOS"))
                self.assertEqual({k: sale[k] for k in case["sale"]}, case["sale"])

    def test_from_the_bookings(self):
        with open(os.path.join(ROOT, "tests", "tax_bookings.json"), encoding="utf-8") as f:
            text, year = f.read(), date.today().year
        case = json.loads(text.replace("{y}", str(year)).replace("{p}", str(year - 1)))
        for i, tx in enumerate(case["transactions"]):
            database.add_transaction({"broker": "Musterbroker", "order_no": str(i), "source_file": "test", **tx})
        database.save_position({"broker": "Musterbroker", "symbol": "S", "wkn": "", "day_change_percent": 0, "day_change_amount": 0, "currency": "EUR",
                                **case["position"]})

        main.update_tax_settings({"country": "de"})

        def summary(want):
            got = main.get_tax_summary()
            self.assertEqual({k: got[k] for k in want}, want)
        summary(case["summary"])
        self.assertEqual(main.get_tax_yearly()["years"][-1]["tax_paid"], 290.12)
        sale = main.simulate_tax(main.TaxSimulateRequest(isin="XXA", shares=5))
        self.assertEqual({k: sale[k] for k in case["sale"]}, case["sale"])
        main.update_tax_settings({"church": case["church"]["state"]})
        summary({"estimated_tax_paid": case["church"]["estimated_tax_paid"]})
        main.update_tax_settings({"church": None, "kinds": {"XXE": "stock"}})
        summary(case["etf_as_share"])
        main.update_tax_settings({"kinds": {"XXE": None}})      # back to the suggestion
        summary(case["summary"])

    def test_countries_with_the_average_price(self):
        with open(os.path.join(ROOT, "tests", "tax_bookings_average.json"), encoding="utf-8") as f:
            case = json.loads(f.read().replace("{y}", str(date.today().year)))
        for i, tx in enumerate([*case["transactions"], case["later"]]):
            database.add_transaction({"order_no": str(i), "source_file": "test", **tx})
        database.save_position({"symbol": "S", "wkn": "", "day_change_percent": 0, "day_change_amount": 0, "currency": "EUR", **case["position"]})
        for country, want in case["countries"].items():
            with self.subTest(country):
                main.update_tax_settings({"country": country})
                got, sale = main.get_tax_summary(), main.simulate_tax(main.TaxSimulateRequest(isin="XXA"))
                self.assertEqual({k: got[k] for k in want["summary"]}, want["summary"])
                self.assertEqual({k: sale[k] for k in want["sale"]}, want["sale"])
        database.save_position({"symbol": "S", "wkn": "", "day_change_percent": 0, "day_change_amount": 0, "currency": "EUR", **case["position"], "shares": 99})
        self.assertFalse(main.simulate_tax(main.TaxSimulateRequest(isin="XXA"))["by_lots"])      # more held than bought

    def test_settings(self):
        database.set_setting("sparerpauschbetrag", "750.5")      # from a version without profiles
        self.assertEqual(main.get_tax_settings()["allowance"], 750.5)
        self.assertEqual(main.update_tax_settings({"church": "NW"})["allowance"], 750.5)
        self.assertEqual(main.update_tax_settings({"sparerpauschbetrag": -5})["sparerpauschbetrag"], 0)
        self.assertEqual(database.get_setting("sparerpauschbetrag"), "0.0")       # for phones with an older version
        before = tax_settings.load()
        for wrong in ({"country": "xx"}, {"country": []}, {"church": "XX"}, {"church": ["BY"]}, {"allowance": "viel"},
                      {"allowance": float("nan")}, {"kinds": {"X": "car"}}, {"kinds": {"X": ["stock"]}}, {"church": "BY", "rate": {}}):
            with self.subTest(wrong), self.assertRaises(main.HTTPException):
                main.update_tax_settings(wrong)
            self.assertEqual(tax_settings.load(), before)
        for broken in ("", "null", "[]", "{", '{"country": 5, "kinds": [], "allowance": "x", "church": {}}'):
            database.set_setting("tax_config", broken)
            self.assertEqual((tax_settings.load()["country"], tax_settings.load()["church"]), (None if "country" in broken else "de", None), broken)

    def test_phone_and_pc_keep_the_newer_choice(self):
        main.update_tax_settings({"country": "de", "church": "BY", "allowance": 500})
        for old in (None, [], {}, {"updated_at": 5}, {"updated_at": "2000-01-01T00:00:00.000Z", "church": "NW"}):
            tax_settings.merge(old)
        self.assertEqual(tax_settings.load()["church"], "BY")
        before = phone_state.stamp()[0]
        tax_settings.merge({"updated_at": "2999-01-01T00:00:00.000Z", "country": "de", "church": "NW", "allowance": 2000, "kinds": {"XXE": "mixed_fund", "XXA": "car"}})
        cfg = tax_settings.load()
        self.assertEqual((cfg["church"], cfg["allowance"], cfg["kinds"]), ("NW", 2000, {"XXE": "mixed_fund"}))
        self.assertNotEqual(phone_state.stamp()[0], before)

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/tax.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
