"""A set-up under the old name depotlive is taken over: old and new are never on together, or the daily round would run twice.

systemd is played by a small stand-in that knows the unit files in a throw-away home and checks that after every command."""
from tests import linux_module

linux_module("install.py sets up systemd, foliowarden.sh needs bash")

import contextlib
import fcntl
import fnmatch
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import install
import paths
from tests import ROOT

WAKE = "depotlive-wake-20261228-1718.timer"
TIMERS = ("sim", "simwatch", "wake")


class Systemd:
    """Loaded units stay active when their file goes, like in the real one."""

    def __init__(self, config):
        self.dir, self.active, self.calls = os.path.join(config, "systemd", "user"), set(), []
        self.before, self.fail = (lambda verb, names: None), set()

    def run(self, cmd, **kw):
        assert cmd[:2] == ["systemctl", "--user"], cmd
        verb, names = cmd[2], [a for a in cmd[3:] if not a.startswith("-")]
        self.calls.append((verb, *names))
        self.before(verb, names)
        code, out = (1 if verb in self.fail else 0), ""
        if code == 0:
            code, out = getattr(self, verb.replace("-", "_"))(names, "--now" in cmd)
        for job in ("", *(f"-{t}" for t in TIMERS)):
            for kind in ("service", "timer"):
                assert not {f"depotlive{job}.{kind}", f"foliowarden{job}.{kind}"} <= self.active, f"both on after {cmd}"
        return SimpleNamespace(returncode=code, stdout=out, stderr="")

    def match(self, names):
        return {u for u in self.active for n in names if fnmatch.fnmatch(u, n)}

    def list_units(self, names, _):
        return 0, "".join(f"{u} loaded active running Text\n" for u in sorted(self.match(names)))

    def is_active(self, names, _):
        return (0 if self.match(names) else 3), ""

    def daemon_reload(self, *_):
        return 0, ""

    def start(self, names, _):
        there = [n for n in names if os.path.exists(os.path.join(self.dir, n))]
        self.active |= {n for n in there if n not in ("depotlive-wake.service", "foliowarden-wake.service")}      # done at once
        return (0 if there == names else 5), ""

    def stop(self, names, _):
        self.active -= self.match(names)
        return 0, ""

    def enable(self, names, _):
        for n in names:
            if not os.path.exists(os.path.join(self.dir, n)):
                return 1, ""
            link = os.path.join(self.dir, "timers.target.wants", n)
            os.makedirs(os.path.dirname(link), exist_ok=True)
            if not os.path.lexists(link):
                os.symlink(os.path.join(self.dir, n), link)
        return 0, ""

    def disable(self, names, now):
        for n in names:
            with contextlib.suppress(FileNotFoundError):
                os.remove(os.path.join(self.dir, "timers.target.wants", n))
        return self.stop(names, now) if now else (0, "")

    def enabled(self):
        folder = os.path.join(self.dir, "timers.target.wants")
        return set(os.listdir(folder)) if os.path.isdir(folder) else set()


def old_name(text):
    """What the version before the rename wrote."""
    text = re.sub(r"foliowarden((-sim|-simwatch|-wake)?\.(service|timer)|\.sh)", r"depotlive\1", text)
    return text.replace("Icon=foliowarden\n", "Icon=depotlive\n")


