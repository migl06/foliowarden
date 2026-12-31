"""One code for Linux and Windows: what differs is in backend/system.py. The Windows half runs here against stand-ins for its DLLs."""
import contextlib
import ctypes
import glob
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import datakey
import dbaccess
import paths
import system
from tests import ROOT, needs_linux

BACKEND = os.path.join(ROOT, "backend")
MODULES = ("fcntl", "resource", "pwd", "grp", "termios")
# functions of os and signals that Python's documentation does not promise for Windows
OS = """chflags chown chroot confstr ctermid fchdir fchown fdatasync fork forkpty fpathconf fstatvfs getegid geteuid getgid getgrouplist getgroups
    getloadavg getpgid getpgrp getpriority getresgid getresuid getsid getuid initgroups killpg lchown lockf login_tty memfd_create mkfifo mknod nice openpty
    pathconf pidfd_open pipe2 posix_fadvise posix_fallocate posix_openpt posix_spawn posix_spawnp pread preadv pwrite pwritev readv register_at_fork
    sched_getaffinity sched_setaffinity sendfile setegid seteuid setgid setgroups setpgid setpgrp setpriority setregid setresgid setresuid setreuid setsid
    setuid splice statvfs sync sysconf tcgetpgrp tcsetpgrp ttyname uname unshare wait wait3 wait4 waitid writev""".split()
SIGNALS = "SIGALRM SIGBUS SIGCHLD SIGCONT SIGHUP SIGKILL SIGPIPE SIGPROF SIGQUIT SIGSTOP SIGTSTP SIGUSR1 SIGUSR2 SIGXCPU SIGXFSZ".split()

LOAD = """
import importlib, json, os, signal, sys
modules, functions, signals, names = json.load(sys.stdin)
sys.path.insert(0, "backend")
for name in names:                  # first as on Linux: the packages of others are then there
    importlib.import_module(name)
folder = os.path.abspath("backend") + os.sep
for name, module in list(sys.modules.items()):
    if str(getattr(module, "__file__", "")).startswith(folder):
        del sys.modules[name]
sys.modules.update(dict.fromkeys(modules))
for name in functions:
    vars(os).pop(name, None)
for name in signals:
    vars(signal).pop(name, None)
sys.platform = "win32"
failed = {}
for name in names:
    try:
        importlib.import_module(name)
    except Exception as e:
        failed[name] = repr(e)
print(json.dumps([failed, "install" in sys.modules, sys.modules["system"].CLOSING_DROPS_LOCKS]))
"""


def sources():
    return {os.path.relpath(p, BACKEND): p for p in glob.glob(os.path.join(BACKEND, "**", "*.py"), recursive=True)}


