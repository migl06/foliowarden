"""Stored market data at once, newer data by itself: the page's cache and the phone's own answers, checked with node."""
import os
import shutil
import subprocess
import unittest

from tests import ROOT


class Refreshing(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and os.path.isdir(os.path.join(ROOT, "frontend", "node_modules", "react")),
                         "node or the frontend packages not installed")
    def test_page_and_phone(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "refreshing.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-3000:])


if __name__ == "__main__":
    unittest.main()
