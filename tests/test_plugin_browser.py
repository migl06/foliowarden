"""The browser steps of a plugin on the PC, against an invented broker on localhost."""
import asyncio
import http.server
import os
import threading
import unittest
from unittest import mock

import paths
import plugin_run
import plugins
from tests.test_plugins import Base

PAGES = {"/login": "<input id=user><button onclick=\"location='/depot'\">Weiter</button>", "/depot": "<table><tr><td>Muster AG<td>4</table>",
         "/away": "<button onclick=\"location='http://localhost:1/x'\">Weg</button>", "/popup": "<script>window.open('/depot')</script>",
         "/file": "%PDF-1.4 invented", "/page": "<a href='/file'>PDF</a>"}


class Portal(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "").encode())

    def log_message(self, *a):
        pass


def _chromium_missing():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            return not os.path.exists(p.chromium.executable_path)
    except Exception:
        return True


@unittest.skipIf(_chromium_missing(), "Chromium für Playwright fehlt")
class Browser(Base):
    def setUp(self):
        super().setUp()
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Portal)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"
        for p in (mock.patch.dict(os.environ, {"DEPOTLIVE_PLUGIN_TEST": "1"}),
                  mock.patch.object(paths, "postbox_dir", lambda: os.path.join(self._dir, "postbox"))):
            p.start()
            self.addCleanup(p.stop)
        plugins.install("musterbroker")

    def run_steps(self, steps):
        async def go():
            token = (await plugin_run.start("musterbroker"))["token"]
            session = plugin_run._session
            try:
                await steps(lambda step, **args: plugin_run.step(token, step, args))
            finally:
                await plugin_run.end(token)
            self.assertIsNone(session.browser)
        asyncio.run(go())

    def test_login_read_and_keep_a_document(self):
        async def steps(do):
            await do("open", url=self.url + "/login")
            await do("fill", selector="#user", value="erika")
            self.assertEqual(await do("eval", script="document.querySelector('#user').value"), "erika")
            await do("click", selector="button:has-text('Weiter')")
            for _ in range(50):
                if (await do("find", selector="td"))["count"]:
                    break
                await asyncio.sleep(0.1)
            self.assertEqual((await do("find", selector="td"))["text"], "Muster AG")
            self.assertEqual((await do("document", url="/page", name="x"))["state"], "other")
            self.assertEqual((await do("document", url="/file", name="../../a b"))["state"], "saved")
            self.assertEqual((await do("document", url="/file", name="../../a b"))["state"], "exists")
        self.run_steps(steps)
        self.assertEqual(os.listdir(os.path.join(self._dir, "postbox")), ["a_b.pdf"])

    def test_a_page_cannot_lead_the_browser_to_another_host(self):
        async def steps(do):
            await do("open", url=self.url + "/away")
            await do("click", selector="button")
            await asyncio.sleep(0.5)
            url = plugin_run._session.page.url
            self.assertTrue(url.startswith(self.url) or url.startswith("chrome-error:"), url)
            with self.assertRaises(plugins.PluginError):
                await do("load", url="http://localhost:1/x")
        self.run_steps(steps)

    def test_an_error_never_quotes_what_was_typed(self):
        async def steps(do):
            await do("open", url=self.url + "/depot")
            plugin_run._session.context.set_default_timeout(300)
            with self.assertRaises(plugins.PluginError) as e:
                await do("fill", selector="#missing", value="73519")
            self.assertNotIn("73519", str(e.exception))
        self.run_steps(steps)


if __name__ == "__main__":
    unittest.main()
