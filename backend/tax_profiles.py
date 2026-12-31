"""The tax profiles: those the app comes with (tax-profiles/) and newer ones loaded on request (port: frontend/src/local/taxLoad.js,
keep both in sync). The format is described in docs/tax-profiles.md.

Nothing is loaded by itself. check() asks for index.json, loads what is newer and says which values would change; apply() takes over
exactly what was shown. A file counts only if its SHA-256 is the one in the index and every field in it is known and in its range;
otherwise the profile in use stays."""
import functools
import hashlib
import json
import math
import os
import re
import threading
from datetime import date

import paths
from currency import CURRENCIES, EURO

DIR = os.path.join(paths.ROOT, "tax-profiles")
ADDRESS = "https://raw.githubusercontent.com/migl06/foliowarden/main/tax-profiles/"
FORMAT = 1                   # of the index, and of a profile in euro
FORMAT_CURRENCY = 2          # of a profile with `currency`: an app that would take its amounts for euros refuses it
MAX_BYTES, MAX_FILES = 100_000, 300

KINDS = {"stock", "equity_fund", "mixed_fund", "real_estate_fund", "foreign_real_estate_fund", "other", "private_sale"}
POTS = {"other", "stock", "gains"}
OTHER = "other"              # the pot and the kind every profile has
QUESTIONS = {"allowance", "church", "rate"}
MISSING = {"advance_lump_sum", "foreign_tax", "old_funds", "lower_rate", "tariff_option", "fund_income", "large_holdings", "old_holdings",
           "business", "wealth_tax", "one_time_interest", "personal_minimum", "wash_sales", "fund_switches", "regional_rules",
           "several_brokers", "tax_free_accounts", "high_income", "tax_year"}
