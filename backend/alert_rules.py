"""User/AI-defined alert rules (port: frontend/src/local/alertRules.js - keep both in sync).

A rule watches one metric of one stock (or of the whole depot, symbol 'DEPOT') and fires a notification with
the user's own message when the condition is met. Stored in settings['alert_rules']:
  {"rules": [{"id", "symbol", "name", "metric", "op", "value", "days", "message", "repeat", "enabled",
              "created_by", "created_at", "updated_at", "fired_at", "typed"}], "removed": {"<id>": ts}}
The limit of a price is in euro. Typed in another currency it has `typed` beside it (converted.typed()) and is checked in that one,
whatever the app shows; `value` is then what it was in euro on that day, for older apps and an AI.
Synced two-way like the watchlists (newer updated_at wins, deletions are tombstones).
"""
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import converted
import notifications
from database import get_connection, get_setting, set_setting
from i18n import as_data, msg, t
from currency import EURO
from watchlists import now_iso

logger = logging.getLogger(__name__)
KEY = "alert_rules"
TOMBSTONE_DAYS = 180

# metric -> (German label, unit, description for the AI); the app shows metric.<name> of the language files
METRICS = {
    "price": ("Kurs", "€", "current price in EUR (DEPOT: total depot value in EUR)"),
    "day_change_pct": ("Tagesveränderung", "%", "change vs. previous close in % (e.g. below -5 = drops 5 %)"),
    "change_pct": ("Veränderung über N Tage", "%", "change over the last `days` trading days in %"),
    "volatility_pct": ("Schwankung (Volatilität p.a.)", "%", "annualised volatility of the last 60 days in %"),
    "day_sigma": ("Ungewöhnliche Bewegung", "σ", "today's move in standard deviations of normal daily moves (2.5 = rare)"),
    "rsi": ("RSI (14)", "", "relative strength index 0-100 (below 30 oversold, above 70 overbought)"),
    "dist_sma200_pct": ("Abstand 200-Tage-Linie", "%", "distance to the 200-day average in % (crossing 0 = trend change)"),
    "dist_sma50_pct": ("Abstand 50-Tage-Linie", "%", "distance to the 50-day average in %"),
    "drawdown_pct": ("Abstand zum 52-Wochen-Hoch", "%", "distance from the 52-week high in % (e.g. below -20)"),
    "volume_ratio": ("Handelsvolumen vs. Ø", "x", "today's volume divided by the 20-day average (e.g. above 2)"),
}
OPS = {"above": "über", "below": "unter"}
DEPOT_METRICS = {"price", "day_change_pct"}


# ---------------------------------------------------------------- storage

def load():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
    except Exception:
        data = {}
    data.setdefault("rules", [])
    data.setdefault("removed", {})
    return data


def save(data):
    set_setting(KEY, json.dumps(data, ensure_ascii=False))


def validate(metric, op, value, symbol, days=None):
    if metric not in METRICS:
        raise ValueError(t("rule.unknown_metric", metric=metric, allowed=", ".join(METRICS)))
    if op not in OPS:
        raise ValueError(t("rule.op"))
    if symbol.upper() == "DEPOT" and metric not in DEPOT_METRICS:
        raise ValueError(t("rule.depot_only"))
    if metric == "change_pct" and not (days and int(days) > 0):
        raise ValueError(t("rule.days"))
    float(value)


def limit(r):
    """(amount, currency) of the limit as the user typed it."""
    return converted.as_typed(r["value"], r.get("typed")) if r["metric"] == "price" else (r["value"], EURO)


def upsert(rule, created_by="app"):
    """Create (no id) or update (with id) a rule. Returns the stored rule. currency: the one a price is typed in, without it euro."""
    rule = dict(rule)
    ccy = rule.pop("currency", None)
    rule.pop("typed", None)
    data = load()
    ts = now_iso()
    cur = next((r for r in data["rules"] if r["id"] == rule.get("id")), None) if rule.get("id") else None
    merged = {**(cur or {}), **{k: v for k, v in rule.items() if v is not None}}
    merged["symbol"] = (merged.get("symbol") or "").strip()
    validate(merged.get("metric"), merged.get("op"), merged.get("value"), merged["symbol"], merged.get("days"))
    if rule.get("value") is not None:
        merged["value"], kept = converted.typed(merged["value"], ccy if merged["metric"] == "price" else None)
        merged.pop("typed", None)
        if kept:
            merged["typed"] = kept
    if merged.get("days") is not None:
        merged["days"] = int(merged["days"])
    merged.setdefault("repeat", "once")
    merged.setdefault("enabled", True)
    if cur is None:
        merged.update(id=uuid.uuid4().hex[:12], created_by=created_by, created_at=ts, fired_at=None)
        data["rules"].append(merged)
    else:
        cur.clear()
        cur.update(merged)
        if rule.get("enabled"):
            cur["fired_at"] = None  # re-armed
    merged["updated_at"] = ts
    save(data)
    return merged


