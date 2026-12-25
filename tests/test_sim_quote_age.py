import time
from unittest import mock

import simulation
from tests.support import TempDb


class OldQuote(TempDb):
    def test_an_old_price_is_shown_but_never_traded_on(self):
        with mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0, "time": time.time() - 3 * 86400}):
            self.assertIsNone(simulation._tradable_quote("KO", "USD"))
        with mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0, "time": time.time()}):
            self.assertEqual(simulation._tradable_quote("KO", "USD")["price"], 100.0)
