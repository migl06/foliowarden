"""The app answers to localhost and the one configured name, to nothing else, and only its own pages may write."""
import system
import json
import os
import tempfile
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import appconfig
import browser_store
import launcher
import main
import paths
from tests import ROOT, assert_private

PORT = main.PORT


class AddressCase(unittest.TestCase):
    def setUp(self):
        hosts = tempfile.NamedTemporaryFile("w", delete=False)
        hosts.write("127.0.0.1 localhost depot.heim\n::1 localhost\n10.0.0.5 fern.heim\n# 127.0.0.1 aus.heim\n")
        hosts.close()
        self.addCleanup(os.remove, hosts.name)
        patch = mock.patch.object(appconfig, "HOSTS_FILE", hosts.name)
        patch.start()
        self.addCleanup(patch.stop)
        for path in (paths.app_config_path(), paths.browser_store_path()):
            self.addCleanup(lambda p=path: os.path.exists(p) and os.remove(p))

    def get(self, host, path="/api/app"):
        return TestClient(main.app, base_url=f"http://{host}:{PORT}").get(path)

    def post(self, origin, body=None, host="localhost", path="/api/ui-storage"):
        headers = {"Origin": origin} if origin else {}
        return TestClient(main.app, base_url=f"http://{host}:{PORT}").post(path, json=body or {}, headers=headers)


class HostTests(AddressCase):
    def test_default_name_and_localhost(self):
        for host in ("localhost", "127.0.0.1", appconfig.DEFAULT_HOST):
            self.assertEqual(self.get(host).status_code, 200, host)
        self.assertEqual(self.get("localhost").json()["url"], f"http://{appconfig.DEFAULT_HOST}:{PORT}/")

    def test_foreign_names_are_turned_down(self):
        for host in ("evil.example", "x.localhost", appconfig.DEFAULT_HOST + ".evil.example", "a." + appconfig.DEFAULT_HOST,
                     "www." + appconfig.DEFAULT_HOST, "depot.heim"):
            self.assertEqual(self.get(host).status_code, 400, host)
        self.assertNotIn("*", "".join(main._ALLOWED_HOSTS))

    def test_a_new_name_counts_at_once_and_replaces_the_old_one(self):
        appconfig.save(host="meins.localhost")
        self.assertEqual(self.get("meins.localhost").status_code, 200)
        self.assertEqual(self.get(appconfig.DEFAULT_HOST).status_code, 400)
        self.assertEqual(self.get("localhost").status_code, 200)

    def test_own_domain_needs_the_hosts_entry(self):
        appconfig.save(host="depot.heim")
        self.assertEqual(self.get("depot.heim").status_code, 200)
        for name in ("fern.heim", "aus.heim", "example.com"):
            with self.assertRaises(ValueError, msg=name):
                appconfig.save(host=name)
        # a name written into the file by hand that leads elsewhere is not accepted either
        with open(paths.app_config_path(), "w", encoding="utf-8") as f:
            json.dump({"host": "example.com"}, f)
        self.assertEqual(self.get("example.com").status_code, 400)
        self.assertEqual(appconfig.active_host(), "localhost")

    def test_no_wildcards_ports_or_addresses(self):
        for bad in ("*", "*.localhost", "a.localhost:80", "http://a.localhost", "10.0.0.1", "a b.localhost", "-a.localhost", ""):
            with self.assertRaises(ValueError, msg=bad):
                appconfig.save(host=bad)
        self.assertEqual(appconfig.save(host=" Mein-Depot.LOCALHOST. ")["host"], "mein-depot.localhost")


