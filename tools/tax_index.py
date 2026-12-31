#!/usr/bin/env python3
"""Writes tax-profiles/index.json: file, version and SHA-256 of every tax profile.

    python3 tools/tax_index.py

Run it after every change in tax-profiles/<country>/. A changed file gets the next version and counts as not checked by a person
again; set "checked" to true by hand only if a person compared every value with its source. tests/test_tax_profiles.py fails when
the index does not fit.
"""
import glob
import hashlib
import json
import os

DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tax-profiles")


def main():
    path = os.path.join(DIR, "index.json")
    known = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            known = {e["file"]: e for e in json.load(f)["profiles"]}
    lines = []
    for file in sorted(glob.glob(os.path.join(DIR, "??", "????.json"))):
        name = os.path.relpath(file, DIR).replace(os.sep, "/")
        with open(file, "rb") as f:
            checksum = hashlib.sha256(f.read()).hexdigest()
        entry = known.get(name)
        if not entry or entry["sha256"] != checksum:
            entry = {"country": name[:2], "year": int(name[3:7]), "file": name, "version": entry["version"] + 1 if entry else 1,
                     "sha256": checksum, "checked": False}
            print(f"{name}: version {entry['version']}")
        lines.append("    " + json.dumps(entry))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('{\n  "format": 1,\n  "profiles": [\n' + ",\n".join(lines) + "\n  ]\n}\n")


if __name__ == "__main__":
    main()
