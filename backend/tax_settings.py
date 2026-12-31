"""What the user says about their tax: settings['tax_config'] = {updated_at, country, church, rate, allowance, allowances, kinds: {isin: kind}}.
Port: frontend/src/local/taxSettings.js, keep both in sync. Synced with the phone, the newer choice wins.

The allowance used to be a setting of its own ('sparerpauschbetrag'). It counts until this one has a value, and is written along for
phones with an older version of the app. It is in euro; `allowances` {currency: amount} has those for rules in another currency, so
none is ever read in the wrong one."""
import json
import math
import re
from datetime import date, datetime, timezone

import converted
import fx
import quant
import tax
import tax_profiles
from currency import CURRENCIES, EURO
from database import get_positions, get_setting, get_transactions, set_setting

KEY = "tax_config"
OLD_ALLOWANCE = "sparerpauschbetrag"
BEFORE_THE_CHOICE = "de"      # what counted for everyone before the user had to choose a country


def _amount(v, highest=1e9):
    """A number from 0 to `highest`, or None."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return min(max(v, 0.0), highest) if math.isfinite(v) else None


def _kinds(country):
    if not country:
        return tax_profiles.KINDS      # tax is off: what was said about the papers stays
    return {k for p in tax.profiles(country) for k in p["kinds"]}


def _states(country):
    if not country:
        return {}
    return tax.profiles(country)[-1]["rate"].get("church", {})


def currency_of(country):
    """The currency the tax of this country is calculated in, whatever is shown elsewhere."""
    return tax_profiles.currency_of(tax.profile(country, date.today().year)) if country else EURO


def _clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    country = raw.get("country") if raw.get("country") in tax.countries() else None
    church, kinds = raw.get("church"), raw.get("kinds") if isinstance(raw.get("kinds"), dict) else {}
    known, theirs = _kinds(country), raw.get("allowances") if isinstance(raw.get("allowances"), dict) else {}
    others = {c: _amount(v) for c, v in theirs.items() if c in CURRENCIES and _amount(v) is not None}
    return {"country": country, "church": church if isinstance(church, str) and church in _states(country) else None,
            "rate": _amount(raw.get("rate"), 100.0), "allowance": _amount(raw.get("allowance")),
            "kinds": {str(i): k for i, k in kinds.items() if i and isinstance(k, str) and k in known}, **({"allowances": others} if others else {})}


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


def _answers():
    stored = _stored()
    if not stored and get_setting(OLD_ALLOWANCE):       # answered before there was a choice of country
        stored = {"country": BEFORE_THE_CHOICE}
    cfg = _clean(stored)
    if cfg["allowance"] is None:
        cfg["allowance"] = _amount(get_setting(OLD_ALLOWANCE))
    return cfg


def load():
    """The answers, checked, as tax.py wants them: `allowance` is the one in the currency of the rules."""
    cfg = _answers()
    others, ccy = cfg.pop("allowances", {}), currency_of(cfg["country"])
    return cfg if ccy == EURO else {**cfg, "allowance": others.get(ccy)}


def rates(country):
    """The rates of the ECB for the currency of the rules, None for euro: then nothing is converted and nobody is asked."""
    ccy = currency_of(country)
    return None if ccy == EURO else fx.rates(ccy)


def bookings(table):
    """The bookings in the currency of the rules, each amount at the rate of its day. Without a rate, or where only the day is known
    on which a plugin first saw a holding, an amount is NaN: never a guess."""
    txs = get_transactions(limit=None)
    if table is None:
        return txs
    lost = {k: math.nan for k in converted.BOOKED}
    return [{**t, **lost} if t.get("order_no") == f"{t.get('broker')}-{t.get('isin')}" else t for t in converted.bookings(txs, table, math.nan)]


def sale_estimate(shares, buy_price, price, position=None):
    """(tax, gain) in euro of a sale for hints beside a position: none without a chosen country, the flat rate for Germany, else the
    country's. Rules in another currency tax the gain in that one, from the purchases of `position`; tax None: a rate is missing."""
    tax_de, gain = quant.sale_tax(shares, buy_price, price)
    cfg = load()
    if not cfg["country"]:
        return 0.0, gain
    if cfg["country"] == "de":
        return tax_de, gain
    table = rates(cfg["country"])
    if table is not None:
        now, cost = table.latest(), position and average_cost(position, table)
        if not now or cost is None:
            return None, gain
        due = tax.tax_on(tax.profile(cfg["country"], date.today().year), cfg, max(shares * (price * now[0] - cost), 0.0))
        return (due or 0.0) / now[0], gain
    return tax.tax_on(tax.profile(cfg["country"], date.today().year), cfg, max(gain, 0.0)) or 0.0, gain


