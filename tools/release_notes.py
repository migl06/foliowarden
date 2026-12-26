#!/usr/bin/env python3
"""Checks that a version can be released and prints its section of the changelog.

    python3 tools/release_notes.py 0.1.0 [--link-base https://github.com/<owner>/<repo>/blob/<commit>/]
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def notes(version, current, changelog, link_base=""):
    """The text for the release; ValueError says why the version cannot be released."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("the version has to look like 1.2.3, without a leading v")
    if version != current:
        raise ValueError(f"the file VERSION says {current}, not {version}")
    sections = {}
    for part in re.split(r"^## ", changelog, flags=re.M)[1:]:
        heading, _, body = part.partition("\n")
        sections[(heading.split() or [""])[0]] = body.strip()
    if sections.get("Unreleased"):
        raise ValueError("CHANGELOG.md still has entries under Unreleased: move them into the section of this version")
    if not sections.get(version):
        raise ValueError(f"CHANGELOG.md has no section for {version}")
    text = sections[version]
    if link_base:   # links to files of the repository do not work in the text of a release
        text = re.sub(r"\]\((?![a-z]+:|#)([^)\s]+)\)", lambda m: f"]({link_base}{m[1]})", text)
    return text + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version")
    parser.add_argument("--link-base", default="")
    args = parser.parse_args()
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
        current = f.read().strip()
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
        changelog = f.read()
    try:
        sys.stdout.write(notes(args.version, current, changelog, args.link_base))
    except ValueError as error:
        sys.exit(f"Cannot release: {error}")


if __name__ == "__main__":
    main()
