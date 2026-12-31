"""
Advisor: analyses holdings + candidate universe and produces concrete, evidence-backed hints
(buy / reduce / sell / swap / info). Every hint carries the backtest numbers it is based on.

Rules only fire as BUY/SELL when the walk-forward backtest supports them; rules without a
measurable edge are downgraded to INFO (or not shown at all). Their thresholds are the user's own (profile, section
advisor); without them there are only neutral hints: earnings dates, unusual moves, market regime.
"""
import json
import time
import logging
import threading
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

from database import get_positions, get_setting, set_setting, get_connection
from quant import load_history, features, rolling_positive_rate
import tax_settings
from i18n import msg
from universe import UNIVERSE, MARKET_PROXY, is_fund
import backtest
import converted
import i18n
import notifications
import plugin_run
import rulebook

logger = logging.getLogger(__name__)

SEVERITY_RANK = {"info": 0, "medium": 1, "high": 2}
_RUN_LOCK = threading.Lock()
STATE = {"running": False}

DEFAULTS = {
    "alerts_morning_time": "08:00",
    "alerts_interval_hours": "2",
    "alerts_window_start": "09:00",
    "alerts_window_end": "22:00",
    "alerts_weekends": "false",
    "alerts_max_weight": "",      # empty: the profile's value, without a profile no limit
    "ntfy_server": "https://ntfy.sh",
    "ntfy_topic": "",
    "watchlist_extra": "",
}


def setting(key):
    value = get_setting(key, DEFAULTS.get(key, ""))
    if key == "alerts_max_weight" and not value:
        limit = rulebook.optional("advisor").get("max_weight_pct")
        return f"{limit:g}" if limit else ""
    return value


# ---------------------------------------------------------------- storage

