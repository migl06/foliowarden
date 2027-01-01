"""The built interface in a browser, with invented answers in place of a server: what happens when something fails."""
import functools
import os
import shutil
import subprocess
import tempfile
import unittest

from tests import ROOT
import system

FRONTEND = os.path.join(ROOT, "frontend")
VITE = os.path.join(FRONTEND, "node_modules", ".bin", "vite")
CARDS = [{"id": "g", "type": "goal", "span": 2, "opts": {"target": 1000}}, {"id": "l", "type": "latest", "span": 2, "opts": {}}]


def answers():
    return {"/api/lock": {"on": False}, "/api/language": {"choice": "en", "seen": "en"},
            "/api/dashboards": {"depots": {"real": [{"id": "a", "name": "Mine", "cards": CARDS}]}},
            "/api/portfolio": {"summary": {"total_value": 4711.5}, "positions": []},
            "/api/transactions": [None],   # a booking that is nothing: whatever lists bookings fails
            "/api/settings": {"sync_mode": "manual"}, "/api/sync/device/status": {"devices": []}}


@functools.cache
def built():
    """The folder with the built interface, one per process. Vite refuses a second build of the project at the same time, so
    test processes running side by side take turns."""
    out = tempfile.TemporaryDirectory()
    with open(os.path.join(FRONTEND, "package.json")) as turn:
        system.lock(turn)
        done = subprocess.run([shutil.which("npx"), "--no-install", "vite", "build", "--outDir", out.name, "--emptyOutDir"], cwd=FRONTEND,
                              capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(f"vite build failed: {done.stderr[-2000:]}")
    return out


class BuiltApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise unittest.SkipTest("playwright not installed")
        if not (os.path.exists(VITE) or os.path.exists(os.path.join(ROOT, "node_modules", ".bin", "vite"))) or not shutil.which("npx"):
            raise unittest.SkipTest("frontend packages not installed")
        cls.out = built()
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


class BrokerBanner(BuiltApp):
    def test_it_says_how_the_connection_was_tested(self):
        for live, words in (({"dry_run": True, "tested": "fake"}, "never at the bank"), ({"dry_run": True, "tested": None}, "names no test"),
                            ({"dry_run": False, "tested": "simulation"}, "bank's test system"), ({"dry_run": False, "tested": "real"}, "real orders before"),
                            ({"dry_run": True}, "not sent to the broker.")):      # a PC with an older version
            with self.subTest(live):
                page = self.open({"/api/health": {"ok": True, "live": {"configured": True, "killed": False, **live}}})
                banner = page.get_by_role("status").filter(has_text="depot")
                self.assertIn(words, banner.first.inner_text())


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


TAX = {"country": "de", "countries": ["de"], "questions": ["allowance", "church"], "church": None, "rate": None, "allowance": 1000,
       "legal_allowance": {"single": 1000, "joint": 2000}, "states": [{"id": "BY", "name": "Bayern", "percent": 8}], "sources": [], "checked_until": 2026,
       "kinds": [{"id": k, "free": 0} for k in ("stock", "other", "private_sale")],
       "papers": [{"isin": "XX1", "name": "Muster Silver ETC", "kind": "other", "by": "unclear"}, {"isin": "XX2", "name": "Muster AG", "kind": "stock", "by": "name"}]}


class TaxDetails(BuiltApp):
    def test_answers_are_sent_and_old_choices_taken_over(self):
        page = self.open({"/api/transactions": [BOOKING], "/api/tax/settings": TAX, "/api/tax/yearly": {"years": [], "rate_percent": 26.375, "missing": []},
                          "/api/tax/lots": {"positions": []}, "/api/portfolio/closed-trades": {"summary": {}, "closed_trades": []}})
        page.evaluate("() => localStorage.setItem('depot.holding', JSON.stringify({ XX1: 'yes', XX2: 'no' }))")
        page.reload()
        page.get_by_role("button", name="Trades").click()
        page.get_by_role("button", name="Taxes & allowance").click()
        page.get_by_role("button", name="Tax details").click()
        page.get_by_label("Church tax").select_option("BY")
        page.get_by_label("Kind of security: Muster AG").select_option("private_sale")
        page.get_by_role("button", name="Married couple").click()
        page.wait_for_function("() => localStorage.getItem('depot.holding') === null")
        sent = [body for path, body in self.posts if path == "/api/tax/settings"]
        self.assertCountEqual(sent, [{"kinds": {"XX1": "private_sale", "XX2": None}}, {"church": "BY"}, {"kinds": {"XX2": "private_sale"}}, {"allowance": 2000}])


    def test_new_profiles_are_shown_before_they_count(self):
        evil = "<img src=x onerror=\"document.title='owned'\"> (https://www.boe.es/)"
        found = {"country": "it", "year": 2027, "version": 3, "checked": False, "sha256": "a" * 64, "changes": [
            {"path": "rate.income", "old": 25, "new": 26}, {"path": "rate.scale.6000", "new": 21}, {"path": "rate.church.BY", "name": "Bayern", "old": 8},
            {"path": "kinds.private_sale.pot", "old": "other", "new": None}, {"path": "pots.gains.losses_against", "new": "same"},
            {"path": "missing", "old": [], "new": ["foreign_tax"]}, {"path": "sources.x", "new": evil}]}
        es = {**TAX, "country": "es", "countries": ["de", "es"], "questions": [], "legal_allowance": None, "states": [],
              "profile": {"year": 2025, "version": 1, "checked": False, "downloaded": False},
              "kinds": [{"id": "stock", "free": 0, "after_years": None}, {"id": "other", "free": 0, "after_years": None}, {"id": "private_sale", "free": 0, "after_years": None}]}
        basis = {"order": "average", "fees": False, "loss_years": 4, "bank_pots": False, "allowance": False, "rate_to": 30, "gains_free": False}
        now = {"rate_percent": 19, "missing": ["wash_sales"], "basis": basis, "country": "es", "checked": False, "unknown_country": None}
        page = self.open({"/api/transactions": [BOOKING], "/api/tax/settings": es, "/api/tax/lots": {"positions": []},
                          "/api/tax/yearly": {"years": [{"year": "2026", "brokers": {}, "pots": {"gains": 5, "other": 0}, "bank_pots": {}, "carry_in": 0, "carry_out": 5,
                                                         "dividends": 0, "exempt": 0, "private_sales": 0, "allowance": 0}], **now},
                          "/api/tax/summary": {"year": 2026, "allowance_total": 0, "allowance_percent": 0, "allowance_remaining": 0, **now},
                          "/api/portfolio/closed-trades": {"summary": {}, "closed_trades": []},
                          "POST /api/tax/profiles/check": (502, {"detail": "no answer"}), "POST /api/tax/profiles/apply": {**es, "profile": {**es["profile"], "version": 3}}})
        page.get_by_role("button", name="Trades").click()
        page.get_by_role("button", name="Taxes & allowance").click()
        page.get_by_role("button", name="Tax details").click()
        self.assertIn("19.00% to 30.00%, rising with the amount. The average purchase price at each broker counts. Fees do not count.", page.inner_text("main"))
        self.assertNotIn("Verlustbescheinigung", page.inner_text("main"))
        box = page.locator("[data-tax-profiles]")
        self.assertIn("Tax profile Spain 2025, version 1 · No person has checked", box.inner_text())
        self.assertEqual([p for p, _ in self.posts if "profiles" in p], [])
        box.get_by_role("button", name="Search for new profiles").click()
        box.get_by_text("no answer").wait_for()
        self.api["POST /api/tax/profiles/check"] = {"found": [found], "refused": [{"country": "fr", "year": 2026, "reason": "checksum"}]}
        box.get_by_role("button", name="Search for new profiles").click()
        new = box.locator("[data-tax-found]")
        new.wait_for()
        for text in ("Italy 2027, version 3", "25.00% → 26.00%", "Church tax Bayern", "Gold and the like: belongs to", "other income → none", evil):
            self.assertIn(text, new.inner_text())
        self.assertIn("France 2026 not taken: The checksum does not match.", box.inner_text())
        self.assertEqual((new.locator("img").count(), page.title() == "owned"), (0, False))
        box.get_by_role("button", name="Use these profiles").click()
        box.get_by_text("version 3").wait_for()
        self.assertEqual(self.posts[-1], ("/api/tax/profiles/apply", {"files": ["a" * 64]}))


BOOKING = {"id": 1, "date": "2026-01-02", "type": "BUY", "name": "Muster AG", "symbol": "MUS", "shares": 1, "price": 2, "amount": 2}


class NewVersion(BuiltApp):
    def test_a_newer_version_is_a_dot_and_a_note(self):
        link = "https://github.com/migl06/foliowarden/releases/tag/v9.0.0"
        newer = {"installed": "0.1.0", "weekly": True, "latest": "9.0.0", "status": "newer", "newer": True, "url": link}
        page = self.open({"/api/update": newer})
        page.locator("[data-settings] [data-update-dot]").wait_for()
        page.locator("[data-settings]").click()
        page.get_by_role("tab", name="App").click()
        self.assertEqual(page.locator("[data-update-newer] a").get_attribute("href"), link)
        self.assertEqual(page.get_by_role("dialog").count(), 0)
        phone = self.open({"/api/update": newer}, phone=True)
        phone.locator("nav [data-update-dot]").wait_for()

    def test_without_one_there_is_no_dot(self):
        for answer in ({}, (500, {}), {"newer": False, "status": "unknown"}):
            page = self.open({"/api/update": answer})
            page.locator("[data-settings]").click()
            page.get_by_role("tab", name="App").wait_for()
            self.assertEqual(page.locator("[data-update-dot]").count(), 0, answer)


class Saving(BuiltApp):
    def test_a_dashboard_the_server_did_not_get_is_sent_again(self):
        page = self.open({"/api/transactions": [BOOKING], "POST /api/dashboards": (500, {})})
        page.locator("[data-edit]").click()
        page.locator('[data-id="l"] [data-remove]').click()
        page.locator("[data-edit]").click()
        notice = page.locator("[data-save-notice]")
        notice.wait_for()
        self.api["POST /api/dashboards"] = {"success": True}
        notice.wait_for(state="detached", timeout=15000)
        cards = [body["dashboards"][0]["cards"] for path, body in self.posts if path == "/api/dashboards"]
        self.assertGreaterEqual(len(cards), 2)
        self.assertEqual([c["id"] for c in cards[-1]], ["g"])

    def test_a_setting_that_was_not_saved_goes_back(self):
        page = self.open({"/api/transactions": [], "POST /api/settings": (403, {"detail": "Not on this computer."})})
        page.get_by_role("button", name="Sync").click()
        chosen, refused = page.get_by_role("button", name="Only by hand"), page.get_by_role("button", name="Every 15 min")
        refused.click()
        page.locator("[data-save-notice]", has_text="Not on this computer.").wait_for()
        # the notice comes first, then the app asks the server for the real setting
        page.locator(r"button.bg-sky-500\/15", has_text="Only by hand").wait_for()
        self.assertIn("bg-sky-500/15", chosen.get_attribute("class"))
        self.assertNotIn("bg-sky-500/15", refused.get_attribute("class"))


class NumberFields(BuiltApp):
    def test_a_threshold_is_read_as_the_region_writes_it(self):
        kind = {"on": True, "app": True, "system": False, "ntfy": False, "value": None}
        kinds = {k: dict(kind) for k in ("buy", "sell", "weight", "market", "alarms", "ki_done", "ki_failed", "safety")}
        kinds.update({k: {**kind, "value": v} for k, v in (("earnings", 1), ("move", 6.5), ("broker", 7))})
        page = self.open({"/api/transactions": [], "/api/language": {"choice": "en", "seen": "en", "region": "DE"}, "/api/notifications": {"kinds": kinds},
                          "/api/alerts/settings": {"alerts_max_weight": "30", "alerts_interval_hours": "2"}})
        page.get_by_role("button", name="Settings").first.click()
        fields = page.locator('input[inputmode="decimal"]')
        fields.first.wait_for()
        self.assertEqual([f.input_value() for f in fields.all()], ["30", "1", "6,5", "7"])

        def saved(n, text):
            self.posts.clear()
            fields.nth(n).fill(text)
            fields.nth(n).blur()
            page.wait_for_timeout(150)
            return [body for path, body in self.posts if path in ("/api/notifications", "/api/alerts/settings")]
        self.assertEqual(saved(2, "7,5"), [{"kinds": {"move": {"value": 7.5}}}])
        self.assertEqual(saved(0, "12,5"), [{"alerts_max_weight": "12.5"}])
        self.assertEqual(saved(2, ""), [{"kinds": {"move": {"value": 0}}}])      # the server takes its default
        self.assertEqual(saved(0, ""), [{"alerts_max_weight": ""}])
        for wrong in ("7,5,0", "viel"):
            self.assertEqual(saved(2, wrong), [], wrong)
            self.assertEqual((fields.nth(2).input_value(), fields.nth(2).get_attribute("aria-invalid")), (wrong, "true"))


class Zoom(BuiltApp):
    def test_the_page_can_be_zoomed_and_no_field_makes_it_zoom_by_itself(self):
        page = self.open({"/api/transactions": [BOOKING], "/api/watchlists": {"lists": []}}, phone=True)
        meta = page.get_attribute('meta[name="viewport"]', "content")
        self.assertNotIn("maximum-scale", meta)
        self.assertNotIn("user-scalable", meta)
        size = """(classes) => { const made = ['input', 'select', 'textarea'].map((tag) => {
            const el = document.body.appendChild(document.createElement(tag)); el.className = classes; return el; });
          const got = made.map((el) => parseFloat(getComputedStyle(el).fontSize)); made.forEach((el) => el.remove()); return got; }"""
        page.locator("header").wait_for()
        self.assertEqual(page.evaluate(size, "text-xs"), [16, 16, 16])
        page.set_viewport_size({"width": 1024, "height": 768})   # a tablet: still a finger
        self.assertEqual(page.evaluate(size, "text-xs"), [16, 16, 16])


class Backups(BuiltApp):
    OLD = {"file": "depot-20260102-080000-auto.db", "time": "2026-01-02T08:00:00", "reason": "auto", "size": 2_400_000, "suspect": True,
           "positions": 2, "transactions": 41, "sim": 3}
    VIEW = {"backups": [OLD, {**OLD, "file": "depot-20260101-080000-x.db", "reason": "<b>x", "positions": None, "transactions": None, "sim": None}],
            "now": {"positions": 3, "transactions": 47, "sim": 5}, "place": {"folder": None, "missing": "plain"}, "password": True}

    def data_page(self, view, **api):
        page = self.open({"/api/backups": view, **api})
        page.get_by_role("button", name="Settings").first.click()
        page.get_by_role("tab", name="Data").click()
        page.locator("[data-backup]").first.wait_for()
        return page

    def test_restoring_asks_with_both_states_and_the_password(self):
        answer = {"file": self.OLD["file"], "problems": [], "positions": 2, "transactions": 41, "sim": 3}
        page = self.data_page(self.VIEW, **{"POST /api/backups/check": answer, "POST /api/backups/restore": (403, {"detail": "wrong word"})})
        row = page.locator(f'[data-backup="{self.OLD["file"]}"]')
        for text in ("41 bookings, 2 positions", "2.4 MB", "automatic", "suspicious"):
            self.assertIn(text, row.inner_text())
        self.assertIn("<b>x", page.locator("[data-backup]").nth(1).inner_text())
        row.get_by_role("button", name="Restore").click()
        ask = page.locator("[data-backup-ask]")
        ask.wait_for()
        for text in ("47 bookings, 3 positions", "41 bookings, 2 positions", "has 5 entries now and 3 afterwards"):
            self.assertIn(text, ask.inner_text())
        self.assertNotIn("/api/backups/restore", [p for p, _ in self.posts])
        button = ask.get_by_role("button", name="Restore")
        self.assertTrue(button.is_disabled())
        ask.locator("input").fill("a word")
        button.click()
        ask.get_by_text("wrong word").wait_for()
        self.assertEqual(ask.locator("input").input_value(), "")
        self.api["POST /api/backups/restore"] = {"file": self.OLD["file"]}
        ask.locator("input").fill("the word")
        with page.expect_navigation():               # the app loads anew
            button.click()
        self.assertEqual(self.posts and [b for p, b in self.posts if p == "/api/backups/restore"][-1], {"file": self.OLD["file"], "password": "the word"})

    def test_a_damaged_backup_is_not_offered(self):
        page = self.data_page(self.VIEW, **{"POST /api/backups/check": {"problems": ["broken page"], "positions": None, "transactions": None, "sim": None}})
        page.locator("[data-backup]").first.get_by_role("button", name="Restore").click()
        page.get_by_text("broken page").wait_for()
        self.assertEqual(page.locator("[data-backup-ask]").count(), 0)

    def test_the_second_place_says_what_is_missing_or_wrong(self):
        page = self.data_page(self.VIEW)
        self.assertEqual(page.locator("[data-place-missing=plain]").count(), 1)
        place = {"folder": "/mnt/stick", "missing": None, "same_disk": True, "running": False, "problem": "not there", "last": None, "stale": True}
        page = self.data_page({**self.VIEW, "place": place})
        text = page.locator("main").inner_text()
        for part in ("not there", "No copy yet", "same disk", "more than 7 days"):
            self.assertIn(part, text)