_NAME = re.compile(r"[a-z]{2}/[12][0-9]{3}\.json")
_URL = re.compile(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+(/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?")
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")

_lock = threading.Lock()
_shown = {}                  # SHA-256 -> (entry, text) of what the last check() showed


class Refused(ValueError):
    """The argument is the reason: too_big, damaged, unknown, newer_app, checksum, older or changed (tax.refused_... in the texts)."""


# ---------------------------------------------------------------- is it a profile?

def _need(ok, why="damaged"):
    if not ok:
        raise Refused(why)


def _fields(x, required, optional=()):
    _need(isinstance(x, dict))
    _need(set(x) <= {*required, *optional}, "unknown")
    _need(set(required) <= set(x))


def _number(v, highest, lowest=0):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and lowest <= v <= highest


def _whole(v, highest, lowest=0):
    return isinstance(v, int) and _number(v, highest, lowest)


def _percent(v):
    return _number(v, 100)


def _day(v):
    try:
        return isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v) is not None and date.fromisoformat(v).year >= 1900
    except ValueError:
        return False


def _text(v, longest):
    return isinstance(v, str) and 0 < len(v) <= longest and not _CONTROL.search(v)


def _one_of(v, known):
    _need(isinstance(v, str))
    _need(v in known, "unknown")
    return True


def _list(v, known):
    _need(isinstance(v, list) and all(isinstance(k, str) for k in v) and len(set(v)) == len(v))
    _need(set(v) <= known, "unknown")


def parse(text):
    """The JSON in it, without what only Python accepts."""
    try:
        return json.loads(text, parse_constant=lambda _: _need(False))
    except (ValueError, RecursionError) as e:
        raise e if isinstance(e, Refused) else Refused("damaged")


def valid(p, country, year):
    """The profile, or Refused. Only what tax.py can calculate passes; an unknown field is refused, never ignored."""
    _need(isinstance(p, dict) and _whole(p.get("format"), 10**6, 1))
    _need(p["format"] == FORMAT or p["format"] == FORMAT_CURRENCY and "currency" in p, "newer_app")
    _fields(p, ("format", "country", "from_year", "checked_until", "questions", "rate", "pots", "dividends", "kinds", "sale_order",
                "missing", "sources", *(["currency"] if p["format"] == FORMAT_CURRENCY else [])),
            ("allowance", "loss_years", "fees_count", "bank_pots"))
    if "currency" in p:
        _one_of(p["currency"], {EURO, *CURRENCIES})     # only what fx.py has rates for
    _need(p["country"] == country and _whole(p["from_year"], 2100, 1990) and p["from_year"] == year)
    _need(_whole(p["checked_until"], year + 60, year))

    _need(isinstance(p["sources"], dict) and 0 < len(p["sources"]) <= 50)
    for key, s in p["sources"].items():
        _need(re.fullmatch(r"[a-z0-9-]{1,40}", key))
        _fields(s, ("title", "url", "read"))
        _need(_text(s["title"], 200) and isinstance(s["url"], str) and len(s["url"]) <= 500 and _URL.fullmatch(s["url"]) and _day(s["read"]))

    def value(x, ok, *more):
        _fields(x, ("value", "source", *more))
        _need(isinstance(x["source"], str) and x["source"] in p["sources"] and ok(x["value"]))
        return x["value"]

    rate = p["rate"]
    _need(isinstance(rate, dict))
    if "scale" in rate:
        _fields(rate, ("scale",))
        _need(isinstance(rate["scale"], dict) and 0 < len(rate["scale"]) <= 20 and "0" in rate["scale"])
        for start, step in rate["scale"].items():
            _need(re.fullmatch(r"0|[1-9][0-9]{0,11}", start))
            value(step, _percent)
    else:
        _fields(rate, ("income",), ("surcharge", "church", "church_lowers_income_tax"))
        if isinstance(rate["income"], dict) and "ask" in rate["income"]:
            _fields(rate["income"], ("ask", "source"))
            _need(rate["income"]["ask"] is True and isinstance(rate["income"]["source"], str) and rate["income"]["source"] in p["sources"])
        else:
            value(rate["income"], _percent)
        if "surcharge" in rate:
            value(rate["surcharge"], _percent)
        _need(("church" in rate) == ("church_lowers_income_tax" in rate))
        if "church" in rate:
            value(rate["church_lowers_income_tax"], lambda v: isinstance(v, bool))
            _need(isinstance(rate["church"], dict) and 0 < len(rate["church"]) <= 60)
            for state, x in rate["church"].items():
                _need(re.fullmatch(r"[A-Z]{2,3}", state))
                value(x, _percent, "name")
                _need(_text(x["name"], 60))

    if "allowance" in p:
        _fields(p["allowance"], ("single", "joint"))
        for x in p["allowance"].values():
            value(x, lambda v: _number(v, 10**9 if "currency" in p else 10**6))      # a yen or a won is small
    if "loss_years" in p:
        value(p["loss_years"], lambda v: _whole(v, 50))
    for key in ("fees_count", "bank_pots"):
        if key in p:
            value(p[key], lambda v: isinstance(v, bool))

    _need(isinstance(p["pots"], dict) and OTHER in p["pots"])
    _need(set(p["pots"]) <= POTS, "unknown")
    for pot in p["pots"].values():
        _fields(pot, ("losses_against",), ("others_percent",))
        against = value(pot["losses_against"], lambda v: _one_of(v, ("same", "all")))
        if "others_percent" in pot:
            value(pot["others_percent"], _percent)
            _need(against == "all")
    _fields(p["dividends"], ("pot",))
    value(p["dividends"]["pot"], lambda v: _one_of(v, p["pots"]))

    _need(isinstance(p["kinds"], dict) and OTHER in p["kinds"])
    _need(set(p["kinds"]) <= KINDS, "unknown")
    for name, kind in p["kinds"].items():
        _need(isinstance(kind, dict) and "pot" in kind)
        if isinstance(kind["pot"], dict) and kind["pot"].get("value", "") is None:
            _need(name != OTHER)
            _fields(kind, ("pot", "free_after_years", "dividends_free"))
            value(kind["pot"], lambda v: True)
            value(kind["free_after_years"], lambda v: _whole(v, 50))
        else:
            _fields(kind, ("pot", "gains_free", "dividends_free"), ("free_if_bought_before",))
            value(kind["pot"], lambda v: _one_of(v, p["pots"]))
            value(kind["gains_free"], _percent)
            if "free_if_bought_before" in kind:
                value(kind["free_if_bought_before"], _day)
        value(kind["dividends_free"], _percent)

    order = value(p["sale_order"], lambda v: _one_of(v, ("fifo", "average")))
    _need(order == "average" or p.get("fees_count", {}).get("value", True), "unknown")      # tax.py leaves fees out only with the average
    _list(p["missing"], MISSING)
    _list(p["questions"], QUESTIONS)
    asked = {q for q, there in (("allowance", "allowance" in p), ("church", "church" in rate), ("rate", "ask" in rate.get("income", {}))) if there}
    _need(set(p["questions"]) == asked)
    return p


def entries(index):
    """The index as {(country, year): entry}, or Refused: a damaged index is not repaired."""
    _need(isinstance(index, dict) and _whole(index.get("format"), 10**6, 1))
    _need(index["format"] == FORMAT, "newer_app")
    _fields(index, ("format", "profiles"))
    _need(isinstance(index["profiles"], list) and len(index["profiles"]) <= MAX_FILES)
    out = {}
    for e in index["profiles"]:
        _fields(e, ("country", "year", "file", "version", "sha256", "checked"))
        _need(isinstance(e["file"], str) and _NAME.fullmatch(e["file"]) and e["file"] == f"{e['country']}/{e['year']}.json")
        _need(_whole(e["year"], 2100, 1990) and _whole(e["version"], 10**6, 1) and isinstance(e["checked"], bool))
        _need(isinstance(e["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", e["sha256"]) and (e["country"], e["year"]) not in out)
        out[e["country"], e["year"]] = e
    return out


def opened(entry, body):
    """The profile in a loaded file, or Refused."""
    _need(len(body) <= MAX_BYTES, "too_big")
    _need(hashlib.sha256(body).hexdigest() == entry["sha256"], "checksum")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("damaged")
    return valid(parse(text), entry["country"], entry["year"])


# ---------------------------------------------------------------- the profiles in use

def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _stamp():
    try:
        s = os.stat(paths.tax_profiles_path())
        return s.st_mtime_ns, s.st_size
    except OSError:
        return None


@functools.lru_cache(maxsize=1)
def _bundled():
    return {key: ({**e, "downloaded": False}, _read(os.path.join(DIR, e["file"])))
            for key, e in entries(_read(os.path.join(DIR, "index.json"))).items()}


def _kept():
    """[(entry, text)] as apply() stored them; nothing if the file is missing or damaged."""
    try:
        stored = _read(paths.tax_profiles_path())
        return [(x["entry"], x["text"]) for x in stored] if isinstance(stored, list) else []
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return []


_own_changes = 0


def own_changed():
    """The user saved or deleted own rules (tax_own.py)."""
    global _own_changes
    _own_changes += 1


@functools.lru_cache(maxsize=1)
def _in_use(stamp):
    """{country: {year: (entry, profile)}}: the bundled ones, and loaded ones where they are newer. Those are checked again each time."""
    found = dict(_bundled())
    for entry, text in _kept():
        try:
            (key, e), = entries({"format": FORMAT, "profiles": [entry]}).items()
            if key not in found or e["version"] > found[key][0]["version"]:
                found[key] = ({**e, "downloaded": True}, opened(e, text.encode("utf-8")))
        except (Refused, AttributeError, UnicodeEncodeError):
            continue
    import tax_own
    for own in tax_own.stored():
        year = own["profile"]["from_year"]
        found[own["code"], year] = ({"country": own["code"], "year": year, "version": 1, "checked": False, "downloaded": False,
                                     "own": own["name"], "currency_said": "currency" in own}, own["profile"])
    out = {}
    for (country, year), pair in sorted(found.items()):
        out.setdefault(country, {})[year] = pair
    return out


def in_use():
    import database
    return _in_use((_stamp(), database.DB_PATH, _own_changes))


def own_names():
    """{code: name} of the user's own rules."""
    return {country: entry["own"] for country, years in in_use().items() for entry, _ in years.values() if "own" in entry}


# ---------------------------------------------------------------- loading newer ones

def currency_of(p):
    """The currency of a profile's amounts, which is also the one its tax is calculated in."""
    return p.get("currency", EURO)


def flat(p):
    """{path: value} of everything that counts, to show what is new."""
    out = {}

    def walk(x, path):
        if isinstance(x, dict) and ("value" in x or "ask" in x):
            out[path] = x.get("value", "ask")
        elif isinstance(x, dict):
            for k, v in x.items():
                walk(v, f"{path}.{k}" if path else k)
    walk({k: v for k, v in p.items() if k != "sources"}, "")
    out["currency"], out["checked_until"], out["missing"] = currency_of(p), p["checked_until"], p["missing"]
    for key, s in p["sources"].items():
        out[f"sources.{key}"] = f"{s['title']} ({s['url']})"
    return out


def changes(old, new):
    """[{path, old, new}]; what is not there on one side has no `old` or `new`. A state of the church tax comes with its name."""
    before, after = flat(old) if old else {}, flat(new)
    out = []
    for path in [*after, *(k for k in before if k not in after)]:
        if path in before and path in after and before[path] == after[path]:
            continue
        change = {"path": path, **({"old": before[path]} if path in before else {}), **({"new": after[path]} if path in after else {})}
        if path.startswith("rate.church."):
            change["name"] = (new if path in after else old)["rate"]["church"][path.rsplit(".", 1)[1]]["name"]
        out.append(change)
    return out


def _get(name):
    import plugins      # the same way of loading: a time limit, a size limit, no word about the user
    return plugins._get(ADDRESS + name, MAX_BYTES)


def _newer(entry, used):
    """Whether the entry is to be loaded; Refused if it would be a step back or a silent change."""
    have = used.get(entry["country"], {}).get(entry["year"])
    if not have:
        return True
    _need(entry["version"] >= have[0]["version"], "older")
    _need(entry["version"] > have[0]["version"] or entry["sha256"] == have[0]["sha256"], "changed")
    return entry["version"] > have[0]["version"]


def check():
    """Looks for newer profiles: {found: [{country, year, version, checked, sha256, changes}], refused: [{country, year, reason}]}.
    OSError if nothing answers, Refused if the index cannot be used."""
    try:
        index = entries(parse(_get("index.json").decode("utf-8")))
    except Refused:
        raise
    except ValueError:                  # too large, or not UTF-8
        raise Refused("damaged")
    used, found, refused, shown = in_use(), [], [], {}
    for (country, year), entry in sorted(index.items()):
        try:
            if not _newer(entry, used):
                continue
            try:
                body = _get(entry["file"])
            except OSError:
                raise
            except ValueError:
                raise Refused("too_big")
            new = opened(entry, body)
        except Refused as e:
            refused.append({"country": country, "year": year, "reason": str(e)})
            continue
        years = used.get(country, {})
        before = years.get(max((y for y in years if y <= year), default=None))      # what counts for that year until now
        shown[entry["sha256"]] = entry, body.decode("utf-8")
        found.append({**{k: entry[k] for k in ("country", "year", "version", "checked", "sha256")}, "currency": currency_of(new), "changes": changes(before and before[1], new)})
    with _lock:
        _shown.clear()
        _shown.update(shown)
    return {"found": found, "refused": refused}


def apply(sums):
    """Takes over what check() showed, by checksum. All or nothing; Refused if it was not shown or is no longer newer."""
    _need(isinstance(sums, list) and sums and all(isinstance(s, str) and s in _shown for s in sums))
    with _lock:
        used, kept = in_use(), {}
        for entry, text in _kept():
            if isinstance(entry, dict):
                kept[str(entry.get("file"))] = {"entry": entry, "text": text}
        for s in sums:
            entry, text = _shown[s]
            _need(_newer(entry, used), "older")
            kept[entry["file"]] = {"entry": entry, "text": text}
        paths.write_private(paths.tax_profiles_path(), json.dumps(list(kept.values()), ensure_ascii=False), sync=True)
        _shown.clear()
    _in_use.cache_clear()
