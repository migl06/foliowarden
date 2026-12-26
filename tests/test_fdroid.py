"""What F-Droid needs: a build without Google's parts."""
import os
import re
import unittest

from tests import ROOT

STORE = os.path.join(ROOT, "fastlane", "metadata", "android")
LOCALES = ("en-US", "de-DE")


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


class Build(unittest.TestCase):
    def test_no_google_services(self):
        for path in (("android", "build.gradle"), ("android", "app", "build.gradle")):
            text = read(*path)
            for part in ("google-services", "com.google.gms", "firebase", "play-services"):
                self.assertNotIn(part, text, path)

    def test_no_blob_for_google_and_no_desktop_libraries_in_the_apk(self):
        text = read("android", "app", "build.gradle")
        self.assertIn("includeInApk = false", text)
        for folder in ("darwin-*/**", "linux-*/**", "win32-*/**"):
            self.assertIn(folder, text)


if __name__ == "__main__":
    unittest.main()
