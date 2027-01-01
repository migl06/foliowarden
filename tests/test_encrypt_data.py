"""Encrypting an existing data folder, the way back, and restoring backups of either kind. All keys and data are invented."""
import contextlib
import io
import json
import os
import re
import shlex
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
import encrypt_data
import key_page
import mcp_access
import move_data
import paths
import safety
import sealed
import simulation
import system
from tests import ON_WINDOWS, ROOT, assert_private, needs_linux
from tests.support import TempDb
from tests.test_datakey import FAKE, WithKeyring, plain


class Abort(BaseException):
    """Like Ctrl+C: no except Exception catches it."""


# the files beside the databases, invented
OTHERS = {"ai_provider.json": b'{"active": true, "url": "https://ki.example/v1", "key": "sk-erfunden", "models": {"chat": "a", "dashboard": "b"}}',
          "device_sync.json": b'{"secret_key": "aa", "devices": {"x": {"name": "Testhandy"}}}', "broker_live.json": b'{"adapter": "test", "dry_run": true}',
          "pdf_uploads/Kauf ä.pdf": b"%PDF-1.4 Testfirma", "pdf_uploads/postbox/Brief.PDF": b"%PDF-1.4 Brief",
          "sim_agent/2026-11-10_1720.log": b"# Sim-Runde 10.11.2026 17:20  (exit 0)\n\nBericht\r\nzwei\n", "sim_agent_live/2026-11-10_1720.log": b"# live\n"}


class Existing(TempDb, WithKeyring):
    """A data folder from before the encryption, with all its databases, a simulation and an old backup."""

    def setUp(self):
        with mock.patch.dict(os.environ, DEPOTLIVE_PLAINTEXT="1"):
            super().setUp()
        self.use_home()
        self.fill()
        ring = tempfile.mkdtemp(prefix="depotlive-ring-")
        self.addCleanup(shutil.rmtree, ring, True)
        self.use_keyring(ring)
        self.db = database.DB_PATH
        for name, value in (("server_answers", None), ("users_of", [])):
            self.patch(move_data, name, value)
        self.units = self.patch(encrypt_data, "active_units", [])
        self.codes, self.said = [], []

    def patch(self, where, name, value):
        p = mock.patch.object(where, name, return_value=value)
        self.addCleanup(p.stop)
        return p.start()

    def fill(self):
        self.seed_depot()
        self.start_run()
        self.buy()
        self.sell()
        broker._orders().close()
        mcp_access._connect().close()
        for file, content in OTHERS.items():
            path = os.path.join(self._dir, file)
            paths.ensure_dir(os.path.dirname(path))
            with open(path, "wb") as f:
                f.write(content)
            os.utime(path, (1_700_000_000, 1_700_000_000))
        self.old_backup = safety.backup("alt")
        safety.golden_update()

    # --- the user at the terminal
    def say(self, text):
        self.said.append(text)
        self.codes += [line.strip() for line in text.splitlines() if datakey._clean(line)]

    def ask(self, question):
        return "j" if "[j/N]" in question else self.codes[-1]

    def change(self, encrypt=True, **kw):
        return encrypt_data.change(encrypt, **{"say": self.say, "ask": self.ask, **kw})

    # --- what is there
    def content(self, path=None):
        conn = dbaccess.connect(path or self.db)
        try:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
            return {t: [tuple(r) for r in conn.execute(f'SELECT * FROM "{t}"')] for t in tables}
        finally:
            conn.close()

    def main_files(self):
        return [p for p in datakey.main_files(self.db) if os.path.exists(p)]

    def kinds(self):
        return {plain(p) for p in self.main_files()}

    def others(self):
        """{file: (is it encrypted, content)}"""
        return {os.path.relpath(f.path, self._dir).replace(os.sep, "/"): (sealed.is_sealed(f.path), sealed.read(*f)) for f in sealed.files(self.db)}

    def keys(self):
        if not os.path.exists(self.ring.path):
            return {}
        with open(self.ring.path) as f:
            return json.loads(f.read() or "{}")

    def assert_usable(self, before):
        self.forget()
        self.assertIsNone(database.problem())
        self.assertEqual({p: self.content(p) for p in self.main_files()}, before)
        self.assertTrue(safety.check()["ok"], safety.check()["problems"])
        self.assertTrue(simulation.verify_chain(self.rows())["ok"])
        self.assertEqual({n: content for n, (_, content) in self.others().items()}, OTHERS)


