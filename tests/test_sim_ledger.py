import contextlib
import io
import json
import sqlite3
from unittest import mock

import database
import safety
import simulation
from tests.support import TempDb


class LedgerTests(TempDb):
    def test_entries_are_chained_and_verifiable(self):
        self.start_run()
        self.buy()
        self.sell()
        self.assertTrue(simulation.verify_chain()["ok"])

    def test_ledger_cannot_be_edited_or_deleted(self):
        self.start_run()
        conn = sqlite3.connect(database.DB_PATH)
        for sql in ("UPDATE sim_ledger SET amount = 1", "DELETE FROM sim_ledger"):
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute(sql)
        conn.close()

    def test_books_are_separate(self):
        self.start_run(book="ki")
        self.start_run(book="regel")
        self.buy(book="ki")
        self.assertEqual(len(self.rows("ki")), 2)
        self.assertEqual(len(self.rows("regel")), 1)


class ChangesDoNotRewriteHistory(TempDb):
    """The promise made to the user: changing rules or starting a new run never alters or hides what already happened."""

    def test_rule_change_leaves_earlier_results_untouched(self):
        self.start_run()
        self.buy(symbol="AAA")
        self.buy(symbol="BBB", date="2026-11-12")
        self.sell(symbol="AAA")
        before = simulation._replay(self.rows())
        with mock.patch.object(simulation, "tick", lambda: []):
            simulation.change_rules({"trailing_from_pct": 5.0}, "Test der Regeländerung im laufenden Lauf")
        after = simulation._replay(self.rows())
        for k in ("cash", "realized", "closed", "buys", "sells", "positions"):
            self.assertEqual(before[k], after[k] if k != "positions" else {s: {**p, "checked_from": before["positions"][s]["checked_from"]} for s, p in after["positions"].items()}, k)
        self.assertEqual(after["rules"]["trailing_from_pct"], 5.0)
        self.assertEqual(before["rules"]["trailing_from_pct"], simulation.default_rules()["trailing_from_pct"])
        self.assertEqual(len(after["rule_changes"]), 1)
        self.assertTrue(simulation.verify_chain()["ok"])

    def test_rules_that_would_break_comparability_are_refused(self):
        self.start_run()
        with mock.patch.object(simulation, "tick", lambda: []), self.assertRaises(simulation.SimError):
            simulation.change_rules({"start_capital_eur": 99999}, "darf nicht gehen")

    def test_new_run_does_not_hide_or_alter_the_old_one(self):
        self.start_run(run_id=1)
        self.buy(run_id=1)
        old = json.dumps(simulation._replay([r for r in self.rows() if r["run_id"] == 1]), sort_keys=True, default=str)
        with mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}), mock.patch.object(simulation, "tick", lambda: []):
            with self.assertRaises(simulation.SimError):      # a second START while one is active is refused
                simulation.start()
            simulation.end("Test")
            simulation.start()
        runs = simulation._runs(self.rows())
        self.assertEqual(sorted(runs), [1, 2])
        self.assertEqual(json.dumps(simulation._replay(runs[1]).get("positions") is not None and {**simulation._replay(runs[1]), "ended_at": None}, sort_keys=True, default=str),
                         json.dumps({**json.loads(old), "ended_at": None, "events": len(runs[1])}, sort_keys=True, default=str))

    def test_start_end_and_rule_changes_take_a_backup_first(self):
        self.seed_depot()
        self.start_run()
        with mock.patch.object(simulation, "tick", lambda: []):
            simulation.change_rules({"trailing_from_pct": 5.0}, "Test der Sicherung vor Regeln")
        self.assertIn("vor-sim-regeln", [b["reason"] for b in safety.list_backups()])


class GoldenReplayTests(TempDb):
    def _history(self):
        self.start_run()
        self.buy(symbol="AAA")
        self.buy(symbol="BBB", date="2026-11-12")
        self.sell(symbol="AAA")

    def test_unchanged_code_matches_the_reference(self):
        self._history()
        safety.golden_update()
        self.assertEqual(safety.check_golden(), [])

    def test_new_entries_do_not_disturb_the_reference(self):
        self._history()
        safety.golden_update()
        self.sell(symbol="BBB", price=95.0, date="2026-11-25")
        self.assertEqual(safety.check_golden(), [])

    def test_changed_evaluation_of_old_entries_is_reported(self):
        self._history()
        safety.golden_update()
        real = simulation._replay

        def tweaked(rows):                       # simulates an algorithm change that shifts old results
            st = real(rows)
            st["realized"] += 1.0
            return st
        with mock.patch.object(simulation, "_replay", tweaked):
            problems = safety.check_golden()
        self.assertTrue(problems and "anders aus" in problems[0], problems)

    def test_automatic_jobs_stop_when_old_results_change(self):
        self._history()
        safety.golden_update()
        real = simulation._replay
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(simulation, "_replay", lambda rows: {**real(rows), "cash": 1.0}):
            self.assertFalse(safety.sim_gate())
        self.assertIn("anders aus", out.getvalue())
        self.assertTrue(safety.sim_gate())

    def test_golden_update_refuses_a_broken_chain(self):
        self._history()
        conn = sqlite3.connect(database.DB_PATH)
        conn.execute("DROP TRIGGER sim_ledger_no_update")
        conn.execute("UPDATE sim_ledger SET price = 1 WHERE kind = 'SELL'")
        conn.commit()
        conn.close()
        with self.assertRaises(RuntimeError):
            safety.golden_update()