class PageTests(AddressCase):
    """A page opened as localhost moves to the app's own name."""

    def setUp(self):
        super().setUp()
        dist = tempfile.TemporaryDirectory()
        self.addCleanup(dist.cleanup)
        for name, content in (("index.html", "page"), ("icon.svg", "icon")):
            with open(os.path.join(dist.name, name), "w") as f:
                f.write(content)
        patch = mock.patch.object(main, "DIST_DIR", dist.name)
        patch.start()
        self.addCleanup(patch.stop)
        self.pending = mock.patch.object(browser_store, "pending", return_value=False).start()
        self.addCleanup(mock.patch.stopall)

    def open(self, host, path="/", method="GET", accept="text/html,*/*"):
        client = TestClient(main.app, base_url=f"http://{host}:{PORT}")
        return client.request(method, path, headers={"Accept": accept}, follow_redirects=False)

    def test_pages_move_to_the_own_name(self):
        for host in ("localhost", "127.0.0.1"):
            for path in ("/", "/index.html", "/depot?tab=2"):
                res = self.open(host, path)
                self.assertEqual((res.status_code, res.headers.get("location")),
                                 (307, f"http://{appconfig.DEFAULT_HOST}:{PORT}{path}"), host + path)

    def test_the_own_name_stays(self):
        self.assertEqual(self.open(appconfig.DEFAULT_HOST).text, "page")

    def test_everything_but_a_browsers_page_stays(self):
        self.assertEqual(self.open("localhost", "/icon.svg").text, "icon")
        self.assertEqual(self.open("localhost", "/api/app").status_code, 200)
        self.assertEqual(self.open("localhost", "/api/missing").status_code, 404)
        self.assertEqual(self.open("localhost", method="HEAD").status_code, 200)
        self.assertEqual(self.open("localhost", accept="*/*").text, "page")

    def test_the_visit_that_takes_the_views_along_stays(self):
        self.assertEqual(self.open("localhost", "/?uebernehmen=1").text, "page")

    def test_views_not_copied_yet_are_copied_first(self):
        self.pending.return_value = True
        res = self.open("localhost")
        self.assertEqual(res.headers["location"], f"http://localhost:{PORT}/?uebernehmen=1")
        self.assertEqual(self.open("localhost", "/?uebernehmen=1").status_code, 200)

    def test_no_redirect_to_a_name_that_leads_elsewhere(self):
        for host in ("localhost", "example.com"):
            with open(paths.app_config_path(), "w", encoding="utf-8") as f:
                json.dump({"host": host}, f)
            for opened in ("localhost", "127.0.0.1"):
                self.assertEqual(self.open(opened).status_code, 200, f"{host} {opened}")


class ForeignPageTests(AddressCase):
    def test_only_the_own_pages_write(self):
        for origin in (f"http://localhost:{PORT}", f"http://{appconfig.DEFAULT_HOST}:{PORT}", "http://localhost:5173", None):
            self.assertEqual(self.post(origin).status_code, 200, origin)
        for origin in ("http://evil.example", f"http://x.localhost:{PORT}", f"http://{appconfig.DEFAULT_HOST}:1234",
                       f"http://{appconfig.DEFAULT_HOST}:5173", f"https://{appconfig.DEFAULT_HOST}:{PORT}", "null"):
            self.assertEqual(self.post(origin).status_code, 403, origin)

    def test_foreign_page_cannot_change_the_address(self):
        res = self.post("http://evil.example", {"host": "a.localhost"}, path="/api/app")
        self.assertEqual(res.status_code, 403)
        self.assertEqual(appconfig.load()["host"], appconfig.DEFAULT_HOST)

    def test_services_listen_on_this_computer_only(self):
        with open(os.path.join(ROOT, "systemd", "foliowarden.service"), encoding="utf-8") as f:
            self.assertIn("--host 127.0.0.1 ", f.read())


class StoreTests(AddressCase):
    def test_merge_keeps_only_the_apps_own_keys(self):
        self.post(None, {"depot.account": "sim", "depotlive_search_history": "[]", "fremd": "x", "depot.zahl": 3})
        self.assertEqual(browser_store.load(), {"depot.account": "sim", "depotlive_search_history": "[]"})
        self.post(None, {"depot.account": None})
        self.assertEqual(self.get("localhost", "/api/ui-storage").json(), {"values": {"depotlive_search_history": "[]"}})
        assert_private(self, paths.browser_store_path())


class LauncherTests(AddressCase):
    def command(self, browser="/usr/bin/chromium", accepts=True, pending=False):
        with mock.patch.object(launcher, "server_accepts", return_value=accepts), \
             mock.patch.object(launcher, "handover_pending", return_value=pending), \
             mock.patch.object(appconfig, "app_browser", return_value=browser):
            return launcher.command()

    def test_window(self):
        url = f"http://{appconfig.DEFAULT_HOST}:{launcher.port()}/"
        self.assertEqual(self.command(), ["/usr/bin/chromium", f"--app={url}"])
        self.assertEqual(self.command(browser=None), [system.OPENER, url])
        appconfig.save(window="browser")
        self.assertEqual(self.command(), [system.OPENER, url])

    def test_old_server_gets_localhost_and_the_views_move_over_once(self):
        local = f"http://localhost:{launcher.port()}/"
        self.assertEqual(self.command(accepts=False, pending=True), ["/usr/bin/chromium", f"--app={local}"])
        self.assertEqual(self.command(pending=True), [system.OPENER, local + "?uebernehmen=1"])


if __name__ == "__main__":
    unittest.main()
