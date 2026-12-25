"""Guards the REAL sim history (depot.db in the data folder, read-only): the current code must still evaluate every ledger entry the
way it did when the reference (sim_golden.json) was last accepted. Skipped on a machine without that data."""
import os
import unittest

import paths
import safety
from tests import REAL_DB, real_profile

GOLDEN = paths.golden_path(REAL_DB)


@unittest.skipUnless(os.path.exists(REAL_DB) and os.path.exists(GOLDEN), "no real sim data / reference on this machine")
class RealHistoryTests(unittest.TestCase):
    def test_old_sim_results_are_unchanged_by_the_current_code(self):
        problems = safety.check_golden(db_path=REAL_DB, golden_file=GOLDEN)
        self.assertEqual(problems, [], "\n".join(problems))


SURFACE = paths.surface_path(REAL_DB)


@unittest.skipUnless(os.path.exists(SURFACE), "no reference for the AI agent's information on this machine")
class AiInformationTests(unittest.TestCase):
    @real_profile
    def test_what_the_ai_agent_sees_is_unchanged(self):
        """Instructions, tool descriptions, hard rules and stock list are the evaluation basis of the simulation. A change must be
        accepted on purpose (python backend/safety.py surface-update), never happen as a side effect."""
        problems = safety.check_surface(reference_file=SURFACE)
        self.assertEqual(problems, [], "\n".join(problems))
