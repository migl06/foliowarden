"""Tax profiles from the internet (backend/tax_profiles.py): every file in tax-profiles/ fits the index, damaged and hostile ones are
refused, nothing is taken over that was not shown. The phone (frontend/src/local/taxLoad.js) decides the same: js/tax_profiles.test.mjs."""
import copy
import glob
import hashlib
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import requests

from tests import ROOT, support

import main
import paths
import plugins
import tax
import tax_profiles as T
import tax_settings


def read(name):
    with open(os.path.join(T.DIR, name), "rb") as f:
        return f.read()


def changed(p, path, value):
    p = copy.deepcopy(p)
    *way, last = path.split(".")
    x = p
    for k in way:
        x = x[k]
    if value == "<gone>":
        del x[last]
    else:
        x[last] = value
    return p


def entry(body, file="es/2025.json", version=2, **more):
    return {"country": file[:2], "year": int(file[3:7]), "file": file, "version": version, "sha256": hashlib.sha256(body).hexdigest(), "checked": False, **more}


def as_file(p):
    return json.dumps(p, ensure_ascii=False).encode()


ES = json.loads(read("es/2025.json"))


class Repository(unittest.TestCase):
    def test_index_and_files_fit(self):
        """After a change of a profile: python3 tools/tax_index.py"""
        index = T.entries(T.parse(read("index.json").decode()))
        there = {os.path.relpath(p, T.DIR).replace(os.sep, "/") for p in glob.glob(os.path.join(T.DIR, "*", "*"))}
        self.assertEqual({e["file"] for e in index.values()}, there)
        for (country, year), e in index.items():
            with self.subTest(e["file"]):
                self.assertEqual(T.opened(e, read(e["file"]))["from_year"], year)

    def test_every_note_has_its_words(self):
        with open(os.path.join(ROOT, "frontend", "src", "locales", "en.json"), encoding="utf-8") as f:
            texts = json.load(f)
        self.assertEqual({k[len("tax.missing_"):] for k in texts if k.startswith("tax.missing_")}, T.MISSING)
        self.assertEqual({k[len("tax.refused_"):] for k in texts if k.startswith("tax.refused_")}, {"too_big", "damaged", "unknown", "newer_app", "checksum", "older", "changed"})


