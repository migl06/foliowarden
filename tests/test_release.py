"""The release workflow refuses a version that is not ready; the Android build signs only with a key from outside."""
import os
import subprocess
import sys
import unittest

from tools.release_notes import notes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = "# Changelog\n\n## Unreleased\n\n## 1.2.0 (invented)\n\n- New ([how](docs/a.md), [web](https://example.org))\n\n## 1.1.0\n\n- Old\n"


class Notes(unittest.TestCase):
    def test_only_the_section_of_the_version(self):
        self.assertEqual(notes("1.2.0", "1.2.0", LOG), "- New ([how](docs/a.md), [web](https://example.org))\n")

    def test_links_to_files_become_full_addresses(self):
        self.assertEqual(notes("1.2.0", "1.2.0", LOG, "https://example.org/blob/abc/"),
                         "- New ([how](https://example.org/blob/abc/docs/a.md), [web](https://example.org))\n")

    def test_refused(self):
        for version, current, log, reason in (
                ("v1.2.0", "v1.2.0", LOG, "look like"),
                ("1.2.0\n", "1.2.0", LOG, "look like"),
                ("1.2.0", "1.3.0", LOG, "VERSION says"),
                ("1.0.0", "1.0.0", LOG, "no section"),
                ("1.2.0", "1.2.0", LOG.replace("## Unreleased\n", "## Unreleased\n\n- Forgotten\n"), "Unreleased")):
            with self.subTest(reason=reason, version=version), self.assertRaisesRegex(ValueError, reason):
                notes(version, current, log)

    def test_command_fails_for_another_version(self):
        res = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release_notes.py"), "0.0.0"],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)
        self.assertIn("Cannot release", res.stderr)


class Signing(unittest.TestCase):
    def test_key_only_from_the_environment(self):
        with open(os.path.join(ROOT, "android", "app", "build.gradle"), encoding="utf-8") as f:
            gradle = f.read()
        for name in ("FILE", "PASSWORD"):
            self.assertIn(f'System.getenv("ANDROID_KEYSTORE_{name}")', gradle)
        for name in ("ALIAS", "PASSWORD"):
            self.assertIn(f'System.getenv("ANDROID_KEY_{name}")', gradle)
        # without the variables a local build needs no key
        self.assertIn("if (releaseKeystore) signingConfig signingConfigs.release", gradle)

    def test_no_key_file_in_the_repository(self):
        res = subprocess.run(["git", "-C", ROOT, "ls-files", "*.jks", "*.keystore", "*.p12", "*.pfx"],
                             capture_output=True, text=True)
        self.assertEqual(res.stdout, "")


if __name__ == "__main__":
    unittest.main()
