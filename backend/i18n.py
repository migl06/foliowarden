"""Texts, numbers and dates in the language of the app (port: frontend/src/i18n.js - keep both in sync).

The texts are the same files the interface uses, frontend/src/locales/<language>.json. How to use them: docs/translating.md.
  t("err.x", n=3)     the text, now: for errors and answers that are shown at once
  msg("sync.x", n=3)  a finished text that also knows its key: for texts that are kept and shown later (fresh, as_data)
A text missing in the language appears in English, never as its key. Where Windows needs other words there is a second text,
<key>.windows; only t() chooses. What the frozen simulation reads or writes stays German
and has nothing to do with this module."""
import glob
import json
import logging
import math
import os
import re
import sys
import time
import urllib.parse
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

import appinfo
from system import TEXT_FORM

log = logging.getLogger(__name__)
FALLBACK = "en"
_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "frontend", "src", "locales")


def _read():
    out = {}
    for path in sorted(glob.glob(os.path.join(_DIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            out[os.path.splitext(os.path.basename(path))[0]] = json.load(f)
    return out


LOCALES = _read()
with open(os.path.join(os.path.dirname(_DIR), "currencies.json"), encoding="utf-8") as _f:
    _CURRENCIES = json.load(_f)["currencies"]
with open(os.path.join(os.path.dirname(_DIR), "regions.json"), encoding="utf-8") as _f:       # made by tools/regions.mjs
    # notifications, files and the terminal get ordinary spaces; the interface writes protected ones
    REGIONS = json.loads(re.sub("[\u00a0\u202f]", " ", _f.read()))["regions"]
COUNTRIES = list(dict.fromkeys(tag[3:] for tag in REGIONS))
_STORED = "SELECT key, value FROM settings WHERE key IN ('language', 'language_seen', 'format_region', 'format_region_seen')"
_fixed = None        # tests: always this language
_fixed_region = ""
_cached = (None, 0.0, (FALLBACK, ""))


def offered(tag):
    """'de_AT.UTF-8' -> 'de'; anything unknown -> English."""
    code = re.split(r"[-_.@]", str(tag or "").lower())[0]
    return code if code in LOCALES else FALLBACK


def system():
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(name):
            return offered(os.environ[name])
    return FALLBACK


def system_region():
    """'de_AT.UTF-8' -> 'AT'; '' for a country without forms of its own."""
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(name):
            found = re.match(r"[A-Za-z]+[-_]([A-Za-z]{2})\b", os.environ[name])
            return _country(found[1].upper()) if found else ""
    return ""


def _country(code):
    return code if code in COUNTRIES else ""


def fix(lang, region=""):
    global _fixed, _fixed_region
    _fixed, _fixed_region = lang, region


def settings():
    """{choice: 'auto' or a language, seen: what the interface last showed, region: 'auto', a country or '' (as the language always
    wrote, for who used the app before there was a choice), region_seen: the country of the device that showed the interface}"""
    import database
    if not os.path.exists(database.DB_PATH):   # asking for the language must not create a depot
        return {"choice": "auto", "seen": "", "region": "auto", "region_seen": ""}
    conn = database.get_connection()
    try:
        found = dict(conn.execute(_STORED).fetchall())
    finally:
        conn.close()
    choice, seen, region = found.get("language"), found.get("language_seen"), found.get("format_region")
    return {"choice": choice if choice in LOCALES else "auto", "seen": seen if seen in LOCALES else "",
            "region": region if region == "auto" else _country(region), "region_seen": _country(found.get("format_region_seen"))}


def current():
    """The chosen language, else the one the interface found in the browser, else the one of the computer."""
    return _shown()[0]


def _shown():
    """(language, country whose forms count or '')"""
    global _cached
    if _fixed:
        return _fixed, _fixed_region
    if "database" not in sys.modules:
        return _peek()
    import database
    path, at, shown = _cached
    if path == database.DB_PATH and time.monotonic() - at < 2:
        return shown
    try:
        s = settings()
        shown = _chosen(s["choice"], s["seen"], s["region"], s["region_seen"])
    except Exception as e:   # no settings table yet, database busy: a text is still needed
        log.debug("language unknown: %s", e)
        return system(), ""
    _cached = (database.DB_PATH, time.monotonic(), shown)
    return shown


def _chosen(choice, seen, region, region_seen):
    return (choice if choice != "auto" else seen or system()), (region if region != "auto" else region_seen or system_region())


def _peek():
    """_shown() for a command line that has not opened the database: importing database would create a missing depot or bring
    an old one up to date, so the settings are only read here."""
    try:
        import dbaccess
        import paths
        path = paths.db_path()
        if os.path.exists(path) and os.path.getsize(path):
            conn = dbaccess.connect(urllib.parse.quote(path), readonly=True)
            try:
                found = dict(conn.execute(_STORED))
            finally:
                conn.close()
            region = found.get("format_region", "")
            shown = _chosen(found.get("language", "auto"), found.get("language_seen"), region if region == "auto" else _country(region), _country(found.get("format_region_seen")))
            if shown[0] in LOCALES:
                return shown
    except Exception as e:   # locked, damaged, not set up yet: a text is still needed
        log.debug("language unknown: %s", e)
    return system(), ""


def save(choice=None, seen=None, region=None, region_seen=None):
    global _cached
    import database
    if choice is not None:
        if choice != "auto" and choice not in LOCALES:
            raise ValueError(t("lang.unknown"))
    if region is not None and region not in ("", "auto") and region not in COUNTRIES:
        raise ValueError(t("formats.unknown"))
    if choice is not None:
        database.set_setting("language", choice)
    if seen in LOCALES:
        database.set_setting("language_seen", seen)
    if region is not None:
        database.set_setting("format_region", region)
    if region_seen is not None:
        database.set_setting("format_region_seen", _country(region_seen))
    _cached = (None, 0.0, (FALLBACK, ""))
    return settings()


def migrate(used_before=None):
    """First start with languages: who used the app before keeps German, whatever the browser says. Everyone else follows the system,
    also with the region. Who had a language before there were regions has none stored and keeps the form of that language."""
    import database
    if database.get_setting("language") is not None:
        return
    if used_before is None:
        import comparisons
        used_before = comparisons.used_before()
    save("de" if used_before else "auto", region="" if used_before else "auto")


# ---------------------------------------------------------------- numbers and dates

def _forms(lang=None):
    """How the language writes in the region, from regions.json. A country without this language (en + DE) writes as its first one does."""
    shown, region = _shown()
    lang = lang or shown
    tag = f"{lang}-{region}"
    if tag not in REGIONS:
        tag = next((r for r in REGIONS if region and r.endswith(region)), LOCALES[lang]["_meta"]["locale"])
    return REGIONS[tag]


def _grouped(digits, by, lakh):
    """1234567 -> 1,234,567, in India 12,34,567."""
    head, tail = digits[:-3], digits[-3:]
    step = 2 if lakh else 3
    while head:
        head, tail = head[:-step], head[-step:] + by + tail
    return tail


def number(v, d=2, sign=False, lang=None, amount=False):
    m = _forms(lang)
    if not math.isfinite(v):
        return str(v)
    whole, _, part = f"{abs(v):.{d}f}".partition(".")
    text = _grouped(whole, amount and m.get("money_group") or m["group"], m.get("lakh"))
    text += (amount and m.get("money_decimal") or m["decimal"]) + part if part else ""
    return ("-" if v < 0 and re.search(r"[1-9]", text) else "+" if sign and v > 0 else "") + text


def _with_sign(pattern, text, inside=False):
    """The sign stands before the currency: -CHF 5.00, in Switzerland before the number: CHF-5.00"""
    head = text[0] if text[0] in "+-" else ""
    if head and inside:
        return re.sub(r" ?\{n\}", lambda _: text, pattern)
    return head + pattern.replace("{n}", text[len(head):])


def _amount(v, ccy, d, sign, lang):
    m = _forms(lang)
    pattern = m["money"].get(ccy) or m["money"]["other"].replace("{c}", ccy)
    return _with_sign(pattern, number(v, d, sign, lang, amount=True), "sign" in m)


def euro(v, d=2, sign=False, lang=None):
    return _amount(v, "EUR", d, sign, lang)


def money(v, ccy, d=2, sign=False, lang=None):
    """An amount that is in `ccy` already, see fx.py. d counts as for euro: a currency without cents shows two digits less."""
    if ccy == "EUR":
        return euro(v, d, sign, lang)
    d = max(0, d - 2 + _CURRENCIES.get(ccy, {}).get("digits", 2))
    if math.isfinite(v) and abs(v) < 1e15:      # a half goes up, as the interface rounds
        v = float(Decimal(str(v)).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP))
    return _amount(v, ccy, d, sign, lang)


def percent(v, d=2, sign=False, lang=None):
    return _with_sign(_forms(lang)["percent"], number(v, d, sign, lang))


def day(v, f="date", lang=None):
    """A date, datetime, '2026-11-05…' or '05.11.2026 …' in the region's form; anything else as it is. f: date, short, time, full, moment.
    With time also a bare '14:05'."""
    if isinstance(v, str):
        try:
            de = re.match(r"(\d\d)\.(\d\d)\.(\d{4})(?:,? (\d\d):(\d\d))?", v)
            bare = f == "time" and re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", v)
            v = (datetime(2000, 1, 1, int(bare[1]), int(bare[2])) if bare else datetime.fromisoformat(v) if not de else
                 datetime(*(int(x or 0) for x in (de[3], de[2], de[1], de[4], de[5]))))
        except ValueError:
            return v
    if not isinstance(v, date):
        return str(v if v is not None else "")
    m = _forms(lang)
    clock = ""
    if isinstance(v, datetime):
        clock = (m["time"].replace("{hh}", f"{v:%H}").replace("{h}", str(v.hour % 12 or 12)).replace("{min}", f"{v:%M}")
                 .replace("{ap}", m.get("am" if v.hour < 12 else "pm", "")))
    if f == "time":
        return clock
    text = m["date_short" if f in ("short", "moment") else "date"]
    text = text.replace("{dd}", f"{v:%d}").replace("{mm}", f"{v:%m}").replace("{yyyy}", f"{v:%Y}")
    return m["date_time"].replace("{date}", text).replace("{time}", clock) if f in ("full", "moment") and clock else text


def for_model(fields):
    """What the prompt of the question chat and the AI dashboard says about the language of the answer; German is what they ask for anyway."""
    lang = current()
    if lang == "de":
        return ""
    return (f"\n\nSprache: Die App ist auf {LOCALES[lang]['_meta']['name']} ({lang}) eingestellt. Schreib {fields} in dieser Sprache, auch wenn Daten, Kennungen und "   # i18n-ok
            f"diese Anweisung deutsch sind und auch wenn der Nutzer in einer anderen Sprache fragt. Zahlen dann so: {euro(1234.56)}, "   # i18n-ok
            f"{percent(3.4, 1)}, {day(date(2026, 11, 5))}. Kennungen und Feldnamen bleiben unverändert.")   # i18n-ok


# ---------------------------------------------------------------- texts

def _plural(lang, n):
    """one / other. Languages with more forms (Polish, Arabic …) need their rule here; the interface knows them all by itself."""
    return "one" if (n in (0, 1) if lang in ("fr", "pt") else n == 1) else "other"


def _value(v, lang):
    if v is None:
        return ""
    if isinstance(v, Msg):
        return t(v.key, lang, **v.vars)
    if not isinstance(v, dict):
        return str(v)
    if "k" in v:
        return t(v["k"], lang, **(v.get("v") or {}))
    if "term" in v:
        return term(*v["term"], lang=lang)
    if "date" in v:
        return day(v["date"], v.get("f", "date"), lang)
    if "c" in v:
        return "–" if v.get("n") is None else money(v["n"], str(v["c"]), v.get("d", 2), bool(v.get("s")), lang)
    for name, fn, d in (("eur", euro, 2), ("pct", percent, 2), ("n", number, 0)):
        if name in v:
            return "–" if v[name] is None else fn(v[name], v.get("d", d), bool(v.get("s")), lang)
    return ""


def t(key, lang=None, **vars):
    lang = lang or current()
    key = key + TEXT_FORM if key + TEXT_FORM in LOCALES[FALLBACK] else key
    text = LOCALES[lang].get(key, LOCALES[FALLBACK].get(key))
    if text is None:
        log.error("missing text: %s", key)
        return ""
    if isinstance(text, dict):
        n = vars.get("n")
        text = text.get(_plural(lang, n.get("n") if isinstance(n, dict) else n)) or text["other"]
    text = text.replace("{app}", appinfo.NAME)
    if not vars:
        return text
    text = re.sub(r"\{(\w+)\}", lambda m: _value(vars[m[1]], lang) if m[1] in vars else m[0], text)
    return re.sub(r"(?i)\b([ap]\.?m\.?) Uhr\b", r"\1", text) if lang == "de" and "am" in _forms(lang) else text   # i18n-ok: "2:05 PM", not "2:05 PM Uhr"


class Msg(str):
    """Reads like a normal text (in the language at the time it was made) and can be said again in another one."""
    key: str
    vars: dict

    def __reduce__(self):   # copies and pickles keep the key
        return msg, (self.key,), {"vars": self.vars}


def msg(key, **vars):
    m = Msg(t(key, **vars))
    m.key, m.vars = key, vars
    return m


def as_data(m):
    """{k, v} for JSON, as frontend/src/i18n.js reads it; a plain text stays a text."""
    if isinstance(m, Msg):
        return {"k": m.key, **({"v": {n: as_data(v) for n, v in m.vars.items()}} if m.vars else {})}
    return m


def tx(x):
    """Text of a msg() or its data in the current language; a finished text as it is."""
    return _value(x, current()) if isinstance(x, (Msg, dict)) else "" if x is None else str(x)


def fresh(x):
    """The same structure with every kept message in the current language."""
    if isinstance(x, Msg):
        return tx(x)
    if isinstance(x, dict):
        return {k: fresh(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [fresh(v) for v in x]
    return x


def term(kind, name, lang=None):
    """A German name that is an identifier in the data (country, sector …) for display; unknown ones as they are."""
    key = f"{kind}.{name}"
    return t(key, lang) if key in LOCALES[FALLBACK] else str(name or "")


def known(area, text, lang=None):
    """A German name the code and the model work with (a column of the AI dashboard, a preset title), as people read it:
    the text of <area>.* that reads the same in German. Anything else, e.g. a name the user typed, stays."""
    lang = lang or current()
    if lang == "de":
        return text
    key = next((k for k, v in LOCALES["de"].items() if v == text and k.startswith(f"{area}.")), None)
    return t(key, lang) if key else text


def localized(row, fields=("title", "message", "evidence")):
    """An alert with its texts in the current language, if they were stored with their keys (data.i18n)."""
    kept = (row.get("data") or {}).get("i18n") if isinstance(row.get("data"), dict) else None
    if not kept:
        return row
    return {**row, **{f: tx(kept[f]) for f in fields if isinstance(kept.get(f), dict) and kept[f].get("k") in LOCALES[FALLBACK]}}


if __name__ == "__main__":      # for the shell scripts: i18n.py <key> [name=value …]
    print(t(sys.argv[1], **dict(a.split("=", 1) for a in sys.argv[2:])))
