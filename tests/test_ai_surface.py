"""Whatever is added around the simulation (backups, the real-money depot, UI), the AI agent keeps getting the same information."""
from unittest import mock

import rulebook
import safety
import simulation
from tests.support import TempDb


class AiSurface(TempDb):
    def test_reference_matches_until_something_the_agent_sees_changes(self):
        safety.surface_update()
        self.assertEqual(safety.check_surface(), [])
        with mock.patch.object(safety, "_prompt_text", lambda: "ein anderer Prompt"):
            problems = safety.check_surface()
        self.assertTrue(problems and "prompt" in problems[0], problems)

    def test_changed_hard_rule_is_reported(self):
        safety.surface_update()
        with mock.patch.dict(rulebook.current().run, {"max_position_pct": 50.0}):
            self.assertIn("rules", safety.check_surface()[0])

    def test_a_change_blocks_the_automatic_sim_jobs(self):
        safety.surface_update()
        self.assertTrue(safety.check()["sim_ok"])
        with mock.patch.object(safety, "_prompt_text", lambda: "x"):
            self.assertFalse(safety.check()["sim_ok"])

    def test_new_sim_run_adds_no_field_to_the_rules_the_agent_sees(self):
        with mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}):
            simulation.start()
        rules = simulation._replay(self.rows())["rules"]
        self.assertEqual(set(rules), set(simulation.default_rules()), "no mode flag or other new field in the simulation's rules")
        self.assertEqual(simulation.rules_text(rules), simulation.rules_text(simulation.default_rules()))

    def test_simulation_orders_do_not_touch_what_the_agent_reads_back(self):
        self.start_run()
        res = None
        self.buy()
        with mock.patch.object(simulation, "tick", lambda: []):
            res = simulation._transact(lambda rows: ([], {"ok": True, "message": "Plan."}))
        self.assertEqual(res, {"ok": True, "message": "Plan."}, "result texts of the simulation stay as they are")
