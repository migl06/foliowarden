"""backend/dbaccess.py is the only way into a database, and each caller still gets the connection it had before."""
import ast
import os
import sqlite3
import tempfile
import unittest

import broker
import database
import dbaccess
import simulation
from tests import ROOT
from tests.support import TempDb


def uses_sqlite3(source):
    """Line numbers that reach for sqlite3: an import, the name handed to an import function, or another module's `.sqlite3`."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] + [a.name for a in node.names]
        elif isinstance(node, ast.Call):
            names = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        else:
            names = [node.attr] if isinstance(node, ast.Attribute) else []
        if any(n.split(".")[0] in ("sqlite3", "_sqlite3") for n in names):
            lines.append(node.lineno)
    return lines


class OneWayIn(unittest.TestCase):
    def test_no_other_module_uses_sqlite3(self):
        found = []
        for folder, _, files in os.walk(os.path.join(ROOT, "backend")):
            for name in files:
                path = os.path.join(folder, name)
                if name.endswith(".py") and path != dbaccess.__file__:
                    with open(path, encoding="utf-8") as f:
                        found += [f"{os.path.relpath(path, ROOT)}:{n}" for n in uses_sqlite3(f.read())]
        self.assertEqual(found, [], "open databases with dbaccess.connect and take Row and Error from dbaccess")

    def test_the_search_finds_the_ways_around(self):
        for source in ("import sqlite3", "import os, sqlite3 as s", "from sqlite3 import connect", "__import__('sqlite3')",
                       "importlib.import_module('sqlite3.dbapi2')", "dbaccess.sqlite3.connect('x')"):
            self.assertEqual(uses_sqlite3(source), [1], source)


class Connections(TempDb):
    def look(self, conn):
        self.addCleanup(conn.close)
        return (conn.execute("PRAGMA busy_timeout").fetchone()[0], conn.isolation_level, conn.row_factory,
                conn.execute("PRAGMA synchronous").fetchone()[0])

    def test_each_caller_gets_the_same_settings_as_before(self):
        full = 2
        self.assertEqual(self.look(database.get_connection()), (30000, "", sqlite3.Row, full))
        self.assertEqual(self.look(simulation._conn()), (30000, None, sqlite3.Row, full))
        self.assertEqual(self.look(broker._orders()), (10000, "", None, full))
        self.assertEqual(self.look(dbaccess.connect(database.db_file())), (5000, "", None, full))

    def test_readonly_neither_writes_nor_creates(self):
        for immutable in (False, True):
            conn = dbaccess.connect(database.db_file(), readonly=True, immutable=immutable)
            self.addCleanup(conn.close)
            with self.assertRaises(dbaccess.Error):
                conn.execute("CREATE TABLE x (a)")
            missing = os.path.join(tempfile.mkdtemp(dir=self._dir), "fehlt.db")
            with self.assertRaises(dbaccess.Error):
                dbaccess.connect(missing, readonly=True, immutable=immutable)
            self.assertFalse(os.path.exists(missing))

    def test_immutable_is_only_for_reading(self):
        with self.assertRaises(ValueError):
            dbaccess.connect(database.db_file(), immutable=True)


if __name__ == "__main__":
    unittest.main()