class Loading(support.TempDb):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(paths, "tax_profiles_path", lambda: os.path.join(self._dir, "tax_profiles.json"))
        patch.start()
        self.addCleanup(T._in_use.cache_clear)
        self.addCleanup(patch.stop)
        T._in_use.cache_clear()
        self.net, self.asked = {}, []

        def get(url, limit):
            self.asked.append(url)
            self.assertTrue(url.startswith(T.ADDRESS))
            body = self.net.get(url[len(T.ADDRESS):])
            if body is None:
                raise requests.HTTPError("404")
            if len(body) > limit:
                raise ValueError("too large")
            return body
        patch = mock.patch.object(plugins, "_get", get)
        patch.start()
        self.addCleanup(patch.stop)

    def offer(self, *files):
        """[(entry, body)] as what GitHub answers."""
        self.net = {e["file"]: body for e, body in files}
        self.net["index.json"] = json.dumps({"format": 1, "profiles": [e for e, _ in files]}).encode()

    def refused(self):
        got = main.check_tax_profiles()
        self.assertEqual(got["found"], [])
        self.assertFalse(os.path.exists(paths.tax_profiles_path()))
        return [r["reason"] for r in got["refused"]]

    def test_nothing_is_asked_by_itself(self):
        main.get_tax_settings()
        main.get_tax_summary()
        main.update_tax_settings({"country": "at"})
        self.assertEqual(self.asked, [])

    def test_a_newer_one_is_shown_first_and_counts_after_that(self):
        main.update_tax_settings({"country": "es"})
        body = as_file(changed(ES, "rate.scale.0.value", 18.5))
        self.offer((entry(body), body), (entry(read("at/2016.json"), "at/2016.json", 1), read("at/2016.json")))
        got = main.check_tax_profiles()
        self.assertEqual(got["found"][0]["changes"], [{"path": "rate.scale.0", "old": 19, "new": 18.5}])
        self.assertEqual((len(got["found"]), got["refused"]), (1, []))
        self.assertNotIn(T.ADDRESS + "at/2016.json", self.asked)        # nothing newer, so not loaded
        self.assertEqual(main.get_tax_yearly()["rate_percent"], 19)
        view = main.apply_tax_profiles({"files": [got["found"][0]["sha256"]]})
        self.assertEqual(view["profile"], {"year": 2025, "version": 2, "checked": False, "downloaded": True})
        self.assertEqual(main.get_tax_yearly()["rate_percent"], 18.5)
        self.assertEqual(main.check_tax_profiles(), {"found": [], "refused": []})
        self.offer((entry(read("es/2025.json"), version=1), read("es/2025.json")))      # a step back
        self.assertEqual([r["reason"] for r in main.check_tax_profiles()["refused"]], ["older"])
        self.assertEqual(main.get_tax_yearly()["rate_percent"], 18.5)

    def test_a_new_year_is_compared_with_the_one_before(self):
        body = as_file({**changed(ES, "rate.scale.0.value", 20), "from_year": 2027, "checked_until": 2027})
        self.offer((entry(body, "es/2027.json", 1), body))
        self.assertEqual({c["path"]: (c["old"], c["new"]) for c in main.check_tax_profiles()["found"][0]["changes"]},
                         {"rate.scale.0": (19, 20), "checked_until": (2026, 2027)})
        main.apply_tax_profiles({"files": [entry(body)["sha256"]]})
        self.assertEqual([p["from_year"] for p in tax.profiles("es")], [2025, 2027])

    def test_a_new_country_only_the_phone_knew(self):
        body = as_file({**ES, "country": "it"})
        theirs = {"updated_at": "2999-01-01T00:00:00.000Z", "country": "it"}
        tax_settings.merge(theirs)
        self.assertEqual((tax_settings.load()["country"], tax_settings.unknown_country(theirs)), (None, "it"))
        self.offer((entry(body, "it/2025.json", 1), body))
        found, = main.check_tax_profiles()["found"]
        self.assertTrue(all("old" not in c for c in found["changes"]))
        main.apply_tax_profiles({"files": [found["sha256"]]})
        tax_settings.merge(theirs)
        self.assertEqual(tax_settings.load()["country"], "it")
        os.remove(paths.tax_profiles_path())                    # lost: say so, do not quietly calculate for another country
        self.assertEqual((main.get_tax_summary()["unknown_country"], main.get_tax_settings()["country"]), ("it", None))

    def test_damaged_and_hostile_files(self):
        with open(os.path.join(ROOT, "tests", "tax_bad_profiles.json"), encoding="utf-8") as f:
            cases = json.load(f)["cases"]
        for case in cases:
            with self.subTest(case["what"]):
                file = case.get("of", "es/2025.json")
                body = case["raw"].encode() if "raw" in case else as_file(changed(json.loads(read(file)), *case["set"]))
                self.offer((entry(body, file, 9), body))
                self.assertEqual(self.refused(), [case["reason"]])
        good = as_file(ES)
        for what, body, e, reason in (
                ("other content than announced", good + b" ", entry(good), "checksum"),
                ("too large", good + b" " * T.MAX_BYTES, entry(good + b" " * T.MAX_BYTES), "too_big"),
                ("not UTF-8", b"\xff" + good, entry(b"\xff" + good), "damaged"),
                ("nested without end", b"[" * 90_000, entry(b"[" * 90_000), "damaged"),
                ("same version, other content", good, entry(good, version=1), "changed")):
            with self.subTest(what):
                self.offer((e, body))
                self.assertEqual(self.refused(), [reason])

    def test_one_bad_file_does_not_hold_back_the_others(self):
        good, bad = as_file(changed(ES, "loss_years.value", 5)), b"{}"
        self.offer((entry(bad, "fr/2026.json"), bad), (entry(good), good))
        got = main.check_tax_profiles()
        self.assertEqual(([f["country"] for f in got["found"]], [r["country"] for r in got["refused"]]), (["es"], ["fr"]))

    def test_a_bad_index_or_no_answer(self):
        good = entry(as_file(ES))
        for what, index in (("empty", b""), ("page", b"<html>"), ("later format", b'{"format": 2, "profiles": []}'), ("too large", b" " * (T.MAX_BYTES + 1)),
                            ("way out of the folder", {**good, "file": "../2025.json"}), ("other file", {**good, "file": "de/2023.json"}),
                            ("unknown field", {**good, "url": "https://example.org"}), ("version 0", {**good, "version": 0}),
                            ("no checksum", {**good, "sha256": "x"}), ("checked as text", {**good, "checked": "yes"}), ("nothing", None)):
            with self.subTest(what):
                self.net = {} if index is None else {"index.json": index if isinstance(index, bytes) else json.dumps({"format": 1, "profiles": [index]}).encode()}
                with self.assertRaises(main.HTTPException) as e:
                    main.check_tax_profiles()
                self.assertEqual(e.exception.status_code, 502)
                self.assertNotIn("tax.", e.exception.detail)
        self.net = {"index.json": json.dumps({"format": 1, "profiles": [good, good]}).encode()}
        with self.assertRaises(main.HTTPException):
            main.check_tax_profiles()

    def test_only_what_was_shown_can_be_taken_over(self):
        for files in (None, [], "x", [None], ["0" * 64], {"a": 1}):
            with self.subTest(files), self.assertRaises(main.HTTPException) as e:
                main.apply_tax_profiles({"files": files})
            self.assertEqual(e.exception.status_code, 409)
        self.assertFalse(os.path.exists(paths.tax_profiles_path()))

    def test_a_damaged_store_leaves_the_bundled_ones(self):
        body = as_file(changed(ES, "loss_years.value", 5))
        for stored in ("", "null", "{", "[1]", '[{"entry": null, "text": ""}]', json.dumps([{"entry": entry(body), "text": body.decode() + " "}]),
                       json.dumps([{"entry": entry(body), "text": 5}])):
            with self.subTest(stored[:40]):
                paths.write_private(paths.tax_profiles_path(), stored)
                T._in_use.cache_clear()
                self.assertEqual(tax.profiles("es")[0]["loss_years"]["value"], 4)

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/tax_profiles.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
