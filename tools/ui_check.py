#!/usr/bin/env python3
"""Opens every view of the built app in every language, on a wide and on phone screens, with the invented depot.

    cd frontend && npm run build && cd ..
    .venv/bin/python tools/ui_check.py [folder for screenshots] [--phone] [--lang de,en] [--view 'real/trades*'] [--currency CHF]
                                 [--region CH] [--size 360@130]

Phone screens are 360 and 412 px wide, and 360 px with the text enlarged to 130 % the way Android's WebView does it; there the
app is also opened in its own phone mode (?local=1), empty and with the depot. It reports German texts in the other languages,
whatever reaches beyond the screen or is blocked by the page's content policy, and on the phone: overlapping or cut off text,
text beside its card, shortened numbers, text under the fixed bars, small buttons and links and small text (ui_layout.js). Every
test server gets its own data and home folder, no internet, and stand-ins for
programs that would reach outside (claude, systemctl, notify-send).

--currency shows the amounts in another currency, with invented rates; what is wider than in euro then shows.
--view takes a name as printed, or its beginning, or a pattern with *: 'real/settings', 'local/*', '*/stock*'.
"""
import argparse
import json
import math
import multiprocessing
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import date, timedelta
from fnmatch import fnmatchcase

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("DEPOTLIVE_PORT") or 8650)
URL = f"http://127.0.0.1:{PORT}"
LOCALES = os.path.join(ROOT, "frontend", "src", "locales")
# width, height, text size
SIZES = {"360": (360, 780, 1.0), "412": (412, 915, 1.0), "360@130": (360, 780, 1.3), "wide": (1280, 900, 1.0)}
with open(os.path.join(ROOT, "tools", "ui_layout.js"), encoding="utf-8") as _f:
    LAYOUT = _f.read()
# the tabs in the order of their buttons (App.jsx: TABS, PHONE_TABS)
BAR = {"real": ["dashboard", "positions", "trades", "watchlist"], "sim": ["dashboard", "positions", "trades", "agent"]}
MORE = {"real": ["structure", "research", "sync", "settings"], "sim": ["structure", "watchlist", "research", "settings"]}
WIDE_TABS = {"real": ["dashboard", "positions", "trades", "structure", "watchlist", "research", "sync"],
             "sim": ["dashboard", "positions", "trades", "structure", "watchlist", "research", "agent"]}
for _tabs in (BAR, MORE, WIDE_TABS):
    _tabs["regel"] = _tabs["sim"]
# invented entries, so that the plugin shop and one of its pages have something to show
PLUGINS = {"plugins": [{"id": i, "name": name, "monogram": name[:2].upper(), "version": "1.0.0", "api": 1, "sha256": "0" * 64,
                        "hosts": [f"{i}.example"], "status": status, "description": {
                            "de": "Ruft Bestände und Umsätze deiner erfundenen Bank ab. Nur zum Ansehen, mit einer etwas längeren Beschreibung.",
                            "en": "Fetches holdings and bookings of your invented bank. Only to look at, with a somewhat longer description.",
                            "fr": "Récupère les positions et les opérations de votre banque inventée. Seulement pour voir, avec une description plus longue.",
                            "es": "Obtiene las posiciones y los movimientos de tu banco inventado. Solo para mirar, con una descripción algo más larga."}}
                       for i, name, status in (("musterbank", "Musterbank Direkt", "verified"), ("beispiel-broker", "Beispiel Broker", "unverified"))]}
# buttons that switch what a page shows
SUBTABS = {"settings": "main [role=tab]", "trades": '[data-ki="view:trades"] .overflow-x-auto > button',
           "research": "main div.border-b.pb-3 > button", "stock": "main div.border-b.pb-3 > button",
           "watchlist": "main div.w-fit.rounded-xl > button"}

# the simulation's runs, with made-up prices: nothing is asked from outside
SEED = """
import sys
sys.path.insert(0, sys.argv[1])
import database, simulation
simulation.init_sim_tables()
simulation.market_open = lambda *a, **k: True
simulation.tick = lambda *a, **k: None
price = [100.0]
simulation._live = simulation._tradable_quote = lambda *a, **k: {"price": price[0], "ts": None, "source": "Test"}
simulation._metrics = lambda s: {"vol_1y_pct": 20.0, "atr_pct": 1.5, "rsi": 55.0, "uptrend": True}
for book in ("ki", "regel"):
    with simulation.use_book(book):
        simulation.start()
        symbols = iter(simulation._uni(simulation.default_rules()))
        bought = []
        for sym in symbols:
            try:
                simulation.buy(sym, 1500, stop_loss_pct=8, reason="Test purchase with invented prices.")
                bought.append(sym)
            except simulation.SimError as e:
                print(e)
            if len(bought) == 3:
                break
        if bought:
            price[0] = 112.0   # only a gain may be sold
            simulation.sell(bought[0], reason="Test sale with invented prices.")
            price[0] = 100.0
        simulation.note("A test note with invented content.")
"""

