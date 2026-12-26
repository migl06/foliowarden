#!/usr/bin/env python3
"""Changes the visible name of the app.

    python3 tools/rename_app.py "New Name"              preview, changes nothing
    python3 tools/rename_app.py "New Name" --apply      do it
    ... --slug new-name                                 the form in web addresses (default: the name in lower case)

The code reads the name from frontend/src/appname.json (texts say {app}). This rewrites that file and the files that cannot
read it: web and Android manifests, service descriptions, pages and documents. Technical identifiers stay as they are.
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = "frontend/src/appname.json"
FILES = (SOURCE, "frontend/index.html", "frontend/public/manifest.json", "capacitor.config.json",
         "android/app/src/main/res/values*/strings.xml", "foliowarden.sh", "start.sh", "systemd/*", "server.json",
         "*.md", "docs/*.md", ".github/**/*", "site/**/*")
PRIVATE = ("VEROEFFENTLICHUNG.md", "AUFGABEN.md")     # planning notes, they talk about names
NAME = r"(?=.{2,30}$)[A-Za-z][A-Za-z0-9]*([ -][A-Za-z0-9]+)*"
SLUG = r"(?=.{2,30}$)[a-z][a-z0-9]*(-[a-z0-9]+)*"
TECHNICAL = r"\.(?:sh|service|desktop|svg)\b|-(?:sim|simwatch|wake)\b"      # script and services: foliowarden.sh, foliowarden-sim.timer
APP_ID_PREFIX = "io.github.migl06."     # the Android app ID ends in the slug, but is fixed for good
STAYS = """Stays as it is, or installations and paired phones would be lost:
  Android appId, namespace and URL scheme (io.github.migl06.foliowarden)
  data folder ~/.local/share/depotlive and ~/.local/state/depotlive-install, database names, the phone's database "depotlive"
  services foliowarden*.service and *.timer, foliowarden.sh (and the old name depotlive.sh), foliowarden.desktop and its icon
  variables DEPOTLIVE_*, browser keys depot.* and depotlive_*, MCP server names "depotlive" and "depot"
  phone sync: protocol depotlive/sync/1 and the "app" mark in pairing codes and backups
  everything the simulation's AI is given (backend/mcp_server.py), the FinTS product id, the route /DepotLive.apk"""


def files(root):
    found = {os.path.relpath(p, root) for pattern in FILES
             for p in glob.glob(os.path.join(root, pattern), recursive=True, include_hidden=True) if os.path.isfile(p)}
    return sorted(found - set(PRIVATE))


def changes(root, name, slug):
    """{file: (old text, new text)}"""
    with open(os.path.join(root, SOURCE), encoding="utf-8") as f:
        now = json.load(f)
    new = {now["name"]: name, now["slug"]: slug}
    pattern = re.compile(r"(?<![A-Za-z0-9])(?<!" + re.escape(APP_ID_PREFIX) + r")(" + "|".join(map(re.escape, new)) + r")(?![a-z0-9]|" + TECHNICAL + ")")
    out = {}
    for file in files(root):
        try:
            with open(os.path.join(root, file), encoding="utf-8", newline="") as f:
                old = f.read()
        except UnicodeDecodeError:
            continue      # a picture
        text = pattern.sub(lambda m: new[m[1]], old)
        if text != old:
            out[file] = (old, text)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Changes the visible name of the app.")
    ap.add_argument("name")
    ap.add_argument("--slug")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    slug = args.slug or args.name.lower().replace(" ", "-")
    if not re.fullmatch(NAME, args.name):
        ap.error("name: 2 to 30 letters, digits, single spaces or hyphens, starting with a letter")
    if not re.fullmatch(SLUG, slug) or "depotlive" in slug:
        ap.error('slug: lower case letters, digits and hyphens; "depotlive" is taken by technical identifiers (use --slug)')
    found = changes(args.root, args.name, slug)
    for file, (old, new) in found.items():
        lines = [(a, b) for a, b in zip(old.splitlines(), new.splitlines()) if a != b]
        print(f"{file}: {len(lines)} line(s)")
        if not args.apply:
            for a, b in lines[:3]:
                print(f"    - {a.strip()[:110]}\n    + {b.strip()[:110]}")
    if not found:
        print("Nothing to change.")
        return 0
    if args.apply:
        for file, (_, new) in found.items():
            with open(os.path.join(args.root, file), "w", encoding="utf-8", newline="") as f:
                f.write(new)
    print(f"\n{STAYS}\n")
    if args.apply:
        print("Now: cd frontend && npm run build; python tools/site_images.py (the pictures show the name); run the tests;\n"
              "build the Android app; ./foliowarden.sh install renews the menu entry. Check trademarks, repository and site address.")
    else:
        print("Preview only. Add --apply to change the files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
