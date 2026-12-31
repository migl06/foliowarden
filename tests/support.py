import io
import logging
import os
import shutil
import tempfile
import unittest
from unittest import mock

import database
import safety
import simulation


class TempDb(unittest.TestCase):
    """Every test gets its own empty database (and backup folder) next to a fresh temp dir."""

    def setUp(self):
        logging.disable(logging.CRITICAL)            # expected warnings (wiped backups, NaN) stay out of the test output
        self.addCleanup(logging.disable, logging.NOTSET)
        self._dir = tempfile.mkdtemp(prefix="depotlive-t-")
        self._old = database.DB_PATH
        database.DB_PATH = os.path.join(self._dir, "depot.db")
        database.init_db()
        simulation.init_sim_tables()
        self.addCleanup(self._cleanup)
        self.splits = {}                             # symbol -> [(ex-date, ratio)]; no test asks Yahoo
        p = mock.patch.object(simulation, "_splits", lambda sym: self.splits.get(sym, []))
        p.start()
        self.addCleanup(p.stop)

    def _cleanup(self):
        database.DB_PATH = self._old
        shutil.rmtree(self._dir, ignore_errors=True)

    # --- helpers
    def seed_depot(self, positions=2, transactions=3):
        for i in range(positions):
            database.save_position({"broker": "Musterbroker", "symbol": f"S{i}", "isin": f"ISIN{i}", "wkn": "", "name": f"Aktie {i}",
                                    "shares": 1.0 + i, "buy_price": 100.0, "current_price": 110.0, "day_change_percent": 0.0,
                                    "day_change_amount": 0.0, "currency": "EUR"})
        for i in range(transactions):
            database.add_transaction({"broker": "Musterbroker", "isin": f"ISIN{i % max(positions, 1)}", "name": "x", "type": "BUY", "shares": 1.0,
                                      "price": 100.0, "total_amount": 100.0, "date": f"0{i + 1}.10.2026", "order_no": f"O{i}", "source_file": None})

    def ledger_add(self, entries, book="ki"):
        with simulation.use_book(book):
            conn = simulation._conn()
            try:
                conn.execute("BEGIN IMMEDIATE")
                simulation._append(conn, entries)
                conn.execute("COMMIT")
            finally:
                conn.close()

    def start_run(self, run_id=1, capital=10000.0, book="ki"):
        R = simulation.default_rules()
        self.ledger_add([{"run_id": run_id, "kind": "START", "eff_date": "2026-11-10", "amount": capital,
                          "data": {"rules": R, "rules_text": [], "benchmark_price": 100.0}}], book)

    def buy(self, run_id=1, symbol="AAA", shares=10.0, price=100.0, stop=90.0, date="2026-11-11", book="ki"):
        self.ledger_add([{"run_id": run_id, "kind": "BUY", "eff_date": date, "symbol": symbol, "name": symbol, "sector": "Tech",
                          "shares": shares, "price": price, "amount": -shares * price, "stop": stop, "data": {"ccy": "EUR", "reason": "test"}}], book)

    def sell(self, run_id=1, symbol="AAA", shares=10.0, price=110.0, date="2026-11-20", book="ki"):
        self.ledger_add([{"run_id": run_id, "kind": "SELL", "eff_date": date, "symbol": symbol, "name": symbol, "sector": "Tech",
                          "shares": shares, "price": price, "amount": shares * price, "data": {"trigger": "manual", "reason": "test"}}], book)

    def rows(self, book="ki"):
        with simulation.use_book(book):
            conn = simulation._conn()
            try:
                return simulation._load(conn)
            finally:
                conn.close()


def writable(function, path, _):
    """For shutil.rmtree: makes a read-only file, as git leaves them, removable on Windows."""
    os.chmod(path, 0o700)
    function(path)


def listed(folder):
    """What lies in a folder, without the file Windows locks it through (system.guarded)."""
    return sorted(n for n in os.listdir(folder) if n != "foliowarden.lock")
