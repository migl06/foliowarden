"""Languages (backend/i18n.py, frontend/src/i18n.js, frontend/src/locales): complete, the same on both sides, and no new fixed texts.

How many fixed texts a file still has is in i18n_baseline.json. After moving texts into the language files:
    python -m tests.test_i18n lower
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from . import ROOT, TEST_PROFILE
import appinfo
import database
import i18n

sys.path.insert(0, os.path.join(ROOT, "tools"))
import backend_texts  # noqa: E402

SRC = os.path.join(ROOT, "frontend", "src")
BASELINE = os.path.join(ROOT, "tests", "i18n_baseline.json")
NODE = shutil.which("node")
HOLES = re.compile(r"\{(\w+)\}")
TAGS = re.compile(r"</?\w+>")


def _node(*args, stdin=None):
    res = subprocess.run([NODE, *args], input=stdin, capture_output=True, text=True, cwd=ROOT, timeout=60)
    if res.returncode:
        raise AssertionError(res.stderr[-1500:])
    return json.loads(res.stdout)


def counted():
    """The fixed texts per file now."""
    out = {"backend": backend_texts.count()}
    if NODE and os.path.isdir(os.path.join(ROOT, "frontend", "node_modules")):
        out["frontend"] = _node("tools/ui_texts.mjs")
    return out


def _parts(text):
    """{form: text}: a text with one form counts as "other"."""
    return text if isinstance(text, dict) else {"other": text}


def _two_places(text):
    """What the app shows of a German analysis text: every percent figure with two places."""
    return re.sub(r"(\d+(?:[.,]\d+)?)(?= %)", lambda m: f"{float(m[1].replace(',', '.')):.2f}".replace(".", ","), text)


class Files(unittest.TestCase):
    def test_same_keys_placeholders_and_marks(self):
        en = i18n.LOCALES["en"]
        for lang, texts in i18n.LOCALES.items():
            with self.subTest(lang=lang):
                self.assertEqual(set(texts) ^ set(en), set(), "keys only one language has")
                for key, text in texts.items():
                    if key == "_meta":
                        self.assertEqual(set(text), set(en[key]))
                        continue
                    self.assertEqual(isinstance(text, dict), isinstance(en[key], dict), f"{key}: singular and plural in one language only")
                    want = {h for p in _parts(en[key]).values() for h in HOLES.findall(p)}
                    for form, part in _parts(text).items():
                        self.assertTrue(part, f"{key} is empty")
                        # "one" may leave out the number
                        self.assertEqual(set(HOLES.findall(part)) | ({"n"} & want if form == "one" else set()), want, f"{key} ({form})")
                        self.assertEqual(sorted(TAGS.findall(part)), sorted(TAGS.findall(_parts(en[key])["other"])), f"{key}: marks")

    def test_french_and_spanish_stay_formal(self):
        informal = {"fr": r"\b(tu|toi|ton|tes)\b", "es": r"\b(tú|tu|tus|contigo|puedes|quieres|tienes|haces)\b"}
        for lang, words in informal.items():
            for key, text in i18n.LOCALES[lang].items():
                if key != "_meta":
                    for part in _parts(text).values():
                        self.assertIsNone(re.search(words, part, re.I), f"{lang} {key}: say vous / usted")

    def test_interface_lists_every_file(self):
        with open(os.path.join(SRC, "locales", "index.js"), encoding="utf-8") as f:
            listed = set(re.findall(r"from '\./(\w+)\.json'", f.read()))
        self.assertEqual(listed, set(i18n.LOCALES))

    def test_windows_gets_texts_that_are_true_there(self):
        linux = re.compile(r"foliowarden\.sh|/run/user|systemctl|journalctl|Secret Service|keyring|Schlüsselbund|llavero|trousseau")
        elsewhere = re.compile(r"(install|run)\.|(backup\.shrunk|key\.locked|crypt\.units)$")      # only said on Linux, or on the phone
        for lang, texts in i18n.LOCALES.items():
            for key, text in texts.items():
                if key != "_meta" and not elsewhere.match(key):
                    if key.endswith(".windows"):
                        self.assertIn(key.removesuffix(".windows"), texts)
                    if any(linux.search(p) for p in _parts(text).values()):
                        self.assertFalse(key.endswith(".windows"), f"{lang} {key}")
                        self.assertIn(f"{key}.windows", texts, lang)

    def test_one_place_chooses_the_text(self):
        ask = "const m = await import('./frontend/src/i18n.js'); const c = await import('./frontend/src/pcCommand.js');" \
              "console.log(JSON.stringify([m.t('key.missing'), m.t('crypt.copies', { n: 2 }), m.t('key.locked'), c.pcCommand('check')]))"
        for form, agent in (("", "Mozilla/5.0 (X11; Linux x86_64)"), (".windows", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")):
            with self.subTest(form), mock.patch.object(i18n, "TEXT_FORM", form):
                here = [i18n.t("key.missing", "en"), i18n.t("crypt.copies", "en", n=2), i18n.t("key.locked", "en")]
                self.assertEqual("Credential Manager" in here[0], bool(form))
                self.assertEqual("foliowarden.sh" in here[1], not form)
                self.assertTrue(here[2])
                self.assertEqual(i18n.t("no.such_key", "en"), "")
                if NODE:
                    agent = f"Object.defineProperty(globalThis, 'navigator', {{ value: {{ language: 'en', userAgent: {json.dumps(agent)} }} }});"
                    *there, command = _node("--input-type=module", "-e", agent + ask)
                    self.assertEqual(there, here)
                    self.assertEqual("foliowarden.sh" in command, not form)

    def test_no_key_twice(self):
        for lang in i18n.LOCALES:
            with open(os.path.join(SRC, "locales", f"{lang}.json"), encoding="utf-8") as f:
                keys = [k for k, _ in json.load(f, object_pairs_hook=list)]
            self.assertEqual(len(keys), len(set(keys)), lang)

    def test_used_keys_exist(self):
        missing = set()
        for folder, pattern in ((SRC, r"""(?<![\w.])(?:t|msg|has)\(\s*'(\w+\.[\w.]+)'|\bk="([\w.]+)\""""), (os.path.join(ROOT, "backend"), r'(?<![\w.])(?:i18n\.)?(?:t|msg)\(\s*"(\w+\.[\w.]+)"')):
            for path, _, files in os.walk(folder):
                for name in files:
                    if not name.endswith((".js", ".jsx", ".py")) or name in ("i18n.js", "lang.jsx", "i18n.py"):
                        continue
                    with open(os.path.join(path, name), encoding="utf-8") as f:
                        for found in re.findall(pattern, f.read()):
                            key = found if isinstance(found, str) else found[0] or found[1]
                            if key not in i18n.LOCALES["en"]:
                                missing.add((name, key))
        self.assertEqual(missing, set())

    def test_android_starts_with_the_same_texts(self):
        res = os.path.join(ROOT, "android", "app", "src", "main", "res")
        for lang, folder in (("en", "values"), ("de", "values-de"), ("fr", "values-fr"), ("es", "values-es")):
            texts = {e.get("name")[7:]: e.text.replace("\\'", "'") for e in ET.parse(os.path.join(res, folder, "strings.xml")).getroot()
                     if e.get("name").startswith("native_")}
            want = {k[7:]: v.replace("{app}", appinfo.NAME) for k, v in i18n.LOCALES[lang].items() if k.startswith("native.")}
            tag = i18n.LOCALES[lang]["_meta"]["locale"]
            self.assertEqual(texts, {**want, "locale": tag, "euro": i18n.REGIONS[tag]["money"]["EUR"], "percent": i18n.REGIONS[tag]["percent"]})