def delete(rule_id):
    data = load()
    before = len(data["rules"])
    data["rules"] = [r for r in data["rules"] if r["id"] != rule_id]
    if len(data["rules"]) < before:
        data["removed"][rule_id] = now_iso()
        save(data)
    return len(data["rules"]) < before


def merge(a, b):
    a, b = a or {}, b or {}
    removed = dict(a.get("removed") or {})
    for k, v in (b.get("removed") or {}).items():
        if v > removed.get(k, ""):
            removed[k] = v
    rules = {}
    for src in (a, b):
        for r in src.get("rules") or []:
            cur = rules.get(r["id"])
            if cur is None or (r.get("updated_at") or "") > (cur.get("updated_at") or ""):
                rules[r["id"]] = r
    out = [r for r in rules.values() if removed.get(r["id"], "") < (r.get("updated_at") or "~")]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=TOMBSTONE_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    return {"rules": out, "removed": {k: v for k, v in removed.items() if v >= cutoff}}


def describe(r):
    """The condition in German, for the AI tools; what the user sees is spoken()."""
    label, unit, _ = METRICS.get(r["metric"], (r["metric"], "", ""))
    days = f" ({r['days']} Tage)" if r["metric"] == "change_pct" else ""
    who = "Depot" if r["symbol"].upper() == "DEPOT" else (r.get("name") or r["symbol"])
    value, ccy = limit(r)
    val, unit = (f"{value:g}", unit) if ccy == EURO else (f"{value:.12g}", ccy)
    return f"{who}: {label}{days} {OPS[r['op']]} {val}{(' ' + unit) if unit else ''}"


def spoken(r, table=None):
    """The same as data for a msg(): "{who}: {what} above {limit}" in the user's language. A limit typed in
    another currency is named in that one. Typed in euro, the text names it in the chosen currency if there is a `table` (converted.py)."""
    unit = METRICS.get(r["metric"], ("", "", ""))[1]
    value, ccy = limit(r)
    shown = {"n": value, "d": min(len(f"{value:.12g}".partition(".")[2]), 4)}
    return {"who": msg("rule.depot") if r["symbol"].upper() == "DEPOT" else (r.get("name") or r["symbol"]),
            "what": msg("metric.change_pct_days", n=int(r["days"])) if r["metric"] == "change_pct" else
            msg(f"metric.{r['metric']}") if r["metric"] in METRICS else r["metric"],
            "limit": {"n": value, "c": ccy, "d": max(2, shown["d"])} if ccy != EURO else
            converted.amount(value, table, max(2, shown["d"])) if table and unit == "€" else {"pct": value, "d": shown["d"]} if unit == "%" else
            msg("rule.with_unit", x=shown, unit=unit) if unit else shown}


# ---------------------------------------------------------------- evaluation

def metrics_for(symbol):
    """Current values of all metrics for one symbol (or 'DEPOT')."""
    import quant
    from market_data import fetch_live_quote
    if symbol.upper() == "DEPOT":
        from database import get_positions
        ps = get_positions()
        total = sum((p.get("current_price") or 0) * (p.get("shares") or 0) for p in ps)
        day = sum((p.get("day_change_amount") or 0) * (p.get("shares") or 0) for p in ps)
        prev = total - day
        return {"price": round(total, 2), "day_change_pct": round(day / prev * 100, 2) if prev else 0.0}
    q = fetch_live_quote(symbol, force_refresh=True) or {}
    out = {"price": q.get("price"), "day_change_pct": q.get("day_change_percent"), "_quoted": (q.get("raw_price"), q.get("raw_currency"))}
    hist = quant.load_history(q.get("symbol") or symbol)
    if hist is not None and len(hist) > 60:
        close = hist["Close"]
        raw = q.get("raw_price") or float(close.iloc[-1])
        f = quant.features(hist) or {}
        out["volatility_pct"] = f.get("vol_annual_pct")
        out["rsi"] = f.get("rsi")
        out["day_sigma"] = abs((out["day_change_pct"] or 0) / 100) / f["vol_daily"] if f.get("vol_daily") else None
        sma200 = float(close.tail(200).mean()) if len(close) >= 200 else None
        sma50 = float(close.tail(50).mean())
        out["dist_sma200_pct"] = (raw / sma200 - 1) * 100 if sma200 else None
        out["dist_sma50_pct"] = (raw / sma50 - 1) * 100
        out["drawdown_pct"] = (raw / max(float(hist["High"].tail(252).max()), raw) - 1) * 100
        vol20 = float(hist["Volume"].tail(21).iloc[:-1].mean() or 0)
        out["volume_ratio"] = float(hist["Volume"].iloc[-1]) / vol20 if vol20 else None
        out["_closes"] = close
        out["_raw"] = raw
    return out


