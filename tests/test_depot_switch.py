"""Switching the depot (frontend/src/cache.js and places.js), checked with node."""
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DepotSwitch(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and os.path.isdir(os.path.join(ROOT, "frontend", "node_modules", "react")),
                         "node or the frontend packages not installed")
    def test_cached_parts_at_once_missing_ones_together_and_places_kept(self):
        res = subprocess.run(["node", os.path.join("tests", "js", "depot_switch_cases.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
