"""Watchlists (port: frontend/src/local/watchlists.js - keep both in sync).

Stored as one JSON blob in settings['watchlists']:
  {"lists": [{"id", "name", "private", "created_at", "updated_at",
              "items": [{"symbol", "name", "note", "target_price", "target_typed", "added_at", "updated_at", "added_price", "added_by"}]}],
   "removed": {"list:<id>": ts, "item:<id>|<SYMBOL>": ts}}

Two-way sync between PC and phone: merge() keeps the union of both sides, the newer version of anything
edited on both, and drops whatever was explicitly deleted on either side after its last change (tombstones).
A target is in euro. Typed in another currency it has target_typed beside it (converted.typed()), and that one counts.
Private lists are invisible to the AI (MCP server). Timestamps: UTC 'YYYY-MM-DDTHH:MM:SS.mmmZ' (= JS toISOString).
"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from database import get_setting, set_setting
from i18n import t

KEY = "watchlists"
DEFAULT_NAME = "Meine Watchlist"
TOMBSTONE_DAYS = 180


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def slug(name):
    """Lists get their id from the name they were created with, so the same list created on two devices merges."""
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower().replace("ä", "ae").replace("ö", "oe")
               .replace("ü", "ue").replace("ß", "ss")).strip("-")
    return s or "liste"


def load():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
    except Exception:
        data = {}
    data.setdefault("lists", [])
    data.setdefault("removed", {})
    return data


def save(data):
    set_setting(KEY, json.dumps(data, ensure_ascii=False))


def find(data, ref):
    """List by id or (case-insensitive) name."""
    ref_l = str(ref or "").strip().lower()
    for wl in data["lists"]:
        if wl["id"] == ref or wl["name"].lower() == ref_l:
            return wl
    return None


def _new_list(data, name, private=False):
    name = (name or "").strip() or DEFAULT_NAME
    base, n, wid = slug(name), 2, slug(name)
    while any(w["id"] == wid for w in data["lists"]):
        wid, n = f"{base}-{n}", n + 1
    ts = now_iso()
    wl = {"id": wid, "name": name, "private": bool(private), "created_at": ts, "updated_at": ts, "items": []}
    data["lists"].append(wl)
    return wl


def create(name, private=False):
    data = load()
    wl = find(data, name) or _new_list(data, name, private)
    save(data)
    return wl


def update_list(ref, name=None, private=None):
    data = load()
    wl = find(data, ref)
    if not wl:
        raise KeyError(t("watchlist.not_found"))
    if name and name.strip():
        wl["name"] = name.strip()
    if private is not None:
        wl["private"] = bool(private)
    wl["updated_at"] = now_iso()
    save(data)
    return wl


def delete(ref):
    data = load()
    wl = find(data, ref)
    if not wl:
        return False
    data["removed"][f"list:{wl['id']}"] = now_iso()
    data["lists"] = [w for w in data["lists"] if w is not wl]
    save(data)
    return True


def add_item(ref, symbol, name=None, note=None, target_price=None, added_price=None, added_by="app", currency=None):
    """Add or update a stock on a list (the list is created if it doesn't exist). currency: the one the target is typed in, without it euro."""
    import converted
    target, kept = (None, None) if target_price in (None, "", 0) else converted.typed(target_price, currency)
    data = load()
    wl = find(data, ref) or _new_list(data, ref)
    sym = symbol.strip().upper()
    ts = now_iso()
    item = next((i for i in wl["items"] if i["symbol"].upper() == sym), None)
    if item is None:
        item = {"symbol": symbol.strip(), "added_at": ts, "added_price": added_price, "added_by": added_by}
        wl["items"].append(item)
    if name:
        item["name"] = name
    if note is not None:
        item["note"] = note
    if target_price is not None:
        item["target_price"] = target
        item.pop("target_typed", None)
        if kept:
            item["target_typed"] = kept
    item["updated_at"] = ts
    data["removed"].pop(f"item:{wl['id']}|{sym}", None)
    save(data)
    return wl


def remove_item(ref, symbol):
    data = load()
    wl = find(data, ref)
    if not wl:
        return False
    sym = symbol.strip().upper()
    before = len(wl["items"])
    wl["items"] = [i for i in wl["items"] if i["symbol"].upper() != sym]
    if len(wl["items"]) < before:
        data["removed"][f"item:{wl['id']}|{sym}"] = now_iso()
        save(data)
    return len(wl["items"]) < before


def merge(a, b):
    """Two-way merge of two watchlist states (same algorithm as the JS port)."""
    a, b = a or {}, b or {}
    removed = dict(a.get("removed") or {})
    for k, v in (b.get("removed") or {}).items():
        if v > removed.get(k, ""):
            removed[k] = v
    lists = {}
    order = []
    for src in (a, b):
        for wl in src.get("lists") or []:
            cur = lists.get(wl["id"])
            if cur is None:
                lists[wl["id"]] = {**wl, "items": {i["symbol"].upper(): i for i in wl.get("items") or []}}
                order.append(wl["id"])
                continue
            if (wl.get("updated_at") or "") > (cur.get("updated_at") or ""):
                cur.update({k: v for k, v in wl.items() if k != "items"})
            for it in wl.get("items") or []:
                k = it["symbol"].upper()
                mine = cur["items"].get(k)
                if mine is None or (it.get("updated_at") or "") > (mine.get("updated_at") or ""):
                    cur["items"][k] = it
    out = []
    for wid in order:
        wl = lists[wid]
        if removed.get(f"list:{wid}", "") >= (wl.get("updated_at") or "~"):
            continue
        items = [it for k, it in wl["items"].items()
                 if removed.get(f"item:{wid}|{k}", "") < (it.get("updated_at") or it.get("added_at") or "~")]
        out.append({**wl, "items": items})
    cutoff = (datetime.now(timezone.utc) - timedelta(days=TOMBSTONE_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    return {"lists": out, "removed": {k: v for k, v in removed.items() if v >= cutoff}}


def with_quotes(data=None, include_private=True, table=None):
    """Lists with live price (EUR, or what converted.py makes of it), day change, change since added, distance to target price, and next earnings date."""
    from market_data import fetch_live_quote, get_earnings_date
    data = data or load()
    lists = [w for w in data["lists"] if include_private or not w.get("private")]
    syms = sorted({i["symbol"] for wl in lists for i in wl["items"]})
    with ThreadPoolExecutor(8) as ex:
        quotes = dict(zip(syms, ex.map(lambda s: _safe_quote(fetch_live_quote, s), syms)))
    out = []
    for wl in lists:
        items = []
        for it in wl["items"]:
            q = quotes.get(it["symbol"]) or {}
            px = q.get("price")
            ed = get_earnings_date(it["symbol"])
            row = {**it, "price": px, "day_change_percent": q.get("day_change_percent"),
                   "raw_price": q.get("raw_price"), "raw_currency": q.get("raw_currency"),
                   "earnings_date": ed}
            if table:
                px = _in_currency(row, table)
            distance = _typed_target(row, table, q)
            if px and row.get("added_price"):
                row["since_added_percent"] = round((px / row["added_price"] - 1) * 100, 2)
            if distance is not None:
                row["to_target_percent"] = distance
            elif px and row.get("target_price"):
                row["to_target_percent"] = round((row["target_price"] / px - 1) * 100, 2)
            items.append(row)
        out.append({**wl, "items": items})
    return {"lists": out, "updated": time.time()}


def _typed_target(row, table, quote):
    """A target in another currency counts in that one: sets what it is now in the currency of the row, without a rate what was stored.
    Returns the distance in percent, None for a target in euro or without a price or rate."""
    import converted
    import fx
    amount, ccy = converted.as_typed(row.get("target_price_eur", row.get("target_price")), row.get("target_typed"))
    row.pop("target_typed", None)
    if ccy == converted.currency.EURO:
        return None
    row["target_typed"] = {"amount": amount, "currency": ccy}
    now = table if table and table.ccy == ccy else fx.rates(ccy)
    if rate := now.latest():
        row["target_price"] = amount if now is table else table.now(amount / rate[0]) if table else amount / rate[0]
    price = converted.price_in(ccy, quote.get("price"), quote.get("raw_price"), quote.get("raw_currency"))
    return round((amount / price - 1) * 100, 2) if price else None


def _in_currency(row, table):
    """The amounts of a row: the price when it was added at the rate of that day. Where the stock is quoted in the chosen
    currency its own price counts. Returns the price."""
    raw = row.get("raw_price") if row.get("raw_currency") == table.ccy else None
    if not raw:
        row["day_change_percent"] = table.day_percent(row.get("day_change_percent"))
    row.update(price=raw or table.now(row.get("price")), added_price=table.convert(row.get("added_price"), row.get("added_at")),
               target_price=table.now(row.get("target_price")), target_price_eur=row.get("target_price"), currency=table.ccy)
    return row["price"]


def _safe_quote(fn, s):
    try:
        return fn(s)
    except Exception:
        return None
