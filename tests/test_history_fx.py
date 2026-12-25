import unittest
from unittest import mock

from tests import support  # noqa: F401  (backend on sys.path)

import history


class FxByDay(unittest.TestCase):
    def test_each_day_is_converted_at_its_own_rate(self):
        with mock.patch.object(history, "_fx_history", lambda c: {"2026-10-01": 0.8, "2026-11-02": 0.9}):
            eur = history._to_eur("USD")
            self.assertEqual([eur(d, 100.0) for d in ("2026-10-01", "2026-10-15", "2026-11-02")], [80.0, 80.0, 90.0])

    def test_pence_are_a_hundredth_of_a_pound(self):
        with mock.patch.object(history, "_fx_history", lambda c: {"2026-10-01": 1.2}):
            self.assertAlmostEqual(history._to_eur("GBp")("2026-10-01", 500.0), 6.0)


class Splits(unittest.TestCase):
    TX = {"date": "13.05.2026", "shares": 2.0, "price": 480.0, "total_amount": 960.0}

    def test_shares_from_before_a_split_are_counted_in_todays_shares(self):
        t = history._comparable(self.TX, [("2026-07-01", 4.0)])
        self.assertEqual((t["shares"], t["price"], t["total_amount"]), (8.0, 120.0, 960.0))
        self.assertEqual(history._comparable(self.TX, [("2026-05-13", 4.0)])["shares"], 2.0)   # bought on the split day: already new shares

    def test_ing_start_balance_with_an_outdated_count(self):
        t = history._comparable({"source_file": "Beispielbank Direkt-Depot", "date": "2026-12-07", "shares": 1.15, "price": 170.0, "total_amount": 400.0}, [])
        self.assertAlmostEqual(t["shares"], 400 / 170)
