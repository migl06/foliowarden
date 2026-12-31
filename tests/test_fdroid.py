"""What F-Droid needs: a build without Google's parts and a store listing that fits its limits."""
import os
import re
import unittest

from tests import ROOT

STORE = os.path.join(ROOT, "fastlane", "metadata", "android")
LOCALES = ("en-US",)          # with pictures and changes
TRANSLATED = ("de-DE",)       # texts only; clients take the rest from en-US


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

    def test_the_release_has_no_library_for_the_emulator(self):
        text = read("android", "app", "build.gradle")
        filters = re.findall(r"^( *)(debug|release) \{\n\1    ndk \{ abiFilters (.+?) \}", text, re.M)
        self.assertEqual({"debug": '"arm64-v8a", "x86_64"', "release": '"arm64-v8a"'}, {kind: abis for _, kind, abis in filters})
        self.assertEqual(2, text.count("abiFilters "))   # one in defaultConfig would add to both


class Listing(unittest.TestCase):
    def test_texts_fit_the_limits(self):
        code = re.search(r"versionCode (\d+)", read("android", "app", "build.gradle")).group(1)
        texts = {"title.txt": 50, "short_description.txt": 80, "full_description.txt": 4000}
        changes = {os.path.join("changelogs", f"{code}.txt"): 500}
        self.assertEqual(set(os.listdir(STORE)), {*LOCALES, *TRANSLATED})
        for locale in LOCALES + TRANSLATED:
            for name, limit in (texts | changes if locale in LOCALES else texts).items():
                text = read(STORE, locale, name).strip()
                self.assertTrue(0 < len(text) <= limit, (locale, name, len(text)))

    def test_icon_and_screenshots(self):
        for locale in LOCALES:
            images = os.path.join(STORE, locale, "images")
            with open(os.path.join(images, "icon.png"), "rb") as f:
                head = f.read(24)
            self.assertEqual((head[:4], head[16:24]), (b"\x89PNG", (512).to_bytes(4, "big") * 2), locale)
            self.assertTrue(os.listdir(os.path.join(images, "phoneScreenshots")), locale)


if __name__ == "__main__":
    unittest.main()
