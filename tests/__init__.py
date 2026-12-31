"""Offline tests for the safety net and the sim ledger. Run:  .venv/bin/python -m unittest discover -s tests -t .
They never touch the user's data folder: it is redirected to a temp folder before any backend module but paths is imported
(only the golden-replay test reads the real sim ledger, read-only).

The trading profile in use is the invented one in tests/profil/. What checks the user's real profile runs in a process of its own
with DEPOTLIVE_TEST_PROFILE=real (see real_profile), and is skipped on a machine without one."""
import functools
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

import paths  # noqa: E402

REAL_DB = os.path.join(paths.data_dir(), paths.DB_NAME)
REAL_PROFILE = paths.profile_dir()
TEST_PROFILE = os.path.join(ROOT, "tests", "profil")
USES_REAL_PROFILE = os.environ.get("DEPOTLIVE_TEST_PROFILE") == "real"
os.environ["DEPOTLIVE_HOME"] = tempfile.mkdtemp(prefix="depotlive-test-")
os.environ["DEPOTLIVE_DB"] = os.path.join(os.environ["DEPOTLIVE_HOME"], paths.DB_NAME)
os.environ["DEPOTLIVE_PLAINTEXT"] = "1"      # no test asks the real keyring; test_datakey.py has one in memory
if not (USES_REAL_PROFILE and not os.path.isdir(REAL_PROFILE)):
    shutil.copytree(REAL_PROFILE if USES_REAL_PROFILE else TEST_PROFILE, paths.profile_dir())

import i18n  # noqa: E402
import system  # noqa: E402

i18n.fix("de")   # the texts the tests compare; not through the environment, which the recorded AI call would show


ON_WINDOWS = sys.platform == "win32"


def needs_linux(why):
    """Decorator for a test or a class that cannot work without Linux. why: what it needs from it."""
    return unittest.skipIf(ON_WINDOWS, why)


def linux_module(why):
    """The same for a whole module, before it imports what only Linux has."""
    if ON_WINDOWS:
        raise unittest.SkipTest(why)


def assert_private(test, path, mode=0o600):
    """Only the user gets at this file or folder: by its mode, on Windows by its access list."""
    if not ON_WINDOWS:
        test.assertEqual(os.stat(path).st_mode & 0o777, mode, path)
    elif os.path.isdir(path):
        test.assertFalse(system.open_to_others(path), path)
    else:
        with open(path, "rb") as f:
            test.assertTrue(system.only_mine(f), path)


def with_real_profile(*args):
    """Runs `python -m <args>` with a copy of the user's real profile. Tool descriptions are filled at import, so it takes a new process."""
    env = {k: v for k, v in os.environ.items() if k not in ("DEPOTLIVE_HOME", "DEPOTLIVE_DB")}
    env["DEPOTLIVE_TEST_PROFILE"] = "real"
    return subprocess.run([sys.executable, "-W", "ignore", "-m", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)


def real_profile(test):
    """Decorator: the test checks what the user's real profile gives the AI agent."""
    @functools.wraps(test)
    def run(self):
        if USES_REAL_PROFILE:
            return test(self)
        if not os.path.isdir(REAL_PROFILE):
            self.skipTest("no real trading profile on this machine")
        res = with_real_profile("unittest", self.id())
        self.assertEqual(res.returncode, 0, res.stderr[-6000:])
    return unittest.skipIf(USES_REAL_PROFILE and not os.path.isdir(REAL_PROFILE), "no real trading profile on this machine")(run)
