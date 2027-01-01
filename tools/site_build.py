#!/usr/bin/env python3
"""Puts the project page together for publishing: site/, plus the part about F-Droid clients once there is a repository.

    python3 tools/site_build.py <output> [--fingerprint <SHA-256 of the repository's certificate>]

With a fingerprint, <output>/fdroid/repo must already hold the result of tools/fdroid_repo.py; its QR code goes onto the page.
"""
import argparse
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
ADDRESS = "migl06.github.io/foliowarden/fdroid/repo"
MARK = "    <!-- F-Droid clients: tools/site_build.py -->\n"
CLIENTS = """\
    <h3>F-Droid, Droid-ify and Neo Store</h3>
    <p>With one of these apps on your phone, <a href="fdroidrepos://{address}?fingerprint={fingerprint}">add the FolioWarden repository</a>. Or add this address in the app's list of repositories, or scan the code. Then search for FolioWarden there; updates come through the same app.</p>
    <p><code>https://{address}?fingerprint={fingerprint}</code></p>
    <p><img class="qr" src="fdroid/repo/index.png" width="200" height="200" alt="QR code with the address of the FolioWarden repository"></p>
"""


def build(output, fingerprint=""):
    repo = os.path.join(output, "fdroid", "repo")
    if fingerprint:
        if not re.fullmatch(r"[0-9A-F]{64}", fingerprint):
            sys.exit("The fingerprint is not a SHA-256 in capital letters.")
        for name in ("entry.jar", "index.png"):
            if not os.path.isfile(os.path.join(repo, name)):
                sys.exit(f"The repository has no {name}.")
    elif os.path.lexists(repo):
        sys.exit("There is a repository, but no fingerprint for it.")
    with open(os.path.join(SITE, "index.html"), encoding="utf-8") as f:
        page = f.read()
    if page.count(MARK) != 1:
        sys.exit("site/index.html needs the mark for the F-Droid clients exactly once.")
    page = page.replace(MARK, CLIENTS.format(address=ADDRESS, fingerprint=fingerprint) if fingerprint else "")
    shutil.copytree(SITE, output, dirs_exist_ok=True)
    with open(os.path.join(output, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("output")
    parser.add_argument("--fingerprint", default="")
    args = parser.parse_args()
    build(args.output, args.fingerprint)


if __name__ == "__main__":
    main()
