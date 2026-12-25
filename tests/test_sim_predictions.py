from unittest import mock

import simulation
from tests.support import TempDb


class Rebuy(TempDb):
    def test_a_new_buy_does_not_show_the_result_of_the_old_sale(self):
        self.start_run()
        self.buy(date="2026-11-11")
        self.sell(price=110, date="2026-11-12")
        self.buy(date="2026-11-13")
        rows = self.rows()
        view = {"positions": [{"symbol": "AAA", "gain_pct": -3.0}]}
        with mock.patch.object(simulation, "_bars_eur", side_effect=Exception("offline")):
            items = simulation._predictions(rows, simulation._replay(rows), view)["items"]
        self.assertEqual([i["outcome"]["state"] for i in items], ["offen", "verkauft"])   # newest first
