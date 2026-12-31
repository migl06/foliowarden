"""The optional password: without it everything as before, with it no route answers without a session. Invented data, clocks set by hand."""
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from tests import needs_linux, support
from tests.fake_keyring import FakeKeyring

import applock
import database
import datakey
import launcher
import main
import notifications
import notifier

PASSWORD = "erfundenes Wort 1"
HOST = f"http://localhost:{main.PORT}"


class Lock(support.TempDb):
    def setUp(self):
        super().setUp()
        self.idle, self.mono, self.wall = 1000.0, 1000.0, 1_800_000_000.0
        for name, clock in (("_idle_clock", lambda: self.idle), ("_tab_clock", lambda: self.mono)):
            self.patch(mock.patch.object(applock, name, clock))
        self.patch(mock.patch.object(applock.time, "time", lambda: self.wall))
        self.forget()
        self.addCleanup(self.forget)
        self.page = self.client()

    def patch(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def forget(self):
        """Like a restart of the server."""
        applock._sessions.clear()
        applock._cached = (None, 0.0, None)

    def client(self):
        return TestClient(main.app, base_url=HOST)      # without "with": nothing of the start runs

    def switch_on(self, minutes=5):
        self.assertEqual(self.page.post("/api/lock/on", json={"password": PASSWORD}).status_code, 200)
        self.assertEqual(self.page.post("/api/lock/minutes", json={"minutes": minutes}).status_code, 200)

    def login(self, client, password=PASSWORD):
        return client.post("/api/lock/login", json={"password": password})

    def works(self, client=None):
        return (client or self.page).get("/api/depot-marks").status_code == 200

    def beat(self, client, tab, bye=False):
        self.assertEqual(client.post("/api/heartbeat", json={"id": tab, "bye": bye}).status_code, 200)

    def later(self, seconds):
        self.idle += seconds
        self.mono += seconds
        self.wall += seconds


class Off(Lock):
    def test_off_is_as_before(self):
        self.assertFalse(applock.on())
        for path in ("/api/depot-marks", "/api/settings", "/api/language", "/openapi.json"):
            r = self.page.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertNotIn("cache-control", r.headers, path)
            self.assertNotIn("set-cookie", r.headers, path)
        self.later(10 ** 6)
        self.assertTrue(self.works())
        self.assertEqual(self.page.get("/api/lock").json()["on"], False)
        self.assertIsNone(database.get_setting(applock.KEY))
        self.assertEqual(self.login(self.page).status_code, 409)

    def test_asking_creates_no_database(self):
        database.DB_PATH = os.path.join(self._dir, "none", "depot.db")
        self.assertFalse(applock.on())
        self.assertFalse(os.path.exists(database.DB_PATH))


class EveryRoute(Lock):
    def requests(self):
        """Every route of the server with every method, so that a new one is checked without being listed here."""
        for path, methods in main.app.openapi()["paths"].items():
            for method in methods:
                yield method.upper(), path
        for route in main.app.router.routes:
            if getattr(route, "path", None) and not getattr(route, "include_in_schema", False):
                for method in getattr(route, "methods", None) or ["GET"]:
                    yield method, route.path

    def test_nothing_answers_without_a_session(self):
        self.switch_on()
        stranger, seen = self.client(), 0
        self.patch(mock.patch.object(subprocess, "Popen", side_effect=AssertionError("started something")))
        for method, path in self.requests():
            if (method, path) in applock.OPEN or path in applock.PAGES | {"/{full_path}"}:
                continue
            r = stranger.request(method, path.replace("{", "").replace("}", ""))
            seen += 1
            self.assertEqual(r.status_code, 401, f"{method} {path}")
            self.assertEqual((r.headers["x-app-locked"], r.headers["cache-control"]), ("1", "no-store"), path)
            if method != "HEAD":
                self.assertEqual(list(r.json()), ["detail"], path)
        self.assertGreater(seen, 110)

    def test_only_these_are_open(self):
        self.assertEqual(applock.OPEN, {("GET", "/api/lock"), ("POST", "/api/lock/login"), ("POST", "/api/lock/reset"), ("GET", "/api/language"),
                                        ("POST", "/api/language"), ("POST", "/api/heartbeat"), ("POST", "/api/ki/chat/tool")})
        self.assertEqual(applock.PAGES, {"/assets", "/{full_path:path}", "/mcp"})
        self.switch_on()
        stranger = self.client()
        self.assertEqual(stranger.get("/api/language").status_code, 200)
        self.beat(stranger, "x")
        self.assertEqual(stranger.post("/api/ki/chat/tool", json={"token": "x", "tool": "x"}).status_code, 400)      # its own token
        self.assertEqual(stranger.post("/mcp", json={}, headers={"Accept": "application/json"}).json()["error"]["message"], "A valid access token is needed")
        self.assertNotEqual(stranger.get("/").status_code, 401)

    def test_no_way_around_the_path(self):
        self.switch_on()
        stranger = self.client()
        for path in ("/api/unknown", "/api/portfolio/", "/api", "/%61pi/depot-marks", "/api/lock/../depot-marks", "/api/language/../depot-marks", "/docs", "/DepotLive.apk"):
            self.assertEqual(stranger.get(path).status_code, 401, path)
        self.assertNotIn("application/json", stranger.get("//api/depot-marks").headers.get("content-type", "") if os.path.exists(main.DIST_DIR) else "")
        self.assertEqual(stranger.head("/api/depot-marks").status_code, 401)

    def test_a_made_up_or_foreign_cookie_does_not_help(self):
        self.switch_on()
        for value in ("", "x", "None", database.get_setting(applock.KEY)[:20]):
            self.assertEqual(self.client().get("/api/depot-marks", headers={"Cookie": f"foliowarden_session_{main.PORT}={value}"}).status_code, 401)
        self.assertEqual(self.client().post("/api/lock/off", json={"password": PASSWORD}, headers={"Origin": "http://evil.example"}).status_code, 403)

    def test_an_unreadable_setting_or_database_opens_nothing(self):
        database.set_setting(applock.KEY, "{broken")
        self.forget()
        self.assertFalse(self.works())
        self.assertEqual(self.login(self.page, "").status_code, 403)
        self.forget()
        with mock.patch.object(database, "get_setting", side_effect=OSError):
            self.assertEqual(self.page.get("/api/depot-marks").status_code, 503)


class Sessions(Lock):
    def test_cookie_and_hash(self):
        r = self.page.post("/api/lock/on", json={"password": PASSWORD})
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertNotIn("max-age", cookie)
        self.assertNotIn("expires", cookie)
        self.assertEqual(r.json()["minutes"], 5)
        stored = json.loads(database.get_setting(applock.KEY))
        self.assertTrue(stored["hash"].startswith("$argon2id$v=19$m=65536,t=3,p=4$"))
        self.assertNotIn(PASSWORD, database.get_setting(applock.KEY))
        self.assertTrue(self.works())      # who switched it on stays in
        self.assertEqual(self.page.get("/api/depot-marks").headers["cache-control"], "no-store")

    def test_locks_after_the_time_without_use(self):
        self.switch_on(5)
        self.beat(self.page, "a")
        for _ in range(29):                # reloads by itself and reports that it is open
            self.later(10)
            self.beat(self.page, "a")
            self.assertTrue(self.works())
        self.later(9)
        self.assertTrue(self.works())
        self.assertAlmostEqual(self.page.get("/api/lock").json()["remaining"], 1)
        self.later(1)
        self.assertFalse(self.works())
        self.assertTrue(self.page.get("/api/lock").json()["locked"])
        self.assertEqual(self.page.post("/api/lock/activity").status_code, 401)      # too late

    def test_use_keeps_it_open(self):
        self.switch_on(1)
        self.beat(self.page, "a")
        for _ in range(10):
            self.later(50)
            self.beat(self.page, "a")
            self.assertEqual(self.page.post("/api/lock/activity").json()["remaining"], 60)
        self.assertTrue(self.works())

    def test_only_at_the_start(self):
        self.switch_on(0)
        self.beat(self.page, "a")
        for _ in range(100):
            self.later(100)
            self.beat(self.page, "a")
        self.assertTrue(self.works())
        self.assertIsNone(self.page.get("/api/lock").json()["remaining"])
        self.idle += 10 ** 6               # the computer slept
        self.assertTrue(self.works())
        self.forget()                      # the server starts again
        self.assertFalse(self.works())

    def test_sleep_counts_as_time_without_use(self):
        self.switch_on(5)
        self.beat(self.page, "a")
        self.idle += 300
        self.assertFalse(self.works())

    def test_closing_the_last_tab_locks_a_reload_does_not(self):
        self.switch_on(60)
        self.beat(self.page, "a")
        self.beat(self.page, "b")
        self.beat(self.page, "a", bye=True)
        self.later(30)
        self.assertTrue(self.works())
        self.beat(self.page, "b", bye=True)
        self.later(5)
        self.beat(self.page, "c")          # reloaded
        self.later(100)
        self.assertTrue(self.works())
        self.beat(self.page, "c", bye=True)
        self.later(10)
        self.assertFalse(self.works())
        self.beat(self.page, "d")          # opened again: no way back in without the password
        self.assertFalse(self.works())
        self.login(self.page)
        self.beat(self.page, "d")
        self.later(applock.TAB_TIMEOUT_S)  # the browser crashed
        self.assertFalse(self.works())

    def test_lock_now_ends_every_window(self):
        self.switch_on()
        other = self.client()
        self.assertEqual(self.login(other).status_code, 200)
        self.page.post("/api/lock/now")
        self.assertEqual((self.works(), self.works(other)), (False, False))

    def test_change_and_off_ask_for_the_old_password(self):
        self.switch_on(15)
        other = self.client()
        self.login(other)
        for path, body in (("password", {"old": "falsch", "password": "anderes Wort 2"}), ("off", {"password": "falsch"})):
            self.assertEqual(self.page.post(f"/api/lock/{path}", json=body).status_code, 403)
        self.assertEqual(self.page.post("/api/lock/password", json={"old": PASSWORD, "password": "kurz"}).status_code, 400)
        self.assertEqual(self.page.post("/api/lock/password", json={"old": PASSWORD, "password": "anderes Wort 2"}).json()["minutes"], 15)
        self.assertEqual((self.works(), self.works(other)), (True, False))
        self.assertEqual(self.login(self.client()).status_code, 403)
        self.assertEqual(self.page.post("/api/lock/on", json={"password": PASSWORD}).status_code, 409)
        self.assertEqual(self.page.post("/api/lock/off", json={"password": "anderes Wort 2"}).json()["on"], False)
        self.assertTrue(self.works(self.client()))
        self.assertEqual(self.page.post("/api/lock/minutes", json={"minutes": 5}).status_code, 400)

    def test_odd_times_are_refused(self):
        self.switch_on()
        for n in (-1, 2, 10 ** 9):
            self.assertEqual(self.page.post("/api/lock/minutes", json={"minutes": n}).status_code, 400)

    def test_a_fetch_from_a_broker_holds_the_session_for_a_while(self):
        self.switch_on(1)
        self.beat(self.page, "a")
        with mock.patch.object(main.plugin_run, "start", mock.AsyncMock(return_value={"token": "x"})), \
                mock.patch.object(main.plugin_run, "end", mock.AsyncMock()):
            self.page.post("/api/plugins/x/start")
            for _ in range(5):
                self.later(100)
                self.beat(self.page, "a")
            self.assertTrue(self.works())
            self.page.post("/api/plugins/run/x/end")
            self.later(59)
            self.assertTrue(self.works())
            self.later(1)
            self.assertFalse(self.works())
            self.login(self.page)
            self.page.post("/api/plugins/x/start")
            for _ in range(6):
                self.beat(self.page, "a")
                self.later(100)
            self.assertFalse(self.works())      # not for ever


class Guessing(Lock):
    def test_waiting_after_wrong_tries(self):
        self.switch_on()
        stranger = self.client()
        waits = []
        for n in range(12):
            self.assertEqual(self.login(stranger, "falsch!").status_code, 403, n)
            r = self.login(stranger)           # even the right one has to wait
            if r.status_code == 200:
                self.assertLess(n, 2)
                self.page = stranger
                stranger = self.client()
                database.set_setting(applock.WAIT_KEY, json.dumps({"failed": n + 1, "until": 0}))
                continue
            self.assertEqual(r.status_code, 429)
            waits.append(int(r.headers["retry-after"]))
            self.forget()                      # a restart does not help
            self.assertEqual(self.login(stranger).status_code, 429)
            self.later(waits[-1])
        self.assertEqual(waits, [5, 10, 20, 40, 80, 160, 300, 300, 300, 300])
        self.assertEqual(self.login(stranger).status_code, 200)
        self.assertEqual(applock._waiting(), (0, 0))

    def test_a_clock_set_back_does_not_lock_out(self):
        database.set_setting(applock.WAIT_KEY, json.dumps({"failed": 5, "until": self.wall + 10 ** 7}))
        self.assertEqual(applock._waiting(), (5, applock.MAX_WAIT_S))

    def test_password_in_no_answer(self):
        r = self.page.post("/api/lock/on", json={"password": {"x": PASSWORD}})
        self.assertEqual(r.status_code, 422)
        self.switch_on()
        self.assertNotIn(PASSWORD, self.login(self.client(), PASSWORD + "x").text)


class Forgotten(support.TempDb):
    def setUp(self):
        super().setUp()
        applock._sessions.clear()
        applock._cached = (None, 0.0, None)
        p = mock.patch.object(datakey, "store", FakeKeyring(os.path.join(self._dir, "keys.json")))
        p.start()
        self.addCleanup(p.stop)
        self.page = TestClient(main.app, base_url=HOST)

    def test_recovery_code_sets_a_new_password(self):
        datakey.create(database.DB_PATH)
        code = datakey.new_recovery_code(database.DB_PATH)
        datakey.confirm_recovery_code(database.DB_PATH, code)
        applock.set_password(PASSWORD)
        self.assertTrue(self.page.get("/api/lock").json()["code"])
        wrong = datakey._new_code()
        reset = lambda c, p="neues Wort 3": self.page.post("/api/lock/reset", json={"code": c, "password": p})      # noqa: E731
        self.assertEqual(reset(wrong).status_code, 400)
        self.assertEqual(reset(code[:-1] + ("y" if code[-1] == "X" else "x")).status_code, 400)      # never the code itself
        self.assertEqual(reset(code, "kurz").status_code, 400)
        self.assertEqual(self.page.get("/api/depot-marks").status_code, 401)
        self.assertEqual(reset(code.lower()).status_code, 200)
        self.assertEqual(self.page.get("/api/depot-marks").status_code, 200)
        self.assertTrue(applock._fits("neues Wort 3", applock.config()))

    def test_without_a_code_only_the_command_helps(self):
        applock.set_password(PASSWORD)
        self.assertFalse(self.page.get("/api/lock").json()["code"])
        self.assertEqual(self.page.post("/api/lock/reset", json={"code": datakey._new_code(), "password": "neues Wort 3"}).status_code, 400)
        with mock.patch.object(applock.getpass, "getpass", return_value="neues Wort 3"), mock.patch("builtins.print"):
            self.assertEqual(applock.main(["reset"]), 0)
            self.assertTrue(applock._fits("neues Wort 3", applock.config()))
            self.assertEqual(applock.main(["off"]), 0)
        self.assertFalse(applock.on())

    def test_command_asks_for_the_code_if_there_is_one(self):
        datakey.create(database.DB_PATH)
        code = datakey.new_recovery_code(database.DB_PATH)
        datakey.confirm_recovery_code(database.DB_PATH, code)
        applock.set_password(PASSWORD)
        with mock.patch.object(applock.getpass, "getpass", return_value="neues Wort 3"), mock.patch("builtins.print"):
            for typed, result in ((datakey._new_code(), 1), (code, 0)):
                with mock.patch("builtins.input", return_value=typed):
                    self.assertEqual(applock.main(["reset"]), result)
                self.assertEqual(applock._fits("neues Wort 3", applock.config()), result == 0)


class Browser(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_page_reports_use_and_clears_itself(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "lock.test.mjs")], cwd=root, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout[-3000:])