def init_alerts_table():
    conn = get_connection()
    conn.execute("""
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL,
        type TEXT NOT NULL,
        action TEXT NOT NULL,
        severity TEXT NOT NULL,
        symbol TEXT,
        name TEXT,
        title TEXT NOT NULL,
        message TEXT,
        evidence TEXT,
        data TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        active INTEGER DEFAULT 1,
        read INTEGER DEFAULT 0,
        notified INTEGER DEFAULT 0
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_alerts_key ON alerts(key, active)")
    conn.commit()
    conn.close()


def list_alerts(active_only=True, limit=100):
    conn = get_connection()
    q = "SELECT * FROM alerts " + ("WHERE active = 1 " if active_only else "") + "ORDER BY active DESC, updated_at DESC LIMIT ?"
    rows = [dict(r) for r in conn.execute(q, (limit,)).fetchall()]
    conn.close()
    for r in rows:
        r["data"] = json.loads(r["data"] or "{}")
    rows = [i18n.localized(r) for r in rows]
    rows.sort(key=lambda r: (-r["active"], -SEVERITY_RANK.get(r["severity"], 0), r["read"]))
    return rows


def mark_read(alert_id=None):
    conn = get_connection()
    if alert_id is None:
        conn.execute("UPDATE alerts SET read = 1 WHERE active = 1")
    else:
        conn.execute("UPDATE alerts SET read = 1 WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()


def dismiss(alert_id):
    conn = get_connection()
    conn.execute("UPDATE alerts SET active = 0, read = 1 WHERE id = ?", (alert_id,))
    conn.commit()
    conn.close()


def data_of(s):
    """What an alert keeps besides its text: the texts' keys (data.i18n), so that it can be shown in another language later."""
    kept = {f: i18n.as_data(s[f]) for f in ("title", "message", "evidence") if isinstance(s[f], i18n.Msg)}
    return json.dumps({**s["data"], **({"i18n": kept} if kept else {})})


def _store(signals):
    """Upsert signals by key. Returns the alerts that are new or escalated (to be notified)."""
    now = datetime.now().isoformat(timespec="seconds")
    conn = get_connection()
    cur = conn.cursor()
    fresh = []
    keys = set()
    for s in signals:
        keys.add(s["key"])
        row = cur.execute("SELECT id, severity FROM alerts WHERE key = ? AND active = 1", (s["key"],)).fetchone()
        if row:
            escalated = SEVERITY_RANK[s["severity"]] > SEVERITY_RANK.get(row["severity"], 0)
            cur.execute("""UPDATE alerts SET severity=?, title=?, message=?, evidence=?, data=?, updated_at=?,
                           read = CASE WHEN ? THEN 0 ELSE read END WHERE id=?""",
                        (s["severity"], s["title"], s["message"], s["evidence"], data_of(s), now, escalated, row["id"]))
            if escalated:
                fresh.append(s)
            continue
        # same hint dismissed/resolved within the last 3 days -> don't nag again
        recent = cur.execute("SELECT 1 FROM alerts WHERE key = ? AND active = 0 AND updated_at > ?",
                             (s["key"], (datetime.now() - timedelta(days=3)).isoformat())).fetchone()
        cur.execute("""INSERT INTO alerts (key, type, action, severity, symbol, name, title, message, evidence, data, created_at, updated_at, read)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (s["key"], s["type"], s["action"], s["severity"], s.get("symbol"), s.get("name"), s["title"],
                     s["message"], s["evidence"], data_of(s), now, now, 1 if recent else 0))
        if not recent:
            fresh.append(s)
    # hints that no longer apply are resolved
    active = cur.execute(f"SELECT id, key FROM alerts WHERE active = 1 AND type NOT IN ({','.join('?' * len(notifications.EVENT_TYPES))})",
                         notifications.EVENT_TYPES).fetchall()  # own alarms and events stay
    for r in active:
        if r["key"] not in keys:
            cur.execute("UPDATE alerts SET active = 0, updated_at = ? WHERE id = ?", (now, r["id"]))
    conn.commit()
    conn.close()
    return fresh


# ---------------------------------------------------------------- analysis

_SYM_CACHE = {}


def _resolve(pos):
    """Depot symbols can be ISINs (ETFs) -> map to a Yahoo ticker once."""
    from market_data import resolve_query_to_symbol
    sym = (pos.get("symbol") or "").strip()
    if not sym or (len(sym) == 12 and sym[:2].isalpha() and sym[2:].isalnum() and "." not in sym):
        key = pos.get("isin") or sym
        if key not in _SYM_CACHE:
            _SYM_CACHE[key] = resolve_query_to_symbol(key) or sym
        sym = _SYM_CACHE[key]
    return sym


def _earnings_date(symbol):
    try:
        from market_data import get_earnings_date
        ed_str = get_earnings_date(symbol)
        if ed_str:
            return datetime.strptime(ed_str[:10], "%Y-%m-%d")
    except Exception:
        pass
    return None


def _due_before_next_weekday(day, today=None):
    """True on the last weekday before `day` (and on the day itself): the moment to push a date."""
    d = (today or datetime.now().date()) + timedelta(days=1)
    while d < day:
        if d.weekday() < 5:
            return False
        d += timedelta(days=1)
    return True


def _pct(v, sign=False, digits=2):
    """A percentage for a message. digits=0 only for the limits the user chose."""
    return {"pct": round(float(v), digits), "d": digits, **({"s": True} if sign else {})}


def _amount(v, table):
    """An amount for a message, in the chosen currency; what is stored keeps it."""
    return {"eur": round(float(v)), "d": 0} if table is None else converted.amount(float(v), table, 0)


def analyse():
    table = converted.newest()
    stats = backtest.get_stats()
    mom_bt = stats.get("momentum") or {}
    tb_bt = stats.get("trend_break") or {}
    rsi_bt = stats.get("rsi_oversold") or {}
    max_weight = float(setting("alerts_max_weight") or 0)
    rule = rulebook.optional("advisor")

    positions = get_positions()
    total = sum(float(p["shares"]) * float(p.get("current_price") or p["buy_price"]) for p in positions) or 0.0

    holdings = []
    for p in positions:
        sym = _resolve(p)
        price = float(p.get("current_price") or p["buy_price"])
        holdings.append({**p, "yf": sym, "price": price, "value": float(p["shares"]) * price,
                         "fund": is_fund(p.get("symbol"), p.get("name"))})

    extra = [s.strip().upper() for s in (setting("watchlist_extra") or "").split(",") if s.strip()]
    cand_syms = list(dict.fromkeys([u["symbol"] for u in UNIVERSE] + extra))
    names = {u["symbol"]: u["name"] for u in UNIVERSE}
    sectors = {u["symbol"]: u["sector"] for u in UNIVERSE}

    def feat(sym, age):
        h = load_history(sym, max_age_hours=age)
        return sym, features(h.tail(400)) if h is not None else None, h

    with ThreadPoolExecutor(max_workers=8) as ex:
        uni = {s: (f, h) for s, f, h in ex.map(lambda s: feat(s, 6), cand_syms)}
        hold = {s: (f, h) for s, f, h in ex.map(lambda s: feat(s, 1.5), [h["yf"] for h in holdings] + [MARKET_PROXY["symbol"]])}

    # momentum ranking across the universe (stocks only)
    moms = sorted([f["mom_12_1"] for f, _ in uni.values() if f and f["mom_12_1"] is not None])
    def mom_pct_rank(m):
        if m is None or not moms:
            return None
        return sum(1 for x in moms if x <= m) / len(moms) * 100

    held_syms = {h["yf"].upper() for h in holdings}
    # Xetra listings of US names (AMZ.DE etc.) map to the US ticker in the universe
    held_names = {(h.get("name") or "").split()[0].upper() for h in holdings}

    signals = []
    ev_mom = msg("alert.ev_momentum", n=mom_bt.get("samples", 0), since=stats.get("period_from", "?"),
                 edge=_pct(mom_bt.get("excess_vs_universe_pa_pct", 0), True),
                 share=_pct(mom_bt.get("periods_beating_universe_pct", 0))) if mom_bt else msg("alert.no_backtest")

    # ---- market regime
    mf, _ = hold.get(MARKET_PROXY["symbol"], (None, None))
    if mf and mf["sma200"] and mf["price"] < mf["sma200"]:
        signals.append(dict(key="market_regime", type="market", action="INFO", severity="info", symbol=MARKET_PROXY["symbol"],
                            name=MARKET_PROXY["name"], title=msg("alert.market_title"),
                            message=msg("alert.market_text", dist=_pct(mf["dist_sma200_pct"], True)),
                            evidence=_trend_evidence(tb_bt), data={"dist_sma200_pct": round(mf["dist_sma200_pct"], 1)}))

    # ---- holdings
    hold_rows = []
    for h in holdings:
        f, hist = hold.get(h["yf"], (None, None))
        weight = h["value"] / total * 100 if total else 0
        tax, gain = tax_settings.sale_estimate(float(h["shares"]), float(h["buy_price"]), h["price"], h)
        mrank = mom_pct_rank(f["mom_12_1"]) if f and not h["fund"] else None
        ed = _earnings_date(h["yf"]) if not h["fund"] else None
        hold_rows.append({"symbol": h["yf"], "name": h["name"], "weight": round(weight, 1), "value": round(h["value"], 2),
                          "fund": h["fund"], "features": _round_feat(f), "momentum_rank_pct": round(mrank, 0) if mrank is not None else None,
                          "unrealized_gain": round(gain, 2), "tax_if_sold": None if tax is None else round(tax, 2),
                          "history_3y": rolling_positive_rate(hist, 3),
                          "earnings_date": ed.strftime("%Y-%m-%d") if ed else None})

        # concentration
        if max_weight and weight > max_weight and total > 0:
            target = max_weight - 5
            trim_val = h["value"] - total * target / 100
            trim_shares = trim_val / h["price"]
            t_tax = tax_settings.sale_estimate(trim_shares, float(h["buy_price"]), h["price"], h)[0] or 0.0
            sev = "high" if weight > max_weight + 15 else "medium"
            signals.append(dict(
                key=f"concentration:{h['isin']}", type="concentration", action="REDUCE", severity=sev, symbol=h["yf"], name=h["name"],
                title=msg("alert.weight_title", name=h["name"], weight=_pct(weight)),
                message=msg("alert.weight_text_tax" if t_tax > 0 else "alert.weight_text", limit=_pct(max_weight, digits=0), target=_pct(target, digits=0),
                            shares={"n": round(trim_shares, 2), "d": 2}, value=_amount(trim_val, table), **({"tax": _amount(t_tax, table)} if t_tax > 0 else {})),
                evidence=msg("alert.weight_reason"),
                data={"weight": round(weight, 1), "trim_shares": round(trim_shares, 3), "trim_value": round(trim_val, 2), "tax": round(t_tax, 2)}))

        if not f:
            continue

        # unusual daily move (live day change from the quote update) - only alert on real market shocks (>= 6%), not normal daily noise
        day = float(h.get("day_change_percent") or 0.0)
        sigma = abs(day) / (f["vol_daily"] * 100) if f["vol_daily"] else 0
        if abs(day) >= notifications.value("move") and sigma >= 3.5:
            signals.append(dict(
                key=f"move:{h['isin']}:{datetime.now():%Y-%m-%d}", type="move", action="INFO",
                severity="high" if day <= -6 else "medium", symbol=h["yf"], name=h["name"],
                title=msg("alert.move_title", name=h["name"], change=_pct(day, True)),
                message=msg("alert.move_text", sigma={"n": round(sigma, 1), "d": 1}),
                evidence=msg("alert.move_reason"), data={"day_change_pct": day, "sigma": round(sigma, 1)}))

        if h["fund"]:
            continue

        # earnings
        ed = _earnings_date(h["yf"])
        if ed:
            diff_days = (ed.date() - datetime.now().date()).days
            # from N days before on, at the latest on the last weekday before the date
            if 0 <= diff_days <= 10 and (diff_days <= notifications.value("earnings") or _due_before_next_weekday(ed.date())):
                title = msg("alert.earnings_today" if diff_days == 0 else "alert.earnings_tomorrow" if diff_days == 1 else "alert.earnings_in",
                            name=h["name"], day={"date": f"{ed:%Y-%m-%d}", "f": "short"}, n=diff_days)
                signals.append(dict(
                    key=f"earnings:{h['isin']}:{ed:%Y-%m-%d}", type="earnings", action="INFO", severity="medium", symbol=h["yf"], name=h["name"],
                    title=title,
                    message=msg("alert.earnings_text", vol=_pct(f["vol_daily"] * 100)),
                    evidence=msg("alert.earnings_reason"), data={"date": ed.strftime("%Y-%m-%d"), "days": diff_days}))

        # oversold dip in a long-term uptrend: only if the uptrend is solid (clearly over the 200 SMA) and volatility is moderate (no falling knife)
        if rule and rsi_bt and f["rsi"] < rule["dip_rsi"] and f["sma200"] and f["price"] > f["sma200"] * (1 + rule["dip_above_sma200_pct"] / 100) and \
                (f["vol_annual_pct"] or 0) < rule["dip_vol_max_pct"] and \
                rsi_bt.get("after_oversold_return_pct", 0) - rsi_bt.get("normal_return_pct", 0) > rule["dip_edge_pct"]:
            signals.append(dict(
                key=f"dip:{h['isin']}", type="dip", action="BUY", severity="info", symbol=h["yf"], name=h["name"],
                title=msg("alert.dip_title", name=h["name"], rsi={"n": round(float(f["rsi"]))}),
                message=msg("alert.dip_text"),
                evidence=_rsi_evidence(rsi_bt), data={"rsi": round(f["rsi"], 1)}))

    # ---- buy candidates: ONLY exceptional setups with strong momentum, low/moderate risk, and clear risk/reward (no high-risk gambles)
    cands = []
    for s, (f, _) in uni.items() if rule else ():
        if not f or f["mom_12_1"] is None:
            continue
        held = s.upper() in held_syms or names.get(s, "").split()[0].upper() in held_names
        r = mom_pct_rank(f["mom_12_1"])
        cand_ed = _earnings_date(s)
        days_to_ed = (cand_ed.date() - datetime.now().date()).days if cand_ed else 999
        # Strict quality criteria: top momentum, solid uptrend, healthy RSI, low risk, no earnings risk
        is_high_quality = (
            r >= rule["buy_rank_min"] and
            f["uptrend"] and
            (f["dist_sma200_pct"] or 0) >= rule["buy_above_sma200_pct"] and
            rule["buy_rsi_min"] <= (f["rsi"] or 50) <= rule["buy_rsi_max"] and
            (f["vol_annual_pct"] or 0) <= rule["buy_vol_max_pct"] and
            (f["atr_pct"] or 0) <= rule["buy_atr_max_pct"] and
            days_to_ed > rule["buy_earnings_days"]
        )
        if is_high_quality:
            cands.append({"symbol": s, "name": names.get(s, s), "sector": sectors.get(s, ""), "held": held,
                          "momentum_rank_pct": round(r), "score": f["mom_12_1"] / max(f["vol_annual_pct"] / 100, 0.05),
                          "features": _round_feat(f),
                          "earnings_date": cand_ed.strftime("%Y-%m-%d") if cand_ed else None})
    cands.sort(key=lambda c: c["score"], reverse=True)
    top = [c for c in cands if not c["held"]][:rule.get("buy_max", 0)]
    mom_ok = mom_bt.get("excess_vs_universe_pa_pct", 0) > 0
    from market_data import fetch_live_quote
    for c in top:
        q = fetch_live_quote(c["symbol"]) or {}
        c["price_eur"] = q.get("price")
        f = c["features"]
        signals.append(dict(
            key=f"momentum_buy:{c['symbol']}", type="momentum_buy", action="BUY" if mom_ok else "INFO",
            severity="info", symbol=c["symbol"], name=c["name"],
            title=msg("alert.buy_title", name=c["name"], top=_pct(100 - c["momentum_rank_pct"] + 1)),
            message=msg("alert.buy_text", momentum=_pct(f["mom_12_1"], True), above=_pct(f["dist_sma200_pct"], True),
                        vol=_pct(f["vol_annual_pct"]), stop=_pct(-2 * f["atr_pct"])),
            evidence=ev_mom, data=c))

    signals += broker_due(positions)
    return {"signals": signals, "holdings": hold_rows, "candidates": cands[:8], "total_value": round(total, 2),
            "backtest": {k: stats.get(k) for k in ("generated_at", "period_from", "momentum", "trend_break", "rsi_oversold", "swing_status", "swing_calibration", "caveat")}}


def broker_due(positions, now=None):
    """One hint per broker in the depot whose last fetch is older than the chosen number of days."""
    now, days, out = now or datetime.now(), notifications.value("broker"), []
    for label, when in plugin_run.last_syncs().items():
        if not any(p.get("broker") == label for p in positions):
            continue
        try:
            last = datetime.strptime(when, "%d.%m.%Y %H:%M")
        except ValueError:
            continue
        if now - last >= timedelta(days=days):
            out.append(dict(key=f"broker:{label}:{last:%Y-%m-%d}", type="broker", action="INFO", severity="medium", symbol=None, name=label,
                            title=msg("alert.broker_title", name=label),
                            message=msg("alert.broker_text", day={"date": f"{last:%Y-%m-%d}"}),
                            evidence=msg("alert.broker_reason"), data={"days": (now - last).days}))
    return out


def _round_feat(f):
    if not f:
        return None
    out = {}
    for k, v in f.items():
        if isinstance(v, float):
            out[k] = round(v * 100, 1) if k in ("mom_12_1", "mom_6m", "mom_1m") else round(v, 3 if k == "vol_daily" else 2)
        else:
            out[k] = v
    return out


def _trend_evidence(tb):
    if not tb:
        return msg("alert.no_backtest")
    return msg("alert.ev_trend", n=tb["events"], after=_pct(tb["after_signal_return_pct"], True), normal=_pct(tb["normal_return_pct"], True),
               dip=_pct(tb["after_signal_worst_dip_pct"]), normal_dip=_pct(tb["normal_worst_dip_pct"]))


def _rsi_evidence(r):
    return msg("alert.ev_rsi", n=r["events"], after=_pct(r["after_oversold_return_pct"], True), normal=_pct(r["normal_return_pct"], True),
               positive=_pct(r["after_oversold_positive_pct"]), normal_positive=_pct(r["normal_positive_pct"]))


# ---------------------------------------------------------------- run

def deliver(fresh):
    """Sends the new hints on the ways chosen per kind. Returns (the hints sent out, the channels)."""
    from notifier import NTFY_PRIORITY
    pushed, channels = [], set()
    ordered = sorted(fresh, key=lambda a: -SEVERITY_RANK[a["severity"]])
    for kind in dict.fromkeys(notifications.kind_of(a) for a in ordered):
        mine = [a for a in ordered if notifications.kind_of(a) == kind]
        used = notifications.deliver(kind, [{"title": f"{i18n.t('action_name.' + a['action'])}: {a['title']}", "message": a["message"],
                                             "priority": NTFY_PRIORITY[a["severity"]]} for a in mine])
        if used:
            pushed += mine
            channels.update(used)
    return pushed, sorted(channels)


def run(reason="manual"):
    """Full cycle: refresh quotes, analyse, store, notify. Safe to call from a thread."""
    if not _RUN_LOCK.acquire(blocking=False):
        return get_last_result()
    STATE["running"] = True
    t0 = time.time()
    try:
        from market_data import update_all_positions_quotes
        try:
            update_all_positions_quotes(force=True)
        except Exception as e:
            logger.warning(f"quote refresh failed before analysis: {e}")
        result = analyse()
        fresh = _store([s for s in result["signals"] if notifications.on(notifications.kind_of(s))])
        to_push, sent = deliver(fresh)
        summary = {
            "time": datetime.now().isoformat(timespec="seconds"), "reason": reason,
            "duration_s": round(time.time() - t0, 1), "signals": len(result["signals"]),
            "new": len(fresh), "pushed": len(to_push), "channels": sent,
        }
        result["run"] = summary
        set_setting("advisor_last_run", json.dumps(summary))
        set_setting("advisor_last_result", json.dumps({k: v for k, v in result.items() if k != "signals"}))
        logger.info(f"Advisor run ({reason}): {summary}")
        return result
    finally:
        STATE["running"] = False
        _RUN_LOCK.release()


def get_last_result():
    try:
        res = json.loads(get_setting("advisor_last_result", "") or "{}")
    except ValueError:
        res = {}
    try:
        res["run"] = json.loads(get_setting("advisor_last_run", "") or "{}")
    except ValueError:
        res["run"] = {}
    return res
