"""The overview of licences (tools/licenses.py, frontend/src/licenses.json) names every package the app runs on.

Reads only files of the repository. The Android modules as Gradle resolves them are checked by LicensesTest.java.
"""
import json
import os
import re
import sys
import unittest
from unittest import mock

from . import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
import licenses  # noqa: E402

DATA = json.loads(licenses.read(licenses.OUTPUT))
HINT = "run python3 tools/licenses.py"


def listed(group):
    return {(p["name"], p["version"]) for p in DATA["parts"] if p["group"] == group}


class Complete(unittest.TestCase):
    def test_npm_packages(self):
        wanted = set(licenses.npm_runtime())
        self.assertTrue({"react", "pdfjs-dist", "lucide-react", "@capacitor/android"} <= {n for n, _ in wanted})
        self.assertEqual(wanted - listed("web"), set(), HINT)

    def test_python_packages(self):
        wanted = set(licenses.requirements().items())
        self.assertIn("iroh", {n for n, _ in wanted})
        self.assertEqual(wanted - listed("python"), set(), HINT)

    def test_declared_android_libraries(self):
        gradle = licenses.read(os.path.join(ROOT, "android", "app", "build.gradle"))
        variables = dict(re.findall(r"(\w+Version) = '([^']+)'", licenses.read(os.path.join(ROOT, "android", "variables.gradle"))))
        wanted = {(name, variables.get(version.lstrip("$"), version))
                  for name, version in re.findall(r'^\s*implementation "([^:"]+:[^:"]+):([^"]+)"', gradle, re.M)}
        self.assertGreaterEqual(len(wanted), 5)
        self.assertEqual(wanted - listed("android"), set(), HINT)

    def test_every_part_has_its_texts(self):
        for p in DATA["parts"]:
            with self.subTest(p["name"]):
                self.assertTrue(p["license"])
                self.assertEqual([k for k in p["texts"] if not DATA["texts"].get(k)], [])
                self.assertTrue(p["texts"])
        self.assertIn("Wikiquote", "".join(DATA["texts"][k] for p in DATA["parts"] if p["group"] == "content" for k in p["texts"]))


class Generator(unittest.TestCase):
    PACKAGES = {"node_modules/a": {"dependencies": {"b": "1"}, "optionalDependencies": {"native": "1"}},
                "node_modules/b": {}, "node_modules/a/node_modules/b": {"dependencies": {"a": "1"}}}

    def test_walk_takes_the_nearest_copy_and_ends_on_cycles(self):
        self.assertEqual(licenses.npm_walk(self.PACKAGES, ["a"]), {"node_modules/a", "node_modules/a/node_modules/b"})
        self.assertEqual(licenses.npm_walk({}, []), set())

    def test_what_it_cannot_say_stops_it(self):
        with self.assertRaises(licenses.Missing):
            licenses.npm_walk(self.PACKAGES, ["gone"])
        with self.assertRaises(licenses.Missing):
            licenses.part("web", "a", "1", None, [])
        for broken in ("a>=1\n", "a\n", "./gone\n"):
            with mock.patch.object(licenses, "read", return_value=broken), self.assertRaises(licenses.Missing):
                licenses.requirements()

    def test_a_package_of_this_repository_says_its_version_itself(self):
        self.assertIn("+", licenses.requirements()["bleach"])
        with self.assertRaises(licenses.Missing):
            licenses.own_package("./third_party/gone")
        for broken in ("", "[project]\nname = 'a'\n", "[project"):
            with mock.patch.object(licenses, "read", return_value=broken), self.assertRaises(licenses.Missing):
                licenses.own_package("./a")

    def test_a_package_of_another_system_needs_a_look_when_it_changes(self):
        with mock.patch.object(licenses, "requirements", return_value={"pywin32-ctypes": "0.0.1"}), \
                mock.patch.object(licenses, "installed", return_value={}), self.assertRaises(licenses.Missing):
            list(licenses.python_parts())

    def test_equal_texts_are_stored_once_and_odd_ones_survive(self):
        odd = 'quote " and \\ and \u2028\n' * 5000
        out = json.loads(licenses.render([licenses.part("web", n, "1", "X", [odd + "\r\n"]) for n in "ab"]))
        self.assertEqual(len(out["texts"]), 1)
        self.assertEqual(out["texts"][out["parts"][1]["texts"][0]], odd.strip("\n"))

    def test_only_addresses_are_marked_as_published(self):
        self.assertTrue(licenses.text_key("Copyright (c) A <a@b-c.org>").endswith("-privacy-ok"))  # privacy-ok
        self.assertNotIn("privacy", licenses.text_key(""))
        with self.assertRaises(licenses.Missing):
            licenses.text_key("built in /home/somebody/x")  # privacy-ok


if __name__ == "__main__":
    unittest.main()
