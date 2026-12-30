"""The optional password on the phone: its JavaScript side (node, tests/js/), and that no way out of the app was forgotten.
The rules themselves are tested in android/app/src/test/.../AppLockTest.java."""
import json
import os
import re
import shutil
import subprocess
import unittest
from unittest import mock

import applock
from tests import ROOT

JAVA = os.path.join(ROOT, "android", "app", "src", "main", "java", "io", "github", "migl06", "foliowarden")
TEXTS = ("ca. 12 Stück (≈ 1.234,50 €), Anteil 12,5 %", "am 05.11. um 08:30, zuletzt 5.11.2026", "am 05.11.2026 und 2026-11-05", "Wert 12.30 5 %",
         "now €1,234.56 or -500 USD, up 3.4%", "cash 10.05.", "on 05/11", "vaut 1 234,56 € (+2,1 %)", "12\u202f345 €", "1'234.50 CHF", "ohne Zahl", "", "7")


def read(name):
    with open(os.path.join(JAVA, name), encoding="utf-8") as f:
        return f.read()


class PhoneLock(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_javascript(self):
        cases = []
        for lang in ("de", "en", "es", "fr"):
            with mock.patch.object(applock.i18n, "current", lambda lang=lang: lang):
                cases += [[lang, text, applock.hide_amounts(text)] for text in TEXTS]
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "phone_lock.test.mjs")], cwd=ROOT, capture_output=True, text=True,
                             timeout=120, env={**os.environ, "PHONE_LOCK_CASES": json.dumps(cases)})
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])

    def test_same_choices_and_waits_as_on_the_pc(self):
        java = read("AppLock.java")
        numbers = {k: int(v.replace("_", "")) for k, v in re.findall(r"\b([A-Z_]+) = ([\d_]+)\b", java)}
        self.assertEqual(re.search(r"MINUTES = \{([^}]*)\}", java)[1], ", ".join(map(str, applock.MINUTES)))
        self.assertEqual((numbers["DEFAULT_MINUTES"], numbers["MIN_LENGTH"], numbers["MAX_LENGTH"], numbers["FREE_TRIES"]),
                         (applock.DEFAULT_MINUTES, applock.MIN_LENGTH, applock.MAX_LENGTH, applock.FREE_TRIES))
        self.assertEqual((numbers["FIRST_WAIT_MS"], numbers["MAX_WAIT_MS"], numbers["FETCH_MS"]),
                         (applock.FIRST_WAIT_S * 1000, applock.MAX_WAIT_S * 1000, applock.FETCH_S * 1000))

    def test_nothing_shows_outside_the_app(self):
        for name in ("MainActivity.java", "BrokerActivity.java", "WidgetSettings.java"):
            self.assertIn("keepSecret(this)", read(name))
        widget = read("DepotWidget.java")
        build = widget[widget.index("static RemoteViews build("):]
        self.assertLess(build.index("AppLock.of(ctx).on()"), build.index("WidgetData.read"))
        self.assertNotIn("WidgetData.", read("WidgetDraw.java"))

    def test_every_widget_is_known_to_the_refresh_and_the_lock(self):
        with open(os.path.join(ROOT, "android", "app", "src", "main", "AndroidManifest.xml"), encoding="utf-8") as f:
            listed = re.findall(r'<receiver android:name="\.(\w+)"', f.read())
        kinds = re.search(r"enum Kind \{(.*?);", read("WidgetDraw.java"), re.S)[1]
        self.assertEqual(sorted(re.findall(r"(\w+)\.class", kinds)), sorted(listed))
        self.assertLessEqual({"DepotWidget", "DepotWidgetSmall", "DepotWidgetBar", "DepotWidgetMini", "DepotWidgetColumn"}, set(listed))      # renamed, they vanish from the home screens

    def test_other_apps_cannot_reach_the_newer_widgets(self):
        with open(os.path.join(ROOT, "android", "app", "src", "main", "AndroidManifest.xml"), encoding="utf-8") as f:
            opened = re.findall(r'<receiver android:name="\.(\w+)" android:exported="true"', f.read())
        self.assertLessEqual(set(opened), {"DepotWidget", "DepotWidgetSmall"})      # Android itself reaches a closed one too

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_what_the_app_sends_to_the_widgets(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "widget.test.mjs")], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])

    def test_the_window_stays_dark_behind_the_bars(self):
        # Capacitor paints it in the colour of the theme after onCreate; the icons of the bars are always light
        with open(os.path.join(ROOT, "android", "app", "src", "main", "res", "values", "styles.xml"), encoding="utf-8") as f:
            theme = re.search(r'<style name="AppTheme.NoActionBar" .*?</style>', f.read(), re.S)[0]
        self.assertEqual(re.findall(r'"android:windowBackground">([^<]*)<', theme), re.findall(r'BACKGROUND = "([^"]*)"', read("MainActivity.java")))

    def test_background_work_never_waits_for_the_lock(self):
        self.assertNotIn(".locked()", read("BackgroundJob.java"))
        self.assertNotIn(".locked()", read("IrohSync.kt"))
        with open(os.path.join(ROOT, "frontend", "src", "local", "lock.js"), encoding="utf-8") as f:
            self.assertNotIn("./db", f.read())      # what is stored there is synced and in backups


if __name__ == "__main__":
    unittest.main()