# every text a person can see or hear, and what sticks out on the right
READ = """() => {
  const shown = (el) => el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  const texts = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walk.nextNode(); n; n = walk.nextNode())
    if (n.nodeValue.trim() && n.parentElement && !n.parentElement.closest('script, style') && shown(n.parentElement)) texts.push(n.nodeValue.trim());
  for (const el of document.querySelectorAll('[title], [placeholder], [aria-label], [alt]'))
    if (shown(el)) for (const a of ['title', 'placeholder', 'aria-label', 'alt']) if (el.getAttribute(a)) texts.push(el.getAttribute(a));
  for (const el of document.querySelectorAll('svg title')) texts.push(el.textContent);
  const wide = [];
  const width = document.documentElement.clientWidth;
  const clipped = (el) => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') return true; return false; };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width && r.right > width + 1 && !clipped(el) && shown(el)) wide.push(`${el.tagName.toLowerCase()} "${el.innerText?.slice(0, 50)}" +${Math.round(r.right - width)}px`);
  }
  // a word that does not fit its button or cell
  for (const el of document.querySelectorAll('button, th, td, label, h1, h2, h3, h4, span, a')) {
    const s = getComputedStyle(el);
    if (shown(el) && el.clientWidth && el.scrollWidth > el.clientWidth + 1 && s.textOverflow !== 'ellipsis' && s.overflowX === 'visible' && el.innerText)
      wide.push(`${el.tagName.toLowerCase()} "${el.innerText.slice(0, 50)}" text +${el.scrollWidth - el.clientWidth}px`);
  }
  // the label in the middle of the ring must not reach into the ring (its hole is 0.66 of the radius)
  for (const el of document.querySelectorAll('[data-ring-label] > span')) {
    const box = el.parentElement.getBoundingClientRect(), range = document.createRange();
    range.selectNodeContents(el);
    if (shown(el) && [...range.getClientRects()].some((r) => Math.hypot(Math.max(box.left + box.width / 2 - r.left, r.right - box.left - box.width / 2), Math.max(box.top + box.height / 2 - r.bottom, r.top - box.top - box.height / 2, 0)) > box.width * .33))
      wide.push(`ring label "${el.innerText.slice(0, 50)}" reaches into the ring`);
  }
  const nav = document.querySelector('header nav');
  if (nav && shown(nav)) {
    const next = nav.nextElementSibling.getBoundingClientRect();
    const over = Math.round(Math.max(...[...nav.children].map((b) => b.getBoundingClientRect().right)) - next.left);
    if (over > 0) wide.push(`header: the tabs reach ${over}px under the figures`);
  }
  // licence texts name their authors, umlauts included
  const licences = !!document.querySelector('main [role=tab][aria-selected=true] svg.lucide-scale');
  return { texts, licences, wide: [...new Set(wide)].slice(0, 40) };
}"""

# fonts as Android's textZoom makes them: the text grows, the layout does not
ZOOM = """(factor) => {
  const all = [...document.querySelectorAll('body, body *')].filter((el) => el.style);
  const was = all.map((el) => { const s = getComputedStyle(el); return [parseFloat(s.fontSize), s.lineHeight]; });
  window.__zoomed = all.map((el) => [el, ['font-size', 'line-height'].map((p) => [p, el.style.getPropertyValue(p), el.style.getPropertyPriority(p)])]);
  all.forEach((el, i) => {
    el.style.setProperty('font-size', `${was[i][0] * factor}px`, 'important');
    if (was[i][1] !== 'normal') el.style.setProperty('line-height', `${parseFloat(was[i][1]) * factor}px`, 'important');
  });
}"""
# a chart that notices the larger text draws some of its words anew, which then have to grow as well
ZOOM_NEW = """(factor) => {
  const known = new Set((window.__zoomed || []).map(([el]) => el));
  for (const el of document.querySelectorAll('svg text')) {
    if (known.has(el)) continue;
    window.__zoomed.push([el, [['font-size', el.style.getPropertyValue('font-size'), el.style.getPropertyPriority('font-size')]]]);
    el.style.setProperty('font-size', `${parseFloat(getComputedStyle(el).fontSize) * factor}px`, 'important');
  }
}"""
UNZOOM = """() => {
  for (const [el, props] of window.__zoomed || [])
    for (const [p, value, priority] of props) value ? el.style.setProperty(p, value, priority) : el.style.removeProperty(p);
  window.__zoomed = [];
}"""

# no movement while looking, and no messages that come and go by themselves
CALM = """
window.__changed = performance.now();
new MutationObserver(() => { window.__changed = performance.now(); }).observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
addEventListener('DOMContentLoaded', () => {
  const style = new CSSStyleSheet();   // a style element would be against the policy of the page
  style.replaceSync('*, *::before, *::after { transition: none !important; animation-duration: 1ms !important; animation-delay: 0s !important; }'
    + '.celebrate, div.fixed.right-4.z-\\\\[60\\\\] { display: none !important; }');
  document.adoptedStyleSheets.push(style);
});
"""
QUIET = """() => performance.now() - window.__changed > 180
  && ![...document.querySelectorAll('.animate-spin, .animate-pulse')].some((el) => el.checkVisibility())"""
# something lies over the page that scrolling would close or not reach
POPUP = """() => [...document.querySelectorAll('dialog[open], [role=dialog], [role=listbox], [role=menu]')].some((el) => el.checkVisibility())
  || [...document.querySelectorAll('div.fixed.inset-0')].some((el) => el.checkVisibility() && getComputedStyle(el).pointerEvents !== 'none')"""
