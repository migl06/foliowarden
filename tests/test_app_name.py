"""The visible name is in one place (frontend/src/appname.json), and tools/rename_app.py changes it everywhere."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

from . import ROOT
from .support import TempDb
import appinfo

sys.path.insert(0, os.path.join(ROOT, "tools"))
import rename_app  # noqa: E402
from tests import needs_linux

CODE = ("backend", "frontend/src", "android/app/src/main/java", "android/app/src/main/res/layout", "android/app/src/main/AndroidManifest.xml")
# the former name as a technical identifier; anywhere else it would be a text that the rename missed
OLD = "DepotLive"
TECHNICAL = {"backend/plugin_run.py", "backend/device_sync.py", "backend/main.py", "backend/mcp_server.py", "backend/sim_agent.py",
             "backend/smoke.py", "frontend/src/local/backup.js"}


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


def code_with(word):
    found = set()
    for top in CODE:
        path = os.path.join(ROOT, top)
        for folder, _, names in [("", [], [path])] if os.path.isfile(path) else os.walk(path):
            for name in names:
                file = os.path.join(folder, name)
                if name.endswith((".py", ".js", ".jsx", ".json", ".java", ".kt", ".xml")) and name != "appname.json":
                    with open(file, encoding="utf-8") as f:
                        if re.search(rf"\b{re.escape(word)}\b", f.read()):
                            found.add(os.path.relpath(file, ROOT).replace(os.sep, "/"))
    return found


class OnePlace(unittest.TestCase):
    @needs_linux("needs bash")
    def test_server_and_start_script_read_the_file(self):
        self.assertEqual(appinfo.NAME, json.loads(read("frontend", "src", "appname.json"))["name"])
        line = next(l for l in read("foliowarden.sh").splitlines() if l.startswith("APP="))
        res = subprocess.run(["bash", "-c", f'ROOT="$1"; {line}; printf %s "$APP"', "-", ROOT], capture_output=True, text=True)
        self.assertEqual(res.stdout, appinfo.NAME)

    def test_code_does_not_spell_it_out(self):
        self.assertEqual(code_with(appinfo.NAME) - ({"backend/mcp_server.py"} if appinfo.NAME == OLD else set()), set())
        self.assertLessEqual(code_with(OLD), TECHNICAL)

    def test_files_that_cannot_read_it_agree(self):
        app_name = ET.parse(os.path.join(ROOT, "android/app/src/main/res/values/strings.xml")).find("string[@name='app_name']").text
        self.assertEqual(app_name, appinfo.NAME)
        self.assertEqual(json.loads(read("capacitor.config.json"))["appName"], appinfo.NAME)
        self.assertEqual(json.loads(read("frontend", "public", "manifest.json"))["short_name"], appinfo.NAME)
        self.assertIn(f"<title>{appinfo.NAME}</title>", read("frontend", "index.html"))
        self.assertTrue(read("README.md").startswith(f"# {appinfo.NAME}\n"))


class AppId(unittest.TestCase):
    ID = "io.github.migl06.foliowarden"     # fixed with the first release: another one is another app to Android

    def test_every_place_has_the_same(self):
        gradle = read("android", "app", "build.gradle")
        self.assertIn(f'namespace = "{self.ID}"', gradle)
        self.assertIn(f'applicationId "{self.ID}"', gradle)
        self.assertEqual(json.loads(read("capacitor.config.json"))["appId"], self.ID)
        strings = ET.parse(os.path.join(ROOT, "android/app/src/main/res/values/strings.xml"))
        for name in ("package_name", "custom_url_scheme"):
            self.assertEqual(strings.find(f"string[@name='{name}']").text, self.ID)

    def test_sources_lie_in_its_package(self):
        for top in ("main", "test"):
            base = os.path.join(ROOT, "android", "app", "src", top, "java")
            own = os.path.join(base, *self.ID.split("."))
            names = os.listdir(own)
            self.assertTrue(names)
            for name in names:
                self.assertRegex(read(own, name), rf"(?m)^package {re.escape(self.ID)};?$", name)


class Rename(TempDb):
    def copy(self):
        for file in [*rename_app.files(ROOT), "VEROEFFENTLICHUNG.md", "backend/mcp_server.py", "android/app/build.gradle"]:
            if not os.path.exists(os.path.join(ROOT, file)):
                continue
            os.makedirs(os.path.dirname(os.path.join(self._dir, file)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, file), os.path.join(self._dir, file))

    def run_tool(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rename_app.main([*argv, "--root", self._dir])
        return out.getvalue()

    def content(self):
        out = {}
        for folder, _, names in os.walk(self._dir):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    out[os.path.relpath(os.path.join(folder, name), self._dir).replace(os.sep, "/")] = f.read()
        return out

    def test_preview_changes_nothing(self):
        self.copy()
        before = self.content()
        self.assertIn("Preview only", self.run_tool("Testname"))
        self.assertEqual(self.content(), before)

    def test_apply_renames_and_keeps_technical_identifiers(self):
        self.copy()
        before = self.content()
        self.run_tool("Test Name", "--apply")
        after = self.content()
        self.assertEqual(json.loads(after["frontend/src/appname.json"]), {"name": "Test Name", "slug": "test-name"})
        left = [f for f in rename_app.files(self._dir) if re.search(rf"\b{appinfo.NAME}\b".encode(), after.get(f, b""))]
        self.assertEqual(left, [])
        for kept in ("VEROEFFENTLICHUNG.md", "backend/mcp_server.py", "android/app/build.gradle"):
            if kept in before:
                self.assertEqual(after[kept], before[kept], kept)
        for file, word in (("capacitor.config.json", b"io.github.migl06.foliowarden"), ("foliowarden.sh", b"foliowarden.service"), ("docs/simulation.md", b"foliowarden-sim.timer"), ("README.md", b"foliowarden.sh"),
                           ("android/app/src/main/res/values/strings.xml", b"io.github.migl06.foliowarden")):
            self.assertEqual(after[file].count(word), before[file].count(word), file)

    def test_names_that_would_break_something_are_refused(self):
        self.copy()
        for argv in (["a<b"], ["x"], ["Ok Name", "--slug", "depotlive2"], ["DepotLive"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.run_tool(*argv)


if __name__ == "__main__":
    unittest.main()