class Takeover(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.share, self.data = os.path.join(tmp.name, "share"), os.path.join(tmp.name, "data")
        shutil.copytree(os.path.join(ROOT, "tests", "profil"), os.path.join(self.data, "profil"))
        env = mock.patch.dict(os.environ, {"HOME": tmp.name, "XDG_CONFIG_HOME": os.path.join(tmp.name, "config"), "XDG_DATA_HOME": self.share,
                                           "XDG_STATE_HOME": os.path.join(tmp.name, "state"), "XDG_RUNTIME_DIR": os.path.join(tmp.name, "run"),
                                           "DEPOTLIVE_HOME": self.data})
        env.start()
        self.addCleanup(env.stop)
        for key in ("DEPOTLIVE_PORT", "DEPOTLIVE_DB"):
            os.environ.pop(key, None)
        self.systemd = Systemd(os.environ["XDG_CONFIG_HOME"])
        self.units = self.systemd.dir
        for target, name, value in ((install, "setup_steps", lambda: []), (install, "missing_programs", lambda steps: ([], [])),
                                    (install.subprocess, "run", self.systemd.run)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def old_setup(self, enabled=TIMERS, active=TIMERS, server=True, listed=True):
        """Files, list and state as the version before left them."""
        files = {}
        for path, text in install.wanted()[0].items():
            old = os.path.join(os.path.dirname(path), os.path.basename(path).replace("foliowarden", "depotlive"))
            install.write(old, old_name(text))
            files[old] = {"before": None, "sha": install._sha(old)}
        if listed:
            install.save_manifest({"files": files, "created": []})
        self.systemd.enable([f"depotlive-{t}.timer" for t in enabled], False)
        self.systemd.active = {f"depotlive-{t}.timer" for t in active} | ({"depotlive.service"} if server else set())
        if "wake" in active:
            self.systemd.active.add(WAKE)
        self.systemd.calls.clear()

    def install(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("builtins.input", return_value=""):
            code = install.main(list(args) or ["--yes"])
        return code, out.getvalue()

    def names(self):
        """Every file and link of both names in the throw-away home."""
        return sorted(os.path.relpath(os.path.join(d, n), self.home) for d, folders, names in os.walk(self.home) for n in [*names, *folders]
                      if re.match("depotlive|foliowarden", n) and "state" not in d)

    def old_names(self):
        return [n for n in self.names() if "depotlive" in os.path.basename(n)]

    def new(self, names=TIMERS):
        return {f"foliowarden-{t}.timer" for t in names}

    def test_everything_moves_and_stays_on(self):
        self.old_setup()
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.old_names(), [])
        self.assertEqual(self.systemd.enabled(), self.new())
        self.assertEqual(self.systemd.active, self.new() | {"foliowarden.service"})
        self.assertIn(("start", "foliowarden-wake.service"), self.systemd.calls, "the next wake-up is planned anew")
        self.assertNotIn("nicht eingeschaltet", out)
        self.assertIn("Alles ist schon eingerichtet.", self.install()[1])

    def test_only_what_was_on_goes_on(self):
        self.old_setup(enabled=("sim", "wake"), active=("sim", "simwatch"), server=False)
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.systemd.enabled(), self.new(("sim", "wake")))
        self.assertEqual(self.systemd.active, self.new(("sim", "simwatch")))

    def test_nothing_was_on(self):
        self.old_setup(enabled=(), active=(), server=False)
        code, out = self.install()
        self.assertEqual((code, self.systemd.enabled(), self.systemd.active, self.old_names()), (0, set(), set(), []))
        self.assertIn("systemctl --user enable --now foliowarden-sim.timer", out)

    def test_dry_run_and_no_show_every_step_and_change_nothing(self):
        self.old_setup()
        names, active = self.names(), set(self.systemd.active)
        for args in (("--dry-run",), ("install",)):
            _, out = self.install(*args)
            for step in ("anhalten: depotlive-sim.timer", f"anhalten: {WAKE}", "anhalten: depotlive.service",
                         "ausschalten: depotlive-sim.timer", "depotlive.desktop (Fremdes", "depotlive.svg (Fremdes",
                         "einschalten: foliowarden-sim.timer", "starten: foliowarden.service", "neu planen: foliowarden-wake.service"):
                self.assertIn(step, out)
            self.assertLess(out.index("anhalten: depotlive-sim.timer"), out.index("einschalten: foliowarden-sim.timer"))
            self.assertEqual((self.names(), self.systemd.active, {c[0] for c in self.systemd.calls}), (names, active, {"list-units"}))

    def test_uninstall_leaves_nothing_of_either_name(self):
        self.old_setup()
        self.install()
        code, _ = self.install("uninstall", "--yes")
        self.assertEqual((code, self.names(), self.systemd.enabled(), self.systemd.active), (0, [], set(), set()))

    def test_uninstall_works_without_the_change(self):
        self.old_setup()
        self.assertEqual(self.install("uninstall", "--yes")[0], 0)
        self.assertEqual((self.names(), self.systemd.enabled(), self.systemd.active), ([], set(), set()))

    def test_edited_files_and_additions(self):
        self.old_setup()
        timer = os.path.join(self.units, "depotlive-sim.timer")
        with open(timer, "a", encoding="utf-8") as f:
            f.write("# meins\n")
        for unit in ("depotlive.service", "depotlive-wake.timer"):
            install.write(os.path.join(self.units, unit + ".d", "override.conf"), f"[Unit]\nDescription={unit}\n")
        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn("-# meins", out)
        with open(os.path.join(self.units, "foliowarden-wake.timer.d", "override.conf"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "[Unit]\nDescription=foliowarden-wake.timer\n")
        self.assertEqual(self.old_names(), [])
        self.install("uninstall", "--yes")
        self.assertFalse([n for n in self.names() if "foliowarden" in n])
        with open(timer, encoding="utf-8") as f:
            self.assertTrue(f.read().endswith("# meins\n"))
        for unit in ("depotlive.service", "depotlive-wake.timer"):
            with open(os.path.join(self.units, unit + ".d", "override.conf"), encoding="utf-8") as f:
                self.assertIn(f"Description={unit}\n", f.read())
        self.assertEqual((self.systemd.enabled(), self.systemd.active), (set(), set()))

    def test_links_into_the_project_whose_target_is_gone(self):
        self.old_setup(listed=False)
        for name in ("depotlive.service", "depotlive-simwatch.timer"):
            os.remove(os.path.join(self.units, name))
            os.symlink(os.path.join(self.home, "weg", name), os.path.join(self.units, name))
        self.assertEqual(self.install()[0], 0)
        self.assertEqual((self.old_names(), self.systemd.enabled()), ([], self.new()))
        self.install("uninstall", "--yes")
        self.assertEqual(self.names(), [])

    def test_a_running_round_is_not_interrupted(self):
        self.old_setup()
        names = self.names()
        self.systemd.active.add("depotlive-sim.service")
        code, out = self.install()
        self.assertEqual((code, self.names()), (1, names))
        self.assertIn("Gerade läuft: depotlive-sim.service", out)
        self.systemd.active.discard("depotlive-sim.service")
        folder = paths.ensure_dir(paths.agent_log_dir() + "_live")       # started from the app, not by a timer
        with open(os.path.join(folder, "round.lock"), "w", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            code, out = self.install()
        self.assertEqual((code, self.names()), (1, names))
        self.assertIn("KI-Runde", out)
        self.assertEqual({c[0] for c in self.systemd.calls}, {"list-units"})

    def test_a_round_that_starts_at_the_last_moment(self):
        self.old_setup()

        def before(verb, names):
            if verb == "stop" and "depotlive-sim.timer" in names:
                self.systemd.active.add("depotlive-sim.service")
        self.systemd.before = before
        code, out = self.install()
        self.assertEqual(code, 1)
        self.assertIn("Die alten Zeitpläne laufen weiter", out)
        self.assertLessEqual({f"depotlive-{t}.timer" for t in TIMERS} | {"depotlive-sim.service", "depotlive.service"}, self.systemd.active)
        self.assertFalse(self.new() & (self.systemd.active | self.systemd.enabled()))
        self.assertIn(("start", "depotlive-wake.service"), self.systemd.calls)
        self.systemd.before = lambda *a: None
        self.systemd.active.discard("depotlive-sim.service")
        self.assertEqual(self.install()[0], 0)
        self.assertEqual((self.systemd.enabled(), self.old_names()), (self.new(), []))

    def test_interrupted_anywhere_the_next_run_finishes(self):
        """Killed before each command and before each removed file."""
        def attempt(stop_at):
            steps = iter(range(1, 1000))

            def tick(*a):
                if next(steps) == stop_at:
                    raise KeyboardInterrupt
            real = os.remove
            self.systemd.before = tick
            try:
                with mock.patch.object(install.os, "remove", lambda p: (tick(), real(p))):
                    self.install()
                return True
            except KeyboardInterrupt:
                return False
            finally:
                self.systemd.before = lambda *a: None
        for stop_at in range(1, 100):
            shutil.rmtree(os.environ["XDG_CONFIG_HOME"], ignore_errors=True)
            shutil.rmtree(os.environ["XDG_STATE_HOME"], ignore_errors=True)
            shutil.rmtree(self.share, ignore_errors=True)
            self.old_setup()
            finished = attempt(stop_at)
            with self.subTest(stop_at=stop_at):
                self.assertEqual(self.install()[0], 0)
                self.assertEqual((self.old_names(), self.systemd.enabled(), self.systemd.active),
                                 ([], self.new(), self.new() | {"foliowarden.service"}))
                self.install("uninstall", "--yes")
                self.assertEqual(self.names(), [])
            if finished:
                break
        self.assertTrue(finished)
        self.assertGreater(stop_at, 15)

    def test_failing_commands(self):
        for verb, old_on in (("stop", True), ("list-units", True), ("daemon-reload", True), ("enable", False), ("start", False)):
            with self.subTest(verb=verb):
                shutil.rmtree(self.units, ignore_errors=True)
                shutil.rmtree(os.environ["XDG_STATE_HOME"], ignore_errors=True)
                self.old_setup()
                self.systemd.fail = {verb}
                self.assertEqual(self.install()[0], 1)
                self.assertEqual("depotlive-sim.timer" in self.systemd.active, old_on)
                self.systemd.fail = set()
                self.assertEqual(self.install()[0], 0)
                self.assertEqual((self.old_names(), self.systemd.enabled(), self.systemd.active),
                                 ([], self.new(), self.new() | {"foliowarden.service"}))

    def test_without_a_profile_the_round_does_not_vanish(self):
        self.old_setup()
        names = self.names()
        shutil.rmtree(os.path.join(self.data, "profil"))
        code, out = self.install()
        self.assertEqual((code, self.names()), (1, names))
        self.assertIn("depotlive-sim.timer ist an", out)

    def test_port_and_data_folder_go_along(self):
        os.environ["DEPOTLIVE_PORT"] = "9000"
        self.old_setup()
        for _ in range(2):      # also when the old file is gone
            for key in ("DEPOTLIVE_PORT", "DEPOTLIVE_HOME"):
                os.environ.pop(key, None)
            self.assertEqual(self.install()[0], 0)
            with open(os.path.join(self.units, "foliowarden.service"), encoding="utf-8") as f:
                text = f.read()
            self.assertIn("--port 9000\n", text)
            self.assertIn(f"Environment=DEPOTLIVE_HOME={self.data}\n", text)

    def test_the_last_run_of_a_timer_is_kept(self):
        self.old_setup()
        folder = os.path.join(self.share, "systemd", "timers")
        os.makedirs(folder)
        old = os.path.join(folder, "stamp-depotlive-sim.timer")
        open(old, "w").close()
        os.utime(old, (1000, 1000))
        self.install()
        self.assertEqual(os.stat(os.path.join(folder, "stamp-foliowarden-sim.timer")).st_mtime, 1000)

    def test_a_planned_wake_up_alone_is_found(self):
        self.systemd.active = {WAKE}
        folder = os.path.join(self.home, "run", "systemd", "transient")
        os.makedirs(folder)
        open(os.path.join(folder, WAKE), "w").close()
        self.systemd.before = lambda verb, names: verb == "stop" and os.path.exists(os.path.join(folder, WAKE)) and os.remove(os.path.join(folder, WAKE))
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.systemd.active, set())
        self.assertIn(("start", "foliowarden-wake.service"), self.systemd.calls)


class Script(unittest.TestCase):
    """The start script with a systemctl that only writes down what it is asked."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.calls = tmp.name, os.path.join(tmp.name, "calls")
        self.units = os.path.join(tmp.name, "config", "systemd", "user")
        os.makedirs(self.units)
        os.makedirs(os.path.join(tmp.name, "bin"))
        listing = os.path.join(tmp.name, "active")
        for name, text in (("systemctl", f'echo "$*" >> "{self.calls}"\ncase "$*" in *list-units*) cat "{listing}" 2>/dev/null;; esac\n'), ("notify-send", "")):
            path = os.path.join(tmp.name, "bin", name)
            with open(path, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\n" + text)
            os.chmod(path, 0o755)
        self.listing = listing

    def run_script(self, name, *args, root=ROOT):
        env = {**os.environ, "HOME": self.dir, "XDG_CONFIG_HOME": os.path.join(self.dir, "config"),
               "PATH": os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"]}
        open(self.calls, "w").close()
        res = subprocess.run([os.path.join(root, name), *args], env=env, capture_output=True, text=True, timeout=60)
        with open(self.calls, encoding="utf-8") as f:
            return res, f.read().splitlines()

    def test_the_old_name_passes_on(self):
        link = os.path.join(self.dir, "bin", "depot")
        os.symlink(os.path.join(ROOT, "depotlive.sh"), link)
        for root, name in ((ROOT, "depotlive.sh"), (os.path.dirname(link), "depot")):
            res, calls = self.run_script(name, "status", root=root)
            self.assertIn("foliowarden.sh", res.stderr)
            self.assertEqual(calls, ["--user --no-pager status foliowarden.service"])
        self.assertTrue(os.stat(os.path.join(ROOT, "foliowarden.sh")).st_mode & stat.S_IXUSR)

    def test_an_old_set_up_keeps_its_service_until_install_ran(self):
        os.symlink("/nowhere", os.path.join(self.units, "depotlive.service"))
        res, calls = self.run_script("foliowarden.sh", "status")
        self.assertEqual(calls, ["--user --no-pager status depotlive.service"])
        self.assertIn("./foliowarden.sh install", res.stderr)

    def test_encrypt_pauses_both_names(self):
        """The command itself is replaced; the timers stop before it and start again after it, single wake-ups are planned anew."""
        root = os.path.join(self.dir, "project")
        os.makedirs(os.path.join(root, ".venv", "bin"))
        os.makedirs(os.path.join(root, "frontend", "src"))
        shutil.copy(os.path.join(ROOT, "foliowarden.sh"), root)
        shutil.copy(os.path.join(ROOT, "frontend", "src", "appname.json"), os.path.join(root, "frontend", "src"))
        python = os.path.join(root, ".venv", "bin", "python")
        with open(python, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\necho "python" >> "{self.calls}"\n')
        os.chmod(python, 0o755)
        for app in ("foliowarden", "depotlive"):
            with open(self.listing, "w", encoding="utf-8") as f:
                f.write(f"{app}-sim.timer loaded active waiting x\n{app}-wake.timer loaded active waiting x\n{app}-wake-20261228-1718.timer loaded active waiting x\n")
            _, calls = self.run_script("foliowarden.sh", "encrypt", root=root)
            self.assertIn("depotlive*.timer", calls[0])
            self.assertEqual(calls[1:], [f"--user stop {app}-sim.timer {app}-wake.timer {app}-wake-20261228-1718.timer", "python",
                                         f"--user start {app}-sim.timer {app}-wake.timer", f"--user start --no-block {app}-wake.service"])


if __name__ == "__main__":
    unittest.main()