class GoesOn(Lock):
    def test_nothing_of_it_in_the_export_for_the_phone(self):
        self.switch_on()
        self.login(self.client(), "falsch!")
        main.advisor.init_alerts_table()
        text = json.dumps(main.backup_export(), default=str)
        self.assertNotIn(applock.KEY, text)
        self.assertNotIn("argon2", text)
        self.assertIn("data", main._phone_sync({}))      # without any session

    def test_the_address_still_counts_as_reachable(self):
        for code, ok in ((401, True), (400, False)):
            error = launcher.urllib.error.HTTPError("x", code, "x", {}, None)
            with mock.patch.object(launcher.urllib.request, "build_opener") as opener:
                opener.return_value.open.side_effect = error
                self.assertEqual(launcher.server_accepts("foliowarden.localhost"), ok)

    def test_notifications_without_amounts(self):
        sent = []
        self.patch(mock.patch.object(notifier, "send_desktop", lambda title, text: sent.append((title, text)) or True))
        notifications.save({"alarms": {"on": True, "system": True}})
        alert = {"title": "Alarm: Nordlicht: Kurs über 1.234,56 €", "message": "Aktueller Wert: 1.240,00", "priority": 4}
        notifications.deliver("alarms", [alert])
        self.assertEqual(sent.pop(), (alert["title"], alert["message"]))
        self.switch_on()
        notifications.deliver("alarms", [alert])
        self.assertEqual(sent.pop(), ("Alarm: Nordlicht: Kurs über ••• €", "Aktueller Wert: •••"))

    def test_hidden_numbers(self):
        cases = {"de": (("ca. 12 Stück (≈ 1.234,50 €), Anteil 12,5 %", "ca. ••• Stück (≈ ••• €), Anteil 12,5 %"),
                        ("Quartalszahlen am 05.11. um 08:30, zuletzt 5.11.2026", None),
                        ("Zahlen am 05.11.2026 und 2026-11-05", "Zahlen am 05.11.2026 und 2026-11-05"),
                        ("Wert 12.30 5 %", "Wert ••• 5 %")),
                 "en": (("now €1,234.56 or -500 USD, up 3.4%", "now €••• or -••• USD, up 3.4%"), ("cash 10.05.", "cash •••."), ("on 05/11", "on 05/11")),
                 "fr": (("vaut 1 234,56 € (+2,1 %)", "vaut ••• € (+2,1 %)"), ("12\u202f345 €", "••• €"))}
        for lang, pairs in cases.items():
            with mock.patch.object(applock.i18n, "current", lambda lang=lang: lang):
                for text, wanted in pairs:
                    if wanted:
                        self.assertEqual(applock.hide_amounts(text), wanted)
                    else:
                        self.assertIn("05.11. um 08:30", applock.hide_amounts(text))

    @needs_linux("needs bash")
    def test_command_exists(self):
        sh = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "foliowarden.sh")
        with open(sh, encoding="utf-8") as f:
            self.assertIn('backend/applock.py" "${@:2}"', f.read())
        self.assertEqual(subprocess.run(["bash", "-n", sh]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
