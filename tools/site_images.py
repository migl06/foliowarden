#!/usr/bin/env python3
"""Makes the pictures of the READMEs and the project page, from the invented demo portfolio.

    cd frontend && npm run build && cd ..
    DEPOTLIVE_PORT=8650 .venv/bin/python tools/site_images.py

Writes site/img/. Needs the internet for the index prices of the comparison; no data of yours is used.
Run it again after tools/rename_app.py, the pictures show the name.
"""
import base64
import html
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ui_check  # noqa: E402

ROOT = ui_check.ROOT
OUT = os.path.join(ROOT, "site", "img")
TAGLINE = "Portfolio tracker for stocks and ETFs. Local. AI agents with limits."


def views(page, lang):
    page.wait_for_timeout(5000)
    page.screenshot(path=os.path.join(OUT, f"{lang}-dashboard.png"))
    for name, tab in (("positions", 2), ("structure", 4)):
        page.locator("header nav button").nth(tab).click()
        page.wait_for_timeout(2500)
        page.screenshot(path=os.path.join(OUT, f"{lang}-{name}.png"))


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
    os.makedirs(OUT, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        server = ui_check.start(tmp, online=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for lang in ("en", "de"):
                    ui_check.post("/api/language", {"choice": lang})
                    for device, size, scale in (("wide", (1280, 800), 1), ("phone", (390, 800), 2)):
                        page = browser.new_page(viewport={"width": size[0], "height": size[1]}, device_scale_factor=scale,
                                                reduced_motion="reduce")
                        page.goto(ui_check.URL)
                        if device == "wide":
                            views(page, lang)
                        else:
                            page.wait_for_timeout(5000)
                            page.screenshot(path=os.path.join(OUT, f"{lang}-phone.png"))
                        page.close()
                preview(browser)
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)
    print(f"Written to {os.path.relpath(OUT, ROOT)}/")


if __name__ == "__main__":
    main()
