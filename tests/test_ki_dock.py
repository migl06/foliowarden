import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class KiDock(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_only_a_click_or_a_key_opens_and_closes(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "ki_dock.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout[-3000:])


if __name__ == "__main__":
    unittest.main()
