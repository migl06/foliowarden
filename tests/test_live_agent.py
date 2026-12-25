"""The real-money depot has its OWN AI run: same rules and instructions, own decisions and money. The simulation's run stays exactly as it was."""
import json
import os
import tempfile
import types
from datetime import datetime
from unittest import mock

import database
import paths
import sim_agent
import sim_watch
import simulation
from tests.test_broker import LiveTest

OUT = json.dumps({"result": "fertig", "num_turns": 3, "duration_ms": 1000, "modelUsage": {"claude-opus-5-5": {"outputTokens": 10}}})


class Instructions(LiveTest):
    def test_the_simulation_gets_exactly_the_prompt_file(self):
        with open(os.path.join(paths.profile_dir(), "prompt.md"), encoding="utf-8") as f:
            self.assertEqual(sim_agent.system_prompt("ki"), f.read())

    def test_the_live_run_gets_the_same_text_with_one_true_preamble(self):
        base = sim_agent.system_prompt("ki")
        live = sim_agent.system_prompt("live")
        self.assertTrue(live.endswith(base), "everything the simulation's agent reads is in there, unchanged")
        pre = live[: -len(base)]
        self.assertIn("echtem Geld", pre)
        self.assertIn("Echtgeld", pre)
        self.assertNotIn("Das Depot ist Spielgeld", pre)

    def test_state_keys_and_logs_are_separate(self):
        self.assertEqual(sim_agent._key("sim_agent_last", "ki"), "sim_agent_last")
        self.assertEqual(sim_agent._key("sim_agent_last", "live"), "sim_agent_last_live")
        self.assertNotEqual(sim_agent.log_dir("live"), sim_agent.log_dir("ki"))


