"""Setting up, starting and messages on Windows (backend/windows.py, foliowarden.ps1), as far as Linux can tell: the commands that
are built, what gets written and taken back, and the server's own start and stop."""
import asyncio
import contextlib
import importlib.util
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import main
import paths
import setup_common
import system
import windows
from tests import ROOT

ODD = 'Ä "quoted" $(Remove-Item x) `n\nzweite Zeile'


def windows_half():
    spec = importlib.util.spec_from_file_location("system_as_windows", os.path.join(ROOT, "backend", "system.py"))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "platform", "win32"):
        spec.loader.exec_module(module)
    return module


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def patch(self, *args, **more):
        patch = mock.patch.object(*args, **more)
        self.addCleanup(patch.stop)
        return patch.start()

    def file(self, *parts, text=""):
        path = os.path.join(self.dir, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


class Commands(Folder):
    def setUp(self):
        super().setUp()
        self.win = windows_half()

    def test_a_message_is_never_part_of_the_command(self):
        with mock.patch.object(self.win, "start_detached") as started:
            self.win.show_notice("x", ODD, ODD + "\0\x07" + "y" * 100_000)
            self.win.show_notice("x", None, "\ud800")
        (cmd,), more = started.call_args_list[0]
        self.assertEqual(cmd[-2:], ["-Command", self.win._TOAST])
        self.assertNotIn('"', cmd[-1])
        self.assertNotIn("Remove-Item", " ".join(cmd))
        self.assertEqual(more["env"]["FOLIOWARDEN_TITLE"], ODD)
        self.assertEqual(more["env"]["FOLIOWARDEN_TEXT"], (ODD + "y" * 100_000)[:1000])
        empty = started.call_args_list[1].kwargs["env"]
        self.assertEqual((empty["FOLIOWARDEN_TITLE"], empty["FOLIOWARDEN_TEXT"]), ("", ""))

    def test_the_shortcut_takes_paths_with_spaces_and_umlauts_through_the_environment(self):
        path = os.path.join(self.dir, "Start Menü", "it's $x.lnk")
        with mock.patch.object(setup_common, "ok_with", return_value=True) as ran:
            self.assertFalse(windows.write_shortcut(path, {"target": "C:\\a b\\ü\\pythonw.exe", "arguments": '"w.py" open',
                                                           "folder": "C:\\a b", "icon": "i.ico,0"}))      # nothing was made
        cmd, env = ran.call_args.args
        self.assertNotIn('"', windows.SHORTCUT)
        self.assertNotIn("$x", " ".join(cmd))
        self.assertEqual((env["FOLIOWARDEN_LINK"], env["FOLIOWARDEN_TARGET"]), (path, "C:\\a b\\ü\\pythonw.exe"))

    def shim(self, line, *targets, name="tool.cmd"):
        for target in targets:
            self.file("npm ü", *target.split("/"))
        return self.file("npm ü", name, text=f"@ECHO off\n{line}\n")

    def test_a_script_of_npm_is_gone_around(self):
        args = ['{"a": "b & c"}', "100 %", "a\nb"]
        path = self.shim('"%_prog%"  "%dp0%\\node_modules\\x\\cli.js" %*', "node_modules/x/cli.js", "node.exe")
        with mock.patch.object(self.win, "program", return_value=path):
            folder = os.path.dirname(path)
            self.assertEqual(self.win.runnable(["tool", *args]),
                             [os.path.join(folder, "node.exe"), os.path.join(folder, "node_modules", "x", "cli.js"), *args])
        path = self.shim('"%dp0%\\bin\\claude.exe"   %*', "bin/claude.exe")
        with mock.patch.object(self.win, "program", return_value=path):
            self.assertEqual(self.win.runnable(["claude", *args])[1:], args)

    def test_other_batch_files_get_only_harmless_arguments(self):
        for text in ("", "echo %*", '"%dp0%\\gone.js" %*', "\0\udcff"):
            path = self.file("tool.cmd", text="@echo off\n" + text.encode(errors="replace").decode())
            with self.subTest(text), mock.patch.object(self.win, "program", return_value=path):
                self.assertEqual(self.win.runnable(["tool", "ci", "run build"]), [path, "ci", "run build"])
                for bad in ('a"b', "a&calc", "%PATH%", "a|b", "a>b", "a\nb", "(x)", "!x!", "^"):
                    with self.assertRaises(FileNotFoundError):
                        self.win.runnable(["tool", bad])
        with mock.patch.object(self.win, "program", return_value=None):
            self.assertEqual(self.win.runnable(["tool", "&"]), ["tool", "&"])      # not there: starting it says so
        self.assertIs(system.runnable(["tool", "&"])[1], "&")

    def test_programs_as_exe_and_cmd_in_the_folder_of_the_user(self):
        with mock.patch.dict(os.environ, {"HOME": self.dir, "USERPROFILE": self.dir, "PATH": ""}):
            self.assertIsNone(self.win.program("claude"))
            for end in (".cmd", ".exe"):
                path = self.file(".local", "bin", "claude" + end)
                self.assertEqual(self.win.program("claude"), path)

    def test_edge_or_chrome_by_their_places_and_the_registry(self):
        nothing = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, QueryValue=mock.Mock(side_effect=OSError))
        with mock.patch.dict(os.environ, {"ProgramFiles(x86)": "", "ProgramFiles": self.dir, "LOCALAPPDATA": ""}), \
                mock.patch.dict(sys.modules, winreg=nothing):
            self.assertIsNone(self.win.find_browser(()))
            chrome = self.file("Google", "Chrome", "Application", "chrome.exe")
            self.assertEqual(self.win.find_browser(()), chrome)
            edge = self.file("elsewhere", "msedge.exe")
            nothing.QueryValue = mock.Mock(return_value=f'"{edge}"')
            self.assertEqual(self.win.find_browser(()), edge)
            nothing.QueryValue = mock.Mock(return_value="")
            self.assertEqual(self.win.find_browser(()), chrome)

    def test_an_address_goes_to_windows_itself(self):
        with mock.patch.object(os, "startfile", create=True) as opened, mock.patch.object(self.win.subprocess, "Popen") as popen:
            self.win.start_detached([self.win.OPENER, "http://localhost:1/?a=1&b=2"])
        opened.assert_called_once_with("http://localhost:1/?a=1&b=2")
        popen.assert_not_called()

    def test_the_environment_lies_where_windows_puts_it(self):
        self.assertEqual(self.win.venv_python("r"), os.path.join("r", ".venv", "Scripts", "python.exe"))
        with mock.patch.object(setup_common, "system", self.win):
            steps = setup_common.setup_steps(self.dir)
        self.assertIn(os.path.join(self.dir, ".venv", "Scripts", "python.exe"), steps[1][1])
        self.assertEqual([s[1][-1] for s in steps if s[1][0] == "npm"], ["ci", "build"])
        own = self.file("python", "python.exe")      # what the installer brings comes first
        self.assertEqual(self.win.venv_python(self.dir), own)


