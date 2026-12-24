"""What the depot is compared with (port: frontend/src/local/comparisons.js - keep both in sync).

The presets are data in frontend/src/comparisons.json, the user's own list is in settings['comparisons_config']:
  {"updated_at": ts, "classic": bool, "items": [{id, name, group, color, hint, source, line?, chart, hidden}]}
"classic" marks a user from before the list became editable: they keep everything they saw then. The comparison index of a
simulation is part of that run's rules and has nothing to do with this list."""
import json
import os
import re

from database import get_connection, get_setting, set_setting
from watchlists import now_iso

KEY = "comparisons_config"
MAX_ITEMS = 40
GROUPS = ("stocks", "safe", "real", "own")
_ID = re.compile(r"^[A-Za-z0-9_.^=-]{1,40}$")
_SYMBOL = re.compile(r"^[A-Za-z0-9.^=-]{1,24}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "src", "comparisons.json"),
          encoding="utf-8") as _f:
    DATA = json.load(_f)
CATALOG = {item["id"]: item for item in DATA["catalog"]}


def _source(raw):
    """A checked source, or None."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    if kind == "price":
        symbol, ccy = str(raw.get("symbol") or ""), str(raw.get("ccy") or "")
        if not _SYMBOL.match(symbol):
            return None
        return {"type": kind, "symbol": symbol, **({"ccy": ccy} if re.match(r"^[A-Za-z]{3}$", ccy) else {})}
    if kind == "rate":
        rate = raw.get("rate")
        if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not -5 <= rate <= 50:
            return None
        return {"type": kind, "rate": rate}
    if kind == "ecb_deposit":
        return {"type": kind}
    if kind == "ecb_yield" and raw.get("series") in ("SR_1Y", "SR_10Y"):
        return {"type": kind, "series": raw["series"]}
    if kind in ("hicp", "hpi") and re.match(r"^[A-Z]{2}$", str(raw.get("geo") or "")):
        return {"type": kind, "geo": raw["geo"]}
    return None


def clean(items):
    out, seen = [], set()
    for raw in items if isinstance(items, list) else []:
        if not isinstance(raw, dict):
            continue
        key, source, name = str(raw.get("id") or ""), _source(raw.get("source")), str(raw.get("name") or "").strip()[:60]
        if not _ID.match(key) or key in seen or not source or not name or key in ("real", "sim_ki", "sim_regel"):
            continue
        seen.add(key)
        item = {"id": key, "name": name, "group": raw["group"] if raw.get("group") in GROUPS else "own",
                "color": raw["color"] if _COLOR.match(str(raw.get("color") or "")) else "#94a3b8",
                "hint": str(raw.get("hint") or "")[:160], "source": source, "chart": raw.get("chart") is True,
                "hidden": raw.get("hidden") is True}
        line = _source(raw.get("line"))
        if line:
            item["line"] = line
        out.append(item)
    return out[:MAX_ITEMS]


def presets(classic):
    if classic:
        return clean(DATA["catalog"])
    return clean([{**CATALOG[key], "chart": True} for key in DATA["standard"]])


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def books():
    """{book: it has a run} of the simulation and the real-money agent."""
    import simulation
    conn = get_connection()
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
        return {key: b["table"] in tables and conn.execute(f"SELECT 1 FROM {b['table']} LIMIT 1").fetchone() is not None
                for key, b in simulation.BOOKS.items()}
    finally:
        conn.close()


def _used_before():
    conn = get_connection()
    try:
        traded = conn.execute("SELECT 1 FROM transactions LIMIT 1").fetchone() is not None
    finally:
        conn.close()
    return traded or any(books().values())


def _write(items, classic, updated_at):
    set_setting(KEY, json.dumps({"updated_at": updated_at, "classic": classic, "items": items}, ensure_ascii=False))


def _layout_version():
    try:
        return json.loads(get_setting("ui_config", "") or "{}").get("version")
    except (ValueError, AttributeError):
        return None


def migrate(classic=None):
    """First start with this list: a depot with bookings or a simulation belongs to a user from before, whose view is written
    into the settings as it is (also what was only ever the default). Everyone else starts small."""
    if _stored():
        return False
    classic = _used_before() if classic is None else classic
    if classic and _layout_version() != DATA["classic_layout"]["version"]:   # none saved: the app showed the default
        set_setting("ui_config", json.dumps(DATA["classic_layout"], ensure_ascii=False))
    _write(presets(classic), classic, "")
    return True


def config():
    migrate()
    data = _stored()
    return {"updated_at": data.get("updated_at") or "", "classic": data.get("classic") is True, "items": clean(data.get("items"))}


def view():
    """For the app: the list and which depots of the simulation exist."""
    return {**config(), "books": books()}


def save(items):
    _write(clean(items), config()["classic"], now_iso())
    return view()


def merge(theirs):
    """Takes over the phone's list if it is newer."""
    mine = config()
    if isinstance(theirs, dict) and isinstance(theirs.get("items"), list) and (theirs.get("updated_at") or "") > mine["updated_at"]:
        _write(clean(theirs["items"]), mine["classic"], theirs["updated_at"])


def line_source(key):
    """(name, price source) of the chart line of a comparison: the user's list first, then the presets."""
    mine = {i["id"]: i for i in config()["items"]}
    item = mine.get(key) or CATALOG.get(key)
    source = item and (item.get("line") or item["source"])
    return (item["name"], source) if source and source["type"] == "price" else (key, None)