class Rounds(LiveTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(simulation._BOOK.set, "ki")
        self.addCleanup(setattr, sim_agent, "BOOK", "ki")
        self.tmp = tempfile.mkdtemp(prefix="depotlive-logs-")
        mock.patch.object(sim_agent, "LOG_DIR", os.path.join(self.tmp, "sim_agent")).start()
        mock.patch.object(simulation, "market_open", lambda *a, **k: True).start()
        mock.patch.object(simulation, "any_market_open", lambda *a, **k: True).start()
        mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}).start()
        self.run_cmd = mock.patch.object(sim_agent.subprocess, "run", return_value=types.SimpleNamespace(stdout=OUT, stderr="", returncode=0)).start()
        import sim_bot
        self.bot = mock.patch.object(sim_bot, "run_round", return_value=[]).start()

    def cmd(self):
        return self.run_cmd.call_args.args[0]

    def test_live_round_runs_on_the_live_book_with_its_own_state(self):
        self.go()
        self.start_live_run()
        self.assertEqual(sim_agent.main(force=True, book="live"), 0)
        cmd = self.cmd()
        self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], sim_agent.system_prompt("live"))
        cfg = json.load(open(cmd[cmd.index("--mcp-config") + 1]))
        self.assertEqual(cfg["mcpServers"]["depotlive"]["env"], {"DEPOTLIVE_SIM_BOOK": "live"})
        self.assertTrue(json.loads(database.get_setting("sim_agent_last_live"))["ok"])
        self.assertIsNone(database.get_setting("sim_agent_last"), "the simulation's last-round record is not touched")
        self.assertEqual(database.get_setting("sim_agent_regular_date_live"), simulation._today().isoformat())
        self.assertTrue(any(n.endswith(".log") for n in os.listdir(sim_agent.log_dir("live"))))
        self.assertFalse(os.path.exists(sim_agent.log_dir("ki")), "no log lands in the simulation's folder")
        self.bot.assert_not_called()   # the control group belongs to the simulation's round only

    def test_the_simulations_round_is_unchanged(self):
        self.start_run()
        self.assertEqual(sim_agent.main(force=True), 0)
        cmd = self.cmd()
        with open(os.path.join(paths.profile_dir(), "prompt.md"), encoding="utf-8") as f:
            self.assertEqual(cmd[cmd.index("--append-system-prompt") + 1], f.read())
        cfg = json.load(open(cmd[cmd.index("--mcp-config") + 1]))
        self.assertNotIn("env", cfg["mcpServers"]["depotlive"], "the simulation's agent gets no extra setting")
        self.assertTrue(json.loads(database.get_setting("sim_agent_last"))["ok"])
        self.assertIsNone(database.get_setting("sim_agent_last_live"))
        self.bot.assert_called_once()

    def test_the_agent_does_not_get_the_users_private_notes(self):
        self.start_run()
        sim_agent.main(force=True)
        env = self.run_cmd.call_args.kwargs["env"]
        self.assertEqual((env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"]), ("1", "1"))
        cmd = self.cmd()
        self.assertTrue(any("memory" in r for r in json.loads(cmd[cmd.index("--settings") + 1])["permissions"]["deny"]))

    def test_the_daily_round_is_kept_for_later_while_another_one_runs(self):
        self.start_run()
        with sim_agent.round_lock("ki"), mock.patch.object(sim_agent, "LOCK_WAIT_S", 0):
            sim_agent.main(force=True)
        self.run_cmd.assert_not_called()
        self.assertTrue(database.get_setting("sim_agent_retry"))

    def test_a_dead_round_does_not_count_as_running(self):
        database.set_setting("sim_agent_last", json.dumps({"running": True}))
        with sim_agent.round_lock("ki"):
            self.assertTrue(simulation._agent_info()["running"])
        self.assertFalse(simulation._agent_info()["running"])

    def test_round_history_of_a_book_reads_only_its_own_logs(self):
        os.makedirs(sim_agent.log_dir("ki"))
        with open(os.path.join(sim_agent.log_dir("ki"), "2026-12-03_1720.log"), "w", encoding="utf-8") as f:
            f.write("# Sim-Runde 03.12.2026 17:20  (exit 0)  Modell: claude-opus-5-5  Prompt v4  {}\n\nBericht der Simulation\n")
        self.assertEqual(len(sim_agent.read_logs("ki")), 1)
        self.assertEqual(sim_agent.read_logs("live"), [])


class Scheduling(LiveTest):
    NOW = datetime(2026, 12, 3, 17, 30, tzinfo=simulation.BERLIN)       # a Thursday
    TODAY = "2026-12-03"

    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.spawned = []
        mock.patch.object(sim_watch, "_spawn_live", lambda *a: self.spawned.append(a)).start()
        mock.patch.object(simulation, "any_market_open", lambda *a, **k: True).start()
        mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}).start()

    def test_nothing_without_a_live_run(self):
        self.go()
        sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [])

    def test_nothing_without_the_connection(self):
        sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [])

    def test_daily_round_starts_once_from_the_profiles_time_on(self):
        self.go()
        self.start_live_run()
        sim_watch._live_agent(self.TODAY, self.NOW)
        sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [()])

    def test_not_before_the_profiles_time_and_not_on_weekends(self):
        self.go()
        self.start_live_run()
        sim_watch._live_agent(self.TODAY, datetime(2026, 12, 3, 17, 0, tzinfo=simulation.BERLIN))
        sim_watch._live_agent("2026-12-05", datetime(2026, 12, 5, 18, 0, tzinfo=simulation.BERLIN))
        self.assertEqual(self.spawned, [])

    def test_extra_round_for_a_position_in_the_target_zone(self):
        self.go()
        self.start_live_run()
        with mock.patch.object(sim_watch, "_zone_check", lambda book, today: "Zielzone erreicht: AAA +7,2 %" if book == "live" else None):
            sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [("--trigger", "Zielzone erreicht: AAA +7,2 %")])

    def test_round_cut_off_by_the_usage_limit_is_repeated(self):
        self.go()
        self.start_live_run()
        database.set_setting("sim_agent_retry_live", json.dumps({"not_before": "2026-12-03T17:25:00+01:00", "trigger": None, "date": self.TODAY}))
        sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [("--retry",)])
        self.assertEqual(database.get_setting("sim_agent_retry_live"), "")

    def test_a_running_round_is_not_started_twice(self):
        self.go()
        self.start_live_run()
        database.set_setting("sim_agent_last_live", json.dumps({"running": True}))
        with mock.patch.object(sim_agent, "LOG_DIR", os.path.join(self._dir, "sim_agent")), sim_agent.round_lock("live"):
            sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(self.spawned, [])

    def test_the_simulations_own_state_is_never_touched(self):
        self.go()
        self.start_live_run()
        database.set_setting("sim_agent_retry", "unberührt")
        sim_watch._live_agent(self.TODAY, self.NOW)
        self.assertEqual(database.get_setting("sim_agent_retry"), "unberührt")
