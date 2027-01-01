#!/usr/bin/env python3
"""Makes the pictures of the README and the project page, from the invented demo portfolio.

    cd frontend && npm run build && cd ..
    DEPOTLIVE_PORT=8650 .venv/bin/python tools/site_images.py

Writes site/img/ and the phone screenshots of the store listing (fastlane/metadata/android/). Needs ffmpeg (for the short film) and no internet: the app runs on a fixed trading day with made-up
prices (tools/demo_world.py), so "Today" is filled and nothing of yours is used.
Run it again after tools/rename_app.py, the pictures show the name.
"""
import base64
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_check  # noqa: E402

ROOT = ui_check.ROOT
OUT = os.path.join(ROOT, "site", "img")
STORE = os.path.join(ROOT, "fastlane", "metadata", "android", "en-US", "images", "phoneScreenshots")
LANG = "en"                      # README, project page and store listing are English only
TAGLINE = "Portfolio tracker for stocks and ETFs. Local. AI agents with limits."
NOW = "2026-12-22T16:30:00"      # a Tuesday, the last day of the demo's prices
# narrow enough that the text stays readable where the README shows the pictures, taken at 2x so that it stays sharp
WIDE = (1024, 768)
FILM = (1024, 700)
FILM_SCALE = 1.5

# the two books of the simulation over three months, with the invented prices of demo_world
SEED = """
import os, sys
sys.path.insert(0, sys.argv[1])
import json
universe = os.path.join(os.environ["DEPOTLIVE_HOME"], "profil", "universe.json")   # the copy, not tests/profil
with open(universe, encoding="utf-8") as f:
    profile = json.load(f)
profile["benchmark"]["name"] = "Example World ETF"
with open(universe, "w", encoding="utf-8") as f:
    json.dump(profile, f)
import demo_world, database, simulation
simulation.init_sim_tables()
simulation.tick = lambda *a, **k: None
simulation._metrics = lambda s: {"vol_1y_pct": 20.0, "atr_pct": 1.5, "rsi": 55.0, "uptrend": True}
def price(symbol, *a, **k):
    closes = [v for d, v in demo_world.series(symbol).items() if d <= demo_world.dt.date.today()]
    return {"price": closes[-1], "prev_close": closes[-2], "day_pct": (closes[-1] / closes[-2] - 1) * 100, "time": 0, "source": "Demo"}
simulation._live = simulation._tradable_quote = price
PLAN = {
    "ki": [("2026-09-01", "BBB", 2500), ("2026-09-01", "CCC.DE", 2000), ("2026-09-15", "AAA", 1800),
           ("2026-10-13", "GGG", 1600), ("2026-12-15", "CCC.DE", None), ("2026-12-15", "HHH.DE", 1500)],
    "regel": [("2026-09-01", "AAA", 2000), ("2026-09-01", "DDD.PA", 2000), ("2026-09-15", "EEE.SW", 2000),
              ("2026-10-13", "CCC.DE", 2000), ("2026-11-10", "BBB", 1800)],
}
for book, plan in PLAN.items():
    with simulation.use_book(book):
        demo_world.set_clock("2026-09-01T11:00:00")
        simulation.start()
        for day, symbol, amount in plan:
            demo_world.set_clock(day + "T11:00:00")
            try:
                if amount:
                    simulation.buy(symbol, amount, stop_loss_pct=12, reason="Invented purchase for the pictures.")
                else:
                    simulation.sell(symbol, reason="Invented sale for the pictures.")
            except simulation.SimError as e:
                print(e, file=sys.stderr)
            if day < "2026-12-15":      # earlier days are rounds of their own
                simulation.note("Invented entry for the pictures.")

# the agent's last round and earlier requests of the two AI accesses, so that no card stays empty
import database, sealed, sim_agent
demo_world.set_clock("2026-12-15T11:00:00")
report = ("Sold Gamma SE after the weak trend and put the money into Theta AG, which is steadier. "
          "All positions keep their stop-loss. Cash stays high enough for one more purchase. "
          "(Invented report for the pictures.)\\n\\n"
          "Beta Inc: below the purchase price after a weak day, but well above the stop-loss. Keep.\\n\\n"
          "Eta Corp: at its target. The profit protection is moved up, so that most of the gain stays.\\n\\n"
          "Theta AG: new position, small on purpose. Nothing else to do until the next round.")
sim_agent._record({"date": "2026-12-15", "started": "2026-12-15T11:00:00", "finished": "2026-12-15T11:04:00", "running": False,
                   "ok": True, "exit_code": 0, "trigger": None, "summary": report, "model": sim_agent.MODEL, "turns": 9, "duration_s": 240})
sealed.write(os.path.join(sim_agent.log_dir("ki"), "2026-12-15_1100.log"),
             f"# Sim-Runde 15.12.2026 11:00  (exit 0)  Modell: {sim_agent.MODEL}\\n\\n{report}\\n\\n--- stderr ---\\n",
             sealed.log_purpose("ki"))
"""

