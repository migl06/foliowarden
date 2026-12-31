"""A query of its own reads the card data and nothing else, with little time and memory."""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import dbaccess
import ki_dashboard as ki
import ki_sql
from ai_provider import AskError
from i18n import t
from tests import needs_linux, ROOT
from tests.support import TempDb

HISTORY = [{"date": "2026-01-02", "broker": "Beispielbank", "profit": 5.0, "twr": 1.0},
           {"date": "2026-01-02", "broker": "Musterbroker", "profit": -2.0, "twr": -1.0},
           {"date": "2026-01-05", "broker": "Beispielbank", "profit": 7.0, "twr": 1.5}]
COLUMNS = [{"label": "Tag", "type": "date"}, {"label": "Broker", "type": "text"}, {"label": "Gewinn", "type": "eur", "signed": True}]


def card(sql="SELECT date, broker, profit FROM broker_history", kind="line", columns=COLUMNS, **kw):
    return {"title": "x", "kind": kind, "source": "sql", "views": [{"name": "Euro", "sql": sql, "columns": columns}], **kw}

MANY = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) "
GREEDY = {
    "recursion": "WITH RECURSIVE n(i, x) AS (SELECT 1, randomblob(900) UNION SELECT i + 1, randomblob(900) FROM n) SELECT count(*) FROM n",
    "cross join": "WITH a(v) AS (VALUES " + ", ".join(["(1)"] * 200) + ") SELECT randomblob(99) r FROM a, a b, a c, a d ORDER BY r",
    "sorting": MANY + "SELECT i, hex(randomblob(500)) x FROM n ORDER BY x",
    "distinct": MANY + "SELECT count(DISTINCT randomblob(900)) FROM n",
    "group_concat": MANY + "SELECT " + ", ".join(f"group_concat(i + {k}, zeroblob(900))" for k in range(100)) + " FROM n",
    "wide rows": MANY + "SELECT " + ", ".join(["zeroblob(99999)"] * 200) + " FROM n",
    "long answer": MANY + "SELECT zeroblob(99000) FROM n",
    "windows": MANY + "SELECT " + ", ".join(f"sum(i) OVER (ORDER BY i % {k} ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)"
                                            for k in range(2, 30)) + " FROM (SELECT i FROM n LIMIT 1000000)",
}
# in a process of its own, because the peak covers all children a process ever had
MEASURE = """
import json, resource, sys
sys.path.insert(0, "backend")
import i18n, ki_sql
i18n.fix("de")
peak = lambda who: resource.getrusage(who).ru_maxrss * 1024
out, before = {}, peak(resource.RUSAGE_SELF)
for name, sql in json.load(sys.stdin).items():
    try:
        ki_sql.run(sql, {"t": {"a": "num"}}, limit=5000)
        out[name] = ["", 0]
    except ki_sql.AskError as e:
        out[name] = [str(e), peak(resource.RUSAGE_CHILDREN)]
print(json.dumps([out, peak(resource.RUSAGE_SELF) - before]))
"""


class Memory(TempDb):
    @needs_linux("measures with the resource module")
    def test_greedy_queries_stay_small(self):
        done = subprocess.run([sys.executable, "-W", "ignore", "-c", MEASURE], input=json.dumps(GREEDY), capture_output=True, text=True, cwd=ROOT, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got, grown = json.loads(done.stdout)
        self.assertEqual(set(got), set(GREEDY))
        for name, (message, peak) in got.items():
            with self.subTest(name):
                self.assertIn(message, (t("kid.sql_error", why=t("kid.sql_memory")), t("kid.sql_error", why="interrupted")))
                self.assertLess(peak, 2 * ki_sql.MAX_MEMORY)
        self.assertLess(grown, 20_000_000, "the server itself")

    def test_the_message_names_the_memory_and_the_server_has_no_limit(self):
        with self.assertRaises(AskError) as got:
            ki_sql.run(GREEDY["sorting"], ki.TABLES)
        self.assertEqual(str(got.exception), t("kid.sql_error", why=t("kid.sql_memory")))
        conn = dbaccess.scratch()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("PRAGMA hard_heap_limit").fetchone(), (0,))

    def test_the_rows_themselves_do_not_count(self):
        rows = [{"a": "x" * 1000}] * 6000
        with mock.patch.object(ki_sql, "MAX_MEMORY", 4_000_000):
            self.assertEqual(ki_sql.run("SELECT count(*), sum(length(a)) FROM t", {"t": {"a": "text"}}, lambda name: rows)[1], [(6000, 6_000_000)])

    def test_one_step_that_never_ends_is_stopped(self):
        slow = "WITH c(h, n) AS MATERIALIZED (SELECT hex(zeroblob(33000)), hex(zeroblob(16000)) || '1') SELECT " + "+".join(["instr(h, n)"] * 300) + " FROM c"
        with mock.patch.object(ki_sql, "MAX_SECONDS", 0.1), mock.patch.object(dbaccess, "_START", 0.4), self.assertRaises(AskError) as got:
            ki_sql.run(slow, ki.TABLES)
        self.assertIn("interrupted", str(got.exception))

    def test_a_process_that_dies_or_does_not_start_is_an_error_of_the_query(self):
        for patch in (mock.patch.object(dbaccess, "_APART", "raise SystemExit(1)"), mock.patch.object(sys, "executable", os.path.join(self._dir, "nichts"))):
            with patch, self.assertRaises(AskError):
                ki_sql.run("SELECT 1", ki.TABLES)


class Query(TempDb):
    def test_values_arrive_as_sqlite_has_them(self):
        sql = "SELECT a, b, x'00ff', 9e999, NULL, 9223372036854775807, '', 'ä€😀' FROM t ORDER BY b"
        rows = [{"a": "ü", "b": 1.5}, {"a": None, "b": float("nan")}, {"b": 10 ** 15}]
        same = (b"\x00\xff", float("inf"), None, 2 ** 63 - 1, "", "ä€😀")
        schema = {"t": {"a": "text", "b": "num"}, "u": {"a": "text"}}
        names, got, used = ki_sql.run(sql, schema, lambda name: rows)
        self.assertEqual((names[:2], used), (["a", "b"], ["t"]))
        self.assertEqual(got, [(None, None, *same), ("ü", 1.5, *same), (None, 1e15, *same)])
        self.assertEqual(ki_sql.run(sql, schema, lambda name: rows, 1)[1], got[:1])
        self.assertEqual(ki_sql.run(sql, schema)[1], [])

    def test_broken_input_is_an_error_of_the_query(self):
        for sql in (None, "", "-- nichts", "SELECT 1\0", "SELECT '\ud800'", "SELECT", "SELECT CAST(x'ff' AS TEXT)", "SELECT ?"):
            with self.subTest(sql), self.assertRaises(AskError):
                ki_sql.run(sql, ki.TABLES)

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
