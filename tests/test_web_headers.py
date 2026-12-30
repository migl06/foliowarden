"""The security headers: on every kind of answer, and the built interface works under the policy of its page."""
import base64
import hashlib
import os
import re
from unittest import mock

from fastapi.testclient import TestClient

import appconfig
import key_page
import main
import sealed
import web_headers
from tests import ROOT, test_robust_ui
from tests.support import TempDb

FIXED = {"x-frame-options": "SAMEORIGIN", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
         "cross-origin-opener-policy": "same-origin", "cross-origin-resource-policy": "same-origin"}
HTML = {"Accept": "text/html"}


class Headers(TempDb):
    def setUp(self):
        super().setUp()
        dist = os.path.join(self._dir, "dist")
        os.makedirs(dist)
        for name in ("index.html", "icon.svg"):
            with open(os.path.join(dist, name), "w") as f:
                f.write("<p>invented</p>")
        self.patch(main, "DIST_DIR", dist)
        self.patch(appconfig, "redirect_host", lambda host: None)
        self.client = TestClient(main.app, base_url=f"http://localhost:{main.PORT}", raise_server_exceptions=False, follow_redirects=False)

    def patch(self, *args):
        p = mock.patch.object(*args)
        p.start()
        self.addCleanup(p.stop)

    def check(self, status, method, path, policy=web_headers.FRAMES, **options):
        r = self.client.request(method, path, **options)
        self.assertEqual(r.status_code, status, f"{method} {path}: {r.text[:200]}")
        self.assertEqual({k: r.headers.get_list(k) for k in FIXED}, {k: [v] for k, v in FIXED.items()}, path)
        self.assertEqual(r.headers.get_list("content-security-policy"), [policy], path)
        return r

    def test_the_page(self):
        for method, path in (("GET", "/"), ("HEAD", "/"), ("GET", "/index.html"), ("GET", "/any/view")):
            self.check(200, method, path, web_headers.PAGE)

    def test_files_api_and_refusals(self):
        self.check(200, "GET", "/icon.svg")
        self.check(404, "GET", "/assets/missing.js") if os.path.exists(main.assets_dir) else None
        self.check(200, "GET", "/api/language")
        self.check(404, "GET", "/api/unknown")
        self.check(404, "GET", "/.well-known/oauth-protected-resource")
        self.check(405, "DELETE", "/api/language")
        self.check(422, "POST", "/api/settings", json={"sync_mode": []})
        self.check(403, "POST", "/api/settings", json={}, headers={"Origin": "https://evil.example"})
        self.check(400, "GET", "/", headers={"Host": "evil.example"})
        self.check(200, "OPTIONS", "/api/settings", headers={"Origin": main._LOCAL_ORIGINS[0], "Access-Control-Request-Method": "POST"})
        self.assertIn("error", self.check(401, "POST", "/mcp", json={}).json())

    def test_an_unexpected_error(self):
        self.patch(sealed, "documents", mock.Mock(side_effect=RuntimeError("invented")))
        self.check(500, "GET", "/api/documents")

    def test_a_pdf_and_the_way_to_the_own_name(self):
        path = os.path.join(self._dir, "Kauf.pdf")
        with open(path, "wb") as f:
            f.write(b"%PDF-1.4")
        self.patch(sealed, "documents", lambda: [sealed.File(path, sealed.DOCUMENT, "Kauf.pdf")])
        self.check(200, "GET", "/api/documents/open?name=Kauf.pdf")
        self.patch(appconfig, "redirect_host", lambda host: "own.localhost")
        self.check(307, "GET", "/", headers=HTML)

    def test_locked_app_and_closed_data(self):
        self.assertEqual(self.client.post("/api/lock/on", json={"password": "erfundenes Wort 1"}).status_code, 200)
        self.client.cookies.clear()
        self.check(401, "GET", "/api/portfolio")
        problem = mock.Mock(text=lambda lang: "invented")
        self.patch(key_page, "_page", lambda problem, lang: "<p>invented</p>")
        with mock.patch.dict(key_page._state, problem=problem):
            self.check(503, "GET", "/", headers=HTML)       # its own, stricter policy stands in the page
            self.check(503, "GET", "/api/portfolio")


