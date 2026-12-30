"""Whatever calculates reads every booking: 6000 invented ones, the decisive purchase the oldest. The phone's side is in tests/js/."""
import shutil
import subprocess
import time
import unittest
from datetime import date

from tests import ROOT, support

import database
import main
import trade_history


def booking(i, isin, kind, shares, price, day):
    return ("Musterbroker", isin, isin, kind, shares, price, shares * price, 0.0, 0.0, f"n{i}", day, "test")


class ManyBookings(support.TempDb):
    def setUp(self):
        super().setUp()
        today = date.today().isoformat()
        rows = [booking(0, "XXOLD", "BUY", 10.0, 100.0, "2019-01-02")]
        rows += [booking(i + 1, f"XXF{i % 20}", "BUY" if i // 20 % 2 == 0 else "SELL", 1.0, 10.0, f"{2020 + i // 1200}-03-02")
                 for i in range(6000)]
        rows.append(booking(7000, "XXOLD", "SELL", 10.0, 150.0, today))
        rows += [booking(8000 + i, "XXDAY", "BUY", 1.0, 20.0, today) for i in range(600)]
        conn = database.get_connection()
        conn.executemany("INSERT INTO transactions (broker, isin, name, type, shares, price, total_amount, fees, taxes, order_no, date,"
                         " source_file) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
        conn.close()
        self.total = len(rows)

    def test_calculations_reach_the_oldest_purchase(self):
        began = time.perf_counter()
        old, = [c for c in trade_history.calculate_closed_trades()["closed_trades"] if c["isin"] == "XXOLD"]
        self.assertEqual((old["buy_price"], old["realized_profit"]), (100.0, 500.0))
        self.assertEqual(main._bought_today()["XXDAY"], [600.0, 12000.0])
        self.assertEqual(trade_history.open_lot_cost_basis("XXDAY"), (600.0, 20.0))
        self.assertLess(time.perf_counter() - began, 10)

    def test_the_list_keeps_its_default_and_gives_all_on_request(self):
        self.assertEqual(len(main.list_transactions()), 500)
        self.assertEqual(len(main.list_transactions(all=True)), self.total)
        self.assertEqual(main.list_transactions(broker="Keiner", all=True), [])

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/many_bookings.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
