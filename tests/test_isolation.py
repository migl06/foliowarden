"""The round must not read Claude's notes about this project, wherever the project lies."""
import unittest

import sim_agent
from tests import needs_linux, ROOT


class IsolationTests(unittest.TestCase):
    @needs_linux("the expected name is of a Unix path")
    def test_project_name_is_built_like_claude_code_does(self):
        self.assertEqual(sim_agent.claude_project_name("/home/alice/my projects/depot_live.v2"), "-home-alice-my-projects-depot-live-v2")

    def test_the_deny_rule_names_this_checkout(self):
        self.assertEqual(sim_agent.ISOLATION_SETTINGS["permissions"]["deny"][0],
                         f"Read(~/.claude/projects/{sim_agent.claude_project_name(ROOT)}/memory/**)")