class Encrypting(Existing):
    def test_there_and_back(self):
        files = self.main_files()
        self.assertEqual(len(files), 4)
        before = {p: self.content(p) for p in files}
        self.assertTrue(self.change())
        self.assertEqual(self.kinds(), {False})
        self.assert_usable({**before, safety.copy_path(): self.content(safety.copy_path())})
        self.assertEqual({p: self.content(p) for p in files}, before)
        self.assertEqual(datakey.recovery_state(self.db), {"encrypted": True, "recovery": True})
        self.assertTrue(plain(self.old_backup), "old backups stay")
        self.assertTrue(any("vor-verschluesselung" in n and plain(os.path.join(safety.backup_dir(), n)) for n in os.listdir(safety.backup_dir()) if n.endswith(".db")))
        self.assertFalse(os.path.exists(paths.conversion_dir(self.db)))
        assert_private(self, self.db)
        self.assertEqual(self.others(), {n: (True, content) for n, content in OTHERS.items()})
        for name, content in OTHERS.items():
            with open(os.path.join(self._dir, name), "rb") as f:
                self.assertNotIn(content[-9:], f.read())
            assert_private(self, f.name)
            self.assertEqual(os.stat(f.name).st_mtime, 1_700_000_000)
        self.assertFalse(self.change(), "nothing left to do")
        first, first_backup = self.codes[0], safety.backup("verschluesselt-2")

        self.assertTrue(self.change(False))
        self.assertEqual(self.kinds(), {True})
        self.assertEqual(self.others(), {n: (False, content) for n, content in OTHERS.items()})
        self.assertFalse(os.path.exists(paths.data_key_path(self.db)))
        self.assertEqual({p: self.content(p) for p in files}, before)
        self.assertEqual(safety.check_file(first_backup)["problems"], [], "the key of the encrypted backups is still there")
        os.remove(paths.mcp_access_path(self.db))
        mcp_access._connect().close()                # encrypted backups do not make the folder an encrypted one
        self.assertTrue(plain(paths.mcp_access_path(self.db)))
        self.assertFalse(self.change(False))

        self.assertTrue(self.change())
        self.assertEqual(len(self.keys()), 1, "the same key again, so that every backup opens with it")
        self.assertEqual(safety.check_file(first_backup)["problems"], [])
        self.assertNotEqual(self.codes[-1], first)

    def test_only_on_command(self):
        database.init_db()
        safety.maintain()
        self.assertEqual({kind for kind, _ in self.others().values()}, {False})
        self.assertIsNone(database.problem())
        self.assertEqual((self.kinds(), self.keys()), ({True}, {}))

    def test_refused_while_somebody_uses_the_data(self):
        before = move_data.inventory(self._dir)
        uses = [] if ON_WINDOWS else [(move_data.users_of, ["1 (x)"])]      # there it is the open files, see below
        for target, value in ((move_data.server_answers, 8642), *uses, (self.units, ["foliowarden-simwatch.timer"])):
            with self.subTest(value=value):
                old, target.return_value = target.return_value, value
                with self.assertRaises(encrypt_data.Stop):
                    self.change()
                target.return_value = old
        self.assertEqual((move_data.inventory(self._dir), self.keys()), (before, {}))

    def test_a_job_that_starts_or_writes_meanwhile(self):
        before = {p: self.content(p) for p in self.main_files()}
        for look in (lambda: setattr(self.units, "return_value", ["foliowarden-sim.service"]), lambda: database.set_setting("x", "neu")):
            def ask(question):
                look()
                return self.ask(question)
            with self.assertRaises(encrypt_data.Stop):
                self.change(ask=ask)
            self.units.return_value = []
            self.assertEqual((self.kinds(), self.keys()), ({True}, {}))
        self.assertEqual(database.get_setting("x"), "neu")
        before[self.db] = self.content()
        self.assert_usable(before)

    @needs_linux("Windows closes the locks before the last look")
    def test_a_writer_waits_for_the_swap(self):
        seen = []
        def idle(db):
            if os.path.isdir(paths.conversion_dir(db)):      # the last look, with the locks held
                conn = dbaccess.connect(db, timeout=0)
                try:
                    conn.execute("BEGIN IMMEDIATE")
                except dbaccess.Error as e:
                    seen.append(str(e))
                finally:
                    conn.close()
        with mock.patch.object(encrypt_data, "require_idle", idle):
            self.change()
        self.assertEqual(seen, ["database is locked"])

    def test_where_open_files_block_the_locks_go_before_the_swap(self):
        before = {p: self.content(p) for p in self.main_files()}
        looked = []

        def in_use(path):
            if path == self.db and os.path.isdir(paths.conversion_dir(self.db)):
                conn = dbaccess.connect(path, timeout=0, isolation_level=None)
                try:
                    conn.execute("BEGIN EXCLUSIVE")      # fails if a lock of the swap were still held
                    conn.execute("ROLLBACK")
                finally:
                    conn.close()
                looked.append(path)
            return False
        with mock.patch.object(system, "OPEN_FILES_BLOCK", True), mock.patch.object(system, "in_use", in_use):
            self.change()
        self.assertEqual((looked, self.kinds()), ([self.db], {False}))
        self.assert_usable({**before, safety.copy_path(): self.content(safety.copy_path())})

    def test_where_open_files_block_one_in_use_stops_everything(self):
        inventory = move_data.inventory(self._dir)
        with mock.patch.object(system, "OPEN_FILES_BLOCK", True), mock.patch.object(system, "in_use", lambda p: p == self.db), \
                self.assertRaisesRegex(encrypt_data.Stop, "depot.db"):
            self.change()
        self.assertEqual((move_data.inventory(self._dir), self.keys()), (inventory, {}))

    @unittest.skipUnless(ON_WINDOWS, "the check for open files of Windows itself")
    def test_an_open_database_is_noticed_on_windows(self):
        self.assertFalse(system.in_use(self.db))
        conn = dbaccess.connect(self.db)
        try:
            conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            self.assertTrue(system.in_use(self.db))
            with self.assertRaises(encrypt_data.Stop):
                self.change()
        finally:
            conn.close()

    def test_wrong_code(self):
        before = {p: self.content(p) for p in self.main_files()}
        for bad in ("", "falsch", datakey._new_code()):
            asked = []
            with self.assertRaises(encrypt_data.Stop):
                self.change(ask=lambda q: asked.append(q) or bad)
            self.assertEqual(len(asked), 3)
            self.assertEqual((self.kinds(), self.keys(), os.path.exists(paths.data_key_path(self.db))), ({True}, {}, False))
        self.assert_usable({**before, safety.copy_path(): self.content(safety.copy_path())})
        answers = ["falsch"]
        self.assertTrue(self.change(ask=lambda q: answers.pop() if answers else self.codes[-1]))

    def test_no_keyring(self):
        for kind in ("no_service", "package"):
            self.ring.fails = kind
            with self.assertRaises(datakey.Unavailable):
                self.change()
            self.assertEqual(self.kinds(), {True})
            self.assertFalse(os.path.exists(paths.conversion_dir(self.db)))
        self.ring.fails = "locked"                   # the user sits there: the window may open
        self.assertTrue(self.change())

    def test_a_copy_that_differs_is_never_used(self):
        convert = dbaccess.convert
        for change in ("UPDATE positions SET shares = shares + 1 WHERE id = 1", "DELETE FROM transactions WHERE id = 3",
                       "UPDATE positions SET name = CAST(name AS BLOB) WHERE id = 1", "DROP TABLE sync_logs", "PRAGMA user_version = 9"):
            def lossy(source, target, key):
                convert(source, target, key)
                if os.path.basename(target) == "depot.db":
                    conn = dbaccess.connect(target)
                    conn.execute(change)
                    conn.commit()
                    conn.close()
            with self.subTest(change), mock.patch.object(dbaccess, "convert", lossy), self.assertRaises(encrypt_data.Stop):
                self.change()
            self.assertEqual((self.kinds(), self.keys()), ({True}, {}))

    def test_a_broken_ledger_is_not_carried_over(self):
        conn = database.get_connection()
        conn.execute("DROP TRIGGER IF EXISTS sim_ledger_no_update")
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'sim_ledger'").fetchall():
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute("UPDATE sim_ledger SET price = 1 WHERE id = 2")
        conn.commit()
        conn.close()
        with self.assertRaises(encrypt_data.Stop):
            self.change()
        self.assertEqual(self.kinds(), {True})

    def test_a_folder_whose_databases_are_encrypted_already(self):
        self.change()
        for name, content in OTHERS.items():
            with open(os.path.join(self._dir, name), "wb") as f:
                f.write(content)
        self.assertEqual({k: encrypt_data.state(self.db)[k] for k in ("kind", "others", "can_delete")},
                         {"kind": "partly", "others": {"all": 7, "encrypted": 0}, "can_delete": True})
        with open(paths.device_sync_path(self.db) + ".tmp", "w") as f:
            f.write("secret of an interrupted write")
        asked = []
        self.assertTrue(self.change(ask=asked.append))
        self.assertEqual((asked, encrypt_data.state(self.db)["kind"]), ([], "encrypted"))
        self.assertFalse(os.path.exists(f.name))
        self.assertFalse(self.change())

    def test_a_damaged_file_stops_the_way_back_before_anything_changes(self):
        self.change()
        path = os.path.join(self._dir, "pdf_uploads", "postbox", "Brief.PDF")
        with open(path, "r+b") as f:
            f.seek(-1, 2)
            f.write(b"x" if f.read(1) != b"x" else b"y")
        before = move_data.inventory(self._dir)
        with self.assertRaisesRegex(encrypt_data.Stop, "Brief.PDF"):
            self.change(False)
        self.assertEqual(move_data.inventory(self._dir), before)

    def test_a_bad_copy_of_a_file_is_never_used(self):
        real, wrong = sealed.seal, lambda data, *args: real(data + b"x", *args)
        with mock.patch.object(sealed, "seal", wrong), self.assertRaises(encrypt_data.Stop):
            self.change()
        self.assertEqual(self.others(), {n: (False, content) for n, content in OTHERS.items()})
        self.assertTrue(self.change())

    def test_show(self):
        self.change()
        out = io.TextIOWrapper(io.BytesIO())
        with contextlib.redirect_stdout(out):
            self.assertEqual(encrypt_data.main(["show", os.path.join(self._dir, "sim_agent", "2026-11-10_1720.log")]), 0)
        self.assertEqual(out.buffer.getvalue(), OTHERS["sim_agent/2026-11-10_1720.log"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(encrypt_data.main(["show", os.path.join(self._dir, "datakey.json")]), 1)

    def test_demo_folder(self):
        with open(os.path.join(self._dir, paths.DEMO_NAME), "w") as f:
            f.write("{}")
        with self.assertRaises(encrypt_data.Stop):
            self.change()
        self.assertEqual(encrypt_data.state(self.db)["kind"], "demo")


class Interrupted(Existing):
    """Stops at every single step, once like Ctrl+C or an error and once like a power failure (nothing is cleaned up)."""

    def at_step(self, stop, n):
        """Runs `stop` instead of the n-th change of a file name or announcement."""
        left = [n]

        def counted(real):
            def call(*args, **kw):
                left[0] -= 1
                if left[0] == 0:
                    stop()
                return real(*args, **kw)
            return call
        return [mock.patch.object(os, "replace", counted(os.replace)), mock.patch.object(os, "rename", counted(os.rename)),
                mock.patch.object(os, "remove", counted(os.remove)), mock.patch.object(dbaccess, "convert", counted(dbaccess.convert)),
                mock.patch.object(dbaccess, "compare", counted(dbaccess.compare)), mock.patch.object(paths, "sync_dir", counted(paths.sync_dir)),
                mock.patch.object(sealed, "convert", counted(sealed.convert))], left

    def run_until(self, encrypt, n):
        """In a process of its own that is gone at step n. True if it got to the end."""
        pid = os.fork()
        if not pid:
            code = 1
            try:
                patches, _ = self.at_step(lambda: os._exit(7), n)
                with contextlib.ExitStack() as stack:
                    for p in patches:
                        stack.enter_context(p)
                    self.change(encrypt)
                code = 0
            finally:
                os._exit(code)
        code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        self.assertIn(code, (0, 7))
        return code == 0

    def everywhere(self, encrypt, attempt):
        """attempt(n) stops at step n; returns True when there is no such step any more."""
        origin = os.path.join(tempfile.mkdtemp(dir=os.path.dirname(self.ring.path)), "data")
        shutil.copytree(self._dir, origin)
        ring = self.keys()
        before = {p: self.content(p) for p in self.main_files()}
        half = 0
        for n in range(1, 200):
            shutil.rmtree(self._dir)
            shutil.copytree(origin, self._dir)
            with open(self.ring.path, "w") as f:
                json.dump(ring, f)
            self.forget()
            done = attempt(n)
            self.codes = self.codes or [""]
            with self.subTest(step=n):
                self.assert_usable({**before, **{p: self.content(p) for p in self.main_files() if p == safety.copy_path()}})
                half += len(self.kinds()) == 2
                self.change(encrypt)
                self.assertEqual(self.kinds(), {not encrypt})
                self.assertEqual({kind for kind, _ in self.others().values()}, {encrypt})
                self.assertEqual([n for _, _, names in os.walk(self._dir) for n in names if n.endswith(".neu") and not n.startswith("datakey")], [])
                self.assertEqual(os.path.exists(paths.data_key_path(self.db)), encrypt)
                self.assertFalse(os.path.exists(paths.conversion_dir(self.db)))
                self.assertLessEqual(len(self.keys()), 1, "no key of an unfinished attempt is left behind")
                self.assert_usable({**before, safety.copy_path(): self.content(safety.copy_path())})
            if done:
                break
        self.assertTrue(done)
        self.assertGreater(n, 20)
        self.assertGreater(half, 0, "the test also stops between two files")

    def raising(self, encrypt, error):
        def attempt(n):
            def stop():
                raise error
            patches, left = self.at_step(stop, n)
            with contextlib.ExitStack() as stack:
                for p in patches:
                    stack.enter_context(p)
                try:
                    self.change(encrypt)
                except (Abort, OSError, encrypt_data.Stop, RuntimeError):
                    pass
            return left[0] > 0
        return attempt

    def test_encrypting_by_hand_or_error(self):
        self.everywhere(True, self.raising(True, Abort()))

    def test_encrypting_disk_error(self):
        self.everywhere(True, self.raising(True, OSError("disk")))

    @needs_linux("os.fork ends the process in the middle")
    def test_encrypting_power_failure(self):
        self.everywhere(True, lambda n: self.run_until(True, n))

    def test_decrypting(self):
        self.change()
        self.everywhere(False, self.raising(False, Abort()))

    @needs_linux("os.fork ends the process in the middle")
    def test_decrypting_power_failure(self):
        self.change()
        self.everywhere(False, lambda n: self.run_until(False, n))


class Backups(Existing):
    def test_either_kind_goes_into_either_folder(self):
        before = self.content()
        self.change()
        encrypted = safety.backup("neu")
        for kind in (False, True):
            self.assertEqual(self.kinds(), {kind})
            for file in (self.old_backup, encrypted):
                with self.subTest(folder=kind, file=os.path.basename(file)):
                    database.delete_position(1)
                    self.forget()
                    safety.restore(file, force=True)
                    self.assertEqual(self.content(), before)
                    self.assertEqual(plain(self.db), kind, "the folder keeps its kind")
                    self.assertFalse(os.path.exists(self.db + ".zurueck"))
            if not kind:
                self.change(False)

    def test_check_file(self):
        self.change()
        encrypted = safety.backup("neu")
        for file, kind in ((self.old_backup, False), (encrypted, True)):
            res = safety.check_file(file)
            self.assertEqual((res["encrypted"], res["problems"]), (kind, []))
            with open(file, "r+b") as f:
                f.seek(5000)
                f.write(b"x" * 9000)
            self.assertTrue(safety.check_file(file)["problems"])

    def test_the_rotation_leaves_the_other_kind_alone(self):
        self.change()
        with mock.patch.multiple(safety, KEEP_ALL_HOURS=0, KEEP_DAILY_DAYS=0, KEEP_PRE_OP_DAYS=0):
            for i in range(9):
                safety.backup(f"r{i}")
        self.assertTrue(plain(self.old_backup))
        self.assertLess(sum(not plain(b["path"]) for b in safety.list_backups()), 10)

    def test_new_computer_with_backup_and_code(self):
        before = self.content()
        self.change()
        code, file = self.codes[-1], safety.backup("umzug")
        stick = os.path.join(tempfile.mkdtemp(dir=os.path.dirname(self.ring.path)), "backups")
        shutil.copytree(safety.backup_dir(), stick)
        file = os.path.join(stick, os.path.basename(file))
        os.remove(self.ring.path)
        self.forget()
        for place in ("stick", "copied into the new folder"):
            with self.subTest(place):
                new = os.path.join(tempfile.mkdtemp(dir=os.path.dirname(self.ring.path)), "depot.db")
                with mock.patch.object(database, "DB_PATH", new), mock.patch.dict(os.environ, DEPOTLIVE_HOME=os.path.dirname(new), DEPOTLIVE_DB=new):
                    database.init_db()               # the new computer has a key of its own
                    if place != "stick":
                        shutil.copytree(stick, safety.backup_dir())
                        file = os.path.join(safety.backup_dir(), os.path.basename(file))
                    with self.assertRaises(datakey.Unavailable):
                        safety.restore(file, force=True)
                    with contextlib.redirect_stdout(io.StringIO()), self.assertRaises((RuntimeError, datakey.Unavailable)):
                        safety.restore(file, force=True, ask=lambda q: "falsch")
                    self.assertEqual(self.content(new)["positions"], [])
                    safety.restore(file, force=True, ask=lambda q: code)
                    self.assertEqual(self.content(new), before)
                    self.assertFalse(plain(new))
                    safety.backup("danach")
                    self.assertEqual(safety.check_file(file)["problems"], [], "the old backups keep their key file")
                name = next(k for k in self.keys() if k != datakey.id_in(paths.data_key_path(new)))
                self.ring.delete(name)
                self.forget()

    def test_deleting_the_old_copies(self):
        with self.assertRaises(encrypt_data.Stop):
            encrypt_data.delete_plain(encrypt_data.plain_copies(self.db), self.db)
        self.change()
        copies = encrypt_data.plain_copies(self.db)
        self.assertIn(os.path.relpath(self.old_backup, self._dir), copies)
        self.assertTrue(any("mcp_access" in c for c in copies) and any("broker_orders" in c for c in copies))
        foreign = os.path.join(self._dir, "backups", "fremd.txt")
        with open(foreign, "w") as f:
            f.write("x")
        self.assertEqual(encrypt_data.delete_plain(["../x.db", "depot.db", "backups/fremd.txt"], self.db), 0)
        with mock.patch.object(safety, "check_file", return_value={"problems": ["x"]}), self.assertRaises(encrypt_data.Stop):
            encrypt_data.delete_plain(copies, self.db)
        self.assertEqual(encrypt_data.plain_copies(self.db), copies)
        self.assertEqual(encrypt_data.delete_plain(copies, self.db), len(copies))
        self.assertEqual(encrypt_data.plain_copies(self.db), [])
        self.assertTrue(os.path.exists(foreign) and safety.check()["ok"])

    @needs_linux("move_data.py looks for running programs in /proc")
    def test_moving_an_encrypted_folder(self):
        self.change()
        root = os.path.join(tempfile.mkdtemp(dir=os.path.dirname(self.ring.path)), "projekt")
        os.makedirs(os.path.join(root, "backend"))
        for name in ("paths.py", "system.py"):
            shutil.copyfile(os.path.join(ROOT, "backend", name), os.path.join(root, "backend", name))
        shutil.copytree(self._dir, os.path.join(root, "data"))
        os.rename(os.path.join(root, "data", "pdf_uploads"), os.path.join(root, "pdf_uploads"))      # where old installations have it
        before = self.content()
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_")}
        with mock.patch.dict(os.environ, {**env, "HOME": root}, clear=True):
            self.forget()
            target = move_data.move(root, say=lambda *_: None)
            self.assertEqual(self.content(os.path.join(target, "depot.db")), before)
        self.assertFalse(plain(os.path.join(target, "depot.db")))
        with mock.patch.dict(os.environ, DEPOTLIVE_HOME=target), mock.patch.object(database, "DB_PATH", os.path.join(target, "depot.db")):
            self.assertEqual({f.name: sealed.read(*f) for f in sealed.documents()},
                             {n.removeprefix("pdf_uploads/"): content for n, content in OTHERS.items() if n.startswith("pdf_uploads/")})


class Interface(Existing):
    def setUp(self):
        super().setUp()
        import main
        self.client = TestClient(main.app, base_url="http://localhost:8642")
        self.addCleanup(key_page._state.update, problem=None, start=None)

    def test_card(self):
        now = self.client.get("/api/encryption/state").json()
        self.assertEqual((now["kind"], now["recovery"], now["can_delete"]), ("plain", False, False))
        self.assertRegex(now["commands"]["encrypt"], r"foliowarden\.ps1' encrypt$" if ON_WINDOWS
                         else re.escape(shlex.quote(os.path.join(ROOT, "foliowarden.sh"))) + " encrypt$")
        self.assertEqual(self.client.post("/api/encryption/delete-plain", json={"files": now["copies"] and [now["copies"][0]["file"]]}).status_code, 409)
        self.change()
        now = self.client.get("/api/encryption/state").json()
        self.assertEqual((now["kind"], now["recovery"], now["can_delete"]), ("encrypted", True, True))
        res = self.client.post("/api/encryption/delete-plain", json={"files": [c["file"] for c in now["copies"]]})
        self.assertEqual(res.json(), {"deleted": len(now["copies"])})

    def test_new_code(self):
        self.change()
        old = self.codes[-1]
        self.assertEqual(self.client.post("/api/encryption/recovery-code").status_code, 409)
        new = self.client.post("/api/encryption/recovery-code", json={"renew": True}).json()["code"]
        self.assertTrue(datakey.recovery_state(self.db)["recovery"], "the old one is valid until the new one is confirmed")
        datakey.recover(self.db, old)
        with self.assertRaises(ValueError):
            datakey.recover(self.db, new)
        self.assertEqual(self.client.post("/api/encryption/recovery-code/confirm", json={"code": new}).status_code, 200)
        datakey.recover(self.db, new)
        with self.assertRaises(ValueError):
            datakey.recover(self.db, old)

    def test_the_export_says_that_it_is_not_encrypted(self):
        self.change()
        advisor.init_alerts_table()
        data = self.client.get("/api/backup/export").json()
        self.assertEqual((next(iter(data)), data["encrypted"], len(data["positions"])), ("notice", False, 2))
        self.assertIn("nicht verschlüsselt", data["notice"])

    @needs_linux("install.py sets up the Linux services")
    def test_install_only_gives_a_hint(self):
        for encrypted in (False, True):
            if encrypted:
                self.change()
            import install
            out = io.StringIO()
            args = mock.Mock(dry_run=True, yes=False)
            elsewhere = {k: os.path.join(self._dir, "x") for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR")}
            with mock.patch.dict(os.environ, DEPOTLIVE_HOME=self._dir, DEPOTLIVE_DB=self.db, **elsewhere), contextlib.redirect_stdout(out), \
                 mock.patch.object(install, "setup_steps", return_value=[]), mock.patch.object(install, "missing_programs", return_value=([], [])):
                install.install(args)
            self.assertEqual("foliowarden.sh encrypt" in out.getvalue(), not encrypted)


class CommandLine(Existing):
    def script(self, name, *args, typed=""):
        """encrypt_data.py needs the look at running programs switched off: other tests run beside this one."""
        base = {k: v for k, v in os.environ.items() if not k.startswith(("DEPOTLIVE_", "LC_"))}
        return subprocess.run([sys.executable, "-W", "ignore", FAKE, self.ring.path, os.path.join(ROOT, "backend", name), *args], text=True, timeout=120,
                              capture_output=True, input=typed, env={**base, "DEPOTLIVE_HOME": self._dir, "DEPOTLIVE_PORT": "1", "LANG": "de_DE"})

    def test_status_check_and_list(self):
        self.assertIn("nicht verschlüsselt", self.script("encrypt_data.py").stdout)
        self.change()
        code = self.codes[-1]
        res = self.script("encrypt_data.py", "status")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Deine Daten sind verschlüsselt.", res.stdout)
        self.assertIn("Snapshots", res.stdout)
        res = self.script("encrypt_data.py", "delete-plain", typed="n\n")
        self.assertEqual(res.returncode, 1)
        self.assertTrue(plain(self.old_backup))
        res = self.script("safety.py", "list")
        self.assertIn("nicht verschlüsselt", res.stdout)
        file = safety.backup("neu")
        os.remove(self.ring.path)
        res = self.script("safety.py", "check", file, typed=code + "\n")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn(code, res.stdout + res.stderr)

    def test_the_text_after_an_abort(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(encrypt_data.main(["encrypt"]), 1)
        self.assertIn("weiter benutzbar", out.getvalue())
        self.assertEqual(self.kinds(), {True})


if __name__ == "__main__":
    unittest.main()
