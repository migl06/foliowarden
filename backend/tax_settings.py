"""What the user says about their tax: settings['tax_config'] = {updated_at, country, church, rate, allowance, kinds: {isin: kind}}.
Port: frontend/src/local/taxSettings.js, keep both in sync. Synced with the phone, the newer choice wins.

The allowance used to be a setting of its own ('sparerpauschbetrag'). It counts until this one has a value, and is written along for
phones with an older version of the app."""
import json
import math
import re
from datetime import date, datetime, timezone

import tax
import tax_profiles
from database import get_positions, get_setting, get_transactions, set_setting

KEY = "tax_config"
OLD_ALLOWANCE = "sparerpauschbetrag"
DEFAULT_COUNTRY = "de"


def _amount(v, highest=1e9):
    """A number from 0 to `highest`, or None."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return min(max(v, 0.0), highest) if math.isfinite(v) else None


def _kinds(country):
    return {k for p in tax.profiles(country) for k in p["kinds"]}


def _states(country):
    return tax.profiles(country)[-1]["rate"].get("church", {})


def _clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    country = raw.get("country") if raw.get("country") in tax.countries() else DEFAULT_COUNTRY
    church, kinds = raw.get("church"), raw.get("kinds") if isinstance(raw.get("kinds"), dict) else {}
    known = _kinds(country)
    return {"country": country, "church": church if isinstance(church, str) and church in _states(country) else None,
            "rate": _amount(raw.get("rate"), 100.0), "allowance": _amount(raw.get("allowance")),
            "kinds": {str(i): k for i, k in kinds.items() if i and isinstance(k, str) and k in known}}


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def unknown_country(raw=None):
    """The chosen country if its rules are not on this device (they were loaded on the other one), else None."""
    country = (_stored() if raw is None else raw).get("country")
    return country if isinstance(country, str) and re.fullmatch("[a-z]{2}", country) and country not in tax.countries() else None


def load():
    """The answers, checked, as tax.py wants them."""
    cfg = _clean(_stored())
    if cfg["allowance"] is None:
        cfg["allowance"] = _amount(get_setting(OLD_ALLOWANCE))
    return cfg


def names():
    """{isin: name}: one name per paper, or a sale could be read as another kind than its dividend."""
    return {t["isin"]: t.get("name") for t in [*reversed(get_transactions(limit=None)), *get_positions()] if t.get("isin")}


def view():
    cfg = load()
    p = tax.profile(cfg["country"], date.today().year)
    papers = [{"isin": i, "name": n, **dict(zip(("kind", "by"), tax.kind_in(p, cfg, i, n)))} for i, n in names().items()]
    held = {x["isin"] for x in get_positions()}
    papers.sort(key=lambda x: (x["by"] != "unclear", x["isin"] not in held, str(x["name"]).lower()))
    legal = p.get("allowance")
    return {"country": cfg["country"], "countries": tax.countries(), "questions": p["questions"], "church": cfg["church"], "rate": cfg["rate"],
            "states": [{"id": k, "name": v["name"], "percent": v["value"]} for k, v in _states(cfg["country"]).items()],
            "allowance": tax.allowance(p, cfg), "legal_allowance": legal and {k: v["value"] for k, v in legal.items()},
            "kinds": [{"id": k, "free": v.get("gains_free", {}).get("value", 0), "after_years": v.get("free_after_years", {}).get("value")}
                      for k, v in p["kinds"].items()], "papers": papers, "sources": list(p["sources"].values()), "checked_until": p["checked_until"],
            "unknown_country": unknown_country(), "profile": origin(p)}


def origin(p):
    """Where the rules come from: {year, version, checked by a person, downloaded}."""
    entry = tax_profiles.in_use()[p["country"]][p["from_year"]][0]
    return {"year": p["from_year"], **{k: entry[k] for k in ("version", "checked", "downloaded")}}


def _write(updated_at, cfg):
    cfg = _clean(cfg)
    set_setting(KEY, json.dumps({"updated_at": updated_at, **cfg}))
    if cfg["allowance"] is not None:
        set_setting(OLD_ALLOWANCE, str(cfg["allowance"]))


def save(changes):
    """`changes` has only what is new; a kind of None goes back to the suggestion. ValueError for an answer that does not exist."""
    cfg = {**load(), **{k: changes[k] for k in ("country", "church", "rate", "allowance") if k in changes}}
    kinds = changes.get("kinds") if isinstance(changes.get("kinds"), dict) else {}
    cfg["kinds"] = {i: k for i, k in {**cfg["kinds"], **kinds}.items() if k is not None}
    clean = _clean(cfg)
    if clean["country"] != cfg["country"] or any(changes.get(k) is not None and clean[k] is None for k in ("church", "rate", "allowance")) \
            or any(k is not None and i not in clean["kinds"] for i, k in kinds.items()):
        raise ValueError("tax setting")
    _write(datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), clean)


def merge(theirs):
    """From a paired phone: the newer choice wins. A country whose rules are not here waits until they are."""
    if isinstance(theirs, dict) and not unknown_country(theirs) and isinstance(theirs.get("updated_at"), str) and theirs["updated_at"] > str(_stored().get("updated_at") or ""):
        _write(theirs["updated_at"], theirs)
