"""Backups in the app: putting one back in the running server, whatever stops it, and the second place. All data is invented."""
import contextlib
import errno
import json
import os
import shutil
import signal
import tempfile
import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from tests import needs_linux
from tests.support import TempDb
from tests.test_datakey import WithKeyring, plain

import applock
import backup_place
import backups
import database
import datakey
import dbaccess
import main
import paths
import quiet
import safety
import sim_agent
import system

PASSWORD = "erfundenes Wort 1"
START = backup_place.start


class Abort(BaseException):
    """Like the end of the process: no except Exception catches it."""


class Server(TempDb):
    def setUp(self):
        super().setUp()
        self.patch(sim_agent, "LOG_DIR", os.path.join(self._dir, "sim_agent"))
        self.patch(quiet, "WAIT_S", 0.2)
        self.addCleanup(applock._sessions.clear)
        self.forget_lock()
        self.page = self.client()

    def patch(self, *args, **kw):
        p = mock.patch.object(*args, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def forget_lock(self):
        applock._cached = (None, 0.0, None)

    def client(self):
        return TestClient(main.app, base_url=f"http://localhost:{main.PORT}")

    def post(self, path="", status=200, page=None, **body):
        r = (page or self.page).post("/api/backups" + path, json=body)
        self.assertEqual(r.status_code, status, r.text)
        return r.json()


class PutBack(Server):
    """In an unencrypted folder; Encrypted does the same in one with a key."""

    def setUp(self):
        super().setUp()
        self.seed_depot(positions=2, transactions=3)
        self.old = os.path.basename(safety.backup("alt"))
        self.then = self.content()
        self.go_on()

    def go_on(self):
        database.delete_position(1)
        database.set_setting("later", "1")
        self.now = self.content()

    def fill(self):
        """Again, with more than SQLite writes in one step."""
        backups._write(os.path.join(safety.backup_dir(), self.old), database.DB_PATH)
        database.set_setting("filler", "x" * 9_000_000)
        self.old = os.path.basename(safety.backup("voll"))
        self.then = self.content()
        self.go_on()

    def content(self, path=None):
        with contextlib.closing(dbaccess.connect(path or database.DB_PATH)) as conn:
            return {table: conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in ("positions", "transactions", "settings")}

    def saved(self):
        return [b["path"] for b in safety.list_backups() if b["reason"] == "vor-restore"]

    def assert_free(self):
        """The server works again and nothing is left lying around."""
        self.assertEqual(self.page.get("/api/depot-marks").status_code, 200)
        self.assertFalse([n for n in os.listdir(self._dir) if "zurueck" in n])
        with quiet.no_watcher(), backups._no_round():
            pass

    def assert_unchanged(self):
        self.assertTrue(self.content() == self.now)
        self.assertIsNone(database.problem())
        self.assert_free()

    def test_it_is_back_and_today_is_saved(self):
        kind = plain(database.DB_PATH)
        answer = self.post("/restore", file=self.old)
        self.assertEqual((answer["positions"], answer["transactions"]), (2, 3))
        now = self.content()
        self.assertEqual((now["positions"], now["transactions"]), (self.then["positions"], self.then["transactions"]))
        self.assertIsNone(database.get_setting("later"))
        self.assertEqual(plain(database.DB_PATH), kind)
        self.assertTrue(self.content(self.saved()[-1]) == self.now)
        self.assert_free()

    def test_a_backup_from_before_the_amounts_of_the_broker(self):
        path = os.path.join(safety.backup_dir(), self.old)
        with contextlib.closing(dbaccess.connect(path)) as conn:
            for table, name, _ in database._ADDED_COLUMNS:
                if name.startswith("orig_"):
                    conn.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
            conn.commit()
        self.post("/restore", file=self.old)
        now = self.content()
        self.assertEqual((now["positions"], now["transactions"]), (self.then["positions"], self.then["transactions"]))
        row = {**database.get_transactions()[0], "order_no": "neu", "orig_currency": "USD", "orig_rate": 1.25, "orig_amount": 5.0}
        database.add_transaction(row)
        self.assertEqual([r["orig_amount"] for r in database.originals("transactions", "USD")], [5.0])
        self.assertTrue(self.page.get("/api/transactions").json())

    def stopped_at(self, n, error):
        """Stops at the n-th opening of a database. Returns whether it came that far."""
        left, opened = [n], dbaccess.connect

        def connect(*args, **kw):
            if threading.get_ident() == me:
                left[0] -= 1
                if left[0] == 0:
                    raise error
            return opened(*args, **kw)
        me = threading.get_ident()
        with mock.patch.object(dbaccess, "connect", connect):
            try:
                backups.restore(self.old)
            except (Abort, OSError, backups.Refused, dbaccess.Error):
                pass
        return left[0] <= 0

    def test_any_error_leaves_the_data_of_before(self):
        for error in (Abort(), OSError("disk")):
            for n in range(1, 60):
                if not self.stopped_at(n, error):
                    break
                with self.subTest(type(error).__name__, step=n):
                    if self.content() != self.now:      # only writing back can fail that late, or a look after the end
                        self.assertTrue(any(self.content(p) == self.now for p in self.saved()))
                    self.assertIsNone(database.problem())
                    self.assert_free()
                backups._write(self.saved()[-1], database.DB_PATH) if self.saved() else None
            self.assertGreater(n, 10)
            self.assertLess(n, 59)

    def test_a_write_that_breaks_off_half_way(self):
        self.fill()
        whole = backups._write

        def write(source, target, **how):
            with mock.patch.object(backups, "WRITE_S", -1 if target == database.DB_PATH else 60):
                whole(source, target, **how)
        with mock.patch.object(backups, "_write", write):
            self.assertIn("unverändert", self.post("/restore", 409, file=self.old)["detail"])
        self.assertEqual(len(self.saved()), 1)
        self.assert_unchanged()

    @needs_linux("fork and SIGKILL")
    def test_power_failure_while_writing(self):
        self.fill()
        whole = backups._write
        for steps, expected in ((1, self.now), (2, self.now), (None, self.then)):
            pid = os.fork()
            if not pid:
                def write(source, target, **how):
                    if target != database.DB_PATH:
                        return whole(source, target, **how)
                    left = [steps]

                    def step(*_):
                        left[0] -= 1
                        if not left[0]:
                            os.kill(os.getpid(), signal.SIGKILL)
                    if steps:
                        src, dst = dbaccess.connect(source, readonly=True), dbaccess.connect(target)
                        src.backup(dst, pages=1000, progress=step)
                    whole(source, target, **how)
                    os.kill(os.getpid(), signal.SIGKILL)
                try:
                    backups._write = write
                    backups.restore(self.old)
                finally:
                    os._exit(3)
            self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), -signal.SIGKILL)
            with self.subTest(steps):
                if steps:
                    self.assertTrue(os.path.exists(database.DB_PATH + "-journal"), "stopped in the middle")
                self.assertTrue(self.content()["positions"] == expected["positions"])
                self.assertIsNone(database.problem())
                self.assertTrue(self.content(self.saved()[-1]) == self.now)
        self.post("/restore", file=self.old)          # and it can be tried again
        self.assert_free()

    def test_a_result_that_is_not_right_is_taken_back(self):
        compare = dbaccess.compare

        def differs(a, b):
            if a.endswith(".zurueck"):
                raise dbaccess.Error("table positions, row 1")
            return compare(a, b)
        for patched in (mock.patch.object(dbaccess, "compare", differs), mock.patch.object(backups, "prepare", side_effect=KeyError("x"))):
            with patched:
                self.assertIn("Stand von vorher ist wieder da", self.post("/restore", 409, file=self.old)["detail"])
            self.assert_unchanged()

    def test_if_even_that_fails_the_file_is_named(self):
        whole = backups._write

        def write(source, target, **how):
            if source in self.saved():
                raise OSError("disk")
            whole(source, target, **how)
        with mock.patch.object(backups, "_write", write), mock.patch.object(backups, "prepare", side_effect=KeyError("x")):
            text = self.post("/restore", 409, file=self.old)["detail"]
        self.assertIn(self.saved()[-1], text)
        self.assertTrue(self.content(self.saved()[-1]) == self.now)

    def test_without_a_backup_of_today_nothing_happens(self):
        full = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(safety, "backup", side_effect=full):
            self.assertIn("No space left", self.post("/restore", 409, file=self.old)["detail"])
        with mock.patch.object(safety, "backup", side_effect=dbaccess.Error("disk full")), mock.patch.object(dbaccess, "copy_raw", side_effect=full):
            self.post("/restore", 409, file=self.old)
        self.assertEqual([n for n in os.listdir(self._dir) if "defekt" in n], [])
        self.assert_unchanged()

    def test_a_damaged_database_is_kept_as_a_file(self):
        self.fill()
        with open(database.DB_PATH, "r+b") as f:
            f.seek(5_000_000)
            f.write(b"\x01" * 50_000)
        mark = dbaccess.fingerprint(database.DB_PATH)
        self.post("/restore", file=self.old)
        self.assertEqual(self.content()["positions"], self.then["positions"])
        aside, = [n for n in os.listdir(self._dir) if "defekt" in n]
        self.assertEqual(dbaccess.fingerprint(os.path.join(self._dir, aside)), mark)
        self.assert_free()

    def test_a_damaged_backup_is_refused(self):
        self.fill()
        path = os.path.join(safety.backup_dir(), self.old)
        with open(path, "rb") as f:
            good = f.read()
        for what, bad in (("a page", good[:5_000_000] + b"\x01" * 50_000 + good[5_050_000:]), ("cut off", good[:6_000_000]), ("empty", b""),
                          ("no database", b"something else" * 5000)):
            with open(path, "wb") as f:
                f.write(bad)
            with self.subTest(what):
                self.assertTrue(self.post("/check", file=self.old)["problems"])
                self.post("/restore", 409, file=self.old)
                self.assertEqual(self.saved(), [])
                self.assert_unchanged()

    def test_a_database_of_something_else_is_refused(self):
        name = "depot-20260101-120000-x.db"
        with contextlib.closing(dbaccess.connect(paths.ensure_private_file(os.path.join(safety.backup_dir(), name)), same_as=database.DB_PATH)) as conn:
            conn.execute("CREATE TABLE other (x)")
            conn.commit()
        self.post("/restore", 409, file=name)
        self.assert_unchanged()

    def test_only_names_from_the_list(self):
        for name in ("../depot.db", database.DB_PATH, os.path.join(safety.backup_dir(), self.old), "", "x\0", self.old[:-3] + ".json"):
            for path in ("/check", "/restore"):
                with self.subTest(name, path=path):
                    self.post(path, 404, file=name)
        self.assert_unchanged()

    def test_list_and_make(self):
        before = self.page.get("/api/backups").json()
        self.assertEqual([(b["file"], b["reason"], b["transactions"]) for b in before["backups"]], [(self.old, "alt", 3)])
        self.assertEqual((before["now"]["positions"], before["password"]), (1, False))
        self.assertNotIn(self._dir, json.dumps(before["backups"]))
        time.sleep(1)                                 # the names have seconds
        self.assertEqual(self.post()["backups"][0]["reason"], "manuell")
        self.assertEqual(self.post("/check", file=self.old)["problems"], [])

    # --- the password
    def test_the_password_is_asked_again_and_stays_todays(self):
        self.assertEqual(self.page.post("/api/lock/on", json={"password": PASSWORD}).status_code, 200)
        self.now = self.content()
        stranger = self.client()
        self.post("/restore", 401, stranger, file=self.old, password=PASSWORD)
        self.post("/restore", 403, file=self.old)
        self.post("/restore", 403, file=self.old, password="falsch")
        self.assertEqual(self.saved(), [])
        self.assertTrue(self.content()["positions"] == self.now["positions"])
        self.post("/restore", file=self.old, password=PASSWORD)       # the backup is from before the password
        self.assertEqual(self.content()["positions"], self.then["positions"])
        self.assertEqual(stranger.get("/api/depot-marks").status_code, 401)
        self.assert_free()                                            # the session goes on

    # --- what else works with the data
    def test_what_runs_makes_it_refuse(self):
        for name, busy in (("a request or worker", self.two_jobs), ("a round", lambda: sim_agent.round_lock("ki")), ("the watcher", quiet.watching)):
            with self.subTest(name):
                with busy():
                    self.post("/restore", 409, file=self.old)
                self.assertEqual(self.saved(), [])
                self.assert_unchanged()

    @contextlib.contextmanager
    def two_jobs(self):
        with quiet.job(), quiet.job():
            yield

    def test_nothing_else_gets_in_meanwhile(self):
        seen = {}

        def prepare():
            page = self.client()
            seen["api"] = page.get("/api/depot-marks")
            seen["write"] = page.post("/api/depot-marks", json={})
            seen["page"] = page.get("/", headers={"accept": "text/html"})
            with self.assertRaises(quiet.Closed):
                main._phone_sync({})
            with quiet.job() as free, sim_agent.round_lock("ki") as round_free:
                seen["free"] = (free, round_free)
            with self.assertRaises(quiet.Busy), quiet.alone():
                pass
        with mock.patch.object(backups, "prepare", prepare):
            self.post("/restore", file=self.old)
        self.assertEqual([seen[k].status_code for k in ("api", "write", "page")], [503] * 3)
        self.assertEqual((seen["page"].headers["refresh"], seen["free"]), ("3", (False, False)))
        self.assert_free()


