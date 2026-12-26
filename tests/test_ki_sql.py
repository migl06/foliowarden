"""A query of its own reads the card data and nothing else."""
import unittest
from unittest import mock

import ki_dashboard as ki
import ki_sql
from ai_provider import AskError
from tests.support import TempDb

HISTORY = [{"date": "2026-01-02", "broker": "Beispielbank", "profit": 5.0, "twr": 1.0},
           {"date": "2026-01-02", "broker": "Musterbroker", "profit": -2.0, "twr": -1.0},
           {"date": "2026-01-05", "broker": "Beispielbank", "profit": 7.0, "twr": 1.5}]
COLUMNS = [{"label": "Tag", "type": "date"}, {"label": "Broker", "type": "text"}, {"label": "Gewinn", "type": "eur", "signed": True}]


def card(sql="SELECT date, broker, profit FROM broker_history", kind="line", columns=COLUMNS, **kw):
    return {"title": "x", "kind": kind, "source": "sql", "views": [{"name": "Euro", "sql": sql, "columns": columns}], **kw}


class Query(TempDb):
    def test_one_line_per_name(self):
        got = ki.calculate(ki.check(card()), {"broker_history": HISTORY}.__getitem__)
        self.assertEqual([c["label"] for c in got["columns"]], ["Tag", "Beispielbank", "Musterbroker"])
        self.assertEqual(got["rows"], [{"c0": "2026-01-02", "s0": 5.0, "s1": -2.0}, {"c0": "2026-01-05", "s0": 7.0, "s1": None}])

    def test_the_tables_read_are_kept_with_the_card(self):
        checked = ki.check(card("SELECT count(*) FROM trades", "number", [{"label": "n", "type": "int"}]))
        self.assertEqual(checked["tables"], ["trades"])

    def test_only_reading_the_card_data(self):
        one = [{"label": "a", "type": "text"}]
        for sql in ("DELETE FROM trades", "DROP TABLE trades", "ATTACH DATABASE '/tmp/x' AS y", "PRAGMA database_list", "SELECT value FROM settings",
                    "SELECT 1; SELECT 2", "SELECT load_extension('x')", "UPDATE trades SET name = 'x'", "SELECT zeroblob(100000000)"):
            with self.subTest(sql), self.assertRaises(AskError):
                ki_sql.run(sql, ki.TABLES, lambda name: [])
            with self.subTest(sql), self.assertRaises(AskError):
                ki.check(card(sql, "table", one))

    def test_an_endless_query_is_stopped(self):
        with mock.patch.object(ki_sql, "MAX_SECONDS", 0.05), self.assertRaises(AskError):
            ki_sql.run("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n", ki.TABLES)

    def test_a_shape_the_chart_cannot_draw_is_refused(self):
        for bad in (card(kind="bar"), card("SELECT date FROM broker_history"), card(columns=[])):
            with self.assertRaises(AskError):
                ki.check(bad)

    def test_a_wish_becomes_a_card_and_stays_one_after_saving(self):
        answer = {"custom": [{**{k: v for k, v in card().items() if k != "source"}, "id": "", "width": 4}]}
        with mock.patch.object(ki, "_run_model", return_value=answer), mock.patch.object(ki, "_reader", return_value={"broker_history": HISTORY}.__getitem__):
            got = ki.ask("Gewinn je Broker", [])
        self.assertEqual((got["status"], got["cards"][0]["ki"]["source"], got["cards"][0]["span"]), ("done", "sql", 4))
        stored = got["cards"][0]
        again = ki.check({**stored["ki"], "id": stored["id"], "width": stored["span"]})
        self.assertEqual(ki._stored(again), stored)


if __name__ == "__main__":
    unittest.main()
