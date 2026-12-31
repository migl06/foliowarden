"""The hint about a new version: the server's check and the phone's (node). GitHub is never asked."""
import json
import shutil
import subprocess
import unittest
import urllib.error
from unittest import mock

from tests import ROOT, support

import database
import updates

DAY = 86400


def answer(tag):
    return json.dumps({"tag_name": tag, "html_url": "https://evil.example"}).encode()


class Server(support.TempDb):
    def setUp(self):
        super().setUp()
        self.now, self.body, self.asked = 1e9, answer("v0.10.0"), 0

        def fetch():
            self.asked += 1
            if isinstance(self.body, Exception):
                raise self.body
            return self.body

        for target, name, value in ((updates, "_fetch", fetch), (updates, "installed", lambda: "0.9.0"),
                                    (updates.time, "time", lambda: self.now)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_nothing_is_asked_unless_switched_on_or_pressed(self):
        self.assertEqual((updates.view()["status"], updates.view()["weekly"], self.asked), ("none", False, 0))
        v = updates.check_now()
        self.assertEqual((v["newer"], v["url"]), (True, "https://github.com/migl06/foliowarden/releases/tag/v0.10.0"))

    def test_once_a_week_after_a_failure_once_a_day(self):
        updates.set_weekly(True)
        self.now += 7 * DAY - 1
        updates.view()
        self.assertEqual(self.asked, 1)
        self.body = urllib.error.URLError("offline")
        self.now += 1
        self.assertTrue(updates.view()["newer"])          # what was known stays
        self.now += DAY - 1
        updates.view()
        self.assertEqual(self.asked, 2)
        self.now += 1
        updates.view()
        self.assertEqual(self.asked, 3)
        self.now -= 30 * DAY                               # the clock was ahead
        updates.view()
        self.assertEqual(self.asked, 4)

    def test_unreadable_is_unknown(self):
        for body in (b"", b"null", b"[]", b"{", b"\xff", b"[" * 100000, answer(5), answer("1.0"), answer("v1.0.0\n"), answer("9" * 10000 + ".0.0")):
            self.body = body
            v = updates.check_now()
            self.assertEqual((v["status"], v["url"]), ("unknown", None), body[:40])

    def test_broken_stored_state(self):
        for stored in ("{", "[1]", "null", '{"weekly": "yes", "tried": "x", "latest": 3}'):
            database.set_setting(updates.KEY, stored)
            self.assertEqual((updates.view()["weekly"], self.asked), (False, 0), stored)


@unittest.skipUnless(shutil.which("node"), "node missing")
class Phone(unittest.TestCase):
    def test_phone_logic(self):
        res = subprocess.run(["node", "--test", "tests/js/update_check.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
