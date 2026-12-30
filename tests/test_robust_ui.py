"""The built interface in a browser, with invented answers in place of a server: what happens when something fails."""
import os
import shutil
import subprocess
import tempfile
import unittest

from tests import ROOT

FRONTEND = os.path.join(ROOT, "frontend")
VITE = os.path.join(FRONTEND, "node_modules", ".bin", "vite")
CARDS = [{"id": "g", "type": "goal", "span": 2, "opts": {"target": 1000}}, {"id": "l", "type": "latest", "span": 2, "opts": {}}]


def answers():
    return {"/api/lock": {"on": False}, "/api/language": {"choice": "en", "seen": "en"},
            "/api/dashboards": {"depots": {"real": [{"id": "a", "name": "Mine", "cards": CARDS}]}},
            "/api/portfolio": {"summary": {"total_value": 4711.5}, "positions": []},
            "/api/transactions": [None],   # a booking that is nothing: whatever lists bookings fails
            "/api/settings": {"sync_mode": "manual"}}


class BuiltApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest("playwright not installed")
        if not (os.path.exists(VITE) or os.path.exists(os.path.join(ROOT, "node_modules", ".bin", "vite"))) or not shutil.which("npx"):
            raise unittest.SkipTest("frontend packages not installed")
        cls.out = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.out.cleanup)
        subprocess.run(["npx", "--no-install", "vite", "build", "--outDir", cls.out.name, "--emptyOutDir"], cwd=FRONTEND,
                       check=True, capture_output=True, timeout=300)
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        if not os.path.exists(cls.playwright.chromium.executable_path):
            raise unittest.SkipTest("chromium not installed")
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def open(self, api=None, phone=False):
        """`api` overrides answers: a value, or (status, value); it may be changed while the page is open."""
        self.api = {**answers(), **(api or {})}
        self.posts = []
        context = self.browser.new_context(viewport={"width": 390, "height": 800} if phone else {"width": 1400, "height": 900},
                                           has_touch=phone, is_mobile=phone, service_workers="block")
        self.addCleanup(context.close)
        page = context.new_page()
        page.route("**/*", self.serve)
        page.goto("http://app.test/")
        return page

    def serve(self, route):
        url = route.request.url
        if not url.startswith("http://app.test/"):
            return route.abort()
        path = url[len("http://app.test"):].split("?")[0]
        if path.startswith("/api/"):
            answer = self.api.get(path, {})
            if route.request.method == "POST":
                self.posts.append((path, route.request.post_data_json if route.request.post_data else None))
                answer = self.api.get("POST " + path, answer)
            status, body = answer if isinstance(answer, tuple) else (200, answer)
            return route.fulfill(status=status, json=body)
        file = os.path.join(self.out.name, path.lstrip("/") or "index.html")
        return route.fulfill(path=file) if os.path.isfile(file) else route.fulfill(status=404)


class Crashes(BuiltApp):
    def test_a_broken_card_leaves_the_rest_of_the_dashboard(self):
        page = self.open()
        crash = page.locator('[data-id="l"] [data-crash]')
        crash.wait_for()
        self.assertEqual(page.locator("[data-crash]").count(), 1)
        self.assertIn("€1,000", page.inner_text('[data-id="g"]'))
        crash.locator("summary").click()
        details = crash.locator("pre").inner_text()
        self.assertIn("TypeError", details)
        self.assertIn("LatestWidget", details)     # the build keeps the names
        self.assertNotIn("1000", details)
        self.assertNotIn("http", details)
        crash.get_by_role("button", name="Try again").click()
        crash.wait_for()                           # still broken: the same again, not an empty page

    def test_another_tab_tries_again(self):
        page = self.open()
        page.get_by_role("button", name="Trades").click()
        page.locator("main > [data-crash]").wait_for()
        page.get_by_role("button", name="Watchlist").click()
        page.locator("main > [data-crash]").wait_for(state="detached")
        self.assertTrue(page.locator("header").is_visible())

    def test_outside_the_tabs_the_app_offers_to_reload(self):
        page = self.open({"/api/dashboards": {"depots": {"real": [{"id": "a"}]}}})   # a dashboard without cards
        page.get_by_role("button", name="Reload").wait_for()
        self.assertNotIn("4,711", page.inner_text("body"))