class Policy(TempDb):
    def test_scripts(self):
        rules = dict(r.split(" ", 1) for r in web_headers.PAGE.split("; "))
        self.assertNotIn("unsafe", web_headers.PAGE)
        with open(os.path.join(ROOT, "frontend", "src", "plugins", "sandbox.js"), encoding="utf-8") as f:
            script = re.search(r"<script>(.*?)</script>", f.read(), re.S)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertEqual(rules["script-src"], f"'self' 'sha256-{digest}'", "PLUGIN_FRAME in web_headers.py has to follow sandbox.js")


PLUGIN = {"id": "musterbank", "name": "Musterbank", "monogram": "MB", "version": "1.0.0", "status": "verified", "description": {"en": "Invented"}}


class InTheBrowser(test_robust_ui.BuiltApp):
    def serve(self, route):
        fulfill = route.fulfill
        url = route.request.url
        if url.startswith(("https://www.tradingview-widget.com/", "https://assets.parqet.com/", "https://data-api.ecb.europa.eu/")):
            self.outside.add(url.split("/")[2])
            return fulfill(status=200, content_type="text/html", body="invented chart")
        if url == "http://app.test/":
            route.fulfill = lambda **o: fulfill(headers={"Content-Security-Policy": web_headers.PAGE, "Content-Type": "text/html"}, **o)
        return super().serve(route)

    def watch(self, api):
        self.outside, blocked = set(), []
        page = self.open(api)
        page.on("console", lambda m: blocked.append(m.text) if "Content Security Policy" in m.text else None)
        return page, blocked

    def test_logo_chart_and_comparison_from_outside(self):
        position = {"id": 1, "name": "Muster AG", "symbol": "MUS", "isin": "XX0000000001", "broker": "Musterbank", "shares": 2, "buy_price": 10,
                    "current_price": 12, "total_value": 24, "total_cost": 20, "profit_loss_amount": 4, "profit_loss_percent": 20}
        depot = {"summary": {"total_value": 24}, "positions": [position]}
        page, blocked = self.watch({"/api/transactions": [test_robust_ui.BOOKING], "/api/portfolio": depot, "/api/portfolio/refresh-prices": depot,
                                    "/api/stock-analysis/MUS": {"symbol": "MUS", "name": "Muster AG", "price": 12, "chart_points": []}})
        page.get_by_role("button", name="Positions").click()
        page.get_by_text("Muster AG").locator("visible=true").first.click()
        page.get_by_role("button", name="TradingView").first.click()
        page.frame_locator('iframe[title^="TradingView"]').get_by_text("invented chart").wait_for()
        page.evaluate("() => fetch('https://data-api.ecb.europa.eu/x', { mode: 'no-cors' })")
        self.assertEqual(self.outside, {"www.tradingview-widget.com", "assets.parqet.com", "data-api.ecb.europa.eu"})
        self.assertEqual(blocked, [])

    def test_a_plugin_runs_and_a_foreign_script_does_not(self):
        page, blocked = self.watch({
            "/api/transactions": [], "/api/plugins": {"installed": [PLUGIN]},
            "/api/plugins/musterbank/code": {
                "code": "definePlugin({ fetch: async (fw) => { await fw.page.load('x'); return { positions: [{ name: fw.lang }] }; } });"},
            "POST /api/plugins/musterbank/start": {"token": "t", "platform": "pc"},
            "POST /api/plugins/run/t/step/load": {"result": "x"},
            "POST /api/plugins/run/t/finish": {"message": "Two bookings, all invented"}})
        page.get_by_role("button", name="Sync").click()
        page.locator('[data-broker="musterbank"] button').first.click()
        page.get_by_text("Two bookings, all invented").wait_for()
        self.assertIn(("/api/plugins/run/t/finish", {"positions": [{"name": "en"}], "transactions": []}), self.posts)
        self.assertEqual(blocked, [])
        page.evaluate("""() => { const s = document.createElement('script'); s.textContent = 'window.foreign = 1'; document.body.append(s);
            document.body.insertAdjacentHTML('beforeend', '<img src="data:," onerror="window.foreign = 1">'); }""")
        page.wait_for_timeout(300)
        self.assertIsNone(page.evaluate("() => window.foreign ?? null"))
        self.assertEqual(len(blocked), 2)
