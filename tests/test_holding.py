"""Holdings that are tax-free after a year: the open purchases (server) and the dates (node)."""
import shutil
import subprocess
import unittest

from tests import ROOT, support

import database
import trade_history

ISIN = "XX0000000001"


class OpenLots(support.TempDb):
    def book(self, day, kind, shares):
        conn = database.get_connection()
        conn.execute("INSERT INTO transactions (broker, isin, name, type, shares, price, total_amount, date) VALUES (?,?,?,?,?,?,?,?)",
                     ("Beispielbank", ISIN, "Example Physical Gold ETC", kind, shares, 10, 10 * shares, day))
        conn.commit()
        conn.close()

    def lots(self, held):
        return trade_history.open_lots([{"broker": "Beispielbank", "isin": ISIN, "name": "x", "shares": held}])[0]

    def test_sales_take_the_oldest_first(self):
        self.book("05.01.2025", "BUY", 5)
        self.book("07.02.2025", "BUY", 5)
        self.book("01.03.2025", "SELL", 6)
        self.assertEqual(self.lots(4)["lots"], [{"date": "07.02.2025", "shares": 4.0}])
        self.assertEqual(self.lots(4)["unknown"], 0)

    def test_position_and_bookings_disagree(self):
        self.book("05.01.2025", "BUY", 5)
        self.assertEqual(self.lots(8)["unknown"], 3)
        self.assertEqual(self.lots(2)["lots"], [{"date": "05.01.2025", "shares": 2.0}])


@unittest.skipUnless(shutil.which("node"), "node missing")
class Dates(unittest.TestCase):
    def test_dates_and_kinds(self):
        res = subprocess.run(["node", "--test", "tests/js/holding.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