class FixedTexts(unittest.TestCase):
    def test_no_new_ones(self):
        with open(BASELINE, encoding="utf-8") as f:
            allowed = json.load(f)
        for side, files in counted().items():
            for name in sorted(set(files) | set(allowed[side])):
                now, was = files.get(name, 0), allowed[side].get(name, 0)
                tool = f"node tools/ui_texts.mjs list frontend/src/{name}" if side == "frontend" else f"python tools/backend_texts.py list backend/{name}"
                self.assertLessEqual(now, was, f"{name} has a new fixed text. Put it into frontend/src/locales, see docs/translating.md. All of them: {tool}")
                self.assertEqual(now, was, f"{name} has fewer fixed texts than noted, good. Run: python -m tests.test_i18n lower")


CASES = [
    ("alert.weight_text_tax", {"limit": {"pct": 30, "d": 0}, "target": {"pct": 25, "d": 0}, "shares": {"n": 1234.5, "d": 2},
                               "value": {"eur": 1234, "d": 0}, "tax": {"eur": -3.456, "d": 2}}),
    ("alert.weight_text_tax", {"limit": {"pct": 30, "d": 0}, "target": {"pct": 25, "d": 0}, "shares": {"n": 1, "d": 2},
                               "value": {"n": 1234.5, "c": "CHF", "s": True}, "tax": {"n": None, "c": "JPY"}}),
    ("alert.move_title", {"name": "A & B", "change": {"pct": 6.28, "d": 1, "s": True}}),
    ("alert.move_title", {"name": "A", "change": {"pct": -1234.5, "d": 1, "s": True}}),
    ("alert.earnings_in", {"name": "A", "day": {"date": "2026-11-05", "f": "short"}, "n": 1}),
    ("alert.earnings_in", {"name": "A", "day": {"date": "2026-11-05", "f": "short"}, "n": 4}),
    ("alert.broker_text", {"day": {"date": "05.11.2026"}}),
    ("sync.last", {"time": {"date": "05.11.2026 07:08", "f": "full"}}),
    ("rule.fired_above", {"who": {"k": "rule.depot"}, "what": {"k": "metric.change_pct_days", "v": {"n": 5}}, "limit": {"n": 2.5, "d": 1}}),
    ("sig.volatility", {"sector": {"term": ["sector", "Halbleiter"]}, "pct": {"pct": None}}),
    ("sig.volatility", {"sector": {"term": ["sector", "Never heard of it"]}, "pct": {"pct": 0, "d": 0, "s": True}}),
]


