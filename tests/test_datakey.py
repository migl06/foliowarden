"""The key (datakey.py), encrypted databases (dbaccess.py) and what the app does without the key. All keys and data are invented."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from starlette.testclient import TestClient

import advisor
import broker
import database
import datakey
import dbaccess
import key_page
import mcp_access
import move_data
import paths
import safety
import simulation
import system
from tests import needs_linux, ROOT, assert_private
from tests.fake_keyring import FakeKeyring
from tests.support import TempDb

FAKE = os.path.join(ROOT, "tests", "fake_keyring.py")
SECRET_NAME = "Geheime Testfirma"


def head(path):
    with open(path, "rb") as f:
        return f.read(16)


def plain(path):
    return head(path) == b"SQLite format 3\0"


class WithKeyring(unittest.TestCase):
    def use_keyring(self, folder):
        self.ring = FakeKeyring(os.path.join(folder, "ring.json"))
        env = {k: v for k, v in os.environ.items() if k != "DEPOTLIVE_PLAINTEXT"}
        for p in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(datakey, "store", self.ring), mock.patch.dict(datakey._keys, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def use_home(self):
        """The whole data folder lies beside the database, not only what belongs to it by name. With the invented profile."""
        shutil.copytree(paths.profile_dir(), os.path.join(self._dir, "profil"))
        p = mock.patch.dict(os.environ, DEPOTLIVE_HOME=self._dir, DEPOTLIVE_DB=database.DB_PATH)
        p.start()
        self.addCleanup(p.stop)

    def forget(self):
        """Like a new process."""
        datakey._keys.clear()


class Encrypted(TempDb, WithKeyring):
    """A new data folder; the ring lies elsewhere."""

    def setUp(self):
        ring = tempfile.mkdtemp(prefix="depotlive-ring-")
        self.addCleanup(shutil.rmtree, ring, True)
        self.use_keyring(ring)
        super().setUp()
        self.db = database.DB_PATH
        self.key = datakey.load(self.db)

    def script(self, name, *args, **env):
        base = {k: v for k, v in os.environ.items() if not k.startswith(("DEPOTLIVE_", "LC_"))}
        return subprocess.run([sys.executable, "-W", "ignore", FAKE, self.ring.path, os.path.join(ROOT, "backend", name), *args], text=True, timeout=120,
                              capture_output=True, stdin=subprocess.DEVNULL, env={**base, "DEPOTLIVE_HOME": self._dir, "DEPOTLIVE_PORT": "1", "LANG": "de_DE", **env})


class NewFolder(Encrypted):
    def test_every_database_is_encrypted_with_one_key(self):
        self.seed_depot()
        database.save_position({**database.get_positions()[0], "isin": "ISINX", "name": SECRET_NAME})
        broker._orders().close()
        mcp_access._connect().close()
        backup = safety.backup("test")
        files = [self.db, safety.copy_path(), broker.orders_path(), paths.mcp_access_path(self.db), backup]
        for path in files:
            self.assertFalse(plain(path), path)
            self.assertTrue(dbaccess.is_encrypted(path) and dbaccess.is_database(path), path)
            with open(path, "rb") as f:
                self.assertNotIn(SECRET_NAME.encode(), f.read())
        self.assertEqual(len(json.load(open(self.ring.path))), 1)
        self.assertEqual({p["name"] for p in database.get_positions()}, {"Aktie 0", "Aktie 1", SECRET_NAME})

    def test_the_key_is_only_in_the_keyring(self):
        safety.backup("test")
        code = datakey.new_recovery_code(self.db)
        for folder, _, files in os.walk(self._dir):
            for name in files:
                with open(os.path.join(folder, name), "rb") as f:
                    content = f.read()
                for secret in (self.key.encode(), bytes.fromhex(self.key), code.encode(), code.replace("-", "").encode()):
                    self.assertNotIn(secret, content, name)
        assert_private(self, paths.data_key_path(self.db))
        self.assertNotIn(self.key, repr(database.get_connection()))

    def test_callers_notice_no_difference(self):
        self.seed_depot()
        conn = database.get_connection()
        self.addCleanup(conn.close)
        row = conn.execute("SELECT * FROM positions ORDER BY id").fetchone()
        self.assertEqual((row["name"], row[4], dict(row)["shares"]), ("Aktie 0", "", 1.0))
        self.assertEqual([r["name"] for r in conn.cursor().execute("SELECT name FROM positions ORDER BY id")], ["Aktie 0", "Aktie 1"])
        self.assertEqual([conn.execute(f"PRAGMA {p}").fetchone()[0] for p in ("busy_timeout", "synchronous")], [30000, 2])
        self.assertEqual((conn.isolation_level, simulation._conn().isolation_level), ("", None))
        with self.assertRaises(dbaccess.Error) as e:
            conn.execute("SELECT * FROM nowhere")
        self.assertEqual(type(e.exception).__name__, "OperationalError")
        with self.assertRaises(dbaccess.Error):
            conn.execute("INSERT INTO settings (key, value) VALUES ('sync_mode', 'x')")
        try:                                         # the form simulation.py uses
            conn.executescript("nonsense")
        except (ValueError, dbaccess.Error):
            pass
        late = dbaccess.connect(self.db)
        self.addCleanup(late.close)
        late.row_factory = dbaccess.Row              # set afterwards, as safety.py does
        self.assertEqual(late.execute("SELECT 1 AS one").fetchone()["one"], 1)

    def test_readonly_and_immutable(self):
        for immutable in (False, True):
            conn = dbaccess.connect(self.db, readonly=True, immutable=immutable)
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0], 0)
            with self.assertRaises(dbaccess.Error):
                conn.execute("CREATE TABLE x (a)")
            missing = os.path.join(self._dir, "fehlt.db")
            with self.assertRaises(dbaccess.Error):
                dbaccess.connect(missing, readonly=True, immutable=immutable)
            self.assertFalse(os.path.exists(missing))

    def test_backup_and_restore(self):
        self.seed_depot(positions=2)
        file = safety.backup("gut")
        database.delete_position(1)
        self.forget()
        safety.restore(file, force=True)
        self.assertEqual(len(database.get_positions()), 2)
        safety.restore(safety.copy_path(), force=True)
        self.assertEqual(len(database.get_positions()), 2)
        self.assertTrue(safety.check()["ok"])
        with open(self.db, "r+b") as f:              # a damaged database is why one restores
            f.write(b"x" * 8192)
        self.assertEqual(dbaccess.problem(self.db).kind, "wrong")
        safety.restore(file, force=True)
        self.assertTrue([n for n in os.listdir(self._dir) if n.startswith("depot.db.defekt-")], "put aside, not deleted")
        self.assertEqual(len(database.get_positions()), 2)

    def test_no_backup_across_kinds(self):
        other = os.path.join(tempfile.mkdtemp(dir=self._dir), "alt.db")
        with mock.patch.dict(os.environ, DEPOTLIVE_PLAINTEXT="1"):
            old = dbaccess.connect(other)
        self.addCleanup(old.close)
        old.execute("CREATE TABLE positions (a)")
        old.commit()
        conn = database.get_connection()
        self.addCleanup(conn.close)
        with self.assertRaises(dbaccess.Error):
            conn.backup(old)
        with self.assertRaises(TypeError):
            old.backup(conn)
        old.execute("INSERT INTO positions VALUES (7)")
        old.commit()
        safety.restore(other, force=True)            # restoring converts first
        self.assertFalse(plain(self.db))
        self.assertEqual(conn.execute("SELECT a FROM positions").fetchall()[0][0], 7)

    def test_the_ledger_is_evaluated_the_same(self):
        self.start_run()
        self.buy()
        self.sell()
        rows = self.rows()
        self.assertTrue(simulation.verify_chain(rows)["ok"])
        safety.golden_update()
        self.assertEqual(safety.check_golden(), [])
        other = tempfile.mkdtemp(dir=self._dir)
        with mock.patch.dict(os.environ, DEPOTLIVE_PLAINTEXT="1"), mock.patch.object(database, "DB_PATH", os.path.join(other, "depot.db")):
            database.init_db()
            simulation.init_sim_tables()
            conn = database.get_connection()
            conn.executemany(f"INSERT INTO sim_ledger ({', '.join(rows[0])}) VALUES ({', '.join('?' * len(rows[0]))})", [tuple(r.values()) for r in rows])
            conn.commit()
            conn.close()
            self.assertTrue(plain(database.DB_PATH))
            self.assertEqual(safety.check_golden(golden_file=paths.golden_path(self.db)), [])

    def test_moving_checks_encrypted_databases(self):
        safety.backup("test")
        _, dbs = move_data.check_folder(self._dir)
        self.assertIn("depot.db", dbs)
        self.assertIn("depot-kopie.db", dbs)
        self.assertNotIn("datakey.json", dbs)

    def test_looking_at_a_file_keeps_the_locks_of_other_connections(self):
        conn = database.get_connection()
        self.addCleanup(conn.close)
        conn.execute("BEGIN IMMEDIATE")
        for _ in range(3):
            self.assertTrue(dbaccess.is_encrypted(self.db))
            database.get_positions()
        code = ("import sys; sys.path[:0] = sys.argv[1:3]; import datakey, dbaccess; from fake_keyring import FakeKeyring\n"
                "datakey.store = FakeKeyring(sys.argv[3]); c = dbaccess.connect(sys.argv[4], timeout=0.2)\n"
                "try: c.execute('BEGIN IMMEDIATE'); print('free')\nexcept dbaccess.Error as e: print(e)")
        res = subprocess.run([sys.executable, "-c", code, os.path.join(ROOT, "tests"), os.path.join(ROOT, "backend"), self.ring.path, self.db],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.stdout.strip(), "database is locked", res.stderr)


class Folders(WithKeyring):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="depotlive-key-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.use_keyring(self.dir)
        self.home = os.path.join(self.dir, "home")
        self.db = os.path.join(paths.ensure_dir(self.home), "depot.db")

    def make(self, path=None):
        conn = dbaccess.connect(path or self.db)
        conn.execute("CREATE TABLE t (a)")
        conn.commit()
        conn.close()

    def test_a_folder_with_unencrypted_data_stays_as_it_is(self):
        with mock.patch.dict(os.environ, DEPOTLIVE_PLAINTEXT="1"):
            self.make()
        self.assertIsNone(dbaccess.problem(self.db))
        self.make(paths.mcp_access_path(self.db))
        os.remove(self.db)
        self.make()                                  # lost, but mcp_access.db shows that the folder is not new
        self.assertTrue(plain(self.db) and plain(paths.mcp_access_path(self.db)))
        self.assertFalse(os.path.exists(paths.data_key_path(self.db)) or os.path.exists(self.ring.path))

    def test_a_demo_needs_no_keyring(self):
        self.ring.fails = "no_service"
        open(os.path.join(self.home, paths.DEMO_NAME), "w").close()
        self.make()
        self.assertTrue(plain(self.db))

    def test_no_keyring_never_means_unencrypted(self):
        for kind in ("no_service", "locked", "package"):
            self.ring.fails = kind
            self.assertEqual(dbaccess.problem(self.db).kind, kind)
            for path in (self.db, paths.mcp_access_path(self.db)):
                with self.assertRaises(datakey.Unavailable):
                    dbaccess.connect(paths.ensure_private_file(path))
                self.assertEqual(os.path.getsize(path), 0)
        self.assertFalse(os.path.exists(paths.data_key_path(self.db)))
        self.ring.fails = "locked"
        self.assertIsNone(dbaccess.problem(self.db, prompt=True))
        self.make()
        self.assertFalse(plain(self.db))

    def test_each_folder_has_its_own_key(self):
        other = os.path.join(paths.ensure_dir(os.path.join(self.dir, "zwei")), "depot.db")
        self.make()
        self.make(other)
        self.assertNotEqual(datakey.load(self.db), datakey.load(other))
        shutil.copyfile(paths.data_key_path(other), paths.data_key_path(self.db))
        self.assertEqual(dbaccess.problem(self.db).kind, "wrong")

    def test_lost_key_file(self):
        self.make()
        os.remove(paths.data_key_path(self.db))
        self.assertEqual(dbaccess.problem(self.db).kind, "key_file")
        with self.assertRaises(datakey.Unavailable):         # no unencrypted neighbour, no second key either
            dbaccess.connect(paths.mcp_access_path(self.db))
        with open(paths.data_key_path(self.db), "w") as f:
            f.write("{")
        self.assertEqual(dbaccess.problem(self.db).kind, "key_file")

    def test_recovery_code(self):
        self.make()
        self.assertEqual(datakey.recovery_state(self.db), {"encrypted": True, "recovery": False})
        first, code = datakey.new_recovery_code(self.db), datakey.new_recovery_code(self.db)
        self.assertRegex(code, r"^([0-9A-HJKMNP-TV-Z]{4}-){6}[0-9A-HJKMNP-TV-Z]{4}$")
        with self.assertRaises(ValueError):          # replaced by the second one
            datakey.confirm_recovery_code(self.db, first)
        paths.ensure_dir(paths.backup_dir(self.db))
        datakey.confirm_recovery_code(self.db, code)
        self.assertTrue(datakey.recovery_state(self.db)["recovery"])
        self.assertEqual(datakey._read(os.path.join(paths.backup_dir(self.db), paths.DATA_KEY_NAME), self.db),
                         datakey._read(paths.data_key_path(self.db), self.db))
        os.remove(self.ring.path)                    # another computer
        self.forget()
        self.assertEqual(dbaccess.problem(self.db).kind, "missing")
        for bad in (first, code[:-1], "", datakey._new_code()):
            with self.assertRaises(ValueError):
                datakey.recover(self.db, bad)
        self.assertEqual(dbaccess.problem(self.db).kind, "missing")
        datakey.recover(self.db, f" {code.lower().replace('-', ' ').replace('0', 'o').replace('1', 'l')} ")
        self.forget()
        self.assertIsNone(dbaccess.problem(self.db))

    def test_without_a_code_the_text_does_not_ask_for_one(self):
        self.make()
        os.remove(self.ring.path)
        self.forget()
        self.assertEqual(dbaccess.problem(self.db).kind, "missing_no_code")

    def test_check_characters_find_every_simple_typo(self):
        for _ in range(20):
            code = datakey._new_code().replace("-", "")
            self.assertEqual(datakey._clean(code), code)
            for i, c in enumerate(code):
                for other in datakey._ALPHABET.replace(c, ""):
                    self.assertIsNone(datakey._clean(code[:i] + other + code[i + 1:]))
                if i and code[i - 1] != c and i != 26:     # across the border to the check characters it is only very likely
                    self.assertIsNone(datakey._clean(code[:i - 1] + c + code[i - 1] + code[i + 1:]))


class Processes(Encrypted):
    def test_programs_get_the_key_themselves_and_never_show_it(self):
        for args in (("safety.py", "check"), ("safety.py", "backup"), ("sim_watch.py",), ("sim_agent.py",), ("sim_bot.py",), ("mcp_server.py",)):
            with self.subTest(args):
                res = self.script(*args)
                # the watcher ends with 1 without a trading profile, after it has read the database
                self.assertEqual(res.returncode, 1 if "Handelsprofil" in res.stdout else 0, (res.stdout + res.stderr)[-2000:])
                self.assertNotIn(self.key, res.stdout + res.stderr)

    def test_without_the_key_they_end_with_the_reason(self):
        before = head(self.db), os.stat(self.db).st_mtime_ns
        for name in ("safety.py", "sim_watch.py", "sim_agent.py", "sim_bot.py", "sim_wake.py", "mcp_server.py", "broker.py"):
            for kind, text in (("locked", "gesperrt"), ("no_service", "nicht erreichbar")):
                with self.subTest(name, kind=kind):
                    res = self.script(name, FAKE_KEYRING_FAILS=kind)
                    self.assertEqual((res.returncode, res.stdout), (1, ""))
                    self.assertIn(text, res.stderr)
                    self.assertNotIn("Traceback", res.stderr)
        self.assertEqual((head(self.db), os.stat(self.db).st_mtime_ns), before)

    def test_many_start_and_write_at_once(self):
        home = os.path.join(self._dir, "neu")
        code = ("import sys; sys.path[:0] = sys.argv[1:3]; import datakey; from fake_keyring import FakeKeyring\n"
                "datakey.store = FakeKeyring(sys.argv[3]); import database, mcp_access; from concurrent.futures import ThreadPoolExecutor\n"
                "def work(i): database.set_setting(f'{sys.argv[4]}-{i}', i); mcp_access._connect().close(); return len(database.get_positions())\n"
                "list(ThreadPoolExecutor(3).map(work, range(8)))")
        env = {**{k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_")}, "DEPOTLIVE_HOME": home}
        jobs = [subprocess.Popen([sys.executable, "-c", code, os.path.join(ROOT, "tests"), os.path.join(ROOT, "backend"), self.ring.path, str(n)],
                                 env=env, stderr=subprocess.PIPE, text=True) for n in range(5)]
        for job in jobs:
            err = job.communicate(timeout=120)[1]
            self.assertEqual(job.returncode, 0, err[-2000:])
        with mock.patch.object(database, "DB_PATH", os.path.join(home, "depot.db")):
            self.assertFalse(plain(database.DB_PATH))
            conn = database.get_connection()
            self.addCleanup(conn.close)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM settings WHERE key LIKE '%-%'").fetchone()[0], 40)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(len(json.load(open(self.ring.path))), 2, "the losers take their key back out")
        self.assertEqual([n for n in os.listdir(home) if n.endswith(".neu")], [])


class RealKeyring(unittest.TestCase):
    """SecretService against a stand-in for the library: what it asks for, without any real keyring."""

    def ask(self, prompt, locked=True, dismissed=False, missing=False):
        import keyring.backends.SecretService as backend
        import secretstorage
        found = mock.Mock(**{"is_locked.return_value": locked, "unlock.return_value": dismissed, "search_items.return_value": iter(())})
        effect = secretstorage.exceptions.ItemNotFoundException if missing else None
        with mock.patch.object(secretstorage, "dbus_init"), mock.patch.object(secretstorage, "Collection", return_value=found, side_effect=effect), \
             mock.patch.object(secretstorage, "get_default_collection", return_value=found) as create, \
             mock.patch.object(backend.Keyring, "_query", return_value={}), mock.patch.object(datakey, "_session_bus", mock.MagicMock()), \
             mock.patch.dict(os.environ, PYTHON_KEYRING_BACKEND="keyrings.alt.file.PlaintextKeyring"):
            try:
                return datakey.SecretService().get("x", prompt), found, create
            except datakey.Unavailable as e:
                return e.kind, found, create

    @needs_linux("the Linux keyring")
    def test_only_the_user_opens_the_window(self):
        kind, found, _ = self.ask(False)
        self.assertEqual(kind, "locked")
        found.unlock.assert_not_called()
        kind, found, _ = self.ask(True)
        self.assertIsNone(kind)
        found.unlock.assert_called_once()
        self.assertEqual(self.ask(True, dismissed=True)[0], "locked")
        kind, _, create = self.ask(False, missing=True)
        self.assertEqual(kind, "locked")
        create.assert_not_called()
        self.assertIsNone(self.ask(False, locked=False)[0])

    @needs_linux("the Linux keyring")
    def test_no_service(self):
        import secretstorage
        with mock.patch.object(secretstorage, "dbus_init", side_effect=secretstorage.exceptions.SecretServiceNotAvailableException("x")), \
             self.assertRaises(datakey.Unavailable) as e, self.assertLogs(datakey.log):
            datakey.SecretService().get("x")
        self.assertEqual(e.exception.kind, "no_service")


class Vault:
    """win32cred with its documented limit. Names do not tell upper from lower case."""
    CRED_TYPE_GENERIC, CRED_PERSIST_SESSION, CRED_PERSIST_LOCAL_MACHINE, CRED_PERSIST_ENTERPRISE = 1, 1, 2, 3

    class error(Exception):
        def __init__(self, code, function):
            super().__init__(code, function)
            self.winerror, self.funcname = code, function

    def __init__(self):
        self.entries, self.broken = {}, None

    def _find(self, function, target):
        if self.broken or target.lower() not in self.entries:
            raise self.error(self.broken or 1168, function)
        return target.lower()

    def CredRead(self, TargetName, Type):
        return dict(self.entries[self._find("CredRead", TargetName)])

    def CredWrite(self, credential, flags):
        blob = credential["CredentialBlob"].encode("utf-16-le")
        if self.broken or len(blob) > 2560:
            raise self.error(self.broken or 1783, "CredWrite")
        self.entries[credential["TargetName"].lower()] = {**credential, "CredentialBlob": blob}

    def CredDelete(self, TargetName, Type):
        del self.entries[self._find("CredDelete", TargetName)]


class OnWindows(Folders):
    """The same as with the ring above, but with keyring's code for Windows on a stand-in for the Credential Manager."""

    def setUp(self):
        import keyring.backends.Windows as backend
        super().setUp()
        self.vault, self.backend = Vault(), backend
        for p in (mock.patch.object(backend, "win32cred", self.vault, create=True), mock.patch.object(backend, "missing_deps", None),
                  mock.patch.object(backend, "pywintypes", self.vault, create=True), mock.patch.object(datakey, "store", datakey.WindowsVault()),
                  mock.patch.dict(os.environ, PYTHON_KEYRING_BACKEND="keyrings.alt.file.PlaintextKeyring", KEYRING_PROPERTY_PERSIST="session")):
            p.start()
            self.addCleanup(p.stop)

    # these look into the ring itself or need none
    test_a_folder_with_unencrypted_data_stays_as_it_is = test_a_demo_needs_no_keyring = None
    test_recovery_code = test_without_a_code_the_text_does_not_ask_for_one = None
    test_check_characters_find_every_simple_typo = None

    def test_no_keyring_never_means_unencrypted(self):
        for missing, broken, kind in ((True, None, "package"), (None, 1312, "no_service")):      # 1312: ERROR_NO_SUCH_LOGON_SESSION
            self.vault.broken = broken
            with mock.patch.object(self.backend, "missing_deps", missing):
                self.assertEqual(dbaccess.problem(self.db, prompt=True).kind, kind)
                with self.assertRaises(datakey.Unavailable):
                    dbaccess.connect(paths.ensure_private_file(self.db))
            self.assertEqual(os.path.getsize(self.db), 0)
        self.assertFalse(os.path.exists(paths.data_key_path(self.db)))

    def test_an_entry_for_each_key_on_this_computer_only(self):
        names = ["a" * 32, "b" * 32]
        for name in names:
            datakey.store.set(name, name * 2)
        self.assertEqual([datakey.store.get(n) for n in names], [n * 2 for n in names])
        self.assertEqual(sorted(self.vault.entries), [f"foliowarden/{n}" for n in names])
        self.assertEqual({e["Persist"] for e in self.vault.entries.values()}, {self.vault.CRED_PERSIST_LOCAL_MACHINE})
        datakey.store.delete(names[0])
        self.assertIsNone(datakey.store.get(names[0]))
        with self.assertRaises(datakey.Unavailable):
            datakey.store.delete(names[0])
        with self.assertRaises(datakey.Unavailable):
            datakey.store.set(names[0], "x" * 1281)
        datakey.forget(names[0])

    def test_a_folder_opens_under_the_other_system_with_the_code(self):
        for here, there in ((self.ring, datakey.store), (datakey.store, self.ring)):
            old, new = (os.path.join(tempfile.mkdtemp(dir=self.dir), name) for name in ("depotlive", "FolioWarden"))
            db = os.path.join(old, "depot.db")
            with mock.patch.object(datakey, "store", here), mock.patch.object(system, "default_data_dir", lambda: old):
                self.make(paths.ensure_dir(old) and db)
                code = datakey.new_recovery_code(db)
                datakey.confirm_recovery_code(db, code)
            shutil.copytree(old, new)
            self.forget()
            with self.subTest(type(there).__name__), mock.patch.object(datakey, "store", there), \
                    mock.patch.object(system, "default_data_dir", lambda: new), mock.patch.dict(os.environ):
                for name in ("DEPOTLIVE_HOME", "DEPOTLIVE_DB"):
                    os.environ.pop(name, None)
                self.assertEqual(paths.db_path(), os.path.join(new, "depot.db"))
                self.assertEqual(dbaccess.problem(paths.db_path()).kind, "missing")
                with self.assertRaises(ValueError):
                    datakey.recover(paths.db_path(), datakey._new_code())
                datakey.recover(paths.db_path(), code)
                self.forget()
                self.assertIsNone(dbaccess.problem(paths.db_path()))
                conn = dbaccess.connect(paths.db_path())
                self.assertEqual(conn.execute("SELECT count(*) FROM t").fetchone()[0], 0)
                conn.close()


