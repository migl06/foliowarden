from datetime import date, datetime
from unittest import mock

import pandas as pd

import simulation
from tests.support import TempDb

NOW = datetime(2026, 11, 25, 12, 0, tzinfo=simulation.BERLIN)


class Split(TempDb):
    def setUp(self):
        super().setUp()
        self.price = 10.0
        for name, fn in (("_now", lambda: NOW), ("_today", NOW.date), ("_bars_intraday_eur", lambda *a, **k: None),
                         ("_live", lambda *a, **k: {"price": self.price}), ("market_open", lambda *a, **k: True),
                         ("_dividends", lambda sym: [])):
            p = mock.patch.object(simulation, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.start_run()
        self.buy(shares=10, price=100, stop=89)

    def test_split_multiplies_shares_and_scales_the_stop(self):
        self.splits = {"AAA": [(date(2026, 11, 20), 10.0)]}
        self.assertEqual([e["kind"] for e in simulation.tick()], ["SPLIT"])
        p = simulation._replay(self.rows())["positions"]["AAA"]
        self.assertEqual((p["shares"], p["stop"], p["cost"]), (100.0, 8.9, 1000.0))
        self.assertEqual(simulation.tick(), [])

    def test_a_collapse_waits_until_yahoo_could_have_listed_the_split(self):
        self.assertEqual(simulation.tick(), [])

    def test_a_crash_is_still_sold_once_the_home_exchange_traded(self):
        bar = pd.DataFrame({"Open": [95.0], "High": [95.0], "Low": [95.0], "end": [NOW]}, index=pd.DatetimeIndex([NOW]))
        with mock.patch.object(simulation, "_bars_intraday_eur", lambda *a, **k: bar):
            self.price = 50.0
            self.assertEqual([e["kind"] for e in simulation.tick()], ["SELL"])

    def test_an_ordinary_stop_is_unchanged(self):
        self.price = 85.0
        self.assertEqual([e["kind"] for e in simulation.tick()], ["SELL"])
