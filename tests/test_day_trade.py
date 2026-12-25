import database
import trade_history
from tests.support import TempDb


class DayTrade(TempDb):
    def test_buy_and_sale_on_one_day_are_matched(self):
        for n, (typ, price) in enumerate((("BUY", 100.0), ("SELL", 110.0))):
            database.add_transaction({"broker": "Musterbroker", "isin": "X", "name": "x", "type": typ, "shares": 1.0, "price": price,
                                      "total_amount": price, "date": "01.12.2026", "order_no": str(n), "source_file": None})
        self.assertEqual(trade_history.calculate_closed_trades()["summary"]["total_realized_profit"], 10.0)
        self.assertEqual(trade_history.open_lot_cost_basis("X"), (0.0, 0.0))
