import contextlib
import io
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta

import database
import safety
from tests.support import TempDb


class BackupTests(TempDb):
    def test_backup_is_consistent_and_restorable(self):
        self.seed_depot(positions=3, transactions=4)
        path = safety.backup("test")
        self.assertTrue(os.path.exists(path))
        f = safety.facts(path)
        self.assertEqual((f["positions"], f["transactions"]), (3, 4))

        conn = database.get_connection()           # disaster: everything gone
        conn.execute("DELETE FROM positions")
        conn.execute("DELETE FROM transactions")
        conn.commit()
        conn.close()
        safety.restore(path, force=True)
        self.assertEqual(len(database.get_positions()), 3)
        self.assertEqual(len(database.get_transactions()), 4)
        self.assertTrue(any(b["reason"] == "vor-restore" for b in safety.list_backups()), "the state before the restore is kept too")

    def test_min_interval_skips_repeated_backups(self):
        self.seed_depot()
        self.assertIsNotNone(safety.backup("a", min_interval_s=600))
        self.assertIsNone(safety.backup("b", min_interval_s=600))

    def test_rotation_keeps_the_fullest_backup_of_an_old_day(self):
        self.seed_depot(positions=3, transactions=4)
        good = safety.backup("good")
        conn = database.get_connection()
        conn.execute("DELETE FROM transactions")
        conn.commit()
        conn.close()
        wiped = safety.backup("wiped")
        self.assertTrue(next(b for b in safety.list_backups() if b["path"] == wiped)["suspect"], "a backup holding far less is marked")
        old = time.time() - 5 * 86400                # both are 5 days old, same day, the wiped one is newer
        for path, shift in ((good, 0), (wiped, 60)):
            for ext in (".db", ".json"):
                os.utime(path[:-3] + ext, (old + shift, old + shift))
        for i in range(5):                           # five fresh ones take the "newest 5" slots
            time.sleep(0.01)
            safety.backup(f"fresh{i}")
        safety.rotate()
        left = {b["path"] for b in safety.list_backups()}
        self.assertIn(good, left, "the good one survives although a newer (wiped) one exists")
        self.assertNotIn(wiped, left)

    def test_second_copy_follows_and_never_takes_over_a_wiped_database(self):
        self.seed_depot(positions=3, transactions=4)
        safety.backup("good")
        self.assertEqual(safety.facts(safety.copy_path())["transactions"], 4)
        conn = database.get_connection()
        conn.execute("DELETE FROM transactions")
        conn.commit()
        conn.close()
        safety.backup("wiped")
        self.assertEqual(safety.facts(safety.copy_path())["transactions"], 4)

    def test_pre_operation_backups_outlive_the_daily_rule(self):
        self.seed_depot()
        keep = safety.backup("vor-sync")
        for i in range(6):
            safety.backup(f"x{i}")
        old = time.time() - 3 * 86400
        for ext in (".db", ".json"):
            os.utime(keep[:-3] + ext, (old, old))
        safety.rotate()
        self.assertIn(keep, {b["path"] for b in safety.list_backups()})


class CheckTests(TempDb):
    def test_healthy_database_passes(self):
        self.seed_depot()
        self.start_run()
        self.buy()
        safety.backup("t")
        res = safety.check()
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(res["sim_ok"])

    def test_wiped_positions_and_transactions_are_reported(self):
        self.seed_depot(positions=3, transactions=10)
        safety.backup("t")
        conn = database.get_connection()
        conn.execute("DELETE FROM positions")
        conn.execute("DELETE FROM transactions WHERE id > 2")
        conn.commit()
        conn.close()
        res = safety.check()
        self.assertFalse(res["ok"])
        self.assertTrue(any("Positionen" in p for p in res["problems"]))
        self.assertTrue(any("Umsätze" in p for p in res["problems"]))

    def test_ledger_edit_is_caught_by_the_hash_chain(self):
        self.start_run()
        self.buy()
        conn = sqlite3.connect(database.DB_PATH)
        conn.execute("DROP TRIGGER sim_ledger_no_update")        # whoever gets here has to remove the trigger first
        conn.execute("UPDATE sim_ledger SET amount = -1 WHERE kind = 'BUY'")
        conn.commit()
        conn.close()
        res = safety.check()
        self.assertFalse(res["sim_ok"])
        self.assertTrue(any("Sim-Protokoll 'ki'" in p for p in res["problems"]))

    def test_ledger_truncation_is_caught_by_the_backup(self):
        """Deleting the newest entries keeps the chain valid, but the earlier backup knows they existed."""
        self.start_run()
        self.buy()
        self.sell()
        safety.backup("t")
        conn = sqlite3.connect(database.DB_PATH)
        conn.execute("DROP TRIGGER sim_ledger_no_delete")
        conn.execute("DELETE FROM sim_ledger WHERE kind = 'SELL'")
        conn.commit()
        conn.close()
        res = safety.check()
        self.assertFalse(res["sim_ok"])
        self.assertTrue(any("passt nicht zur Sicherung" in p for p in res["problems"]), res["problems"])

    def test_sim_gate_blocks_automatic_jobs_on_a_broken_ledger(self):
        self.start_run()
        self.buy()
        self.assertTrue(safety.sim_gate())
        conn = sqlite3.connect(database.DB_PATH)
        conn.execute("DROP TRIGGER sim_ledger_no_update")
        conn.execute("UPDATE sim_ledger SET shares = 99 WHERE kind = 'BUY'")
        conn.commit()
        conn.close()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(safety.sim_gate())