# scrolls the boxes of what lies on top to their end (and back)
SCROLL_POPUP = """(end) => {
  for (const el of document.querySelectorAll('dialog[open] *, dialog[open], [role=dialog] *, [role=dialog], div.fixed *'))
    if (el.scrollHeight > el.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(el).overflowY)) el.scrollTop = end ? el.scrollHeight : 0;
}"""
# the licence page holds hundreds of texts: the first ones stand for all
DETAILS = 25
OPEN_FOLDS = """(DETAILS) => {
  let n = 0;
  for (const b of document.querySelectorAll('main button[aria-expanded=false]:not([aria-haspopup])'))
    if (b.querySelector('svg.lucide-chevron-down, svg.lucide-chevron-right') && b.checkVisibility()) { b.click(); n++; }
  [...document.querySelectorAll('main details')].slice(0, DETAILS).forEach((d) => { d.open = true; });
  return n;
}"""

GERMAN = re.compile(r"[äöüÄÖÜß]|\b(und|der|das|nicht|mit|für|von|ist|eine?n?|auf|bei|noch|kein\w*|Kurs\w*|Aktien?|Gewinn\w*|Verlust\w*"
                    r"|heute|gesamt|Stück|Kauf\w*|Verkauf\w*|Uhr|Wert|Tage\w*|Monat\w*|Jahr\w*|oder|wird|sind|nur|dein\w*)\b|\bab (?=[€\d])")


def _german_texts():
    """German texts that are not also the text of another language."""
    all_texts = {}
    for name in os.listdir(LOCALES):
        if name.endswith(".json"):
            with open(os.path.join(LOCALES, name), encoding="utf-8") as f:
                all_texts[name[:-5]] = {v for k, x in json.load(f).items() if k != "_meta" for v in (x.values() if isinstance(x, dict) else [x])}
    return all_texts


def _allowed(names):
    """Names and the user's own words, which stay in every language."""
    own = names + ["Deutsch", "Français", "Español", "English", "Beispieldaten", "Watching (Demo)", "Sparerpauschbetrag", "Abgeltungsteuer",
                   "Verlustbescheinigung", "Echtgeld-Anbindung", "Handelsprofil", "SIX Zürich", "Demo World Equity ETF",
                   # the invented trading profile: its instructions are the user's own words
                   "Erfundene Anweisung für die Tests. Das Depot ist Spielgeld.", "Führe die Beispielrunde durch.","Münchener Rück", "Münchner Rück", "Düsseldorf"]
    return re.compile("|".join(re.escape(x) for x in sorted(own, key=len, reverse=True)))


def invented_rates(ccy):
    """A rate for every working day of three years, rising and falling; the ones of the ECB are not asked for."""
    base, today = {"JPY": 160.0, "HUF": 400.0, "KRW": 1600.0, "USD": 1.1, "GBP": 0.85}.get(ccy, 0.95), date.today()
    days = [today - timedelta(days=n) for n in range(1100, -1, -1)]
    return [[d.isoformat(), round(base * (1 + 0.08 * math.sin(d.toordinal() / 90)), 4)] for d in days if d.weekday() < 5]


def post(path, body):
    req = urllib.request.Request(URL + path, json.dumps(body).encode(), {"Content-Type": "application/json", "Origin": URL})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.read()


def start(tmp, online=False, seed=SEED, extra=None):
    home, data, stubs = (os.path.join(tmp, x) for x in ("home", "data", "bin"))
    os.makedirs(home)
    os.makedirs(stubs)
    for name in ("claude", "systemctl", "systemd-run", "notify-send", "xdg-open"):
        with open(os.path.join(stubs, name), "w") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(os.path.join(stubs, name), 0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DEPOTLIVE_", "XDG_"))}
    env.update(HOME=home, PATH=f"{stubs}:{env['PATH']}", DEPOTLIVE_HOME=data, DEPOTLIVE_PORT=str(PORT), DEPOTLIVE_PLAINTEXT="1", **(extra or {}))
    if not online:   # prices of the comparisons are the only thing the demo would ask for
        env.update(http_proxy="http://127.0.0.1:9", https_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9",
                   HTTPS_PROXY="http://127.0.0.1:9", no_proxy="127.0.0.1,localhost")
    backend = os.path.join(ROOT, "backend")
    subprocess.run([sys.executable, os.path.join(backend, "demo.py"), "--home", data], env=env, check=True, capture_output=True)
    shutil.copytree(os.path.join(ROOT, "tests", "profil"), os.path.join(data, "profil"))
    with open(os.path.join(data, "app.json"), "w") as f:
        json.dump({"host": "localhost"}, f)   # the pages stay at 127.0.0.1 instead of moving to the app's own name
    subprocess.run([sys.executable, "-c", seed, backend], env=env, check=True)
    log = open(os.path.join(tmp, "server.log"), "w")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT)],
                              cwd=backend, env=env, stdout=log, stderr=log)
    for _ in range(100):
        time.sleep(0.2)
        if server.poll() is not None:
            break
        try:
            urllib.request.urlopen(URL + "/api/language", timeout=2)
            return server
        except OSError:
            pass
    server.kill()
    sys.exit(f"The server did not start, see {log.name}")


def get(path):
    with urllib.request.urlopen(URL + path, timeout=10) as r:
        return json.load(r)