USED = """
import sys
sys.path.insert(0, sys.argv[1])
import mcp_access
for share in mcp_access.shares():
    mcp_access.log(share, "positions", "ok")
"""

# invented brokers: none of these names belongs to a bank that is known to us
BROKERS = [
    ("sample-broker", "Sample Broker (Demo)", "SB", "#0ea5e9", "verified", "depot"),
    ("example-bank", "Example Bank (Demo)", "EB", "#8b5cf6", "verified", "depot"),
    ("harbor-securities", "Harbor Securities (Demo)", "HS", "#14b8a6", "verified", "depot"),
    ("pebble-invest", "Pebble Invest (Demo)", "PI", "#f59e0b", "verified", "depot"),
    ("cloudfield", "Cloudfield (Demo)", "CF", "#f43f5e", "unverified", "bookings"),
    ("linden-desk", "Linden Desk (Demo)", "LD", "#22c55e", "unverified", "bookings"),
]
TEXTS = {
    "depot": {"en": "Reads your positions, bookings and statements. Demo entry with an invented broker."},
    "bookings": {"en": "Reads your positions and bookings. Demo entry with an invented broker."},
}
# what replaces the folders of this computer on the page of the AI access
CONNECT = {"command": "/opt/foliowarden/.venv/bin/python", "args": ["/opt/foliowarden/backend/mcp_share.py"], "env": {}}


def plugin_shop(folder):
    os.makedirs(folder)
    entries = [{"id": key, "name": name, "monogram": mono, "color": color, "status": status, "author": "Demo", "version": "1.0.0",
                "api": 1, "sha256": "0" * 64, "hosts": [f"{key}.example"], "description": TEXTS[kind],
                "provides": ["positions", "transactions"] + (["documents"] if kind == "depot" else [])}
               for key, name, mono, color, status, kind in BROKERS]
    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"plugins": entries}, f)


def ai_shares(data):
    """Two shares with different rights, made through the app itself, both used before."""
    for name, scopes, amounts in (("Assistant A (Demo)", ["positions", "performance", "watchlists"], False),
                                  ("Assistant B (Demo)", ["positions", "transactions"], True)):
        ui_check.post("/api/mcp/shares", {"name": name, "scopes": scopes, "amounts": amounts, "expires_on": "2027-03-22"})
    subprocess.run([sys.executable, "-c", USED, os.path.join(ROOT, "backend")], check=True,
                   env={**os.environ, "DEPOTLIVE_HOME": data, "DEPOTLIVE_PLAINTEXT": "1"})


def texts(lang):
    with open(os.path.join(ui_check.LOCALES, f"{lang}.json"), encoding="utf-8") as f:
        return json.load(f)


def context_for(browser, size, scale=1, **options):
    """A browser that reaches nothing but the test server and lives on the same day as the app."""
    context = browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=scale,
                                  timezone_id="Europe/Berlin", service_workers="block",
                                  bypass_csp=True, **options)   # shot() adds a style
    context.route(lambda url: not url.startswith(ui_check.URL), lambda route: route.abort())
    context.add_init_script(f"""(() => {{
  const Real = Date, offset = new Real('{NOW}').getTime() - Real.now();
  globalThis.Date = class extends Real {{
    constructor(...a) {{ super(...(a.length ? a : [Real.now() + offset])); }}
    static now() {{ return Real.now() + offset; }}
  }};
}})()""")

    def neutral(route):
        answer = route.fetch()
        data = answer.json()
        data["connect"].update(CONNECT)
        data["private_folders"] = ["/opt/foliowarden/data"]
        route.fulfill(response=answer, json=data)

    context.route(ui_check.URL + "/api/mcp", neutral)
    return context


def shot(page, lang, name, element=None, **options):
    """A still picture without the floating AI field, which would only cover content."""
    if name != "phone":
        page.add_style_tag(content="[data-ki-chat] { display: none !important; }")
    page.mouse.move(0, 0)
    page.wait_for_timeout(300)
    (element or page).screenshot(path=os.path.join(OUT, f"{lang}-{name}.png"), **options)


def whole(page, lang, name, last=None):
    """The page from the top down to the end of `last` (or of everything), so that no card is cut in half."""
    page.set_viewport_size({"width": WIDE[0], "height": 2400})     # cards load when they come into view
    page.wait_for_timeout(1500)
    box = (last or page.locator("main > *").last).bounding_box()
    shot(page, lang, name, clip={"x": 0, "y": 0, "width": WIDE[0], "height": box["y"] + box["height"] + 8})
    page.set_viewport_size({"width": WIDE[0], "height": WIDE[1]})