class OneModule(unittest.TestCase):
    def test_every_module_loads_without_what_only_linux_has(self):
        names = sorted(n[:-3].replace(os.sep, ".").removesuffix(".__init__") for n in sources() if n != "install.py")
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k != "DEPOTLIVE_DB"}
            done = subprocess.run([sys.executable, "-W", "ignore", "-c", LOAD], input=json.dumps([MODULES, OS, SIGNALS, names]), cwd=ROOT,
                                  env={**env, "DEPOTLIVE_HOME": home}, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        self.assertEqual(json.loads(done.stdout.splitlines()[-1]), [{}, False, False])

    def test_no_direct_call_outside_system_py(self):
        """Use or extend backend/system.py instead."""
        calls = re.compile(
            rf"\b(?:import|from)\s+(?:[\w, ]+,\s*)?(?:{'|'.join(MODULES)}|msvcrt|winreg|_winapi)\b"
            rf"|\bos\.(?:{'|'.join(OS)}|kill|open|replace|startfile)\b|\bsignal\.(?:{'|'.join(SIGNALS)}|raise_signal)\b"
            r"|\bfrom\s+(?:os|signal)\s+import\b|\b(?:start_new_session|process_group|preexec_fn|creationflags|pass_fds)\s*=|/run/user|\bsys\.platform\b|\bos\.name\b")
        allowed = {("move_data.py", "os.sync"),       # stops long before on a system without /proc
                   ("dbaccess.py", "os.open")}        # the descriptor that stays open, only where CLOSING_DROPS_LOCKS
        for text in ("import json, fcntl", "from resource import x", "os.getuid()", "signal.SIGKILL", "Popen(x, start_new_session=True)", "os.replace(a, b)"):
            self.assertRegex(text, calls)
        found = set()
        for name, path in sources().items():
            if name not in ("system.py", "install.py"):
                with open(path, encoding="utf-8") as f:
                    found |= {(name, hit) for hit in calls.findall(f.read())}
        self.assertEqual(found - allowed, set())


@needs_linux("the Linux half of system.py: fcntl, /proc, sh")
class Linux(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "x")

    def test_locks(self):
        with open(self.path, "a") as one, open(self.path) as two, open(self.path) as three:
            system.lock(two, shared=True, wait=False)
            system.lock(three, shared=True, wait=False)
            with self.assertRaises(BlockingIOError):
                system.lock(one, wait=False)

    def test_the_disk_under_a_folder(self):
        """btrfs gives each subvolume a device number of its own, an encrypted volume hides the disk, a stick has another one."""
        tmp = os.path.dirname(self.path)
        blocks, mounts = os.path.join(tmp, "blocks"), os.path.join(tmp, "mounts")
        for disk, part in (("nvme9n1", "nvme9n1p2"), ("sdz", "sdz1")):
            os.makedirs(os.path.join(tmp, "devices", disk, part))
            open(os.path.join(tmp, "devices", disk, part, "partition"), "w").close()
            os.makedirs(blocks, exist_ok=True)
            os.symlink(os.path.join(tmp, "devices", disk, part), os.path.join(blocks, part))
        os.makedirs(os.path.join(blocks, "dm-99", "slaves", "nvme9n1p2"))
        with open(mounts, "w") as f:
            for place, source in (("/", "/dev/dm-99"), ("/srv", "/dev/dm-99"), ("/mnt/my\\040stick", "/dev/sdz1"), ("/mnt/nas", "server:/share")):
                f.write(f"1 1 0:1 / {place} rw shared:1 - x {source} rw\n")
        for path, disks in (("/srv/x", {"nvme9n1"}), ("/srvx", {"nvme9n1"}), ("/mnt/my stick/a", {"sdz"}), ("/mnt/nas/a", set())):
            with self.subTest(path):
                self.assertEqual(system._disks(path, mounts, blocks), disks)
        self.assertTrue(system.same_disk(tmp, blocks))

    def test_a_private_file_is_new_and_only_the_users(self):
        os.close(system.create_private(self.path))
        with self.assertRaises(FileExistsError):
            system.create_private(self.path)
        for mode, mine in ((0o600, True), (0o640, False), (0o604, False), (0o622, False)):
            os.chmod(self.path, mode)
            with self.subTest(oct(mode)), open(self.path) as f:
                self.assertIs(system.only_mine(f), mine)

    def test_kill_takes_the_children_and_may_come_late(self):
        proc = system.start_program(["sh", "-c", "sleep 60 & echo $!; exit"], stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        child = int(proc.stdout.readline())
        proc.wait(10)
        system.kill_program(proc)
        end = time.monotonic() + 10
        while time.monotonic() < end and self._runs(child):
            time.sleep(0.01)
        self.assertFalse(self._runs(child))
        system.kill_program(proc)

    @staticmethod
    def _runs(pid):
        try:
            with open(f"/proc/{pid}/stat") as f:
                return f.read().rsplit(")", 1)[1].split()[0] != "Z"
        except OSError:
            return False


class Windows(unittest.TestCase):
    """What can be checked without Windows: the order of the calls, their errors, and that nothing goes on without its limit."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("system_on_windows", os.path.join(BACKEND, "system.py"))
        self.win = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "platform", "win32"):
            spec.loader.exec_module(self.win)
        self.kernel, self.adv, self.code = mock.MagicMock(), mock.MagicMock(), 0
        for p in (mock.patch.object(self.win, "_dll", {"kernel32": self.kernel, "advapi32": self.adv}.__getitem__),
                  mock.patch.object(ctypes, "get_last_error", lambda: self.code, create=True),
                  mock.patch.object(ctypes, "FormatError", str, create=True),
                  mock.patch.dict(sys.modules, msvcrt=types.SimpleNamespace(get_osfhandle=lambda fd: fd)),
                  mock.patch.object(self.win.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name

    def test_the_structures_have_the_size_windows_checks(self):
        sizes = [ctypes.sizeof(c) for c in (self.win._JobLimits, self.win._ThreadEntry, self.win._Overlapped, self.win._SecurityAttributes)]
        self.assertEqual(sizes, [144, 28, 32, 24] if ctypes.sizeof(ctypes.c_void_p) == 8 else [112, 28, 20, 12])

    @needs_linux("compares the Linux half with the Windows one")
    def test_both_halves_offer_the_same(self):
        public = lambda m: {n for n, v in vars(m).items() if not n.startswith("_") and not isinstance(v, types.ModuleType)}      # noqa: E731
        self.assertEqual(public(self.win) - {"limit_time", "limit_memory"}, public(system))

    @needs_linux("stands in for the errors of Windows")
    def test_lock_flags_and_errors(self):
        with open(os.path.join(self.dir, "x"), "a") as f:
            for kw, flags in (({}, 2), ({"wait": False}, 3), ({"shared": True, "wait": False}, 1)):
                self.win.lock(f, **kw)
                self.assertEqual(self.kernel.LockFileEx.call_args.args[1], flags)
            self.kernel.LockFileEx.return_value = 0
            for self.code, wait, error in ((33, False, BlockingIOError), (997, False, BlockingIOError), (6, False, OSError), (33, True, OSError)):
                with self.subTest(self.code), self.assertRaises(OSError) as got:
                    self.win.lock(f, wait=wait)
                self.assertIs(type(got.exception), error)

    def test_guarded_locks_a_file_in_a_folder_and_lets_go_on_an_error(self):
        with self.assertRaises(KeyError), self.win.guarded(self.dir):
            raise KeyError
        self.assertEqual(os.listdir(self.dir), ["foliowarden.lock"])
        self.kernel.UnlockFileEx.assert_called_once()

    def test_replace_waits_for_a_scanner_but_not_forever(self):
        self.code = 32
        self.kernel.MoveFileExW.side_effect = [0, 0, 1]
        self.win.replace("a", "b")
        self.kernel.MoveFileExW.side_effect = None
        self.kernel.MoveFileExW.return_value = 0
        for self.code, tries in ((5, 6), (2, 1)):
            self.kernel.MoveFileExW.reset_mock()
            with self.subTest(self.code), self.assertRaises(OSError):
                self.win.replace("a", "b")
            self.assertEqual(self.kernel.MoveFileExW.call_count, tries)

    def test_no_database_stays_open(self):
        path = os.path.join(self.dir, "x.db")
        with open(path, "wb") as f:
            f.write(b"SQLite format 3\0" + b"x" * 3_000_000)
        with mock.patch.object(dbaccess, "system", self.win), mock.patch.dict(dbaccess._open_files, clear=True):
            self.assertTrue(dbaccess.is_plain(path))
            mark = dbaccess.fingerprint(path)
            self.assertEqual(dbaccess._open_files, {})
            self.assertEqual(dbaccess._head(path + "-none"), b"")
        self.assertEqual(mark, dbaccess.fingerprint(path))

    def test_who_counts_as_nobody_else(self):
        me, short = "S-1-5-21-1-2-3-1001", {"SY": "S-1-5-18", "BA": "S-1-5-32-544", "OW": "S-1-3-4", "WD": "S-1-1-0", "BU": "S-1-5-32-545"}
        with mock.patch.object(self.win, "_full_sid", lambda s: short.get(s, s)):
            for rights, private in ((f"O:{me}D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FA;;;{me})", True), ("O:BAD:AI(A;ID;FA;;;SY)(A;ID;FA;;;OW)", True),
                                    (f"O:{me}D:(D;;FA;;;WD)(A;;FA;;;{me})", True), (f"O:{me}D:P(A;;FA;;;{me})(A;;FR;;;BU)", False),
                                    (f"O:{me}D:AI(A;ID;FA;;;{me})(A;ID;0x1200a9;;;WD)", False), (f"O:S-1-5-21-1-2-3-1002D:(A;;FA;;;{me})", False),
                                    (f"O:{me}D:NO_ACCESS_CONTROL", False), (f"O:{me}", False), (f"O:{me}D:", False), ("", False),
                                    (f'O:{me}D:(XA;;FA;;;{me};(Member_of {{BA}}))', False), (f"O:{me}D:(OA;;FA;;;{me})", False)):
                with self.subTest(rights):
                    self.assertIs(self.win._private(rights, me), private)

    @needs_linux("stands in for the places of Windows")
    def test_places_and_key_store(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "/invented/Local", "HOME": "/invented", "XDG_STATE_HOME": ""}):
            self.assertEqual((self.win.default_data_dir(), self.win.default_install_dir()), ("/invented/Local/foliowarden", "/invented/Local/foliowarden-install"))
            self.assertEqual((system.default_data_dir(), system.default_install_dir()), ("/invented/.local/share/depotlive", "/invented/.local/state/depotlive-install"))
            for odd in ("", "Local"):
                os.environ["LOCALAPPDATA"] = odd
                self.assertEqual(self.win.default_data_dir(), "/invented/AppData/Local/foliowarden")
        self.assertIsInstance(getattr(datakey, self.win.KEY_STORE), type)
        self.assertIs(type(datakey.store), datakey.SecretService)

    def test_a_new_folder_passes_its_rights_on(self):
        made = self.adv.ConvertStringSecurityDescriptorToSecurityDescriptorW
        with mock.patch.object(self.win, "_user", lambda: "S-1-5-21-1"):
            self.win.make_private_dir("x")
            self.assertEqual(made.call_args.args[0], "D:P(A;OICI;FA;;;S-1-5-18)(A;OICI;FA;;;S-1-5-32-544)(A;OICI;FA;;;S-1-5-21-1)")
            self.kernel.CreateDirectoryW.return_value, self.code = 0, 5
            with self.assertRaises(OSError):
                self.win.make_private_dir("x")
            made.return_value = 0
            self.kernel.CreateDirectoryW.reset_mock()
            with self.assertRaises(OSError):
                self.win.make_private_dir("x")
            self.kernel.CreateDirectoryW.assert_not_called()

    def test_a_folder_of_ones_own_is_checked_the_default_one_is_not(self):
        me, asked = "S-1-5-21-1", self.adv.GetNamedSecurityInfoW
        asked.return_value = 0
        with mock.patch.object(self.win, "_user", lambda: me), mock.patch.object(self.win, "_full_sid", lambda s: s), \
                mock.patch.object(self.win, "_taken") as rights, mock.patch.object(paths, "system", self.win), \
                mock.patch.dict(os.environ, DEPOTLIVE_HOME=self.dir):
            db = os.path.join(self.dir, "depot.db")
            for other, found in (("S-1-3-0", None), ("S-1-5-32-545", self.dir)):
                rights.return_value = f"O:{me}D:AI(A;OICI;FA;;;{me})(A;OICIIO;GA;;;{other})"
                self.assertEqual(paths.open_folder(db), found)
            with mock.patch.object(self.win, "default_data_dir", lambda: self.dir):
                self.assertIsNone(paths.open_folder(db))
            asked.return_value = 5
            self.assertTrue(self.win.open_to_others(self.dir))
            self.assertFalse(self.win.open_to_others(os.path.join(self.dir, "none")))
        os.chmod(self.dir, 0o755)
        self.assertFalse(system.open_to_others(self.dir))

    def test_the_command_survives_odd_names(self):
        with mock.patch.object(sys, "executable", "C:\\it's\\python.exe"):
            text = self.win.script_command("R", "x.py", ["encrypt"], {"DEPOTLIVE_HOME": "D:\\a\u2019b $c"})
        self.assertEqual(text, "$env:DEPOTLIVE_HOME = 'D:\\a\u2019\u2019b $c'; & 'C:\\it''s\\python.exe' '" + os.path.join("R", "backend", "x.py") + "' encrypt")

    def test_a_program_runs_only_inside_its_job(self):
        self.kernel.Thread32First.side_effect = lambda _, entry: setattr(entry._obj, "th32OwnerProcessID", 7) or 1
        self.kernel.Thread32Next.return_value = 0
        self.kernel.ResumeThread.return_value = 1
        with mock.patch.object(self.win.subprocess, "Popen") as popen:
            popen.return_value.pid = 7
            self.win.kill_program(self.win.start_program(["x"]))
            self.assertTrue(popen.call_args.kwargs["creationflags"] & 0x4)
            names = [c[0] for c in self.kernel.mock_calls]
            order = [names.index(n) for n in ("SetInformationJobObject", "AssignProcessToJobObject", "ResumeThread", "TerminateJobObject")]
            self.assertEqual(order, sorted(order))
            self.kernel.ResumeThread.reset_mock()
            self.kernel.AssignProcessToJobObject.return_value = 0
            with self.assertRaises(OSError):
                self.win.start_program(["x"])
            popen.return_value.kill.assert_called_once()
            self.kernel.ResumeThread.assert_not_called()

    def test_without_its_limits_a_query_never_runs(self):
        for broken in ("CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject", "memory", None):
            ran = []
            sql = types.SimpleNamespace(**{n: getattr(dbaccess.sqlite3, n) for n in ("SQLITE_READ", "SQLITE_OK", "SQLITE_DENY", "SQLITE_NOMEM", "SQLITE_LIMIT_LENGTH")},
                                        connect=lambda _: _Recorder(ran))
            kernel = mock.MagicMock()
            if broken == "memory":
                kernel.SetInformationJobObject.side_effect = [1, 0]
            elif broken:
                getattr(kernel, broken).return_value = 0
            task = dbaccess.marshal.dumps(("SELECT 1", 1, 1, 1, 1, (), ()))
            out = io.BytesIO()
            streams = types.SimpleNamespace(stdin=types.SimpleNamespace(buffer=io.BytesIO(task)), stdout=types.SimpleNamespace(buffer=out))
            fake = {"sqlite3": sql, "sys": streams, "os": types.SimpleNamespace(_exit=lambda code: None)}
            with self.subTest(broken), mock.patch.object(self.win, "_dll", lambda name: kernel), mock.patch.dict(self.win._own, clear=True), \
                    mock.patch.dict(sys.modules, fake), contextlib.suppress(OSError):
                exec(dbaccess._APART, {"limit_time": self.win.limit_time, "limit_memory": self.win.limit_memory})
            self.assertEqual("SELECT 1" in ran, broken is None)
            self.assertFalse(out.getvalue() and dbaccess.marshal.loads(out.getvalue())[0] == "ok")

    def test_a_query_that_hangs_is_ended_with_its_children(self):
        proc = mock.Mock()
        proc.communicate.side_effect = [subprocess.TimeoutExpired("x", 1), (b"", None)]
        with mock.patch.object(self.win, "start_program", return_value=proc), mock.patch.object(self.win, "kill_program") as kill, \
                self.assertRaises(subprocess.TimeoutExpired):
            self.win.run_apart("", lambda f: f.write(b"x"), 1)
        kill.assert_called_once_with(proc)

    def test_the_server_gets_a_signal_it_can_handle(self):
        with mock.patch.object(self.win.signal, "raise_signal") as sent, mock.patch.object(os, "kill") as killed:
            self.win.stop_server()
        sent.assert_called_once_with(self.win.signal.SIGTERM)
        killed.assert_not_called()


class _Recorder:
    def __init__(self, ran):
        self._ran = ran

    def execute(self, sql):
        self._ran.append(sql)
        return mock.MagicMock()

    def __getattr__(self, name):
        return lambda *args: None


if __name__ == "__main__":
    unittest.main()