class PutBackEncrypted(PutBack, WithKeyring):
    def setUp(self):
        ring = tempfile.mkdtemp(prefix="depotlive-ring-")
        self.addCleanup(shutil.rmtree, ring, True)
        self.use_keyring(ring)
        super().setUp()
        self.assertFalse(plain(database.DB_PATH))

    def test_an_unencrypted_backup_from_before(self):
        name = "depot-20260101-120000-alt.db"
        dbaccess.convert(os.path.join(safety.backup_dir(), self.old), os.path.join(safety.backup_dir(), name), None)
        self.post("/restore", file=name)
        self.assertEqual(self.content()["positions"], self.then["positions"])
        self.assertFalse(plain(database.DB_PATH))

    def test_a_key_that_is_gone(self):
        self.ring.fails = "locked"
        self.forget()
        with self.assertRaises(datakey.Unavailable):
            backups.restore(self.old)
        self.ring.fails = None
        self.assert_unchanged()


class Place(Server, WithKeyring):
    """The copying runs here in the test's own process."""

    def setUp(self):
        self.ring_dir = tempfile.mkdtemp(prefix="depotlive-ring-")
        self.addCleanup(shutil.rmtree, self.ring_dir, True)
        self.use_keyring(self.ring_dir)
        super().setUp()
        self.seed_depot()
        self.code = datakey.new_recovery_code(database.DB_PATH)
        datakey.confirm_recovery_code(database.DB_PATH, self.code)
        self.folder = os.path.join(self.ring_dir, "stick")
        os.mkdir(self.folder)
        self.started = self.patch(backup_place, "start")
        self.patch(system, "same_disk", side_effect=lambda *_: False)
        self.stamp = 0

    def backup(self, reason="auto", suspect=False):
        """A backup with a time of its own."""
        path = safety.backup(reason)
        self.stamp += 1
        new = os.path.join(safety.backup_dir(), f"depot-20270101-{self.stamp:06d}-{reason}.db")
        os.rename(path, new)
        with open(path[:-3] + ".json") as f:
            noted = json.load(f)
        os.remove(path[:-3] + ".json")
        with open(new[:-3] + ".json", "w") as f:
            json.dump({**noted, "suspect": suspect}, f)
        return new

    def copies(self):
        return sorted(n for n in os.listdir(self.folder) if n.startswith("depot-2"))

    def place(self):
        return self.page.get("/api/backups").json()["place"]

    def test_a_copy_opens_on_another_computer_with_the_code(self):
        self.post("/place", folder=self.folder)
        self.started.assert_called_once()
        path = self.backup()
        self.assertIsNone(backup_place.run())
        copy, = self.copies()
        self.assertEqual(dbaccess.fingerprint(os.path.join(self.folder, copy)), dbaccess.fingerprint(path))
        self.assertTrue(self.place()["last"])
        positions = database.get_positions()
        os.remove(self.ring.path)
        self.forget()
        new = os.path.join(self.ring_dir, "new", "depot.db")
        with mock.patch.object(database, "DB_PATH", new), mock.patch.dict(os.environ, DEPOTLIVE_HOME=os.path.dirname(new), DEPOTLIVE_DB=new):
            database.init_db()
            with self.assertRaises(datakey.Unavailable):
                safety.restore(os.path.join(self.folder, copy), force=True)
            safety.restore(os.path.join(self.folder, copy), force=True, ask=lambda q: self.code)
            self.assertEqual(database.get_positions(), positions)

    def test_the_last_30_stay_and_nothing_foreign_goes(self):
        foreign = ["depot-20200101-120000-auto.db", "depot-20200101-120000-auto.ffffffff.db", "depot-20200101-120000-auto.ffffffff.db.neu",
                   "datakey.json", "Urlaub.jpg", "depot-notes.db"]
        for name in foreign:
            with open(os.path.join(self.folder, name), "w") as f:
                f.write("mine")
        os.mkdir(os.path.join(self.folder, "depot-20200101-120000-x"))
        own = datakey.id_in(paths.data_key_path(database.DB_PATH))[:8]
        left = os.path.join(self.folder, f"depot-20260101-120000-auto.{own}.db.neu")
        open(left, "w").close()
        self.post("/place", folder=self.folder)
        self.backup("bad", suspect=True)
        self.assertIsNone(backup_place.run())
        with mock.patch.object(safety, "rotate"):
            made = [os.path.basename(self.backup()) for _ in range(33)]
        with mock.patch.object(backup_place, "KEEP", 4):
            self.assertIsNone(backup_place.run())
        mine = [n for n in self.copies() if f".{own}" in n]
        self.assertEqual([n for n in mine if "suspect" not in n], [f"{n[:-3]}.{own}.db" for n in made[-4:]])
        self.assertEqual(len(mine), 5, "a suspicious one neither counts nor pushes out a good one")
        self.assertFalse(os.path.exists(left))
        for name in foreign:
            with open(os.path.join(self.folder, name)) as f:
                self.assertEqual(f.read(), "mine", name)
        self.assertEqual(backup_place.KEEP, 30)

    def test_every_backup_since_is_made_up_for(self):
        self.post("/place", folder=self.folder)
        self.backup()
        backup_place.run()
        away = self.folder + "-away"
        os.rename(self.folder, away)
        for _ in range(3):
            self.assertTrue(os.path.exists(self.backup()))      # the normal backup goes on
            self.assertEqual(backup_place.run(), "gone")
        self.assertFalse(os.path.exists(self.folder), "never created: it would lie on the own disk")
        self.assertIn("nicht erreichbar", self.place()["problem"])
        os.rename(away, self.folder)
        self.assertIsNone(backup_place.run())
        self.assertEqual((len(self.copies()), self.place()["problem"]), (4, None))

    def test_an_empty_mount_point_is_not_the_drive(self):
        self.post("/place", folder=self.folder)
        self.backup()
        with mock.patch.object(system, "same_disk", return_value=True):
            self.assertEqual(backup_place.run(), "gone")
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_full_or_faulty_drive_leaves_no_half_copy(self):
        self.post("/place", folder=self.folder)
        self.backup()
        real = system.replace

        def faulty(source, target):
            real(source, target)
            if target.startswith(self.folder) and target.endswith(".db"):
                with open(target, "r+b") as f:
                    f.seek(5000)
                    f.write(b"x")
        for name, patched in (("full", mock.patch.object(backup_place.os, "fsync", side_effect=OSError(errno.ENOSPC, "full"))),
                              ("differs", mock.patch.object(system, "replace", faulty))):
            with self.subTest(name), patched:
                self.assertEqual(backup_place.run(), name)
            self.assertEqual([n for n in os.listdir(self.folder) if n.startswith("depot") or n.endswith(".neu")], [])
            self.assertTrue(self.place()["problem"])
        self.assertIsNone(backup_place.run())
        self.assertEqual(len(self.copies()), 1)

    def test_only_encrypted_with_a_confirmed_code(self):
        for lacks in ("plain", "code", "demo"):
            with self.subTest(lacks), mock.patch.object(backup_place, "missing", return_value=lacks):
                self.post("/place", 400, folder=self.folder)
                self.assertEqual(self.place()["missing"], lacks)
        self.post("/place", folder=self.folder)
        self.backup()
        file = paths.data_key_path(database.DB_PATH)
        with open(file) as f:
            data = json.load(f)
        with open(file, "w") as f:
            json.dump({k: v for k, v in data.items() if k != "recovery"}, f)
        self.assertEqual((backup_place.missing(), backup_place.run()), ("code", None))
        os.remove(file)
        self.assertEqual((backup_place.missing(), backup_place.run()), ("plain", None))
        self.assertEqual(os.listdir(self.folder), [])

    def test_an_old_unencrypted_backup_never_leaves(self):
        self.post("/place", folder=self.folder)
        self.backup()
        backup_place.run()
        with open(os.path.join(safety.backup_dir(), "depot-20280101-120000-alt.db"), "wb") as f:
            f.write(b"SQLite format 3\0" + b"x" * 5000)
        self.assertIsNone(backup_place.run())
        self.assertEqual(len(self.copies()), 1)

    def test_folders_that_do_not_work(self):
        file = os.path.join(self.ring_dir, "file")
        open(file, "w").close()
        for folder in ("stick", self.folder + "/none", file, self._dir, os.path.join(self._dir, "backups"), "/x\0y"):
            with self.subTest(folder):
                self.assertTrue(self.post("/place", 400, folder=folder)["detail"])
        self.assertEqual(self.place()["folder"], None)
        with mock.patch.object(backup_place, "CHECK_S", 0.1), mock.patch.object(backup_place, "_probe", lambda f: time.sleep(1)):
            before = time.monotonic()
            self.post("/place", 400, folder=self.folder)      # a drive that does not answer
            self.assertLess(time.monotonic() - before, 0.9)
        self.post("/place", folder=self.folder)
        self.assertEqual(os.listdir(self.folder), [])
        self.assertIsNone(self.post("/place", folder=" ")["place"]["folder"])

    def test_warnings(self):
        with mock.patch.object(system, "same_disk", return_value=True):
            self.assertTrue(self.post("/place", folder=self.folder)["place"]["same_disk"])
        self.assertFalse(self.place()["stale"])
        self.backup()
        backup_place.run()
        real = time.time()
        for days, stale in ((6, False), (8, True)):
            with mock.patch.object(backup_place.time, "time", lambda d=days: real + d * 86400):
                self.assertIs(self.place()["stale"], stale)
        for broken in ("", "[]", '{"folder": 5}'):
            with open(paths.backup_place_path(database.DB_PATH), "w") as f:
                f.write(broken)
            self.assertIsNone(self.place()["folder"])

    def test_a_backup_neither_waits_nor_fails(self):
        self.post("/place", folder=self.folder)
        self.started.side_effect = OSError("no process")
        self.assertTrue(os.path.exists(safety.backup("a")))
        with open(paths.ensure_private_file(paths.backup_place_state_path(database.DB_PATH)), "a") as f, mock.patch.object(backup_place, "WAIT_S", 0):
            system.lock(f)
            self.assertIsNone(backup_place.run())
            self.assertTrue(self.place()["running"])
        self.assertEqual(os.listdir(self.folder), [])

    def test_the_process_of_its_own_finds_the_same_data(self):
        with mock.patch.object(system, "same_disk", return_value=True):      # as the other process sees it
            self.post("/place", folder=self.folder)
        path = safety.backup("auto")
        START()
        backup_place.finish(60)
        self.assertEqual([n.split(".")[0] for n in self.copies()], [os.path.basename(path)[:-3]])


if __name__ == "__main__":
    unittest.main()
