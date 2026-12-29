"""The invented depot: always the same, without internet, never into a folder that holds something."""
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from tests import ROOT

# every way out is closed before the demo runs, and it then reads its own data back the way the app does
OFFLINE = """
import socket, sys
def no(*a, **k): raise AssertionError("the demo asked the internet")
socket.socket.connect = socket.getaddrinfo = no
import curl_cffi.requests
curl_cffi.requests.Session.request = no
sys.path.insert(0, "backend")
import demo
assert demo.main(["--home", sys.argv[1]]) == 0
import history, main
assert main.get_portfolio()["summary"]["total_value"] > 0
assert len(history.get_portfolio_history()["points"]) > 200
assert main.get_portfolio_analysis_summary()["dividends"]
assert main.dev_proxy("https://query1.finance.yahoo.com/v8/finance/chart/NRTH.DEMO?range=10y").body
"""


class Demo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="depotlive-demo-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_python(self, *args):
        env = {**os.environ, "LC_ALL": "de_DE.UTF-8", "DEPOTLIVE_HOME": os.path.join(self.dir, "other"), "DEPOTLIVE_DB": os.path.join(self.dir, "other.db")}
        return subprocess.run([sys.executable, "-W", "ignore", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)

    def content(self, home):
        with sqlite3.connect(os.path.join(home, "depot.db")) as conn:
            tx = conn.execute("SELECT broker, isin, name, type, shares, price, total_amount, fees, taxes, date FROM transactions ORDER BY id").fetchall()
            pos = conn.execute("SELECT broker, symbol, name, shares, buy_price FROM positions ORDER BY symbol").fetchall()
        with open(os.path.join(home, "demo.json"), encoding="utf-8") as f:
            return tx, pos, f.read()

    def test_offline_and_always_the_same(self):
        one, two = os.path.join(self.dir, "one"), os.path.join(self.dir, "two")
        res = self.run_python("-c", OFFLINE, one)
        self.assertEqual(res.returncode, 0, res.stderr[-4000:])
        self.assertEqual(self.run_python("backend/demo.py", "--home", two).returncode, 0)
        a, b = self.content(one), self.content(two)
        self.assertEqual(a, b)
        transactions, positions, _ = a
        self.assertGreater(len(transactions), 20)
        self.assertEqual({p[0] for p in positions}, {"Sample Broker", "Example Bank"})     # English, like the README
        self.assertTrue(all(p[1].endswith(".DEMO") for p in positions))
        days = [t[9].split(".")[::-1] for t in transactions]
        self.assertEqual((min(days)[0], max(days)[0]), ("2025", "2026"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "other.db")), "DEPOTLIVE_DB must not redirect the demo")

    def test_a_folder_with_data_is_refused(self):
        with open(os.path.join(self.dir, "note.txt"), "w") as f:
            f.write("mine")
        res = self.run_python("backend/demo.py", "--home", self.dir)
        self.assertEqual(res.returncode, 1)
        self.assertIn("nicht leer", res.stderr)
        self.assertEqual(os.listdir(self.dir), ["note.txt"])