class SetUp(Folder):
    """install and uninstall with everything Windows does replaced, in a project folder of their own."""

    def setUp(self):
        super().setUp()
        self.root, self.data = os.path.join(self.dir, "Pro jekt ü"), os.path.join(self.dir, "data")
        self.file("data", "depot.db", text="invented")
        env = mock.patch.dict(os.environ, {"XDG_STATE_HOME": os.path.join(self.dir, "state"),
                                           "LOCALAPPDATA": os.path.join(self.dir, "Local"), "APPDATA": os.path.join(self.dir, "Roaming"),
                                           "DEPOTLIVE_HOME": self.data, "DEPOTLIVE_DB": "", "DEPOTLIVE_PORT": "9000"})
        env.start()
        self.addCleanup(env.stop)
        self.patch(windows, "ROOT", self.root)
        self.patch(windows, "BACKEND", os.path.join(self.root, "backend"))
        self.patch(setup_common, "setup_steps", return_value=[("make", ["x"], self.root, True)])
        self.patch(setup_common, "run_steps", side_effect=self.run_steps)
        self.patch(windows, "missing_programs", return_value=([], []))
        self.shortcut = self.patch(windows, "write_shortcut", side_effect=self.write_shortcut)
        self.registered = self.patch(system, "register_app")
        self.unregistered = self.patch(system, "unregister_app")
        self.patch(system, "show_notice")

    def run_steps(self, steps, manifest):
        for name in (".venv", "frontend/node_modules", "frontend/dist"):
            self.file("Pro jekt ü", *name.split("/"), "made")
            manifest["created"].append(os.path.join(self.root, *name.split("/")))
        return True

    def write_shortcut(self, path, spec):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(spec))
        return True

    def run_command(self, *args, answer=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("builtins.input", return_value=answer):
            return windows.main(list(args)), out.getvalue()

    def everything(self):
        return sorted(os.path.relpath(os.path.join(f, n), self.dir) for f, folders, names in os.walk(self.dir) for n in folders + names)

    def test_a_dry_run_and_no_change_nothing(self):
        before = self.everything()
        for args, answer, code in ((("install", "--dry-run"), "y", 0), (("install",), "n", 1), (("uninstall", "--dry-run"), "y", 0)):
            self.assertEqual(self.run_command(*args, answer=answer)[0], code)
            self.assertEqual(self.everything(), before)
        self.registered.assert_not_called()

    def test_install_twice_and_take_it_back_without_touching_data(self):
        self.assertEqual(self.run_command("install", "--yes")[0], 0)
        link = windows.shortcut_path()
        with open(link, encoding="utf-8") as f:
            spec = json.load(f)
        self.assertIn(os.path.join(self.root, "backend", "windows.py"), spec["arguments"])
        self.assertTrue(spec["target"].endswith("pythonw.exe"))
        self.assertEqual(setup_common.load_manifest()["env"], {"DEPOTLIVE_HOME": self.data, "DEPOTLIVE_PORT": "9000"})
        with mock.patch.object(setup_common, "setup_steps", return_value=[]):
            self.assertEqual(self.run_command("install")[0], 0)      # nothing to do, nothing asked
        self.shortcut.assert_called_once()
        # a later call without the variables finds the same port and data folder
        with mock.patch.dict(os.environ, {"DEPOTLIVE_HOME": "", "DEPOTLIVE_PORT": ""}):
            windows.adopt_environment()
            self.assertEqual((paths.data_dir(), windows.port()), (self.data, 9000))
        self.assertEqual(self.run_command("uninstall", "--yes")[0], 0)
        self.assertFalse(os.path.exists(link))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".venv")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "frontend", "node_modules")))
        with open(os.path.join(self.data, "depot.db"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "invented")
        self.unregistered.assert_called_once()
        self.assertIn("Nichts eingerichtet", self.run_command("uninstall")[1])

    def test_uninstall_keeps_an_edited_shortcut_and_never_removes_data(self):
        self.run_command("install", "--yes")
        link = windows.shortcut_path()
        with open(link, "a", encoding="utf-8") as f:
            f.write("by hand")
        inside = os.path.join(self.root, ".venv", "data")
        with mock.patch.dict(os.environ, {"DEPOTLIVE_HOME": inside}):
            self.assertEqual(self.run_command("uninstall", "--yes")[0], 1)
        self.assertTrue(os.path.exists(os.path.join(self.root, ".venv")))
        with mock.patch.object(sys, "prefix", os.path.join(self.root, ".venv")):
            self.assertEqual(self.run_command("uninstall", "--yes")[0], 1)
        self.assertEqual(self.run_command("uninstall", "--yes")[0], 0)
        self.assertTrue(os.path.exists(link))

    def test_what_the_installer_brought_is_left_to_the_installer(self):
        self.file("Pro jekt ü", "python", "python.exe")
        before = self.everything()
        for command in ("install", "uninstall"):
            code, said = self.run_command(command, "--yes")
            self.assertEqual(code, 1)
            self.assertIn("Installer", said)
        self.assertEqual(self.everything(), before)

    def test_a_list_that_names_other_folders_removes_none(self):
        other = os.path.dirname(self.file("other", "keep"))
        setup_common.save_manifest({"files": {}, "created": [other, self.data]})
        self.run_command("uninstall", "--yes")
        self.assertTrue(os.path.exists(os.path.join(other, "keep")) and os.path.exists(os.path.join(self.data, "depot.db")))

    def test_a_shortcut_that_cannot_be_written_is_an_error(self):
        self.shortcut.side_effect = None
        self.shortcut.return_value = False
        self.assertEqual(self.run_command("install", "--yes")[0], 1)
        self.registered.assert_not_called()
        self.assertEqual(self.run_command("install", "--yes")[0], 1)      # no file and nothing noted must not pass for done
        self.shortcut.side_effect = self.write_shortcut
        self.assertEqual(self.run_command("install", "--yes")[0], 0)
        self.assertTrue(os.path.isfile(windows.shortcut_path()))

    def test_an_old_shortcut_that_cannot_be_replaced_is_tried_again(self):
        self.assertEqual(self.run_command("install", "--yes")[0], 0)
        self.patch(setup_common, "setup_steps", return_value=[])
        self.patch(setup_common, "run_steps", return_value=True)      # nothing left to set up
        with mock.patch.object(windows, "ICON", "new.ico"):
            self.shortcut.side_effect, self.shortcut.return_value = None, False      # the old file stays
            self.assertEqual(self.run_command("install", "--yes")[0], 1)
            self.shortcut.side_effect = self.write_shortcut
            self.assertEqual(self.run_command("install", "--yes")[0], 0)
        with open(windows.shortcut_path(), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["icon"], "new.ico,0")
        self.assertEqual(self.run_command("uninstall", "--yes")[0], 0)
        self.assertFalse(os.path.exists(windows.shortcut_path()))

    def test_a_broken_list_does_not_keep_the_app_from_starting(self):
        for text in ("{", "[]", '{"env": "x"}', '{"env": {"DEPOTLIVE_PORT": 5}}'):
            os.makedirs(os.path.dirname(setup_common.manifest_path()), exist_ok=True)
            with open(setup_common.manifest_path(), "w", encoding="utf-8") as f:
                f.write(text)
            windows.adopt_environment()
            self.assertEqual(windows.port(), 9000)

    def test_what_is_missing(self):
        mock.patch.stopall()
        build = [("bauen", ["npm", "run", "build"], ROOT, True)]
        with mock.patch.object(system, "program", return_value=None), mock.patch.object(system, "find_browser", return_value=None), \
                mock.patch.object(sys, "base_prefix", "C:\\Program Files\\WindowsApps\\Python"):
            missing, notes = windows.missing_programs(build)
        self.assertEqual((len(missing), len(notes)), (3, 2))      # the Store's Python, node, npm; browser and Claude Code


TINY = """
async def app(scope, receive, send):
    if scope["type"] == "http":
        print("invented " + "x" * 10000)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})
"""


class Server(Folder):
    """The real start and stop, with a tiny app in place of the server and on a free port."""

    def setUp(self):
        super().setUp()
        self.data = os.path.join(self.dir, "da ta ü")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = mock.patch.dict(os.environ, {"DEPOTLIVE_HOME": self.data, "DEPOTLIVE_PORT": str(self.port), "XDG_STATE_HOME": self.dir,
                                           "LOCALAPPDATA": self.dir})
        env.start()
        self.addCleanup(env.stop)
        self.file("tiny_app.py", text=TINY)
        self.started, real = [], system.start_detached
        child = (f"import sys; sys.path[:0] = [{os.path.join(ROOT, 'backend')!r}, {self.dir!r}]; import windows; "
                 "windows.APP = 'tiny_app:app'; sys.exit(windows.main(['serve']))")

        def start_detached(cmd, **more):
            self.assertEqual(cmd[1:], [os.path.join(ROOT, "backend", "windows.py"), "serve"])
            self.assertEqual((more["env"]["DEPOTLIVE_AUTO_EXIT"], more["env"]["PYTHONUTF8"]), ("1", "1"))
            proc = real([sys.executable, "-W", "ignore", "-c", child], **more)
            self.started.append(proc)
            return proc
        self.patch(system, "start_detached", side_effect=start_detached)
        self.patch(system, "show_notice")
        self.patch(windows, "WAIT_S", 30)
        self.addCleanup(self.end)

    def end(self):
        for proc in self.started:
            if proc.poll() is None:
                proc.kill()
            proc.wait()

    def quietly(self, function, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return function(*args)

    def test_start_once_and_stop_in_order(self):
        self.assertIsNone(windows.running())
        self.assertEqual(self.quietly(windows.status), 3)
        self.assertFalse(os.path.exists(self.data))       # looking creates nothing
        self.assertTrue(self.quietly(windows.start))
        self.assertEqual(windows.running()["port"], self.port)
        self.assertTrue(self.quietly(windows.start))
        with mock.patch("launcher.open_app", return_value=0) as opened:
            self.assertEqual(self.quietly(windows.open_app), 0)
        opened.assert_called_once()
        with mock.patch("launcher.open_app", return_value=1), mock.patch.object(windows, "notify") as told:
            self.assertEqual(self.quietly(windows.open_app), 1)
        self.assertIn(str(self.port), told.call_args.args[0])
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.quietly(windows.serve), 0)      # a second server leaves at once
        self.assertEqual(self.quietly(windows.stop), 0)
        self.assertEqual(self.started[0].wait(10), 0)
        self.assertIsNone(windows.running())
        self.assertFalse(os.path.exists(windows.stop_path()))
        with open(windows.log_path(), encoding="utf-8") as f:
            log = f.read()
        self.assertIn("invented", log)
        self.assertLess(max(map(len, log.splitlines())), 4200)

    def test_stop_waits_until_the_process_is_gone(self):
        # as a price fetch still running when the server is done
        self.file("tiny_app.py", text=TINY + "\nimport threading, time\nthreading.Thread(target=time.sleep, args=(4,)).start()\n")
        self.assertTrue(self.quietly(windows.start))
        self.assertEqual(self.quietly(windows.stop), 0)
        self.assertEqual(self.started[0].wait(1), 0)
        self.assertFalse(windows.ending())

    def test_a_process_that_does_not_end_is_reported(self):
        os.makedirs(self.data)
        with open(windows.alive_path(), "a+b") as held, mock.patch.object(windows, "WAIT_S", 0.5):
            system.lock(held, shared=True)
            self.assertIsNone(windows.running())
            self.assertEqual(self.quietly(windows.stop), 1)
        self.assertEqual(self.quietly(windows.stop), 0)      # the file alone means nothing

    def test_another_program_on_the_port_is_left_alone(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            self.assertFalse(self.quietly(windows.start))
            self.assertEqual(self.quietly(windows.stop), 0)
            self.assertTrue(windows.port_taken(self.port))
        self.assertEqual(self.started, [])

    def test_an_old_stop_request_does_not_end_a_new_server(self):
        os.makedirs(self.data)
        self.file("da ta ü", "server.stop", text="an old word")
        self.file("da ta ü", "server.lock", text="{broken")
        self.assertIsNone(windows.running())
        self.assertTrue(self.quietly(windows.start))
        self.file("da ta ü", "server.stop", text="not its word")
        time.sleep(0.7)
        self.assertIsNotNone(windows.running())
        self.assertEqual(self.quietly(windows.stop), 0)

    def test_a_server_that_dies_is_reported_at_once(self):
        self.file("tiny_app.py", text="raise RuntimeError('invented')")
        began = time.monotonic()
        self.assertFalse(self.quietly(windows.start))
        self.assertLess(time.monotonic() - began, 20)

    def test_a_server_that_does_not_stop_is_not_killed(self):
        os.makedirs(self.data)
        with open(windows.lock_path(), "a+b") as held, mock.patch.object(windows, "WAIT_S", 0.5):
            system.lock(held)
            self.assertEqual(windows.running(), {})
            self.assertEqual(self.quietly(windows.stop), 1)


class Restart(Folder):
    def test_nothing_is_stopped_unless_the_checks_pass(self):
        order = []
        with mock.patch.object(windows, "preflight", return_value=False), mock.patch.object(windows, "stop") as stopped, \
                mock.patch.object(windows, "notify"):
            self.assertEqual(windows.main(["restart"]), 1)
        stopped.assert_not_called()
        with mock.patch.object(windows, "preflight", return_value=True), mock.patch.object(windows, "notify"), \
                mock.patch.object(windows, "script", side_effect=lambda name, *a, **k: order.append(name) or 0), \
                mock.patch.object(windows, "stop", side_effect=lambda **k: order.append("stop") or 0), \
                mock.patch.object(windows, "start", side_effect=lambda: order.append("start") or True), \
                mock.patch.object(windows, "running", return_value={"port": 1}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(windows.restart(), 0)
        self.assertEqual(order, ["safety.py", "stop", "start", "smoke.py"])

    def test_each_failed_check_ends_the_preflight(self):
        for good in range(4):
            results = [True] * good + [False]
            with mock.patch.object(windows, "_passes", side_effect=results), contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(windows.preflight())

    def test_without_the_folder_of_the_tests_the_other_checks_still_count(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(windows, "ROOT", root), \
                contextlib.redirect_stdout(io.StringIO()):
            with mock.patch.object(windows, "_passes", return_value=True) as passes:
                self.assertTrue(windows.preflight())
            self.assertNotIn("tests", " ".join(a for c in passes.call_args_list for a in c.args[0]))
            for good in range(3):
                with mock.patch.object(windows, "_passes", side_effect=[True] * good + [False]):
                    self.assertFalse(windows.preflight())
            with mock.patch.object(windows, "script", return_value=1), mock.patch.object(windows, "running", return_value=None):
                self.assertEqual(windows.check(), 1)      # damaged data

    def test_the_import_check_never_sees_the_users_data(self):
        with mock.patch.dict(os.environ, {"DEPOTLIVE_DB": "/invented/depot.db"}), \
                mock.patch.object(windows, "_passes", return_value=True) as passes:
            self.assertTrue(windows.preflight())
        env = next(c.kwargs["env"] for c in passes.call_args_list if "env" in c.kwargs)
        self.assertEqual((env["DEPOTLIVE_DB"], env["DEPOTLIVE_PLAINTEXT"]), ("", "1"))
        self.assertNotEqual(env["DEPOTLIVE_HOME"], paths.data_dir())

    def test_the_other_commands(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(windows, "script", return_value=0) as ran:
            self.assertEqual(windows.main(["password", "reset"]), 0)
            self.assertEqual(windows.main(["ADDRESS", "a b.localhost"]), 0)
            self.assertEqual(windows.main(["nonsense"]), 2)
        self.assertEqual([c.args for c in ran.call_args_list], [("applock.py", "reset"), ("launcher.py", "address", "a b.localhost")])
        self.assertIn("foliowarden.ps1", windows.__doc__ + out.getvalue())

    def test_without_a_window_an_error_becomes_a_message(self):
        with mock.patch.object(windows, "open_app", side_effect=RuntimeError("invented")), mock.patch.object(windows, "notify") as told, \
                mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            self.assertEqual(windows.main([]), 1)
        self.assertIn("invented", told.call_args.args[0])


class Conversion(Folder):
    def convert(self, was_running, code=0):
        done = []
        with mock.patch.object(windows, "running", return_value={} if was_running else None), \
                mock.patch.object(windows, "stop", side_effect=lambda **kw: done.append("stop") or 0), \
                mock.patch.object(windows, "start", side_effect=lambda: done.append("start") or True), \
                mock.patch.object(windows, "script", side_effect=lambda *args: done.append(args) or code):
            self.assertEqual(windows.main(["encrypt"]), code)
        return done

    def test_a_running_app_is_stopped_and_started_again(self):
        self.assertEqual(self.convert(True), ["stop", ("encrypt_data.py", "encrypt"), "start"])
        self.assertEqual(self.convert(True, code=1), ["stop", ("encrypt_data.py", "encrypt"), "start"])

    def test_a_stopped_app_stays_stopped(self):
        self.assertEqual(self.convert(False), [("encrypt_data.py", "encrypt")])

    def test_no_server_starts_meanwhile(self):
        def script(*args):
            self.assertIsNone(windows.hold())
            return 0
        with mock.patch.object(windows, "script", side_effect=script):
            self.assertEqual(windows.convert("decrypt"), 0)


class Interface(Folder):
    def test_the_page_names_the_system_of_the_server(self):
        page = self.file("index.html", text="<html><head><title>Ä</title></head></html>")
        request = mock.Mock(method="GET")
        with mock.patch.object(main, "DIST_DIR", self.dir), mock.patch.object(main, "_to_own_name", return_value=None):
            for name in ("linux", "windows"):
                with mock.patch.object(system, "NAME", name):
                    answer = asyncio.run(main.serve_spa("", request))
                self.assertIn(f'<head><meta name="app-system" content="{name}"><title>Ä</title>', answer.body.decode())
                self.assertIn("Content-Security-Policy", answer.headers)
        self.assertTrue(os.path.exists(page))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_server_counts_more_than_the_browser(self):
        for said, agent, script_name in (("linux", "Windows NT 10.0", "foliowarden.sh"), ("windows", "X11; Linux", "foliowarden.ps1"),
                                         (None, "Windows NT 10.0", "foliowarden.ps1")):
            page = json.dumps({"content": said} if said else None)
            code = (f"Object.defineProperty(globalThis, 'navigator', {{ value: {{ language: 'en', userAgent: {json.dumps(agent)} }} }});"
                    f"globalThis.document = {{ querySelector: () => ({page}), documentElement: {{}} }};"
                    "const c = await import('./frontend/src/pcCommand.js'); console.log(c.pcCommand('check'))")
            done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertIn(script_name, done.stdout, done.stderr[-1000:])


if __name__ == "__main__":
    unittest.main()