class Page(Encrypted):
    def setUp(self):
        super().setUp()
        import main
        self.client = TestClient(main.app, base_url="http://localhost:8642")
        self.starts = 0
        self.addCleanup(key_page._state.update, problem=None, start=None)

    async def _start(self):
        self.starts += 1

    def begin(self):
        self.forget()
        asyncio.run(key_page.begin(self._start))

    def test_open(self):
        self.begin()
        self.assertEqual((self.starts, key_page._state["problem"]), (1, None))
        self.assertEqual(self.client.get("/api/encryption").json(), {"locked": None, "encrypted": True, "recovery": False})

    def test_locked(self):
        self.ring.fails = "locked"
        self.begin()
        self.assertEqual(self.starts, 0)
        res = self.client.get("/api/portfolio")
        self.assertEqual(res.status_code, 503)
        self.assertIn("Schlüsselbund", self.client.get("/api/settings", headers={"Accept-Language": "de-DE,en"}).json()["detail"])
        page = self.client.get("/", headers={"Accept": "text/html", "Accept-Language": "fr"})
        self.assertEqual(page.status_code, 503)
        self.assertIn("Déverrouiller", page.text)
        self.assertEqual(self.client.get("/api/encryption").json()["locked"], "locked")
        self.assertEqual(self.ring.prompts, 0, "looking opens no window")
        self.assertEqual(self.client.post("/api/encryption/unlock", headers={"Origin": "https://example.com"}).status_code, 403)
        self.assertIsNone(self.client.post("/api/encryption/unlock").json()["locked"])
        self.assertEqual((self.ring.prompts, self.starts), (1, 1))
        self.assertEqual(self.client.get("/api/encryption").status_code, 200)
        self.assertEqual(self.starts, 1)

    def test_recover_on_another_computer(self):
        code = self.client.post("/api/encryption/recovery-code").json()["code"]
        self.assertEqual(self.client.post("/api/encryption/recovery-code/confirm", json={"code": code}).json(), {"ok": True})
        self.assertEqual(self.client.post("/api/encryption/recovery-code").status_code, 409)
        os.remove(self.ring.path)
        self.begin()
        self.assertIn('id="f"', self.client.get("/", headers={"Accept": "text/html"}).text)
        wrong = self.client.post("/api/encryption/recover", json={"code": datakey._new_code()})
        self.assertEqual((wrong.status_code, self.starts), (400, 0))
        self.assertIsNone(self.client.post("/api/encryption/recover", json={"code": code}).json()["locked"])
        self.assertEqual(self.starts, 1)

    def test_the_key_is_in_no_answer(self):
        self.seed_depot()
        advisor.init_alerts_table()
        for path in ("/api/encryption", "/api/health", "/api/settings", "/api/backup/export"):
            self.assertIsNone(re.search(self.key, self.client.get(path).text), path)


if __name__ == "__main__":
    unittest.main()