def account(page, name):
    page.evaluate("a => localStorage.setItem('depot.account', a)", name)
    page.reload()
    page.wait_for_timeout(5000)


def tab(page, number):
    page.locator("header nav button").nth(number).click()
    page.wait_for_timeout(2500)


def views(page, lang):
    words = texts(lang)
    account(page, "real")          # the app remembers the last depot
    whole(page, lang, "dashboard", page.locator('main [data-ki="widget:value_chart"]'))
    tab(page, 1)
    whole(page, lang, "positions")
    tab(page, 3)
    whole(page, lang, "structure", page.get_by_text(words["structure.risk_title"], exact=True).locator(
        "xpath=ancestor::div[contains(@class, 'rounded-')][last()]"))

    page.locator("header [data-settings]").click()
    page.wait_for_timeout(800)
    page.get_by_role("tab", name=words["settings.tab_ai"], exact=True).click()
    page.wait_for_timeout(2000)
    page.get_by_role("button", name=words["ai.new"]).click()      # the rights one can choose
    form = page.locator("main form").last
    for box in (0, 1):
        form.locator("input[type=checkbox]").nth(box).check()
    form.locator("input").first.fill("Assistant C (Demo)")
    page.set_viewport_size({"width": WIDE[0], "height": 1400})     # the whole section at once, nothing cut off
    section = page.locator("main section", has=page.locator("form"))
    shot(page, lang, "ai-access", section.last)
    page.set_viewport_size({"width": WIDE[0], "height": WIDE[1]})

    page.reload()
    page.wait_for_timeout(2500)
    page.get_by_role("button", name=words["tab.sync"], exact=True).first.click()
    page.wait_for_timeout(1000)
    page.locator("[data-shop-open]").click()
    page.wait_for_timeout(2000)
    whole(page, lang, "plugins")

    account(page, "sim")
    banner = page.locator("main button:has(svg.lucide-x)")      # the day's banner would push them down
    if banner.count():
        banner.first.click()
    line = page.get_by_role("button", name=words["line.sim_regel_long"], exact=True).first
    line.click()                                                    # the control group's line in the chart
    page.wait_for_timeout(2500)
    whole(page, lang, "simulation", page.locator('main [data-ki="widget:depot_compare"]'))
    line.click()                                                    # the app remembers the choice: undo it
    page.wait_for_timeout(500)
    account(page, "real")


def store(page):
    """The phone screenshots of the store listing, which shows them in the order of their names."""
    os.makedirs(STORE, exist_ok=True)
    page.add_style_tag(content="[data-ki-chat] { display: none !important; }")    # the phone app has no AI field
    for name, number in (("1_dashboard", 0), ("2_positions", 1), ("3_trades", 2)):
        if number:
            page.locator("body nav.fixed button").nth(number).click()    # the bar at the bottom
            page.wait_for_timeout(2500)
        page.mouse.move(0, 0)
        page.wait_for_timeout(300)
        page.screenshot(path=os.path.join(STORE, f"{name}.png"))


