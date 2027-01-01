"""The currency amounts are shown in: settings['currency_config'] = {updated_at, currency} (port: frontend/src/local/currency.js -
keep both in sync). One choice for the whole app, synced with the phone, the newer one wins.

What is stored stays in euro, rates come from fx.py. The simulation, real orders and everything an AI gets stay in euro too.
The currencies are data in frontend/src/currencies.json: those with a reference rate of the ECB. Its "ready" switches the choice
on, once the views convert; until then everything is shown in euro, but a choice that comes from another device is kept."""
import json
import os
import re
from datetime import datetime, timezone

from database import get_setting, set_setting

KEY = "currency_config"
EURO = "EUR"

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "src", "currencies.json"),
          encoding="utf-8") as _f:
    _DATA = json.load(_f)
CURRENCIES = _DATA["currencies"]      # without the euro
MINOR = _DATA["minor"]                # pence and the like: {how it is written: [currency, how many make one]}
READY = _DATA["ready"]


def unit(code):
    """(currency, how many of these make one of it) of a code as a broker writes it; None for one without rates of the ECB."""
    if not isinstance(code, str):
        return None
    if code in MINOR:
        return tuple(MINOR[code])
    return (code, 1) if code == EURO or code in CURRENCIES else None


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _time(data):
    return data["updated_at"] if isinstance(data.get("updated_at"), str) else ""


def view():
    """An unknown currency (from a newer version on the other device) counts as euro, but stays stored."""
    data = _stored()
    code = data.get("currency")
    return {"currency": code if isinstance(code, str) and code in CURRENCIES else EURO, "updated_at": _time(data), "ready": READY}


def current():
    """What the views are to convert to."""
    return view()["currency"] if READY else EURO


def save(code):
    if code != EURO and (not isinstance(code, str) or code not in CURRENCIES):
        raise ValueError(code)
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    set_setting(KEY, json.dumps({"updated_at": now, "currency": code}))
    return view()


def merge(theirs):
    """From a paired phone: the newer choice wins. Older apps send none."""
    if isinstance(theirs, dict) and re.fullmatch("[A-Z]{3}", str(theirs.get("currency"))) and _time(theirs) > _time(_stored()):
        set_setting(KEY, json.dumps({"updated_at": theirs["updated_at"], "currency": theirs["currency"]}))
