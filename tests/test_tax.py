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

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/tax.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
