"""The phone's encrypted storage (node, tests/js/), and that its key is never tied to an unlocked phone."""
import os
import shutil
import subprocess
import unittest

from tests import ROOT

JAVA = os.path.join(ROOT, "android", "app", "src", "main", "java", "io", "github", "migl06", "foliowarden")


class PhoneVault(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_storage(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "phone_vault.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_import_is_all_or_nothing(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "phone_import.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])

    def test_background_runs_need_no_unlocked_phone(self):
        with open(os.path.join(JAVA, "DataKey.java"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('"AndroidKeyStore"', text)
        for call in ("setUserAuthenticationRequired", "setUnlockedDeviceRequired"):
            self.assertNotIn(call, text)

    def test_widget_snapshot_has_one_way_in_and_out(self):
        for name in os.listdir(JAVA):
            if name != "WidgetData.java":
                with open(os.path.join(JAVA, name), encoding="utf-8") as f:
                    self.assertNotIn("DepotWidget.PREFS", f.read(), name)