def dashboard_tools(page, wide, get=None, post=None):
    """The dashboard's own tools: a second dashboard with AI cards, the AI field, editing, the menus, an empty one."""
    def click(selector, ms=500):
        page.locator(selector).first.click()
        page.wait_for_timeout(ms)

    get, post = get or globals()["get"], post or globals()["post"]
    page.evaluate("() => localStorage.setItem('depot.account', 'real')")
    before = get("/api/dashboards")["depots"]["real"]
    blocks = {b["id"]: b["card"] for b in globals()["get"]("/api/ki/blocks")["blocks"]}
    cards = [{"id": f"ui{i}", "type": "ki", "span": c.get("width") or 2, "height": 0, "ki": c}
             for i, c in enumerate(list(blocks.values())[::5][:6])]
    post("/api/dashboards", {"depot": "real", "dashboards": before + [{"id": "ui-ki", "name": "Test", "cards": cards}]})
    page.reload()
    page.wait_for_timeout(2500)
    click("[data-board=ui-ki]", 1500)
    yield "board-ai"
    if wide:
        click("[data-ki-chat] button")
        click("[data-ki-chat] button[aria-pressed=false]")
        click("[data-ki-chat] form button:has(svg.lucide-layout-grid)")
        yield "board-blocks"

        def proposal(route):   # a proposal of the AI, made up: one card goes, one comes
            sent = route.request.post_data_json["cards"]
            made = {"id": "ui-new", "type": "upcoming", "span": 2, "opts": {}}
            route.fulfill(json={"status": "done", "message": "", "cannot": "", "cards": sent[1:] + [made], "changed": [], "data": {}, "groups": []})

        page.route("**/api/ki/ask", proposal)
        page.locator("[data-ki-chat] form textarea").fill("Test")
        click("[data-ki-chat] form button:has(svg.lucide-send)", 900)
        yield "board-preview"
        click("[data-discard]")
        click("[data-ki-chat] button[aria-label]:has(svg.lucide-x)")
        page.unroute("**/api/ki/ask")
    click("[data-edit]")
    yield "board-edit"
    click("main [role=toolbar] button", 900)   # "+ card"
    yield "board-pick"
    page.keyboard.press("Escape")
    menus = page.locator("main button[aria-haspopup=menu]")
    for name, menu in (("board-menu", menus.first), ("board-new", menus.last)):
        menu.click()
        page.wait_for_timeout(300)
        yield name
        page.keyboard.press("Escape")
    menus.last.click()
    click("main [role=menuitem]", 900)   # an empty one
    yield "board-empty"
    post("/api/dashboards", {"depot": "real", "dashboards": before})


def wide_views(page):
    """Walks through the app on a wide screen; yields a name for every state worth looking at."""
    def settle(ms=700):
        page.wait_for_timeout(ms)

    def inner(name):
        yield name
        tabs = page.locator("main [role=tab]")
        for i in range(tabs.count()):
            if i < tabs.count() and tabs.nth(i).is_visible():
                tabs.nth(i).click()
                settle()
                yield f"{name}.{i}"

    for account in ("real", "sim", "regel"):
        page.evaluate("a => localStorage.setItem('depot.account', a)", account)
        page.reload()
        settle(2500)
        buttons = page.locator("header nav button")
        for i in range(buttons.count()):
            buttons.nth(i).dispatch_event("click")   # also when something lies over it, which READ reports
            settle()
            tab = WIDE_TABS[account][i] if i < len(WIDE_TABS[account]) else str(i)
            yield from inner(f"{account}/{tab}")
        page.locator("header [data-settings]").click()   # on the phone it is one of the entries behind "Mehr"
        settle()
        yield from inner(f"{account}/settings")
        page.locator("header button[aria-haspopup=listbox]").first.click()
        settle(300)
        yield f"{account}/menu.account"
        page.keyboard.press("Escape")

    for name in dashboard_tools(page, True):
        yield f"real/dashboard.{name}"

    # the question field, the alerts behind the bell and the view of one stock
    page.evaluate("() => localStorage.setItem('depot.account', 'real')")
    page.reload()
    settle(2500)
    page.keyboard.press("Control+k")
    settle()
    yield "real/ask"
    page.keyboard.press("Escape")
    bell = page.locator("header button:has(svg.lucide-bell), header button:has(svg.lucide-bell-ring)")
    if bell.count():
        bell.first.click()
        settle()
        yield "real/signals"
        page.reload()
        settle(2500)
    page.locator("header nav button").nth(1).click()
    settle()
    page.get_by_text("Northlight Energy").locator("visible=true").first.click()
    settle(2500)
    yield from inner("real/stock")


