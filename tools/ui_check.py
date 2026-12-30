#!/usr/bin/env python3
"""Opens every view of the built app in every language, on a wide and on a phone screen, with the invented depot.

    cd frontend && npm run build && cd ..
    DEPOTLIVE_PORT=8650 .venv/bin/python tools/ui_check.py [folder for screenshots]

Reports German texts in the other languages and whatever reaches beyond the screen. The test server gets its own data and
home folder, no internet, and stand-ins for programs that would reach outside (claude, systemctl, notify-send).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("DEPOTLIVE_PORT") or 8650)
URL = f"http://127.0.0.1:{PORT}"
LOCALES = os.path.join(ROOT, "frontend", "src", "locales")
WIDTHS = {"wide": (1280, 900), "phone": (390, 844)}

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
  return { texts, wide: [...new Set(wide)].slice(0, 8) };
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
    own = names + ["Deutsch", "Français", "Español", "English", "Beispieldaten", "Beobachten (Demo)", "Sparerpauschbetrag", "Abgeltungsteuer",
                   "Verlustbescheinigung", "Echtgeld-Anbindung", "Handelsprofil", "SIX Zürich", "Demo Welt Aktien ETF",
                   # the invented trading profile: its instructions are the user's own words
                   "Erfundene Anweisung für die Tests. Das Depot ist Spielgeld.", "Führe die Beispielrunde durch.","Nordlicht", "Kupferfeld", "Morgentau", "Silberbach",
                   "Tannenhof", "Sonnendeck", "Blauwal", "Münchener Rück", "Münchner Rück", "Düsseldorf"]
    return re.compile("|".join(re.escape(x) for x in sorted(own, key=len, reverse=True)))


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


def dashboard_tools(page, wide):
    """The dashboard's own tools: a second dashboard with AI cards, the AI field, editing, the menus, an empty one."""
    def click(selector, ms=500):
        page.locator(selector).first.click()
        page.wait_for_timeout(ms)

    page.evaluate("() => localStorage.setItem('depot.account', 'real')")
    before = get("/api/dashboards")["depots"]["real"]
    blocks = {b["id"]: b["card"] for b in get("/api/ki/blocks")["blocks"]}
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


def views(page, wide):
    """Walks through the app; yields a name for every state worth looking at."""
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
        if wide:
            buttons = page.locator("header nav button")
            for i in range(buttons.count()):
                buttons.nth(i).dispatch_event("click")   # also when something lies over it, which READ reports
                settle()
                yield from inner(f"{account}-{i}")
        else:
            bar = page.locator("body > div nav.fixed button")
            for i in range(bar.count() - 1):
                bar.nth(i).click()
                settle()
                yield from inner(f"{account}-{i}")
            bar.last.click()
            settle()
            yield f"{account}-menu"
            more = page.locator("button[data-nav]")
            count = more.count()
            bar.last.click()
            for i in range(count):
                bar.last.click()
                settle(300)
                more.nth(i).click()
                settle()
                yield from inner(f"{account}-more{i}")
        if wide:
            page.locator("header [data-settings]").click()   # on the phone it is one of the entries behind "Mehr"
            settle()
            yield from inner(f"{account}-settings")
        page.locator("header button[aria-haspopup=listbox]").first.click()
        settle(300)
        yield f"{account}-accounts"
        page.keyboard.press("Escape")

    yield from dashboard_tools(page, wide)

    # the question field, the alerts behind the bell and the view of one stock
    page.evaluate("() => localStorage.setItem('depot.account', 'real')")
    page.reload()
    settle(2500)
    if wide:
        page.keyboard.press("Control+k")
        settle()
        yield "ask"
        page.keyboard.press("Escape")
    bell = page.locator("header button:has(svg.lucide-bell), header button:has(svg.lucide-bell-ring)")
    if bell.count():
        bell.first.click()
        settle()
        yield "alerts"
        page.reload()
        settle(2500)
    if wide:
        page.locator("header nav button").nth(1).click()
    else:
        page.locator("body > div nav.fixed button").nth(1).click()
    settle()
    page.get_by_text("Nordlicht Energie").locator("visible=true").first.click()
    settle(2500)
    yield from inner("stock")


def main():
    from playwright.sync_api import sync_playwright
    shots = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None
    texts = _german_texts()
    found = {}
    with tempfile.TemporaryDirectory() as tmp:
        server = start(tmp)
        try:
            with open(os.path.join(ROOT, "tests", "profil", "universe.json"), encoding="utf-8") as f:
                allowed = _allowed(re.findall(r'"name":\s*"([^"]+)"', f.read()))
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for lang in sorted(texts):
                    post("/api/language", {"choice": lang})
                    only_german = texts["de"] - texts[lang]
                    for size, (w, h) in WIDTHS.items():
                        context = browser.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce", service_workers="block")
                        context.route(re.compile(r"^(?!http://127\.0\.0\.1)https?://"), lambda route: route.abort())
                        page = context.new_page()
                        errors = []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.goto(URL)
                        for name in views(page, size == "wide"):
                            page.evaluate("() => document.querySelectorAll('main details').forEach((d) => { d.open = true; })")
                            got = page.evaluate(READ)
                            where = f"{lang} {size} {name}"
                            if shots:
                                os.makedirs(shots, exist_ok=True)
                                page.screenshot(path=os.path.join(shots, f"{lang}-{size}-{name}.png"), full_page=True)
                            for text in got["texts"]:
                                if lang != "de" and (text in only_german or (lang == "en" and GERMAN.search(allowed.sub("", text)))):
                                    found.setdefault(f"German: {lang} {text[:160]!r}", where)
                            for text in got["wide"]:
                                found.setdefault(f"Too wide: {lang} {size} {text!r}", where)
                        for e in errors:
                            found.setdefault(f"Error: {lang} {size} {e[:200]}", "")
                        context.close()
                        print(lang, size, "done", flush=True)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)
    for what, where in found.items():
        print(what, f"  [{where}]" if where else "")
    print(f"{len(found)} findings")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
