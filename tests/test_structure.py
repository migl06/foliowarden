from unittest import mock

import analytics
import market_data
from tests.support import TempDb


def meta(**kw):
    return {"sector": "Sonstige", "country": "Irland", "live_country": None, "dividend_rate": None, "dividend_yield": None, "currency": "EUR",
            "next_ex_date": None, "next_pay_date": None, "days_until_ex": None, "days_until_pay": None, **kw}


BASF = {"broker": "Beispielbank", "isin": "DE000BASF111", "symbol": "BAS.DE", "name": "BASF SE", "shares": 10.0, "buy_price": 40.0, "current_price": 40.0}


class Structure(TempDb):
    def setUp(self):
        super().setUp()
        for target, fn in (("fetch_live_stock_metadata", lambda isin, symbol=None: meta()), ("get_eur_exchange_rate", lambda c="USD": 1.0)):
            p = mock.patch.object(analytics, target, fn)
            p.start()
            self.addCleanup(p.stop)

    def test_both_views_show_the_same_sector_and_dividends(self):
        a = market_data.get_portfolio_analysis([BASF])
        b = analytics.get_portfolio_structuring([BASF])
        self.assertEqual([s["name"] for s in a["sectors"]], ["Rohstoffe & Chemie"])
        self.assertEqual([s["name"] for s in b["sectors_list"]], ["Rohstoffe & Chemie"])
        self.assertEqual(a["dividends"]["total_annual"], analytics.get_portfolio_dividends([BASF])["annual_dividend_income"])
        self.assertGreater(a["dividends"]["total_annual"], 0)

    def test_another_company_with_the_same_first_word_is_not_mixed_up(self):
        self.assertIsNone(analytics.find_known_stock_data("DE0005140008", "DBK.DE", "Deutsche Bank AG"))
        self.assertIsNotNone(analytics.find_known_stock_data("", "", "DEUTSCHE TELEKOM AG NA"))


class Symbol(TempDb):
    def test_a_listing_without_price_history_is_skipped(self):
        found = mock.Mock(quotes=[{"symbol": "IWDA.L"}, {"symbol": "IE00B4L5Y983.SG"}])
        with mock.patch.object(market_data.yf, "Search", return_value=found), \
             mock.patch.object(market_data, "_has_daily_prices", lambda s: not s.endswith(".SG")):
            self.assertEqual(market_data.resolve_symbol_from_isin("IE00B4L5Y983"), "IWDA.L")