class Phone:
    """Walks through the app on a phone screen. `local` is the app's own phone mode, which answers inside the page."""

    def __init__(self, page, words, wanted, local, notes):
        self.page, self.words, self.wanted, self.local, self.notes = page, words, wanted, local, notes
        self.prefix = "local/" if local else ""
        self.account = "real"

    # -- moving around
    def settle(self, ms=60):
        from playwright.sync_api import TimeoutError as Slow
        self.page.wait_for_timeout(ms)
        try:
            self.page.wait_for_function(QUIET, timeout=3000, polling=50)
        except Slow:
            pass

    def click(self, what, ms=60):
        (self.page.locator(what) if isinstance(what, str) else what).first.click()
        self.settle(ms)

    def button(self, key, inside="main"):
        return self.page.locator(f"{inside} button:visible", has_text=self.words[key])

    def api(self, path, body=None):
        if not self.local:
            return get(path) if body is None else post(path, body)
        return self.page.evaluate("""async ([path, body]) => {
          const r = await fetch(path, body == null ? {} : { method: 'POST', body: JSON.stringify(body) });
          if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`);
          return r.json();
        }""", [path, body])

    def reload(self):
        self.page.reload()
        self.settle(500)

    def home(self, account, tab=None):
        self.account = account
        self.page.evaluate("a => localStorage.setItem('depot.account', a)", account)
        self.reload()
        if tab:
            self.tab(tab)

    def tab(self, tab):
        bar = self.page.locator("body > div nav.fixed button")
        if tab in BAR[self.account]:
            self.click(bar.nth(BAR[self.account].index(tab)))
        else:
            self.click(bar.last)
            self.click(self.page.locator("button[data-nav]").nth(MORE[self.account].index(tab)))

    def folds(self):
        for _ in range(3):
            if not self.page.evaluate(OPEN_FOLDS, DETAILS):
                return
            self.settle()

    def inner(self, name, tab):
        """The view and what its own tabs show."""
        self.folds()
        yield name
        if tab not in SUBTABS:
            return
        tabs = self.page.locator(SUBTABS[tab])
        for i in range(1, tabs.count()):
            self.click(tabs.nth(i))
            self.folds()
            icon = tabs.nth(i).evaluate("b => b.querySelector('svg')?.getAttribute('class')?.match(/lucide-([a-z0-9-]+)/)?.[1] || ''")
            yield f"{name}.{icon or i}"

    def part(self, name, steps):
        """One stretch of the tour; what cannot be reached is named at the end instead of stopping everything."""
        from playwright.sync_api import Error
        name = self.prefix + name
        if not self.wanted.may(name):
            return
        try:
            for sub in steps(name):
                yield sub
        except Error as e:
            self.notes.append(f"{name}: {str(e).splitlines()[0]}")

    def after(self, account, tab, *actions):
        """A part that opens a tab, does something there and looks once."""
        def steps(name):
            self.home(account, tab)
            for act in actions:
                act()
            yield name
        return steps

    # -- the tour
    def views(self):
        if self.local:
            yield from self.empty()
        for account in ("real", "sim", "regel"):
            for tab in BAR[account] + MORE[account]:
                yield from self.part(f"{account}/{tab}", self.page_of(account, tab))
            yield from self.part(f"{account}/menu", lambda name: self.menus(account, name))
        yield from self.dashboard()
        yield from self.watchlist()
        yield from self.others()

    def page_of(self, account, tab):
        def steps(name):
            self.home(account, tab)
            yield from self.inner(name, tab)
        return steps

    def empty(self):
        """The phone app before anything was brought over, then with the demo depot."""
        for account in ("real", "sim"):
            for tab in BAR[account] + MORE[account]:
                if tab != "settings":
                    yield from self.part(f"empty/{account}/{tab}", self.after(account, tab))
        done = self.api("/api/backup/import", get("/api/backup/export"))
        if not done.get("success"):
            self.notes.append(f"local: the demo depot was not imported: {done}")

    def menus(self, account, name):
        self.home(account)
        buttons = self.page.locator("header button[aria-haspopup=listbox]")
        for i, menu in enumerate(["account", "refresh"]):
            self.click(buttons.nth(i))
            yield f"{name}.{menu}"
            self.click(buttons.nth(i))
        self.click(self.page.locator("body > div nav.fixed button").last)
        more = self.page.locator("button[data-nav]").count()
        if more != len(MORE[account]):
            self.notes.append(f"{name}: {more} entries behind the last button, expected {len(MORE[account])}: update MORE")
        yield f"{name}.more"

    def dashboard(self):
        page = self.page
        before = []

        def keep():
            before.append(self.api("/api/dashboards")["depots"].get("real") or [])

        def custom(name):
            self.home("real", "dashboard")
            keep()
            self.click("[data-range=CUSTOM]")
            yield name
            self.click("[data-range='1Y']", 900)   # the choice is stored with the dashboard

        def cards(name):
            self.home("real", "dashboard")
            self.click("[data-edit]")
            yield f"{name}.edit"
            gears = page.locator("main [data-id] button:has(svg.lucide-settings)")
            compared = False
            for i in range(gears.count()):
                self.click(gears.nth(i))
                yield f"{name}.card-{i}"
                if not compared and self.button("cmp.add").count():
                    compared = True
                    self.click(self.button("cmp.add"))
                    yield f"{name}.comparisons"
                    self.click(page.locator("[role=dialog]").get_by_title(self.words["common.close"], exact=True))
                self.click(gears.nth(i))

        def tools(name):
            self.home("real", "dashboard")
            for sub in dashboard_tools(page, False, self.api, self.api):
                yield f"{name}.{sub}"
                page.set_default_timeout(5000)

        yield from self.part("real/dashboard.custom", custom)
        yield from self.part("real/dashboard", cards)
        yield from self.part("real/dashboard", tools)

    def watchlist(self):
        page = self.page

        def new_list():
            self.click(self.button("watchlist.new_list"))

        def empty_list():
            new_list()
            page.locator("input:focus").fill("Test")
            page.keyboard.press("Enter")
            self.settle(500)

        def alarm_form():
            self.click(page.locator(SUBTABS["watchlist"]).nth(1))
            self.click(self.button("alarm.new"))

        def search():
            page.locator("main input:not([type=checkbox]):visible").first.fill("a")
            self.settle(900)

        title = lambda key: (lambda: self.click(page.get_by_title(self.words[key], exact=True)))
        for what, actions in (("new-list", [new_list]), ("rename", [lambda: self.click(self.button("watchlist.rename"))]),
                              ("note", [title("watchlist.note_title")]), ("alarm-from-stock", [title("watchlist.alarm")]),
                              ("alarm-new", [alarm_form]), ("search", [search]), ("empty-list", [empty_list]),
                              ("delete", [lambda: self.click(self.button("watchlist.delete_list"))])):
            yield from self.part(f"real/watchlist.{what}", self.after("real", "watchlist", *actions))

    def others(self):
        page = self.page

        def research():
            page.locator("main input:not([type=checkbox]):visible").first.fill("Nord")
            self.settle(900)

        def upload():
            self.click(page.locator(SUBTABS["trades"]).nth(1))
            self.click("main button:has(svg.lucide-upload)")

        yield from self.part("real/research.search", self.after("real", "research", research))
        yield from self.part("real/trades.upload", self.after("real", "trades", upload))
        def signals(name):
            self.home("real")
            kinds = self.api("/api/notifications")["kinds"]
            self.api("/api/notifications", {"kinds": {k: {"on": True, "app": True, "system": False} for k in kinds}})
            self.api("/api/advisor/run", {})
            self.settle(2500)
            self.reload()
            self.click(page.get_by_title(self.words["widget.signals"], exact=True), 500)
            yield name

        yield from self.part("real/signals", signals)
        yield from self.part("real/sync.shop", self.after("real", "sync", lambda: self.click("[data-shop-open]", 800)))
        yield from self.part("real/sync.plugin", self.after("real", "sync", lambda: self.click("[data-shop-open]", 800),
                                                            lambda: self.click("main article h3 button")))
        yield from self.part("real/sync.pairing", self.after("real", "sync", lambda: self.click("main button:has(svg.lucide-qr-code)", 900)))

        def stock(name):
            self.home("real", "positions")
            self.click(page.get_by_text("Northlight Energy").locator("visible=true"), 500)
            yield from self.inner(name, "stock")
            self.home("real", "positions")
            self.click(page.get_by_text("Northlight Energy").locator("visible=true"), 500)
            full = page.get_by_title(self.words["chart_pro.popup"], exact=True)
            if full.count():   # the PC has no chart for invented companies, the phone mode has
                self.click(full)
                yield f"{name}.fullscreen"

        yield from self.part("real/stock", stock)


