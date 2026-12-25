from unittest import mock

import market_data
from tests.support import TempDb


class FxFallback(TempDb):
    def test_a_failed_lookup_uses_the_last_rate_that_worked(self):
        market_data.FX_CACHE.clear()
        market_data.FX_FAILED.clear()
        self.addCleanup(market_data.FX_CACHE.clear)
        self.addCleanup(market_data.FX_FAILED.clear)
        with mock.patch.object(market_data, "yahoo_quote", lambda pair: {"price": 1.25}):
            self.assertEqual(market_data.get_eur_exchange_rate("USD"), 0.8)
        market_data.FX_CACHE.clear()     # a new process
        with mock.patch.object(market_data, "yahoo_quote", lambda pair: None), \
             mock.patch.object(market_data.yf, "Ticker", side_effect=OSError("offline")):
            self.assertEqual(market_data.get_eur_exchange_rate("USD"), 0.8)

    def test_without_internet_the_next_price_does_not_ask_again(self):
        market_data.FX_CACHE.clear()
        market_data.FX_FAILED.clear()
        self.addCleanup(market_data.FX_FAILED.clear)
        asked = []
        with mock.patch.object(market_data, "yahoo_quote", lambda pair: asked.append(pair)), \
             mock.patch.object(market_data.yf, "Ticker", side_effect=OSError("offline")):
            for _ in range(5):
                self.assertEqual(market_data.get_eur_exchange_rate("USD"), 0.92)
        self.assertEqual(len(asked), 1)
