"""R8 shrinks the Android release, which cannot run in an emulator (arm64 only): the build type "shrunk" stands in for it."""
import os
import re
import unittest

from tests import ROOT


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


def rules(name):
    return "\n".join(line for line in read("android", "app", name).splitlines() if not line.startswith("#"))


class Shrunk(unittest.TestCase):
    def test_the_emulator_runs_the_app_as_the_release_shrinks_it(self):
        gradle = read("android", "app", "build.gradle")
        block = re.search(r"^        shrunk \{\n(.*?)^        \}", gradle, re.M | re.S).group(1)
        self.assertIn("initWith release", block)
        self.assertIn("proguardFile 'proguard-shrunk.pro'", block)
        for own in ("proguardFiles", "minifyEnabled", "shrinkResources", "debuggable"):     # all of these as in the release
            self.assertNotIn(own, block)
        self.assertIn("testBuildType = findProperty('testBuildType')", gradle)
        workflow = read(".github", "workflows", "android-emulator.yml")
        self.assertIn("build: [Debug, Shrunk]\n", workflow)
        self.assertIn('"${DEVICE}${BUILD}AndroidTest" "-PtestBuildType=${BUILD,}"', workflow)

    def test_what_only_the_tests_keep_does_not_hide_what_the_release_needs(self):
        own = rules("proguard-shrunk.pro")
        for part in ("-dontshrink", "-dontoptimize", "foliowarden.**", "foliowarden.* ", "com.getcapacitor.**", "computer.iroh",
                     "com.sun.jna", "foliowarden.BackgroundJob", "-keep class io.github.migl06.foliowarden.DepotNativePlugin"):
            self.assertNotIn(part, own)

    def test_jna_and_iroh_are_kept_in_the_release(self):
        release = rules("proguard-rules.pro")
        for keep in ("-keep class com.sun.jna.** { *; }", "-keep class computer.iroh.** { *; }"):
            self.assertIn(keep, release)


if __name__ == "__main__":
    unittest.main()