class Wanted:
    """The views asked for with --view."""

    def __init__(self, patterns):
        self.patterns = patterns or []

    def __call__(self, name):
        return not self.patterns or any(name.startswith(p) or fnmatchcase(name, p) for p in self.patterns)

    def may(self, part):
        """Whether a part of the tour can hold one of the views."""
        starts = [re.split(r"[*?\[]", p)[0] for p in self.patterns]
        return not starts or any(part.startswith(x) or x.startswith(part) for x in starts)


def look(page, size):
    """(layout findings, whether something lies over the page) at a phone size; the page is left as it was."""
    zoom = SIZES[size][2]
    found = []
    if zoom != 1:
        page.evaluate(ZOOM, zoom)
        page.wait_for_timeout(200)
        page.evaluate(ZOOM_NEW, zoom)
    try:
        popup = page.evaluate(POPUP)
        if popup:
            found += page.evaluate(LAYOUT, None)
            page.evaluate(SCROLL_POPUP, True)
            found += page.evaluate(LAYOUT, "popup") + page.evaluate(LAYOUT, None)
            page.evaluate(SCROLL_POPUP, False)
        else:
            was = page.evaluate("() => window.scrollY")
            # down step by step: cards are only built shortly before they come into view
            page.evaluate("""async () => {
              for (let y = 0, i = 0; y < document.documentElement.scrollHeight && i < 60; y += innerHeight * 0.8, i++) {
                scrollTo(0, y);
                await new Promise((done) => setTimeout(done, 50));
              }
              for (let h = 0, i = 0; h !== document.documentElement.scrollHeight && i < 10; i++) {
                h = document.documentElement.scrollHeight;
                scrollTo(0, h);
                await new Promise((done) => setTimeout(done, 120));
              }
            }""")
            found += page.evaluate(LAYOUT, "bottom")
            page.evaluate("() => scrollTo(0, 0)")
            page.wait_for_timeout(60)
            found += page.evaluate(LAYOUT, "top") + page.evaluate(LAYOUT, None)
            page.evaluate("y => scrollTo(0, y)", was)
        return found, popup
    finally:
        if zoom != 1:
            page.evaluate(UNZOOM)


