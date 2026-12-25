import sqlite3
from unittest import mock

import database
import main
from tests.support import TempDb

POS = {"symbol": "TST", "isin": "X1", "name": "Test", "buy_price": 10.0}


class TwoBrokers(TempDb):
    def test_the_same_stock_at_two_brokers_is_two_positions(self):
        database.replace_positions("Beispielbank", [{**POS, "shares": 5}])
        database.replace_positions("Musterbroker", [{**POS, "shares": 3}])
        self.assertEqual({p["broker"]: p["shares"] for p in database.get_positions()}, {"Beispielbank": 5.0, "Musterbroker": 3.0})
        database.update_position_prices([("X1", 12.0, 1.0, 0.1)])
        self.assertEqual([p["current_price"] for p in database.get_positions()], [12.0, 12.0])

    def test_an_old_database_is_rebuilt_without_losing_anything(self):
        self.seed_depot()
        before = database.get_positions()
        c = sqlite3.connect(database.DB_PATH)
        c.execute("CREATE UNIQUE INDEX old_rule ON positions(isin)")
        c.commit()
        c.close()
        database.init_db()
        self.assertEqual(database.get_positions(), before)
        conn = database.get_connection()
        self.assertFalse(database._isin_alone_is_unique(conn))
        conn.close()


class RepeatedSync(TempDb):
    def test_a_second_sync_updates_the_share_count_with_the_amount(self):
        tx = {"broker": "Beispielbank", "isin": "X1", "name": "ETF", "type": "BUY", "price": 100.0, "date": "2026-12-01", "order_no": "Beispielbank-X1",
              "source_file": "Beispielbank Direkt-Depot"}
        database.add_transaction({**tx, "shares": 2.0, "total_amount": 200.0})
        database.add_transaction({**tx, "shares": 4.0, "total_amount": 400.0})
        self.assertEqual([(t["shares"], t["total_amount"]) for t in database.get_transactions()], [(4.0, 400.0)])


class TaxSimulation(TempDb):
    def test_losses_are_offset_before_the_allowance(self):
        database.save_position({**POS, "broker": "Beispielbank", "wkn": "", "shares": 100, "current_price": 40.0, "day_change_percent": 0,
                                "day_change_amount": 0, "currency": "EUR"})
        year = main.date.today().year
        closed = {"closed_trades": [{"sell_date": f"01.01.{year}", "realized_profit": -1500.0, "broker": "Beispielbank"}]}
        with mock.patch("trade_history.calculate_closed_trades", return_value=closed):
            r = main.simulate_tax(main.TaxSimulateRequest(isin="X1"))
        self.assertEqual((r["loss_applied"], r["allowance_applied"], r["taxable_gain"]), (1500.0, 1000.0, 500.0))