def film(browser, lang, tmp):
    """Dashboard, a card is moved, positions, simulation: single screenshots, joined losslessly to an animated WebP."""
    context = context_for(browser, FILM, FILM_SCALE, reduced_motion="reduce")
    # screenshots have no mouse pointer of their own
    context.add_init_script("""addEventListener('DOMContentLoaded', () => {
  const dot = document.createElement('div');
  dot.style.cssText = 'position:fixed;left:-40px;top:0;width:20px;height:20px;margin:-10px;border-radius:50%;z-index:2147483647;pointer-events:none;background:#38bdf8aa;border:2px solid #fff';
  document.body.appendChild(dot);
  addEventListener('pointermove', (e) => { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px'; }, true);
})""")
    page = context.new_page()
    page.goto(ui_check.URL)
    account(page, "real")
    folder = os.path.join(tmp, f"film-{lang}")
    os.makedirs(folder)
    frames, pointer = [], [FILM[0] / 2, FILM[1] / 2]

    def frame(seconds):
        path = os.path.join(folder, f"{len(frames):04d}.png")
        page.screenshot(path=path)
        frames.append((path, seconds))

    def hold(seconds, settle=800):
        page.wait_for_timeout(settle)
        frame(seconds)

    def move(x, y, steps=8):
        x0, y0 = pointer
        for i in range(1, steps + 1):
            page.mouse.move(x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps)
            frame(0.06)
        pointer[:] = x, y

    def click(locator, seconds=1.2):
        box = locator.bounding_box()
        move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        locator.click()
        hold(seconds)

    before = ui_check.get("/api/dashboards")
    hold(1.5)
    click(page.locator("[data-edit]"), 0.8)
    grips = page.locator("main [data-grip]")
    a, b = grips.nth(0).bounding_box(), grips.nth(1).bounding_box()
    move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    page.mouse.down()
    move(b["x"] + 400, min(b["y"] + 260, FILM[1] - 120), steps=24)     # well into the second card
    hold(0.4, 400)
    page.mouse.up()
    hold(1.0)
    page.keyboard.press("Escape")
    hold(0.6)
    click(page.locator("header nav button").nth(1), 2.0)
    click(page.locator("header button[aria-haspopup=listbox]").first, 0.8)
    click(page.get_by_role("option").nth(1), 0.8)
    click(page.locator("header nav button").nth(0), 2.5)
    context.close()
    listing = os.path.join(folder, "frames.txt")
    with open(listing, "w") as f:
        f.writelines(f"file '{path}'\nduration {seconds}\n" for path, seconds in frames)
        f.write(f"file '{frames[-1][0]}'\n")     # the concat demuxer ignores the last duration without it
    out = os.path.join(OUT, f"{lang}-tour.webp")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", listing, "-fps_mode", "vfr",
                    "-loop", "0", "-c:v", "libwebp_anim", "-lossless", "1", "-compression_level", "6", out], check=True)
    for depot, boards in before["depots"].items():      # the moved card must not show up in later pictures
        ui_check.post("/api/dashboards", {"depot": depot, "dashboards": boards})
    print(f"{lang}-tour.webp: {sum(s for _, s in frames):.1f} s, {os.path.getsize(out) / 1e6:.1f} MB")


def preview(browser):
    """The picture that links to the page show (1200x630)."""
    with open(os.path.join(ROOT, "frontend", "src", "appname.json"), encoding="utf-8") as f:
        name = json.load(f)["name"]

    def data(path, kind):
        with open(path, "rb") as f:
            return f"data:image/{kind};base64," + base64.b64encode(f.read()).decode()
    page = browser.new_page(viewport={"width": 1200, "height": 630})
    page.set_content(f"""<body style="margin:0;background:#020617;color:#f1f5f9;font:28px system-ui,sans-serif;overflow:hidden">
<div style="padding:48px 64px 32px"><div style="display:flex;gap:22px;align-items:center">
<img src="{data(os.path.join(ROOT, 'frontend', 'public', 'icon.svg'), 'svg+xml')}" width="84" height="84">
<b style="font-size:64px">{html.escape(name)}</b></div><p style="margin:22px 0 0;color:#94a3b8">{TAGLINE}</p></div>
<img src="{data(os.path.join(OUT, 'en-dashboard.png'), 'png')}" style="display:block;width:1072px;margin:0 auto;border:1px solid #1e293b;border-radius:14px">""")
    page.wait_for_timeout(500)
    page.screenshot(path=os.path.join(OUT, "preview.png"))
    page.close()


def main():
    from playwright.sync_api import sync_playwright
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is missing")
    os.makedirs(OUT, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        world, shop = os.path.join(tmp, "world"), os.path.join(tmp, "shop")
        os.makedirs(world)
        shutil.copy(os.path.join(ROOT, "tools", "demo_world.py"), os.path.join(world, "demo_world.py"))
        with open(os.path.join(world, "sitecustomize.py"), "w") as f:
            f.write("import demo_world\n")
        plugin_shop(shop)
        os.environ.update(PYTHONPATH=world, FOLIO_DEMO_NOW=NOW, TZ="Europe/Berlin")
        os.environ.pop("DEPOTLIVE_PLUGIN_SOURCE", None)
        server = ui_check.start(os.path.join(tmp, "app"), seed=SEED, extra={"DEPOTLIVE_PLUGIN_SOURCE": shop})
        try:
            ai_shares(os.path.join(tmp, "app", "data"))
            with sync_playwright() as p:
                browser = p.chromium.launch()
                ui_check.post("/api/language", {"choice": LANG, "region": ""})
                for device, size, scale in (("wide", WIDE, 2), ("phone", (390, 800), 2)):
                    context = context_for(browser, size, scale, reduced_motion="reduce")
                    page = context.new_page()
                    page.goto(ui_check.URL)
                    if device == "wide":
                        views(page, LANG)
                    else:
                        account(page, "real")
                        shot(page, LANG, "phone")
                        store(page)
                    context.close()
                film(browser, LANG, tmp)
                preview(browser)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=20)
    print(f"Written to {os.path.relpath(OUT, ROOT)}/")


if __name__ == "__main__":
    main()
