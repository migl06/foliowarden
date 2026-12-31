"""The plugin shop and what a plugin may do and deliver, with an invented broker."""
import asyncio
import base64
import hashlib
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import requests
import urllib3

import database
import history
import i18n
import paths
import pdf_parser
import plugin_run
import plugins
from tests import ROOT
from tests.support import TempDb

CODE = b"definePlugin({ fetch: async () => ({ positions: [] }) });"
ENTRY = {"id": "musterbroker", "name": "Musterbroker", "monogram": "MB", "author": "Test", "version": "1.0.0", "api": 1, "status": "unverified",
         "description": {"en": "Invented"}, "provides": ["positions", "transactions"], "hosts": ["broker.example"], "statements": ["muster ag bank"],
         "sha256": hashlib.sha256(CODE).hexdigest()}
A, B = "XX0000000001", "XX0000000002"
LOGO = plugins.PNG + b"invented"


class Base(TempDb):
    def setUp(self):
        super().setUp()
        self.source = os.path.join(self._dir, "source")
        os.makedirs(os.path.join(self.source, "plugins"))
        self.publish()
        plugins._cache.update(at=0, source=None, data=None)
        plugins._icons.clear()
        for p in (mock.patch.dict(os.environ, {"DEPOTLIVE_PLUGIN_SOURCE": self.source}),
                  mock.patch.object(paths, "plugins_dir", lambda: os.path.join(self._dir, "installed")),
                  mock.patch("market_data.update_all_positions_quotes", lambda **k: None),
                  mock.patch("market_data.fetch_live_quote", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)

    def publish(self, code=CODE, **changes):
        with open(os.path.join(self.source, "plugins", "musterbroker.js"), "wb") as f:
            f.write(code)
        with open(os.path.join(self.source, "index.json"), "w") as f:
            json.dump({"format": 1, "plugins": [{**ENTRY, **changes}]}, f)


class Shop(Base):
    def test_install_run_and_remove(self):
        self.assertEqual(plugins.installed(), [])
        plugins.install("musterbroker")
        self.assertEqual([m["name"] for m in plugins.installed()], ["Musterbroker"])
        self.assertEqual(plugins.code("musterbroker"), CODE.decode())
        plugins.remove("musterbroker")
        self.assertEqual(plugins.installed(), [])

    def test_wrong_checksum_installs_nothing_and_keeps_the_old_version(self):
        plugins.install("musterbroker")
        self.publish(CODE + b"// other", version="1.1.0")
        with self.assertRaises(plugins.PluginError):
            plugins.install("musterbroker")
        self.assertEqual(plugins.manifest("musterbroker")["version"], "1.0.0")

    def test_a_file_changed_after_the_install_does_not_start(self):
        plugins.install("musterbroker")
        with open(os.path.join(paths.plugins_dir(), "musterbroker", "plugin.js"), "ab") as f:
            f.write(b"// changed")
        with self.assertRaises(plugins.PluginError):
            plugins.code("musterbroker")

    def test_broken_entries_and_newer_interfaces_are_not_offered(self):
        for change in ({"api": 99}, {"hosts": []}, {"hosts": ["*"]}, {"resources": ["*"]}, {"resources": "cdn.example"}, {"resources": None}, {"sha256": "x"}, {"status": "great"}, {"id": "../x"}, {"version": "../1"}):
            self.publish(**change)
            self.assertEqual(plugins.catalogue(fresh=True), [], change)

    def test_resources_are_optional_and_kept_with_the_plugin(self):
        self.publish(resources=["cdn.example"])
        self.assertEqual(plugins.install("musterbroker")["resources"], ["cdn.example"])
        self.assertEqual(plugins.manifest("musterbroker")["resources"], ["cdn.example"])

    def test_no_name_leads_out_of_the_folder(self):
        for bad in ("../x", "", ".", "a/b"):
            with self.assertRaises(plugins.PluginError):
                plugins.manifest(bad)

    def test_downloads_are_never_invented(self):
        self.assertIsNone(plugins.catalogue(fresh=True)[0]["downloads"])


class Logo(Base):
    URL = "data:image/png;base64," + base64.b64encode(LOGO).decode()

    def offer(self, body=LOGO, **icon):
        """Publishes a logo and returns what the shop hands on."""
        os.makedirs(os.path.join(self.source, "icons"), exist_ok=True)
        with open(os.path.join(self.source, "icons", "musterbroker.png"), "wb") as f:
            f.write(body)
        self.publish(icon={"path": "icons/musterbroker.png", "sha256": hashlib.sha256(body).hexdigest(), **icon})
        plugins._icons.clear()
        return plugins.catalogue(fresh=True)[0]["icon"]

    def test_a_checked_logo_is_handed_on_and_stays_offline(self):
        self.assertEqual(self.offer(), self.URL)
        plugins.install("musterbroker")
        shutil.rmtree(self.source)
        self.assertEqual(plugins.installed()[0]["icon"], self.URL)

    def test_a_logo_that_does_not_fit_leaves_the_plugin_usable(self):
        big = plugins.PNG + b"x" * plugins.ICON_BYTES
        for body, icon in ((LOGO, {"sha256": "0" * 64}), (b"<svg/>", {}), (big, {}), (LOGO, {"path": "icons/../icons/musterbroker.png"}),
                           (LOGO, {"path": "icons/other.png"})):
            self.assertIsNone(self.offer(body, **icon), (body[:8], icon))
        for icon in ("data:image/png;base64,AAAA", {}, [], {"path": "icons/musterbroker.png"}):
            self.publish(icon=icon)
            self.assertIsNone(plugins.catalogue(fresh=True)[0]["icon"], icon)
        os.remove(os.path.join(self.source, "icons", "musterbroker.png"))
        self.publish(icon={"path": "icons/musterbroker.png", "sha256": hashlib.sha256(LOGO).hexdigest()})
        plugins.install("musterbroker")
        self.assertIsNone(plugins.installed()[0]["icon"])
        self.assertEqual(plugins.code("musterbroker"), CODE.decode())

    def test_from_github_it_comes_from_the_main_branch(self):
        entry = {**ENTRY, "icon": {"path": "icons/musterbroker.png", "sha256": hashlib.sha256(LOGO).hexdigest()}}
        with mock.patch.dict(os.environ, {"DEPOTLIVE_PLUGIN_SOURCE": ""}), mock.patch.object(plugins, "_get", return_value=LOGO) as get:
            self.assertEqual(plugins._icon("example/plugins", entry), self.URL)
        get.assert_called_once_with("https://raw.githubusercontent.com/example/plugins/main/icons/musterbroker.png", plugins.ICON_BYTES)


class GitHub(Base):
    """The shop as the app reads it, with invented answers in place of GitHub."""
    def setUp(self):
        super().setUp()
        self.index = json.dumps({"plugins": [ENTRY]}).encode()
        self.file = CODE
        for p in (mock.patch.dict(os.environ, {"DEPOTLIVE_PLUGIN_SOURCE": ""}), mock.patch.object(plugins.requests, "get", self.answer)):
            p.start()
            self.addCleanup(p.stop)

    def answer(self, url, **kw):
        body = self.index if url.endswith("index.json") else b"[]" if "api.github" in url else self.file
        if isinstance(body, Exception) and not isinstance(body, urllib3.exceptions.HTTPError):
            raise body
        r = mock.Mock()
        if body == 404:
            r.raise_for_status.side_effect = requests.HTTPError("404")
        r.raw.read.side_effect = body if isinstance(body, Exception) else lambda n, **k: body[:n]
        return r

    def fails(self, key):
        with self.assertRaises(plugins.PluginError) as got:
            plugins.install("musterbroker")
        self.assertEqual(str(got.exception), i18n.t(key))

    def test_the_app_names_the_plugin_repository(self):
        self.assertEqual(plugins.repository(), "migl06/foliowarden-plugins")

    def test_a_failure_says_why_installs_nothing_and_leaves_installed_plugins_running(self):
        plugins.install("musterbroker")
        good = self.index
        cut = urllib3.exceptions.ProtocolError("broken off")
        for body in (404, requests.ConnectionError(), requests.Timeout(), cut, b"<html>", b"", b"null", b"[]", b"{}",
                     b'{"plugins": "x"}', b'{"plugins": {}}', b"\xff", b"[" * 100000, b" " * (plugins.MAX_BYTES * 5 + 1)):
            self.index = body
            self.fails("plug.unreachable")
        self.index = good
        for body, key in ((404, "plug.no_file"), (requests.ConnectionError(), "plug.no_file"), (cut, "plug.no_file"), (b"", "plug.checksum"),
                          (CODE[:-1], "plug.checksum"), (b"x" * (plugins.MAX_BYTES + 1), "plug.too_big"), (b"x" * (plugins.MAX_BYTES * 5 + 1), "plug.too_big")):
            self.file = body
            self.fails(key)
        self.assertEqual(plugins.code("musterbroker"), CODE.decode())
        self.assertEqual(os.listdir(paths.plugins_dir()), ["musterbroker"])

    def test_entries_the_interface_could_not_show_are_left_out(self):
        for change in ({"name": 5}, {"monogram": None}, {"hosts": {"broker.example": 1}}, {"provides": "positions"}, {"description": {"en": {}}}):
            self.index = json.dumps({"plugins": [None, {**ENTRY, **change}]}).encode()
            self.assertEqual(plugins.catalogue(fresh=True), [], change)


class Hosts(Base):
    def test_only_https_to_the_named_hosts(self):
        ok = lambda url: plugin_run.allowed(url, ["broker.example"])
        self.assertTrue(ok("https://broker.example/login") and ok("https://www.broker.example/"))
        for bad in ("http://broker.example/", "https://broker.example.evil.example/", "https://evilbroker.example/", "https://broker.example@evil.example/",
                    "https://user:x@broker.example/", "https://broker.example:8443/", "file:///etc/passwd", "javascript:1", "http://127.0.0.1/", ""):
            self.assertFalse(ok(bad), bad)

    def test_a_plugin_cannot_open_another_host_or_call_anything_else(self):
        async def go():
            token = (await plugin_run.start("musterbroker"))["token"]
            for name, args in (("open", {"url": "https://evil.example/"}), ("fints_start", {"url": "https://evil.example/", "blz": 1, "bic": 1, "user": 1, "pin": 1}),
                               ("check", {"url": "https://broker.example/"}), ("__init__", {})):
                with self.assertRaises(plugins.PluginError):
                    await plugin_run.step(token, name, args)
            with self.assertRaises(plugins.PluginError):
                await plugin_run.step("wrong", "pressed", {})
            await plugin_run.end(token)
        plugins.install("musterbroker")
        asyncio.run(go())


class Result(Base):
    BUY = {"isin": A, "name": "Muster AG", "type": "BUY", "shares": 4, "price": 10, "total_amount": 41, "fees": 1, "taxes": 0, "date": "02.03.2026", "order_no": "7"}

    def test_the_depot_is_replaced_and_the_isin_found_by_name(self):
        self.seed_depot(1, 1)
        plugin_run.save({**ENTRY}, {"positions": [{"name": "MUSTER AG", "shares": 4, "price": 12, "buy_price": 10}], "transactions": [self.BUY]})
        p, = database.get_positions()
        self.assertEqual((p["isin"], p["shares"], p["broker"]), (A, 4.0, "Musterbroker"))
        self.assertAlmostEqual(p["buy_price"], 10.25)      # with the fee, from the booking
        self.assertIn("Musterbroker", plugin_run.last_syncs())

    def test_an_unknown_name_gets_a_placeholder(self):
        plugin_run.save(ENTRY, {"positions": [{"name": "Neue AG", "shares": 1, "price": 5}]})
        self.assertEqual(database.get_positions()[0]["isin"], "MB_NEUE_AG")

    def test_the_same_stock_in_two_depots_is_added_up(self):
        plugin_run.save(ENTRY, {"positions": [{"isin": A, "name": "X", "shares": 1, "price": 9, "buy_price": 10}, {"isin": A, "name": "X", "shares": 3, "price": 9, "buy_price": 20}]})
        p, = database.get_positions()
        self.assertEqual((p["shares"], p["buy_price"]), (4.0, 17.5))

    def test_nothing_and_nonsense_change_nothing(self):
        self.seed_depot()
        before = database.get_positions(), database.get_transactions()
        good = {"isin": A, "name": "X", "shares": 1, "price": 9}
        for result in ({}, {"positions": []}, {"positions": [good, {**good, "shares": -1}]}, {"positions": [good, {**good, "isin": "<b>"}]}, {"positions": [{**good, "price": "NaN"}]},
                       {"positions": ["x"]}, {"positions": [good], "transactions": [{**self.BUY, "type": "GIFT"}]}, {"positions": [good], "transactions": [{**self.BUY, "date": "soon"}]}):
            with self.assertRaises(plugins.PluginError, msg=result):
                plugin_run.save(ENTRY, result)
        self.assertEqual((database.get_positions(), database.get_transactions()), before)

    def test_start_lots_without_bookings_until_a_statement_comes(self):
        only = {**ENTRY, "provides": ["positions"]}
        for shares in (2, 3):
            plugin_run.save(only, {"positions": [{"isin": A, "name": "X", "shares": shares, "price": 9, "buy_price": 8}]})
        lot, = database.get_transactions()
        self.assertEqual((lot["shares"], lot["order_no"]), (3.0, f"Musterbroker-{A}"))
        text = f"Muster AG Bank\nWertpapierabrechnung Kauf\nWertpapierbezeichnung X\nISIN {A}\nNominale 3\nKurs 8,00\nEndbetrag 24,00\nDatum 02.03.2026"
        with mock.patch.object(pdf_parser, "extract_text_from_pdf", lambda src: text):
            pdf_parser.import_pdf_document(b"", "a.pdf", broker="Musterbroker")
        self.assertEqual([t["source_file"] for t in database.get_transactions()], ["a.pdf"])

    def test_statement_belongs_to_the_installed_plugin_that_knows_its_words(self):
        text = f"Muster AG Bank Kauf ISIN {A} Stück 1 Kurs 10,00 Datum 02.03.2026"
        self.assertEqual(pdf_parser.parse_broker_document(text)[0]["broker"], "Depot")
        plugins.install("musterbroker")
        self.assertEqual(pdf_parser.parse_broker_document(text)[0]["broker"], "Musterbroker")
        self.assertEqual(pdf_parser.parse_broker_document(text, broker="Andere")[0]["broker"], "Andere")

    def test_only_a_broker_without_bookings_starts_on_the_day_it_was_seen(self):
        pos = lambda broker, isin: {"broker": broker, "isin": isin, "name": isin, "shares": 1, "current_price": 5, "buy_price": 4}
        txs = [{"broker": "Mit", "isin": A, "name": "a", "order_no": "1"}]
        got = history._baseline_transactions(txs, [pos("Mit", B), pos("Ohne", B)])
        self.assertEqual([(t["broker"], t["isin"]) for t in got], [("Ohne", B)])


class Phone(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_phone_keeps_the_same_rules(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "plugins.test.mjs")], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout[-3000:])


if __name__ == "__main__":
    unittest.main()
