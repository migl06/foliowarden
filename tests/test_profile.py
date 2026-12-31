"""Rules come only from the user's profile: without a complete one no sim job trades, and everything else keeps working."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

import database
import paths
import profile_from_history
import rulebook
import safety
import sim_agent
import sim_bot
import sim_watch
import simulation
from tests import ROOT, TEST_PROFILE, assert_private, needs_linux
from tests.support import TempDb


class ProfileCase(TempDb):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.folder = os.path.join(self._dir, "profil")
        shutil.copytree(TEST_PROFILE, self.folder)
        mock.patch.object(paths, "profile_dir", lambda: self.folder).start()
        mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}).start()
        mock.patch.object(simulation, "any_market_open", lambda *a: True).start()
        self.spawned = mock.patch.object(subprocess, "run", side_effect=AssertionError("no round may start")).start()

    def change(self, name, fn):
        path = os.path.join(self.folder, name)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        fn(data)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def assert_stopped(self, word):
        """No way into a trade is left, and the message names what is missing."""
        before = self.rows()
        self.assertEqual(simulation.tick(), [], "stops wait, the bars are replayed once the profile is back")
        for action in (simulation.start, simulation.default_rules, lambda: simulation.raise_stop("AAA", 95.0, reason="ein Grund"),
                       lambda: simulation.buy("AAA", 1000.0, stop_loss_pct=10.0, reason="ein ganzer Satz als Grund"),
                       lambda: simulation.sell("AAA", reason="ein ganzer Satz als Grund"), simulation.candidates):
            with self.assertRaises(simulation.SimError) as e:
                action()
            self.assertIn(word, str(e.exception))
        for job in (lambda: sim_agent.main(force=True), sim_watch.main, sim_bot.main):
            with mock.patch("builtins.print") as out:
                self.assertEqual(job(), 1)
            self.assertIn(word, " ".join(str(c.args[0]) for c in out.call_args_list))
        self.assertEqual(self.rows(), before, "nothing was written")


class Missing(ProfileCase):
    def test_no_profile_at_all(self):
        self.start_run()
        self.buy()
        shutil.rmtree(self.folder)
        self.assert_stopped("rules.json, universe.json, texts.json, prompt.md fehlt")

    def test_one_missing_value_is_named(self):
        self.start_run()
        self.change("rules.json", lambda d: d["run"].pop("max_position_pct"))
        self.assert_stopped("run.max_position_pct")

    def test_empty_or_senseless_values(self):
        for name, fn, word in (("universe.json", lambda d: d.update(stocks=[]), "Aktienliste ist leer"),
                               ("rules.json", lambda d: d["engine"].update(round_time="25:00"), "round_time"),
                               ("rules.json", lambda d: d["run"].update(stop_min_pct=30.0), "stop_min_pct"),
                               ("rules.json", lambda d: d["run"].update(min_order_eur="viel"), "min_order_eur"),
                               ("rules.json", lambda d: d["run"].update(max_postion_pct=1.0), "max_postion_pct"),
                               ("texts.json", lambda d: d.update(task=" "), "task")):
            shutil.rmtree(self.folder)
            shutil.copytree(TEST_PROFILE, self.folder)
            self.assertIsNone(rulebook.problem())
            self.change(name, fn)
            self.assertIn(word, rulebook.problem() or "")

    def test_the_app_still_shows_the_run_and_says_what_is_missing(self):
        self.start_run()
        self.buy()
        shutil.rmtree(self.folder)
        with mock.patch.object(simulation, "_bars_eur", side_effect=RuntimeError("offline")):
            st = simulation.status(with_tick=False)
        self.assertFalse(st["profile"]["ok"])
        self.assertIn("Kein vollständiges Handelsprofil", st["profile"]["message"])
        self.assertEqual([p["symbol"] for p in st["positions"]], ["AAA"])

    def test_health_check_reports_it_only_while_a_simulation_runs(self):
        away = self.folder + "-weg"
        os.rename(self.folder, away)
        self.assertEqual([p for p in safety.check()["problems"] if "Handelsprofil" in p], [])
        os.rename(away, self.folder)
        self.start_run()
        shutil.rmtree(self.folder)
        res = safety.check()
        self.assertTrue(any(p.startswith("Sim:") and "Handelsprofil" in p for p in res["problems"]), res["problems"])
        self.assertFalse(res["sim_ok"])

    @needs_linux("runs foliowarden.sh with bash and a stand-in for systemctl")
    def test_restart_refuses_new_code_while_a_simulation_lacks_its_profile(self):
        """The tests that need the real profile skip themselves without one, so they do not stop the restart."""
        bin_, calls = os.path.join(self._dir, "bin"), os.path.join(self._dir, "calls")
        os.makedirs(bin_)
        os.makedirs(os.path.join(self._dir, ".venv", "bin"))
        os.symlink(os.path.join(ROOT, "backend"), os.path.join(self._dir, "backend"))
        shutil.copy(os.path.join(ROOT, "foliowarden.sh"), self._dir)
        # only safety.py really runs; whatever else the script starts is written down and fails
        fake = f'#!/bin/sh\necho "$0 $*" >> "{calls}"\n'
        for path, text in ((os.path.join(bin_, "systemctl"), fake + "exit 1\n"), (os.path.join(bin_, "notify-send"), "#!/bin/sh\n"),
                           (os.path.join(self._dir, ".venv", "bin", "python"), fake + 'case "$*" in\n*compileall*) exit 0;;\n'
                            f'*safety.py*) exec "{sys.executable}" "$@";;\nesac\nexit 1\n')):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(path, 0o755)
        env = {**os.environ, "DEPOTLIVE_HOME": self._dir, "DEPOTLIVE_DB": database.DB_PATH, "PATH": bin_ + os.pathsep + os.environ["PATH"]}

        def restart():
            open(calls, "w").close()
            res = _run([os.path.join(self._dir, "foliowarden.sh"), "restart"], env)
            self.assertEqual(res.returncode, 1, res.stdout)
            with open(calls, encoding="utf-8") as f:
                return res.stdout, f.read()
        self.start_run()
        self.assertIn("import main", restart()[1], "with a profile the next check has its turn")
        shutil.rmtree(self.folder)
        said, started = restart()
        self.assertIn("profile_from_history.py", said)
        self.assertNotIn("import main", started)
        self.assertNotIn("systemctl", started)

    def test_every_module_starts_without_a_profile(self):
        code = "import sys; sys.path.insert(0, 'backend'); import main, mcp_server, sim_agent, sim_bot, sim_watch, sim_wake"
        with tempfile.TemporaryDirectory() as home:
            env = {**{k: v for k, v in os.environ.items() if k != "DEPOTLIVE_DB"}, "DEPOTLIVE_HOME": home}
            res = _run([sys.executable, "-W", "ignore", "-c", code], env)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])


class OldRuns(ProfileCase):
    def test_a_run_keeps_the_rules_it_was_started_with(self):
        self.start_run()
        before = simulation._replay(self.rows())["rules"]
        self.change("rules.json", lambda d: d["run"].update(max_position_pct=11.0, version=2))
        self.assertEqual(simulation.default_rules()["max_position_pct"], 11.0)
        self.assertEqual(simulation._replay(self.rows())["rules"], before)


_run = (lambda real: lambda cmd, env: real(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120))(subprocess.run)


class Command(ProfileCase):
    def test_existing_files_are_never_overwritten(self):
        target = os.path.join(self._dir, "neu")
        files = {"rules.json": "{}", "prompts/v1.md": "alt"}
        with mock.patch("builtins.print"):
            profile_from_history.write(files, target)
            with open(os.path.join(target, "rules.json"), "w", encoding="utf-8") as f:
                f.write("meins")
            profile_from_history.write({**files, "prompt.md": "neu"}, target)
        with open(os.path.join(target, "rules.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "meins")
        self.assertEqual(sorted(os.listdir(target)), ["prompt.md", "prompts", "rules.json"])
        assert_private(self, os.path.join(target, "prompt.md"))
        assert_private(self, target, 0o700)
