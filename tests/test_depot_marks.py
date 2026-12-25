"""The "Simulation"/"real" signs of the depots and the comparison of the depots (node)."""
import os
import shutil
import subprocess
import unittest

from tests import ROOT, support

import depot_marks
import main
import phone_state

# everything an AI reads: the simulation's agent and its tools, the dashboard AI, questions and MCP
AI_FILES = ("sim_agent.py", "simulation.py", "sim_account.py", "sim_bot.py", "mcp_server.py", "mcp_data.py", "mcp_share.py",
            "mcp_access.py", "kichat_mcp.py", "ki_chat.py", "ki_dashboard.py", "advisor.py")


class Marks(support.TempDb):
    def test_only_the_users_choice_is_stored(self):
        self.assertEqual(depot_marks.view()["marks"], {})
        saved = main.depot_marks_set({"marks": {"live": "sim", "ki": "nonsense", "other": "real"}})
        self.assertEqual(saved["marks"], {"live": "sim"})
        self.assertEqual(main.depot_marks_get(), saved)

    def test_phone_and_pc_keep_the_newer_choice(self):
        depot_marks.save({"ki": "real"})
        depot_marks.merge({"updated_at": "2000-01-01T00:00:00.000Z", "marks": {"ki": "sim"}})
        self.assertEqual(depot_marks.view()["marks"], {"ki": "real"})
        before = phone_state.stamp()[0]
        depot_marks.merge({"updated_at": "2999-01-01T00:00:00.000Z", "marks": {"ki": "sim"}})
        self.assertEqual(depot_marks.view()["marks"], {"ki": "sim"})
        self.assertNotEqual(phone_state.stamp()[0], before)

    def test_no_ai_gets_the_signs(self):
        for name in AI_FILES:
            with open(os.path.join(ROOT, "backend", name), encoding="utf-8") as f:
                text = f.read()
            for word in ("depot_marks", "depot-marks", "depot_kind"):
                self.assertNotIn(word, text, name)


class Comparison(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_common_period(self):
        res = subprocess.run(["node", "--test", "tests/js/depot_compare.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