def average_cost(position, table):
    """What a share of the holding cost in the currency of the rules; None if a purchase or its rate is missing."""
    from trade_history import open_lots
    booked = open_lots([position], with_cost=True, txs=bookings(table))[0]
    held = sum(lot["shares"] for lot in booked["lots"])
    cost = sum(lot["shares"] * lot["cost"] for lot in booked["lots"]) / held if held and booked["unknown"] < 1e-4 else math.nan
    return None if cost != cost else cost


def names():
    """{isin: name}: one name per paper, or a sale could be read as another kind than its dividend."""
    return {t["isin"]: t.get("name") for t in [*reversed(get_transactions(limit=None)), *get_positions()] if t.get("isin")}


def view():
    cfg = load()
    every = {"countries": tax.countries(), "names": tax_profiles.own_names(), "unknown_country": unknown_country(),
             "chosen": bool(_stored()) or cfg["country"] is not None}
    if not cfg["country"]:
        return {**every, "country": None, "questions": [], "church": None, "rate": None, "states": [], "allowance": 0, "legal_allowance": None,
                "kinds": [], "papers": [], "sources": [], "checked_until": None, "profile": None}
    p = tax.profile(cfg["country"], date.today().year)
    papers = [{"isin": i, "name": n, **dict(zip(("kind", "by"), tax.kind_in(p, cfg, i, n)))} for i, n in names().items()]
    held = {x["isin"] for x in get_positions()}
    papers.sort(key=lambda x: (x["by"] != "unclear", x["isin"] not in held, str(x["name"]).lower()))
    legal, ccy = p.get("allowance"), currency_of(cfg["country"])
    if ccy != EURO:
        every["currency"] = ccy
    if tax_profiles.in_use()[cfg["country"]][p["from_year"]][0].get("currency_said") is False:
        every["currency_unsaid"] = True
    return {**every, "country": cfg["country"], "questions": p["questions"], "church": cfg["church"], "rate": cfg["rate"],
            "states": [{"id": k, "name": v["name"], "percent": v["value"]} for k, v in _states(cfg["country"]).items()],
            "allowance": tax.allowance(p, cfg), "legal_allowance": legal and {k: v["value"] for k, v in legal.items()},
            "kinds": [{"id": k, "free": v.get("gains_free", {}).get("value", 0), "after_years": v.get("free_after_years", {}).get("value")}
                      for k, v in p["kinds"].items()], "papers": papers, "sources": list(p["sources"].values()), "checked_until": p["checked_until"],
            "profile": origin(p)}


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
    cfg = {**_answers(), **{k: changes[k] for k in ("country", "church", "rate") if k in changes}}
    ccy = currency_of(cfg["country"]) if cfg["country"] in tax.countries() else EURO
    if "allowance" in changes and ccy == EURO:
        cfg["allowance"] = changes["allowance"]
    elif "allowance" in changes:
        cfg["allowances"] = {**cfg.get("allowances", {}), ccy: changes["allowance"]}
    kinds = changes.get("kinds") if isinstance(changes.get("kinds"), dict) else {}
    cfg["kinds"] = {i: k for i, k in {**cfg["kinds"], **kinds}.items() if k is not None}
    clean = _clean(cfg)
    said = {**clean, "allowance": clean["allowance"] if ccy == EURO else clean.get("allowances", {}).get(ccy)}
    if clean["country"] != cfg["country"] or any(changes.get(k) is not None and said[k] is None for k in ("church", "rate", "allowance")) \
            or any(k is not None and i not in clean["kinds"] for i, k in kinds.items()):
        raise ValueError("tax setting")
    _write(datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), clean)


def merge(theirs):
    """From a paired phone: the newer choice wins. A country whose rules are not here waits until they are. An older app sends no
    `allowances`; those said here stay."""
    if isinstance(theirs, dict) and not unknown_country(theirs) and isinstance(theirs.get("updated_at"), str) and theirs["updated_at"] > str(_stored().get("updated_at") or ""):
        _write(theirs["updated_at"], {"allowances": _stored().get("allowances"), **theirs})