def _value(r, m):
    """The metric now, a price in the currency of the limit. None: not known, also without a rate of that currency."""
    if r["metric"] == "change_pct":
        close = m.get("_closes")
        d = int(r.get("days") or 1)
        if close is None or len(close) <= d:
            return None
        return (m["_raw"] / float(close.iloc[-1 - d]) - 1) * 100
    return converted.price_in(limit(r)[1], m.get("price"), *m.get("_quoted", ())) if r["metric"] == "price" else m.get(r["metric"])


def due(r, today=None):
    if not r.get("enabled", True):
        return False
    fired = r.get("fired_at")
    if not fired:
        return True
    if r.get("repeat") == "daily":
        return fired[:10] < (today or now_iso()[:10])
    return False


def evaluate(notify=True):
    """Check all enabled rules; fire the ones whose condition is met. Returns the fired rules.
    Nothing happens while own alarms are switched off (notifications.py)."""
    if not notifications.on("alarms"):
        return []
    data = load()
    active = [r for r in data["rules"] if due(r)]
    if not active:
        return []
    cache, fired = {}, []
    for r in active:
        sym = r["symbol"]
        try:
            m = cache.get(sym) or cache.setdefault(sym, metrics_for(sym))
            v = _value(r, m)
        except Exception as e:
            logger.warning("alert rule %s: %s", sym, e)
            continue
        if v is None:
            continue
        if (r["op"] == "above" and v > limit(r)[0]) or (r["op"] == "below" and v < limit(r)[0]):
            fired.append((r, v))
    if not fired:
        return []
    ts = now_iso()
    data = load()  # re-read: the user may have edited rules meanwhile
    by_id = {r["id"]: r for r in data["rules"]}
    for r, v in fired:
        cur = by_id.get(r["id"])
        if not cur:
            continue
        cur["fired_at"] = ts
        if cur.get("repeat", "once") == "once":
            cur["enabled"] = False
            cur["updated_at"] = ts  # sync the 'done' state so the other device doesn't fire it again
        cur["last_value"] = round(v, 2)
    save(data)
    out, table = [], converted.newest()
    for r, v in fired:
        title = msg(f"rule.fired_{r['op']}", **spoken(r, table))
        own, now_at = (r.get("message") or "").strip(), {"n": round(float(v), 2), "d": 2}
        if limit(r)[1] != EURO:
            now_at["c"] = limit(r)[1]
        elif table and r["metric"] == "price":
            now_at = converted.amount(float(v), table)
        body = msg("rule.own_text", text=own, value=now_at) if own else msg("rule.value", value=now_at)
        _store_alert(r, title, body)
        if notify:
            try:
                notifications.deliver("alarms", [{"title": title, "message": body, "priority": 4}])
            except Exception as e:
                logger.warning("alert rule %s not sent: %s", r["symbol"], type(e).__name__)
        out.append({**r, "last_value": round(v, 2), "title": title, "body": body})
    return out


def _store_alert(r, title, body):
    """Show the fired rule in the app's alert list (bell)."""
    now = datetime.now().isoformat(timespec="seconds")
    reason = msg("rule.by_ai" if r.get("created_by") == "ki" else "rule.by_user")
    conn = get_connection()
    conn.execute("""INSERT INTO alerts (key, type, action, severity, symbol, name, title, message, evidence, data,
                    created_at, updated_at, read) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                 (f"rule:{r['id']}:{now}", "rule", "INFO", "high", r["symbol"], r.get("name"), title, body,
                  reason, json.dumps({"rule_id": r["id"], "i18n": {"title": as_data(title), "message": as_data(body), "evidence": as_data(reason)}}),
                  now, now))
    conn.commit()
    conn.close()
