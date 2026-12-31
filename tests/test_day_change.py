"""Overview day change: shares bought today count only from the purchase price, also when the portal lists the stock under
another ISIN and name than the booked transaction (another share class of the same company)."""
from datetime import date
from unittest import mock

import database
import main
from tests.support import TempDb

# an invented alias table, the real one is optional and lies in the user's profile
KNOWN = {"BLAUWAL": {"symbol": "BLW3", "isin": "XXDEMO000012", "name": "Blauwal AG Vz."},
         "ERZMETALL": {"symbol": "ERZ", "isin": "XXDEMO000013", "name": "Erzmetall AG"},
         "META": {"symbol": "MTA", "isin": "XXDEMO000014", "name": "Meta Beispiel"}}
TODAY = date.today().strftime("%d.%m.%Y")


class DayChangeTests(TempDb):
    def setUp(self):
        super().setUp()
        for target, value in (("KNOWN_SYMBOLS", KNOWN), ("position_market_closed", lambda isin: False), ("market_closed_today", lambda: False),
                              ("get_portfolio_dividends", lambda p, table=None: {"annual_dividend_income": 0.0, "upcoming_dividends": []}),
                              ("calculate_all_time_profit", lambda p, broker=None, table=None: {"realized_profit": 0.0, "all_time_profit": 0.0,
                                                                                   "all_time_return_percent": 0.0})):
            p = mock.patch.object(main, target, value)
            p.start()
            self.addCleanup(p.stop)

    def position(self, isin, name, shares, buy, price, day_amount, symbol="X"):
        return {"broker": "Musterbroker", "symbol": symbol, "isin": isin, "wkn": "", "name": name, "shares": shares, "buy_price": buy,
                "current_price": price, "day_change_percent": round(day_amount / (price - day_amount) * 100, 2),
                "day_change_amount": day_amount, "currency": "EUR", "next_earnings_date": "2099-01-01"}

    def buy(self, isin, name, shares, price, date=TODAY):
        database.add_transaction({"broker": "Musterbroker", "isin": isin, "name": name, "type": "BUY", "shares": shares, "price": price,
                                  "total_amount": shares * price, "date": date, "order_no": f"{isin}{date}", "source_file": None})

    def day(self, positions):
        res = main.calculate_portfolio_summary(positions)
        return res["summary"], {p["name"]: p for p in res["positions"]}

    def test_same_isin_counts_from_the_purchase_price(self):
        self.buy("US0000000001", "Foo Corp.", 10, 100.0)
        s, ps = self.day([self.position("US0000000001", "Foo Corp.", 10, 100.0, 97.0, -1.0)])
        self.assertEqual(ps["Foo Corp."]["day_change_total"], -30.0)
        self.assertEqual(ps["Foo Corp."]["day_change_percent"], -3.0)
        self.assertEqual(s["day_change_amount"], -30.0)

    def test_buy_matches_the_position_of_another_share_class(self):
        self.buy("XXDEMO000011", "BLAUWAL AG ST", 8, 190.0)
        pos = self.position("XXDEMO000012", "Blauwal AG Vz.", 8, 190.0, 184.5, -2.1, symbol="BLW3")
        s, ps = self.day([pos])
        got = ps["Blauwal AG Vz."]
        self.assertEqual(got["day_change_total"], -44.0)  # 8 x (184.5 - 190.0), not 8 x the full day move of -2.1
        self.assertEqual(got["day_change_percent"], -2.89)
        self.assertEqual(s["day_change_amount"], -44.0)

    def test_older_stock_keeps_the_full_day_move_next_to_a_new_one(self):
        self.buy("XXDEMO000011", "BLAUWAL AG ST", 8, 190.0)
        old = self.position("US0000000002", "Bar Corp.", 6, 300.0, 310.0, 2.0)
        s, ps = self.day([self.position("XXDEMO000012", "Blauwal AG Vz.", 8, 190.0, 184.5, -2.1), old])
        self.assertEqual(ps["Bar Corp."]["day_change_total"], 12.0)
        self.assertEqual(s["day_change_amount"], -32.0)

    def test_buy_of_an_earlier_day_changes_nothing(self):
        self.buy("XXDEMO000011", "BLAUWAL AG ST", 8, 190.0, date="01.01.2020")
        _, ps = self.day([self.position("XXDEMO000012", "Blauwal AG Vz.", 8, 190.0, 184.5, -2.1)])
        self.assertEqual(ps["Blauwal AG Vz."]["day_change_total"], -16.8)

    def test_added_shares_split_old_vs_yesterday_and_new_vs_purchase(self):
        self.buy("XXDEMO000011", "BLAUWAL AG ST", 3, 187.0)
        _, ps = self.day([self.position("XXDEMO000012", "Blauwal AG Vz.", 8, 190.0, 184.5, -2.1)])
        # 5 old shares: -2.1 each, 3 new ones: 184.5 - 187.0 each
        self.assertEqual(ps["Blauwal AG Vz."]["day_change_total"], round(5 * -2.1 + 3 * (184.5 - 187.0), 2))

    def test_a_name_inside_another_is_not_mixed_up(self):
        self.assertIn("known:ERZ", main._stock_keys("", "ERZMETALL AG"))
        self.assertIn("known:MTA", main._stock_keys("", "META BEISP. A"))