class NamesOfTheAiDashboard(unittest.TestCase):
    def test_each_has_a_translation(self):
        """The catalog stays German for the model; people read it through known("kid", …), which needs the same words."""
        import ki_dashboard as ki
        names = {c["label"] for c in ki.CATALOG.values()} | {f[1] for c in ki.CATALOG.values() for f in c["fields"].values()}
        names |= {b[k] for b in ki.BLOCKS.values() for k in ("group", "title")} | set(ki.TEMPLATES)
        names |= {v for d in (ki.AGGS, ki.PERIODS, ki.BUCKETS, ki.OPS) for v in d.values() if v}
        known = {v for k, v in i18n.LOCALES["de"].items() if k.startswith("kid.")}
        self.assertEqual(names - known, set())


class NamesOfTheDemoDepot(unittest.TestCase):
    def test_each_has_a_translation(self):
        """Sectors and countries are German identifiers in the data; the sample depot must not show one in another language."""
        import demo
        names = {f"sector.{s[3]}" for s in demo.STOCKS} | {f"country.{s[4]}" for s in demo.STOCKS}
        self.assertEqual(names - set(i18n.LOCALES["en"]), set())


class BothSides(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not installed")
    def test_same_words(self):
        script = """
          import { setChoice, t } from './frontend/src/i18n.js';
          import { readFileSync } from 'node:fs';
          const { langs, cases } = JSON.parse(readFileSync(0, 'utf8'));
          console.log(JSON.stringify(langs.map((l) => { setChoice(l); return cases.map(([k, v]) => t(k, v)); })));"""
        langs = list(i18n.LOCALES)
        got = _node("--input-type=module", "-e", script, stdin=json.dumps({"langs": langs, "cases": CASES}))
        for lang, texts in zip(langs, got):
            for (key, vars), text in zip(CASES, texts):
                self.assertEqual(text.replace("\u00a0", " ").replace("\u202f", " "), i18n.t(key, lang, **vars), (lang, key))   # only the browser uses hard spaces

    @unittest.skipUnless(NODE, "node is not installed")
    def test_same_amounts_in_every_currency(self):
        """Server and interface; the widget gets the same patterns (tests/js/fx.test.mjs)."""
        import currency
        values = [1234567.891, -1234.5, 0.5, 2.675, 0, -0.001, 0.001, -3e15]
        cases = [[v, c, d, s] for c in ("EUR", *currency.CURRENCIES, "XXX") for v in values for d in (0, 2, 4) for s in (False, True)
                 if c != "EUR" or v not in (0.5, 2.675, -1234.5, -0.001)]      # euro: a half and "-0.00" were always written differently
        script = """
          import { setChoice, money, t } from './frontend/src/i18n.js';
          import { readFileSync } from 'node:fs';
          const { langs, cases } = JSON.parse(readFileSync(0, 'utf8'));
          console.log(JSON.stringify(langs.map((l) => { setChoice(l); return cases.map((c) => money(...c)); })));"""
        got = _node("--input-type=module", "-e", script, stdin=json.dumps({"langs": list(i18n.LOCALES), "cases": cases}))
        for lang, texts in zip(i18n.LOCALES, got):
            self.assertEqual([x.replace("\u00a0", " ").replace("\u202f", " ") for x in texts], [i18n.money(*c, lang=lang) for c in cases], lang)
        self.assertEqual([i18n.money(-1234.5, "CHF", lang=x) for x in ("de", "en")], ["-1.234,50 CHF", "-CHF 1,234.50"])
        self.assertEqual([i18n.money(1234.5, c, sign=True, lang="de") for c in ("JPY", "EUR")], ["+1.235 ¥", "+1.234,50 €"])

    @unittest.skipUnless(NODE, "node is not installed")
    def test_words_of_the_frozen_simulation(self):
        """The log and the status stay German; what is shown of them is translated, unknown texts are left alone."""
        german = ["manuell gestartet", "Limit erreicht, neuer Versuch ab 14:05 Uhr", "Fehlgeschlagen, neuer Versuch ab 14:05 Uhr",
                  "Limit erreicht, nach dem Zurücksetzen ist die Handelsphase vorbei – kein neuer Versuch heute",
                  "Protokoll ab Eintrag 7 verändert – Ergebnisse nicht mehr vertrauenswürdig.", "12 Einträge, Prüfsummen-Kette intakt.",
                  "Stop-Loss bei 12.30 € ausgelöst am 05.11.2026 um 09:15 Uhr", "Gewinnsicherung bei 12.30 € ausgelöst am 05.11.2026 um 09:15 Uhr (Kurs 12.10 €)",
                  "Stop-Loss bei 12.30 € ausgelöst am 05.11.2026 um 09:15 Uhr – Kurslücke, Kurs 11.00 €",
                  "Gewinnsicherung: Hoch 15.00 € am 05.11. um 09:15 Uhr – Stop 8.0 % darunter (mindestens Einstand) nachgezogen",
                  "+10 % erreicht (15.00 € am 05.11. um 09:15 Uhr) – Stop automatisch auf Einstand",
                  "Zielzone erreicht: AAA +20.1 % · Erneute Prüfung in der Zielzone: BBB weiter gestiegen auf +25.0 % (bei der letzten Prüfung +20.0 %)",
                  "Erneute Prüfung in der Zielzone: BBB 3.0 Prozentpunkte unter das Hoch von +25.0 % zurückgefallen, jetzt +22.0 %"]
        script = """
          import { registerHooks } from 'node:module';
          import { readFileSync } from 'node:fs';
          import { setChoice } from './frontend/src/i18n.js';
          import { frozen } from './frontend/src/frozen.js';
          const texts = JSON.parse(readFileSync(0, 'utf8'));
          console.log(JSON.stringify(['de', 'en'].map((l) => { setChoice(l); return texts.map(frozen); })));"""
        de, en = _node("--input-type=module", "-e", script, stdin=json.dumps([*german, "Eigene Worte des Agenten"]))
        figures = {"Stop 8.0 %": "Stop 8,00 %", "AAA +20.1 %": "AAA +20,10 %", "+25.0 %": "+25,00 %", "+20.0 %": "+20,00 %", "+22.0 %": "+22,00 %"}
        expected = list(german)
        for old, new in figures.items():   # results get two places; the limit "+10 % erreicht" stays as it is
            expected = [x.replace(old, new) for x in expected]
        self.assertEqual(de, [*expected, "Eigene Worte des Agenten"])
        self.assertEqual(en[-1], "Eigene Worte des Agenten")
        for before, after in zip(german, en):
            self.assertNotRegex(after, r"[äöüÄÖÜ]|Uhr|Stop bei|erreicht|Kurs |Prüfung|Einstand|gestartet|\{", before)
        self.assertEqual(en[7], "Profit protection at €12.30 triggered on 05/11/2026 at 09:15 (price €12.10)")

    @unittest.skipUnless(NODE, "node is not installed")
    def test_words_of_the_stock_analysis(self):
        """Server and phone send the analysis in German (the AI tools read it too); the app translates what it shows."""
        import market_data
        import pandas as pd
        texts = {}

        def collect(value, key=""):
            if isinstance(value, dict):
                for k, v in value.items():
                    collect(v, k)
            elif isinstance(value, list):
                for v in value:
                    collect(v, key)
            elif isinstance(value, str) and key in ("status_label", "setup_type", "action_hint", "title", "time_horizon",
                                                    "safety_rating", "fundamental_thesis", "verdict_label", "action"):
                texts[value] = key

        # falling, rising and swinging prices; without thresholds, with easy ones and with strict ones
        waves = [lambda i: 200 - i * 0.4, lambda i: 100 + i * 0.3, lambda i: 100 + (i % 20) - 10, lambda i: 100 + (i % 40) * 0.8]
        easy = {"crv_min": 0, "stop_max_pct": 50, "target_per_stop": 0, "strong_crv_min": 0, "strong_stop_max_pct": 50,
                "weak_crv_max": 0, "weak_stop_min_pct": 99}
        strict = dict(easy, crv_min=99, strong_crv_min=99, weak_crv_max=99)
        stats = {"avg_return_pct": 1.2, "hold_return_pct": 0.4, "edge_vs_hold_pct": 0.8, "hit_rate_pct": 55, "n": 20}
        for wave in waves:
            closes = [float(wave(i)) for i in range(260)]
            hist = pd.DataFrame({"Close": closes, "High": [c * 1.01 for c in closes], "Low": [c * 0.99 for c in closes]})
            for sig in (None, easy, strict):
                with mock.patch("rulebook.optional", return_value=sig), mock.patch("backtest.get_swing_status_stats", return_value=stats):
                    collect(market_data.calculate_swing_trade_setup(hist, closes[-1], 1.0, pe_ratio=20, consensus_upside=12.0))
        self.assertGreater(len(texts), 12)
        texts.update({"Starker Kauf": "", "Kursziel erhöht": "", "3.2 Mio. Stk.": "", "1.50 Mrd. €": ""})
        script = """
          import { readFileSync } from 'node:fs';
          import { setChoice } from './frontend/src/i18n.js';
          import { marketText } from './frontend/src/market_texts.js';
          const texts = JSON.parse(readFileSync(0, 'utf8'));
          console.log(JSON.stringify(['de', 'en'].map((l) => { setChoice(l); return texts.map(marketText); })));"""
        de, en = _node("--input-type=module", "-e", script, stdin=json.dumps(list(texts)))
        self.assertEqual(de, [_two_places(x) for x in texts])
        for before, after in zip(texts, en):
            self.assertNotRegex(after, r"[äöüÄÖÜß]|\b(der|die|das|und|ist|nicht|Ziel|Kurs|Halten|Kauf|Stk|Mrd|Mio|bis|bei)\b|\{", before)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_rules_of_the_frozen_simulation(self):
        """The rules in words, why nothing can be sold and what the app books itself are translated as whole sentences."""
        import types
        import rulebook
        import sim_bot
        import simulation
        with open(os.path.join(TEST_PROFILE, "rules.json"), encoding="utf-8") as f:
            invented = json.load(f)   # never the user's own numbers: test_invented_values checks this file
        rules = {**invented["run"], "fee_eur": 2, "universe": [1, 2]}
        profile = types.SimpleNamespace(engine={**invented["engine"], "good_setups": ["Rücksetzer im Aufwärtstrend", "Am 20-Tage-Hoch (Ausbruch)"]},
                                        control_group=invented["control_group"])
        german = []
        with mock.patch.object(rulebook, "engine", lambda name: 5), mock.patch.object(rulebook, "text", lambda name, default: default):
            for extra in ({}, {"mode": "live", "credit_dividends": True, "trailing_from_pct": None}):
                german += simulation.rules_text({**rules, **extra})
        with mock.patch.object(rulebook, "current", lambda: profile):
            german += sim_bot.rules_text(rules)
        german += ["Verkaufswert unter 200 €", "im Minus – nur Stop-Loss", "Börse geschlossen (Xetra, Mo–Fr 09:00–17:30 Uhr deutscher Zeit, heute Feiertag (Heiligabend))",
                   "Ein Stop kostet 15,0 % (Mitte des Stop-Bereichs), ein Gewinner bringt 30,0 % (Zielzone +30 %). Ein Stop frisst also 0,5 Gewinner. "
                   "Damit das Depot vorne liegt, müssen 33 % der Trades aufgehen (bisher 50 % von 4). Brächte ein Gewinner im Schnitt +45 %, reichten 25 %.",
                   "Aktiensplit 4:1 am 05.11.2026: jetzt 40 Stück, Stop 12.30 €",
                   "Dividende 0.25 $ je Aktie, Ex-Tag 05.11.2026: 10 Stück = 2.11 € brutto, gutgeschrieben zum Ex-Tag",
                   "Stop beim Broker ausgelöst: 3 Stück zu 12.30 €", "Wochenende"]
        script = """
          import { readFileSync } from 'node:fs';
          import { setChoice } from './frontend/src/i18n.js';
          import { frozen } from './frontend/src/frozen.js';
          const texts = JSON.parse(readFileSync(0, 'utf8'));
          console.log(JSON.stringify(['de', 'en'].map((l) => { setChoice(l); return texts.map(frozen); })));"""
        de, en = _node("--input-type=module", "-e", script, stdin=json.dumps([*german, "Ich halte die Aktie, weil der Trend trägt."]))
        figures = {"kostet 15,0 %": "kostet 15,00 %", "bringt 30,0 %": "bringt 30,00 %", "müssen 33 %": "müssen 33,00 %",
                   "bisher 50 %": "bisher 50,00 %", "+45 %, reichten 25 %": "+45,00 %, reichten 25,00 %"}
        expected = list(german)
        for old, new in figures.items():   # the rules themselves stay as they are written
            expected = [x.replace(old, new) for x in expected]
        self.assertEqual(de[:-1], expected)
        self.assertEqual(en[-1], "Ich halte die Aktie, weil der Trend trägt.")
        for before, after in zip(german, en):
            self.assertNotRegex(after.replace("Zürich", ""), r"[äöüÄÖÜß]|\b(der|die|das|und|ist|nicht|Ziel|Kurs|Verkauf|Kauf|Stück|Uhr|bisher|im|am)\b|\{", before)


class Language(unittest.TestCase):
    def setUp(self):
        database.init_db()
        self._forget()
        for p in (mock.patch.object(i18n, "_fixed", None), mock.patch.object(i18n, "_cached", (None, 0.0, ("en", ""))),
                  mock.patch.dict(os.environ, {"LC_ALL": "de_DE.UTF-8"})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._forget)

    def _forget(self):
        conn = database.get_connection()
        conn.execute("DELETE FROM settings WHERE key IN ('language', 'language_seen', 'format_region', 'format_region_seen')")
        conn.commit()
        conn.close()

    def test_offered(self):
        self.assertEqual([i18n.offered(x) for x in ("de", "de_AT.UTF-8", "de-CH", "en-US", "ja", "C", "", None)], ["de", "de", "de", "en", "en", "en", "en", "en"])

    def test_who_used_the_app_before_keeps_german(self):
        i18n.migrate(used_before=True)
        i18n.save(seen="en")        # the browser says something else
        self.assertEqual((i18n.settings()["choice"], i18n.current()), ("de", "de"))
        i18n.save("en")
        i18n.migrate(used_before=True)   # only once
        self.assertEqual(i18n.current(), "en")

    def test_new_users_follow_the_system(self):
        i18n.migrate(used_before=False)
        self.assertEqual((i18n.settings()["choice"], i18n.current()), ("auto", "de"))
        i18n.save(seen="en")
        self.assertEqual(i18n.current(), "en")
        with self.assertRaises(ValueError):
            i18n.save("xx")

    def test_kept_texts_change_with_the_language(self):
        i18n.save("de")
        kept = {"a": [i18n.msg("plug.done", n=2, name="Musterbroker")], "b": "plain"}
        self.assertEqual(kept["a"][0], "2 Positionen von Musterbroker geladen.")
        i18n.save("en")
        self.assertEqual(i18n.fresh(kept), {"a": ["2 positions loaded from Musterbroker."], "b": "plain"})
        self.assertEqual(i18n.tx(json.loads(json.dumps(i18n.as_data(kept["a"][0])))), "2 positions loaded from Musterbroker.")

    def test_missing_text_is_english_never_a_key(self):
        with mock.patch.dict(i18n.LOCALES["de"]):
            del i18n.LOCALES["de"]["sync.last"]
            self.assertEqual(i18n.t("sync.last", "de", time="x"), "Last: x")
        with self.assertLogs("i18n", "ERROR"):
            self.assertEqual(i18n.t("no.such_key"), "")

    def test_answers_of_the_ai_follow_the_language(self):
        import ki_chat
        import ki_dashboard
        i18n.save("de")
        german = ki_chat.system_prompt(), ki_dashboard.system_prompt()
        i18n.save("en")
        for mod, text in ((ki_chat, german[0]), (ki_dashboard, german[1])):
            self.assertTrue(mod.system_prompt().startswith(text))
            self.assertIn("English", mod.system_prompt()[len(text):])

    def test_rounds_of_the_ai_are_reported_in_the_language(self):
        import advisor
        import notifications
        i18n.save("en")
        with mock.patch.object(notifications, "config", return_value={"ki_done": {"on": True, "app": True}}), mock.patch.object(notifications, "deliver") as sent:
            notifications.event("ki_done", "DepotLive: KI-Runde fertig", "ki, 05.11. 15:40: Die Runde ist abgeschlossen.")
        self.assertEqual(sent.call_args[0][1][0]["message"], "ki, 05/11 15:40: the round is finished.")
        i18n.save("de")
        self.assertEqual([a["message"] for a in advisor.list_alerts() if a["type"] == "ki_done"], ["ki, 05.11. 15:40: Die Runde ist abgeschlossen."])
        advisor.dismiss(next(a["id"] for a in advisor.list_alerts() if a["type"] == "ki_done"))


if __name__ == "__main__":
    if sys.argv[1:] == ["lower"]:
        old = {}
        if os.path.exists(BASELINE):
            with open(BASELINE, encoding="utf-8") as f:
                old = json.load(f)
        new = {**old, **counted()}
        more = [n for side, files in new.items() for n, c in files.items() if old and c > old.get(side, {}).get(n, 0)]
        if more:
            sys.exit(f"More fixed texts than before, not written: {', '.join(more)}")
        with open(BASELINE, "w", encoding="utf-8") as f:
            json.dump(new, f, indent=1, sort_keys=True, ensure_ascii=False)
            f.write("\n")
    else:
        unittest.main()
