"""VERSION is the one place for the version number; everything else follows it."""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


class Version(unittest.TestCase):
    version = read("VERSION").strip()

    def test_format(self):
        self.assertRegex(self.version, r"^\d+\.\d+\.\d+$")

    def test_registry_entry(self):
        self.assertEqual(json.loads(read("server.json"))["version"], self.version)

    def test_newest_release_in_the_changelog(self):
        released = [h for h in re.findall(r"^## (.+)$", read("CHANGELOG.md"), re.M) if h != "Unreleased"]
        self.assertEqual(released[0].split()[0], self.version)

    def test_android(self):
        gradle = read("android/app/build.gradle")
        self.assertIn('versionName rootProject.file("../VERSION").text.trim()', gradle)
        # 6 came with 0.1.0; Android refuses to install a lower code over a higher one
        self.assertGreaterEqual(int(re.search(r"^\s*versionCode (\d+)", gradle, re.M)[1]), 6)


if __name__ == "__main__":
    unittest.main()