def free_port():
    """A port of the system's choice: parallel test servers, never the app's own 8642."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_job(job, patterns, shots, ccy=None, region=""):
    """One tour in one language and size with its own server and browser. Returns (findings, notes, views looked at)."""
    global PORT, URL
    from playwright.sync_api import sync_playwright
    lang, size, tour = job
    PORT = free_port()
    URL = f"http://127.0.0.1:{PORT}"
    texts = _german_texts()
    only_german = texts["de"] - texts[lang]
    with open(os.path.join(LOCALES, f"{lang}.json"), encoding="utf-8") as f:
        words = json.load(f)
    with open(os.path.join(ROOT, "tests", "profil", "universe.json"), encoding="utf-8") as f:
        allowed = _allowed(re.findall(r'"name":\s*"([^"]+)"', f.read()))
    wanted = Wanted(patterns)
    found, notes, seen = [], [], 0
    with tempfile.TemporaryDirectory() as tmp:
        shop = os.path.join(tmp, "shop")
        os.makedirs(shop)
        with open(os.path.join(shop, "index.json"), "w", encoding="utf-8") as f:
            json.dump(PLUGINS, f)
        rates = invented_rates(ccy) if ccy else []
        store = f"\nimport fx, market_store\nmarket_store.get('ecb', {ccy!r}, fx.TTL, lambda: ({rates!r}, True))\n" if ccy else ""
        server = start(tmp, extra={"DEPOTLIVE_PLUGIN_SOURCE": shop}, seed=SEED + store)
        try:
            post("/api/language", {"choice": lang, "region": region})
            if ccy:
                post("/api/currency", {"currency": ccy})
            with sync_playwright() as p:
                browser = p.chromium.launch()
                w, h, _ = SIZES[size]
                wide = size == "wide"
                context = browser.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce", service_workers="block",
                                              has_touch=not wide)
                context.route(re.compile(r"^(?!http://127\.0\.0\.1)https?://"), lambda route: route.abort())
                if ccy:   # what the phone mode asks for itself
                    answer = {"dataSets": [{"series": {"0": {"observations": {str(i): [r] for i, (_, r) in enumerate(rates)}}}}],
                              "structure": {"dimensions": {"observation": [{"values": [{"id": d} for d, _ in rates]}]}}}
                    context.route(re.compile(r"data-api\.ecb\.europa\.eu/service/data/EXR/"), lambda route: route.fulfill(json=answer))
                if not wide:
                    context.add_init_script(CALM)
                    # in a desktop browser the phone mode asks for the shop's list through the server's proxy, which refuses it
                    context.route(re.compile(r"/api/dev/proxy\?url=.*index\.json"), lambda route: route.fulfill(json=PLUGINS))
                page = context.new_page()
                page.on("pageerror", lambda e: found.append(("Error", str(e)[:200], "", "")))
                page.on("console", lambda m: found.append(("Blocked", m.text[:300], "", "")) if "Content Security Policy" in m.text else None)
                page.goto(URL + ("/?local=1" if tour == "local" else ""))
                if wide:
                    tour_views = wide_views(page)
                else:
                    page.set_default_timeout(5000)
                    page.set_default_navigation_timeout(30000)
                    phone = Phone(page, words, wanted, tour == "local", notes)
                    phone.settle(500)
                    if tour == "local":
                        phone.api("/api/language", {"choice": lang, "region": region})
                        if ccy:
                            phone.api("/api/currency", {"currency": ccy})
                        phone.reload()
                    tour_views = phone.views()
                for name in tour_views:
                    if not wanted(name):
                        continue
                    seen += 1
                    page.evaluate("n => [...document.querySelectorAll('main details')].slice(0, n).forEach((d) => { d.open = true; })", DETAILS)
                    layout, popup, got = [], False, None
                    if wide:
                        got = page.evaluate(READ)
                    else:
                        phone.settle()
                        layout, popup = look(page, size)
                        if SIZES[size][2] != 1:
                            page.evaluate(ZOOM, SIZES[size][2])
                            page.wait_for_timeout(200)
                            page.evaluate(ZOOM_NEW, SIZES[size][2])
                        got = page.evaluate(READ)
                    if shots:
                        os.makedirs(shots, exist_ok=True)
                        if not popup and not wide:
                            page.evaluate("() => scrollTo(0, 0)")
                        page.screenshot(path=os.path.join(shots, f"{lang}-{size}-{name.replace('/', '-')}.png"), full_page=not popup)
                    if not wide and SIZES[size][2] != 1:
                        page.evaluate(UNZOOM)
                    if not got["licences"]:
                        for text in got["texts"]:
                            if lang != "de" and (text in only_german or (lang == "en" and GERMAN.search(allowed.sub("", text)))):
                                found.append(("German", repr(text[:160]), "", name))
                    found += [("Too wide", text, "", name) for text in got["wide"]]
                    found += [(kind, what, where, name) for kind, what, where in layout]
                browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
    return list(dict.fromkeys(found)), notes, seen


MANY = 8   # so many alike in one box are named together


def report(results):
    """Each finding once, with where it was seen; then the numbers by kind and by view."""
    merged = {}
    for (lang, size, _), findings in results:
        for kind, what, where, view in findings:
            # buttons of the same name in two places are two faults
            key = (kind, re.sub(r"\d+", "#", what), lang if kind == "German" else where if kind == "Small button" else "")
            entry = merged.setdefault(key, {"what": what, "where": where, "views": {}, "sizes": {}, "langs": {}, "n": 0})
            entry["views"][view] = entry["sizes"][size] = entry["langs"][lang] = True
            entry["n"] += 1
    # the rows of a long list (licences) have the same fault: one line for all of them
    alike = {}
    for key, e in merged.items():
        if key[0].startswith("Small") and e["where"]:
            alike.setdefault((key[0], e["where"], e["what"].rsplit('"', 1)[-1]), []).append(key)
    for (kind, where, tail), keys in alike.items():
        if len(keys) <= MANY:
            continue
        rows = [merged.pop(k) for k in keys]
        names = ", ".join(r["what"].rsplit('"', 1)[0] + '"' for r in rows[:3])
        merged[(kind, f"{where}{tail}", "")] = {"what": f"{names} and {len(rows) - 3} more{tail}", "where": where, "n": sum(r["n"] for r in rows),
                                              **{x: {k: True for r in rows for k in r[x]} for x in ("views", "sizes", "langs")}}
    lines, kinds, areas = [], {}, {}
    for (kind, _, _), e in sorted(merged.items(), key=lambda x: (x[0][0], -x[1]["n"], x[1]["what"])):
        views = sorted(v for v in e["views"] if v)
        shown = ", ".join(views[:3]) + (f" +{len(views) - 3}" if len(views) > 3 else "")
        inside = f" in “{e['where']}”" if e["where"] else ""
        lines.append(f"{kind}: {e['what']}{inside}  ×{e['n']}  [{', '.join(sorted(e['langs']))} · {', '.join(e['sizes'])} · {shown}]")
        kinds[kind] = kinds.get(kind, 0) + 1
        for area in sorted({v.split(".")[0] for v in views}):
            areas.setdefault(area, {})[kind] = areas.setdefault(area, {}).get(kind, 0) + 1
    if merged:
        lines += ["", "By kind: " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())), "By view:"]
        lines += [f"  {a}: " + ", ".join(f"{k} {n}" for k, n in sorted(c.items())) for a, c in sorted(areas.items())]
    lines.append(f"{len(merged)} findings")
    return lines


def jobs_for(langs, phone_only, only=None):
    sizes = [s for s in SIZES if s != "wide" and s in (only or SIZES)]
    jobs = [(lang, size, tour) for tour in ("pc", "local") for size in sizes for lang in langs]
    if not phone_only and "wide" in (only or SIZES):
        jobs += [(lang, "wide", "pc") for lang in langs]
    return jobs


def main(argv=None):
    langs = sorted(_german_texts())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", nargs="?", help="write a picture of every view here")
    ap.add_argument("--phone", action="store_true", help="only the phone sizes")
    ap.add_argument("--lang", type=lambda s: s.split(","), default=langs, help="only these languages, e.g. de or de,fr")
    ap.add_argument("--size", type=lambda s: s.split(","), help=f"only these screens: {', '.join(SIZES)}")
    ap.add_argument("--currency", help="amounts in this currency, e.g. CHF")
    ap.add_argument("--region", default="", help="numbers and dates as in this country, e.g. CH; without it as the language writes them")
    ap.add_argument("--view", action="append", help="only these views (name, beginning of it, or a pattern); may be repeated")
    ap.add_argument("--jobs", type=int, default=4, help="browsers at the same time, at most 4")
    args = ap.parse_args(argv)
    unknown = [x for x in args.lang if x not in langs]
    if unknown:
        ap.error(f"unknown language {', '.join(unknown)}; there are {', '.join(langs)}")
    if args.size and (set(args.size) - set(SIZES) or (args.phone and args.size == ["wide"])):
        ap.error(f"--size takes {', '.join(SIZES)}; --phone leaves out wide")
    shots = os.path.abspath(args.folder) if args.folder else None
    jobs = jobs_for(args.lang, args.phone, args.size)
    if args.view:   # a tour that cannot hold the view is not started
        wanted = Wanted(args.view)
        jobs = [j for j in jobs if wanted.may("local/") or j[2] != "local"]
        jobs = [j for j in jobs if j[2] == "local" or any(wanted.may(a) for a in ("real/", "sim/", "regel/"))]
    began = time.time()
    results, notes, seen = [], [], 0
    with ProcessPoolExecutor(max(1, min(args.jobs, 4)), mp_context=multiprocessing.get_context("spawn")) as pool:
        running = {pool.submit(run_job, job, args.view, shots, args.currency, args.region): job for job in jobs}
        for done in as_completed(running):
            job = running[done]
            try:
                findings, job_notes, count = done.result()
            except (Exception, SystemExit) as e:
                findings, job_notes, count = [("Error", f"the tour stopped: {str(e)[:300]}", "", "")], [], 0
            results.append((job, findings))
            notes += [f"{job[0]} {job[1]} {n}" for n in job_notes]
            seen += count
            print(*job, f"done, {count} views, {time.time() - began:.0f} s", flush=True)
    results.sort(key=lambda r: jobs.index(r[0]))
    lines = report(results)
    if notes:
        print("Not reached:", *sorted(notes), sep="\n  ")
    print(*lines, sep="\n")
    print(f"{seen} views looked at in {time.time() - began:.0f} s")
    if not seen:
        print("No view matches --view.")
        return 2
    return 1 if lines[-1] != "0 findings" else 0


if __name__ == "__main__":
    sys.exit(main())
