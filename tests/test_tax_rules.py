"""The tax rules (tax-profiles/, backend/tax.py): cases worked out by hand (tax_rule_cases.json), what must hold for any bookings, and
the phone (frontend/src/local/taxRules.js) with exactly the same result for all of them."""
import copy
import glob
import json
import os
import random
import re
import shutil
import subprocess
import unittest
from unittest import mock

from tests import ROOT, support

import tax
import tax_profiles

with open(os.path.join(ROOT, "tests", "tax_rule_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)
KINDS = ("stock", "equity_fund", "mixed_fund", "real_estate_fund", "foreign_real_estate_fund", "other", "private_sale")
OFFICIAL = {
    "at": re.compile(r"https://(www\.ris\.bka\.gv\.at|www\.bmf\.gv\.at|formulare\.bmf\.gv\.at)/"),
    "ch": re.compile(r"https://www\.fedlex\.admin\.ch/"),
    "de": re.compile(r"https://(www\.gesetze-im-internet\.de|[a-z.]*bundesfinanzministerium\.de|[a-z.]*bundestag\.de|verwaltung\.bund\.de)/"),
    "es": re.compile(r"https://www\.boe\.es/"),
    "fr": re.compile(r"https://(bofip\.impots\.gouv\.fr|(www|entreprendre)\.service-public\.gouv\.fr)/"),
}


def invented(country, income, gains_free):
    """A country of its own, for what Germany does not have: a personal rate, or gains that are not taxed."""
    p = copy.deepcopy(tax.profiles("de")[-1])
    p.update(country=country, from_year=2020, questions=["rate"], pots={"other": p["pots"]["other"]})
    p["rate"] = {"income": income, "surcharge": {"value": 0}}
    del p["allowance"]
    p["kinds"] = {k: {"pot": {"value": "other"}, "gains_free": {"value": gains_free}, "dividends_free": {"value": 0}} for k in ("stock", "other")}
    return [p]


INVENTED = {"x1": invented("x1", {"ask": True}, 0), "x2": invented("x2", {"value": 30}, 100)}


def answers(cfg):
    return {"country": "de", "church": None, "rate": None, "allowance": 1000, "names": {}, **cfg, "kinds": {k: k for k in KINDS}}


def sold(day, kind, broker, profit, bought="2020-01-02", taxes=0):
    return {"sell_date": day, "isin": kind, "name": kind, "broker": broker, "realized_profit": profit, "buy_date": bought, "taxes": taxes}


def paid(day, kind, broker, amount):
    return {"date": day, "isin": kind, "name": kind, "broker": broker, "amount": amount}


def yearly_args(case):
    return [[sold(*s) for s in case.get("sales", [])], answers(case.get("cfg", {})), {}, [paid(*d) for d in case.get("dividends", [])],
            int(case.get("year", 0)) or None]


def random_cases(n, country="de"):
    rnd = random.Random(f"38{country}" if country != "de" else 38)
    for _ in range(n):
        def day():
            return f"{rnd.randint(2015, 2027)}-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}"
        yield {"cfg": {"country": country, "rate": 30 if country == "ch" else None, "church": rnd.choice([None, "BY", "NW"]), "allowance": rnd.choice([None, 0, 500, 1000, 2000])},
               "sales": [[day(), rnd.choice(KINDS), rnd.choice("ABC"), rnd.choice([0, round(rnd.uniform(-9000, 9000), 2)]), day(), round(rnd.uniform(-5, 90), 2)]
                         for _ in range(rnd.randint(0, 25))],
               "dividends": [[day(), rnd.choice(KINDS), rnd.choice("ABC"), round(rnd.uniform(0, 900), 2)] for _ in range(rnd.randint(0, 8))]}


class TaxRules(unittest.TestCase):
    def setUp(self):
        real = tax.profiles
        patch = mock.patch.object(tax, "profiles", lambda c: INVENTED.get(c) or real(c))
        patch.start()
        self.addCleanup(patch.stop)

    def sale(self, case):
        s, args = case["sale"], yearly_args(case)
        return [args[0], args[1], "2026-06-01", {"isin": s["kind"], "name": s["kind"], "broker": "A"}, s["lots"], s["shares"], s["price"], args[3]]

    def test_by_hand(self):
        for case in CASES:
            with self.subTest(case["what"], by_hand=case["by_hand"]):
                if "want" in case:
                    row = next(y for y in tax.yearly(*yearly_args(case)) if y["year"] == case["year"])
                    self.assertEqual({k: row[k] for k in case["want"]}, case["want"])
                if "sale" in case:
                    got, want = tax.sale(*self.sale(case)), case["sale"]["want"]
                    self.assertEqual({k: got[k] for k in want}, want)

    def test_what_must_hold_for_any_bookings(self):
        for case in random_cases(200):
            args = yearly_args(case)
            for y in tax.yearly(*args):
                self.assertGreaterEqual(min(y["tax_due"], y["taxable"], y["allowance_used"], *y["pots"].values()), 0)
                self.assertLessEqual(y["allowance_used"], y["allowance"])
                if y["gains"] <= 0 and y["dividends"] <= 0:
                    self.assertEqual((y["taxable"], y["tax_due"]), (0, 0))
                # nothing gets lost: what counts for tax is taxed, free by the allowance, or moves the pots
                counts = y["net"] + y["dividends"] - y["exempt"]
                self.assertAlmostEqual(counts, y["taxable"] + y["allowance_used"] - (y["carry_out"] - y["carry_in"]), delta=0.05)

    def test_what_must_hold_in_every_country(self):
        for country in tax.countries():
            for case in random_cases(60, country):
                for y in tax.yearly(*yearly_args(case)):
                    self.assertGreaterEqual(min(y["tax_due"], y["taxable"], y["carry_in"] - y["carry_used"], *y["pots"].values()), 0)
                    self.assertLessEqual(y["tax_due"], y["taxable"] * 0.45 + 0.01)
                    self.assertLessEqual(y["taxable"], y["gains"] + y["dividends"] + 0.05)      # losses never make it more

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone_comes_to_the_same_cent(self):
        years = [yearly_args(c) for c in [*CASES, *random_cases(200), *(c for land in tax.countries() if land != "de" for c in random_cases(60, land))]]
        sales = [self.sale(c) for c in CASES if "sale" in c]
        given = {"files": {c: tax.profiles(c) for c in tax.countries()}, "invented": INVENTED, "years": years, "sales": sales, "names": NAMES}
        res = subprocess.run(["node", "tests/js/tax_rules_cases.mjs"], input=json.dumps(given), cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        phone = json.loads(res.stdout)
        self.assertTrue(phone["same_files"], "frontend/src/local/taxProfiles.js does not list what is in tax-profiles/")
        for args, theirs in zip(years, phone["years"]):
            self.assertEqual(theirs, tax.yearly(*args))
        self.assertEqual(phone["sales"], [tax.sale(*a) for a in sales])
        self.assertEqual(phone["kinds"], [list(tax.kind_of(i, n)) for i, n, *_ in NAMES])


NAMES = [
    ("XX1", "Musterwerke AG", "stock", "name"), ("XX2", "Muster MSCI World UCITS ETF", "equity_fund", "name"),
    ("XX3", "iShs VII-Muster S&P 500 EUR Acc", "equity_fund", "name"), ("XX4", "Muster Euro Government Bond ETF", "other", "name"),
    ("XX5", "Muster Mischfonds", "mixed_fund", "name"), ("XX6", "Muster Immobilienfonds", "real_estate_fund", "name"),
    ("XX7", "Muster Trend UCITS ETF", "other", "unclear"), ("IE00XX", "Muster Global Acc", "other", "unclear"), ("IE00XY", "Muster plc", "stock", "name"),
    ("DE000A0S9GB0", "Xetra-Gold", "private_sale", "name"), ("XX8", "Muster Physical Silver ETC", "other", "unclear"),
    ("XX9", "Bundesanleihe 2,5% 2035", "other", "name"), (None, None, "stock", "name"), ("XX10", "", "stock", "name"),
]


class Kinds(unittest.TestCase):
    def test_suggestions(self):
        for isin, name, kind, by in NAMES:
            with self.subTest(name):
                self.assertEqual(tax.kind_of(isin, name), (kind, by))
        self.assertEqual(tax.kind_of("XX1", "Musterwerke AG", {"XX1": "mixed_fund"}), ("mixed_fund", "user"))


class Profiles(unittest.TestCase):
    def test_every_value_has_an_official_source(self):
        def values(x, path=""):
            if isinstance(x, dict):
                if "value" in x or "ask" in x:
                    yield path, x
                for k, v in x.items():
                    yield from values(v, f"{path}/{k}")
        for path in glob.glob(os.path.join(tax.DIR, "*", "*.json")):
            with self.subTest(os.path.relpath(path, ROOT)):
                p = tax._read(path)
                self.assertEqual((p["country"], str(p["from_year"])), (os.path.basename(os.path.dirname(path)), os.path.basename(path)[:-5]))
                found = list(values({k: v for k, v in p.items() if k != "sources"}))
                self.assertGreater(len(found), 5)
                self.assertEqual({v["source"] for _, v in found}, set(p["sources"]))
                for name, v in found:
                    self.assertIsInstance(v.get("value"), (int, float, str, bool, type(None)), name)
                for s in p["sources"].values():
                    self.assertRegex(s["url"], OFFICIAL[p["country"]])
                    self.assertRegex(s["read"], r"^20\d\d-\d\d-\d\d$")

    def test_what_the_calculation_can_do(self):
        """A profile must not ask for something that would quietly be ignored."""
        for country in tax.countries():
            known = tax.profiles(country)
            for p, following in zip(known, [*known[1:], None]):
                with self.subTest(country, year=p["from_year"]):
                    self.assertIs(tax_profiles.valid(p, country, p["from_year"]), p)
                    if following:
                        self.assertEqual(p["checked_until"] + 1, following["from_year"])
                    if country != "de":
                        continue
                    self.assertEqual(p["sale_order"]["value"], "fifo")
                    self.assertEqual(p["pots"]["other"]["losses_against"]["value"], "all")
                    self.assertTrue(all(v["losses_against"]["value"] == "same" for k, v in p["pots"].items() if k != "other"))
                    self.assertIn("other", p["kinds"])
                    self.assertTrue(all(k["pot"]["value"] in p["pots"] or k["pot"]["value"] is None and "free_after_years" in k for k in p["kinds"].values()))
                    self.assertTrue(set(p["questions"]) <= {"allowance", "church", "rate"})


if __name__ == "__main__":
    unittest.main()
