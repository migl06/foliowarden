"""Where the data lives, who may read it, and the move out of the project folder (backend/move_data.py)."""
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import broker
import database
import move_data
import appinfo
import paths
import safety
import system
from tests import ON_WINDOWS, ROOT, assert_private, needs_linux
from tests.support import TempDb


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class Installation:
    """A made-up project folder and home; nothing here touches the real ones."""

    def set_up_installation(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="depotlive-paths-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "projekt mit % und " + ("#" if ON_WINDOWS else "?"))      # Windows has no ? in names
        self.data = os.path.join(self.root, "data")
        self.home = os.path.join(self.tmp, "foliowarden") if ON_WINDOWS else os.path.join(self.tmp, ".local", "share", "depotlive")
        os.makedirs(self.data)
        os.mkdir(os.path.join(self.root, "backend"))
        shutil.copy(paths.__file__, os.path.join(self.root, "backend", "paths.py"))
        shutil.copy(system.__file__, os.path.join(self.root, "backend", "system.py"))
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_")}
        p = mock.patch.dict(os.environ, {**env, "HOME": self.tmp, "USERPROFILE": self.tmp, "LOCALAPPDATA": self.tmp}, clear=True)
        p.start()
        self.addCleanup(p.stop)


class Place(Installation, unittest.TestCase):
    def setUp(self):
        self.set_up_installation()

    def test_order_of_the_places(self):
        self.assertEqual(paths.data_dir(self.root), self.home)
        self.assertEqual(paths.pdf_dir(self.root), os.path.join(self.home, "pdf_uploads"))
        open(os.path.join(self.data, "depot.db"), "w").close()
        self.assertEqual(paths.data_dir(self.root), self.data)
        self.assertEqual(paths.pdf_dir(self.root), os.path.join(self.root, "pdf_uploads"))
        os.environ["DEPOTLIVE_HOME"] = "~/anders"
        self.assertEqual(paths.data_dir(self.root), os.path.join(self.tmp, "anders"))

    def test_a_lost_database_does_not_send_the_app_to_an_empty_folder(self):
        open(os.path.join(self.data, "depot-kopie.db"), "w").close()
        self.assertEqual(paths.data_dir(self.root), self.data)

    def test_depotlive_db_moves_only_the_database(self):
        os.environ["DEPOTLIVE_DB"] = db = os.path.join(self.tmp, "x", "kopie.db")
        self.assertEqual(paths.db_path(), db)
        self.assertEqual(paths.backup_dir(db), os.path.join(self.tmp, "x", "backups"))
        self.assertEqual(paths.data_dir(self.root), self.home)

    def test_no_other_module_builds_data_paths(self):
        names = ('"data", "', '"pdf_uploads"', '"depot.db"', '"sim_golden.json"', '"ai_surface.json"', '"backups"', "DEPOTLIVE_DB\"")
        for name in sorted(os.listdir(os.path.join(ROOT, "backend"))):
            if name.endswith(".py") and name not in ("paths.py", "move_data.py"):
                with open(os.path.join(ROOT, "backend", name), encoding="utf-8") as f:
                    lines = [x for x in f if "os.path.join" in x or "environ" in x]
                self.assertEqual([x for x in lines if any(n in x for n in names)], [], name)


class Modes(TempDb):
    def test_new_folders_databases_and_backups_are_private(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        database.DB_PATH = os.path.join(self._dir, "neu", "tief", "depot.db")
        database.init_db()
        self.seed_depot()
        path = safety.backup("test")
        broker._orders().close()
        for folder in (os.path.join(self._dir, "neu"), os.path.dirname(database.DB_PATH), safety.backup_dir()):
            assert_private(self, folder, 0o700)
        for file in (database.DB_PATH, path, path[:-3] + ".json", safety.copy_path(), broker.orders_path()):
            assert_private(self, file)


@needs_linux("move_data.py looks for running programs in /proc")
class Move(Installation, TempDb):
    def setUp(self):
        TempDb.setUp(self)
        self.seed_depot()
        self.start_run()
        safety.backup("test")
        self.set_up_installation()
        shutil.copytree(self._dir, self.data, dirs_exist_ok=True)
        os.makedirs(os.path.join(self.root, "pdf_uploads", "postbox"))
        with open(os.path.join(self.root, "pdf_uploads", "postbox", "ä.pdf"), "wb") as f:
            f.write(b"%PDF")
        p = mock.patch.object(move_data, "server_answers", return_value=None)
        self.server = p.start()
        self.addCleanup(p.stop)
        self.before = self.tree()

    def tree(self):
        return {k: v for k, v in move_data.inventory(self.tmp).items() if not k.startswith(".local")}

    def move(self, **kw):
        return move_data.move(self.root, say=lambda *_: None, **kw)

    def refused(self, text):
        before = self.tree()
        with self.assertRaisesRegex(move_data.MoveError, text):
            self.move()
        self.assertEqual(self.tree(), before)
        self.assertEqual(paths.data_dir(self.root), self.data)
        self.assertEqual([n for n in os.listdir(os.path.dirname(self.home)) if "umzug" in n] if os.path.isdir(os.path.dirname(self.home)) else [], [])

    def test_move(self):
        self.assertEqual(self.move(), self.home)
        self.assertEqual(paths.data_dir(self.root), self.home)
        old = {n.split("-alt-")[0]: os.path.join(self.root, n) for n in os.listdir(self.root) if "-alt-" in n}
        self.assertEqual(set(old), {"data", "pdf_uploads"})
        new = move_data.inventory(self.home)
        self.assertEqual({k: v for k, v in new.items() if not k.startswith("pdf_uploads")}, move_data.inventory(old["data"]))
        self.assertEqual(move_data.inventory(os.path.join(self.home, "pdf_uploads")), move_data.inventory(old["pdf_uploads"]))
        for name, info in new.items():
            path = os.path.join(self.home, name)
            self.assertEqual(mode(path), 0o600 if info else 0o700, name)
        backup = os.path.join("backups", next(n for n in os.listdir(os.path.join(self.home, "backups")) if n.endswith(".db")))
        self.assertEqual(os.path.getmtime(os.path.join(self.home, backup)), os.path.getmtime(os.path.join(old["data"], backup)))
        # a program that still knows the old path must not start an empty database there
        with mock.patch.object(database, "DB_PATH", os.path.join(self.data, "depot.db")), self.assertRaises(OSError):
            database.get_connection()
        with self.assertRaisesRegex(move_data.MoveError, "liegt keine"):
            self.move()

    def test_dry_run_changes_nothing(self):
        self.move(dry_run=True)
        self.assertEqual(self.tree(), self.before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, ".local")))

    def test_running_programs_stop_the_move(self):
        self.server.return_value = 8642
        self.refused("Server")
        self.server.return_value = None
        script = os.path.join(self.root, "backend", "job.py")
        with open(script, "w") as f:
            f.write("print('da', flush=True)\ninput()\n")
        for args, cwd in (([script], self.tmp), (["-c", f"f = open({os.path.join(self.data, 'depot.db')!r}); print('da', flush=True); input()"], self.tmp)):
            with subprocess.Popen([sys.executable, *args], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
                p.stdout.readline()
                self.refused(f"benutzen {appinfo.NAME} noch")
                p.communicate(b"\n")

    def test_doubtful_data_stops_the_move(self):
        link = os.path.join(self.data, "link")
        os.symlink("depot.db", link)
        with self.assertRaisesRegex(move_data.MoveError, "weder Datei"):
            self.move()
        os.remove(link)
        journal = os.path.join(self.data, "depot.db-journal")
        with open(journal, "w") as f:
            f.write("x")
        self.refused("Schreibvorgang")
        os.remove(journal)
        with sqlite3.connect(os.path.join(self.data, "depot.db")) as c:
            for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
                c.execute(f"DROP TRIGGER {name}")
            c.execute("UPDATE sim_ledger SET amount = 1 WHERE id = 1")
        c.close()
        self.refused("Sim-Protokoll")

    def test_a_filled_target_stops_the_move(self):
        os.makedirs(self.home)
        open(os.path.join(self.home, "etwas"), "w").close()
        self.refused("nicht leer")

    def test_a_bad_copy_is_thrown_away(self):
        real = shutil.copyfile

        def damaged(src, dst):
            real(src, dst)
            with open(dst, "ab") as f:
                f.write(b"x")
        with mock.patch.object(move_data.shutil, "copyfile", damaged):
            self.refused("stimmt nicht")

    def test_data_changed_while_copying(self):
        def write():
            with open(os.path.join(self.data, "neu.json"), "w") as f:
                f.write("{}")
        with mock.patch.object(move_data.os, "sync", write), self.assertRaisesRegex(move_data.MoveError, "geändert"):
            self.move()
        self.assertEqual(paths.data_dir(self.root), self.data)

    def test_a_failed_switch_is_undone(self):
        with mock.patch.object(move_data, "data_dir_of_a_new_process", return_value="/anders"):
            self.refused("Nach dem Umschalten")
        self.move()


if __name__ == "__main__":
    unittest.main()
