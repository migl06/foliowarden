"""
Walk-forward backtest of every rule the app uses to make suggestions.

Results are stored in the settings table ("backtest_stats") and shown next to each signal,
so every number in the UI can be traced back to what actually happened historically.
The thresholds of the momentum, trend and RSI rules are the user's own (profile, section backtest); without them only the
swing model is tested. Runs in the background on startup (if older than 7 days) and weekly.
"""
import json
import time
import logging
import threading
from datetime import datetime

import numpy as np
import pandas as pd

from database import get_setting, set_setting
from quant import load_history, ROUNDTRIP_COST_PCT, SWING_HORIZON_DAYS
from universe import UNIVERSE
import rulebook

logger = logging.getLogger(__name__)

_STATS_CACHE = {"data": None, "time": 0.0}
_RUN_LOCK = threading.Lock()
STATE = {"running": False, "progress": "", "last_error": None}
MAX_AGE_DAYS = 7


def get_stats():
    now = time.time()
    if _STATS_CACHE["data"] is not None and now - _STATS_CACHE["time"] < 60:
        return _STATS_CACHE["data"]
    try:
        data = json.loads(get_setting("backtest_stats", "") or "{}")
    except ValueError:
        data = {}
    _STATS_CACHE.update(data=data, time=now)
    return data


def get_swing_status_stats(status):
    return (get_stats().get("swing_status") or {}).get(status)


def is_stale():
    ts = get_stats().get("generated_at")
    if not ts:
        return True
    try:
        return (datetime.now() - datetime.fromisoformat(ts)).days >= MAX_AGE_DAYS
    except ValueError:
        return True


# ---------------------------------------------------------------- parts

def _swing_part(histories, step=5):
    from market_data import calculate_swing_trade_setup
    rows = []
    for sym, h in histories.items():
        n = len(h)
        for i in range(260, n - SWING_HORIZON_DAYS, step):
            win = h.iloc[i - 260:i]
            px = float(win["Close"].iloc[-1])
            st = calculate_swing_trade_setup(win, px, 1.0)
            if not st:
                continue
            fut = h.iloc[i:i + SWING_HORIZON_DAYS]
            t1, sl = st["target_1"], st["stop_loss"]
            ret, outcome = float(fut["Close"].iloc[-1]) / px - 1, "timeout"
            lows, highs = fut["Low"].values, fut["High"].values
            for lo, hi in zip(lows, highs):
                if lo <= sl:  # conservative: stop first when both are touched on the same day
                    ret, outcome = sl / px - 1, "stop"
                    break
                if hi >= t1:
                    ret, outcome = t1 / px - 1, "target"
                    break
            rows.append((st["status"], st["model"]["p_target"], st["model"]["expected_return_pct"],
                         outcome, ret * 100 - ROUNDTRIP_COST_PCT, (float(fut["Close"].iloc[-1]) / px - 1) * 100))
    df = pd.DataFrame(rows, columns=["status", "p_model", "ev_model", "outcome", "ret", "hold"])
    if df.empty:
        return {}, []
    df["win"] = (df.outcome == "target").astype(float)

    by_status = {}
    for status, g in df.groupby("status"):
        by_status[status] = {
            "n": int(len(g)),
            "hit_rate_pct": round(g.win.mean() * 100, 1),
            "stop_rate_pct": round((g.outcome == "stop").mean() * 100, 1),
            "avg_return_pct": round(g.ret.mean(), 2),
            "hold_return_pct": round(g.hold.mean(), 2),
            "edge_vs_hold_pct": round(g.ret.mean() - g.hold.mean(), 2),
            "model_p_pct": round(g.p_model.mean(), 1),
        }
    calib = []
    for lo, hi in [(0, 20), (20, 40), (40, 60), (60, 80), (80, 101)]:
        g = df[(df.p_model >= lo) & (df.p_model < hi)]
        if len(g) >= 30:
            calib.append({"bucket": f"{lo}–{min(hi, 100)} %", "n": int(len(g)),
                          "predicted_pct": round(g.p_model.mean(), 1), "actual_pct": round(g.win.mean() * 100, 1),
                          "ev_model_pct": round(g.ev_model.mean(), 2), "ev_actual_pct": round(g.ret.mean(), 2)})
    by_status["ALL"] = {
        "n": int(len(df)), "hit_rate_pct": round(df.win.mean() * 100, 1),
        "stop_rate_pct": round((df.outcome == "stop").mean() * 100, 1),
        "avg_return_pct": round(df.ret.mean(), 2), "hold_return_pct": round(df.hold.mean(), 2),
        "edge_vs_hold_pct": round(df.ret.mean() - df.hold.mean(), 2), "model_p_pct": round(df.p_model.mean(), 1),
    }
    return by_status, calib


def _panel(histories):
    # align on each exchange's local trading date (UTC conversion would shift European days)
    cols = {}
    for s, h in histories.items():
        c = h["Close"].copy()
        idx = c.index.tz_localize(None) if getattr(c.index, "tz", None) is not None else c.index
        c.index = pd.DatetimeIndex(idx).normalize()
        cols[s] = c.groupby(level=0).last()
    close = pd.DataFrame(cols).sort_index().ffill(limit=3)
    return close


def _momentum_part(close, horizon=60, step=5):
    rule = rulebook.optional("backtest")
    if not rule:
        return {}
    mom = close.shift(21) / close.shift(252) - 1
    sma200 = close.rolling(200, min_periods=200).mean()
    fwd = close.shift(-horizon) / close - 1
    top, allr, bottom, beats = [], [], [], []
    for i in range(252, len(close) - horizon, step):
        m, f, up = mom.iloc[i], fwd.iloc[i], close.iloc[i] > sma200.iloc[i]
        ok = m.notna() & f.notna()
        if ok.sum() < 12:
            continue
        m, f, up = m[ok], f[ok], up[ok]
        q_hi, q_lo = m.quantile(rule["momentum_top_quantile"]), m.quantile(rule["momentum_low_quantile"])
        sel = (m >= q_hi) & up & (m > 0)
        if sel.sum() == 0:
            continue
        top.append(f[sel].mean())
        allr.append(f.mean())
        bottom.append(f[m <= q_lo].mean())
        beats.append(float(f[sel].mean() > f.mean()))
    if not top:
        return {}
    per_year = 252 / horizon
    t, a, b = np.mean(top), np.mean(allr), np.mean(bottom)
    return {
        "horizon_days": horizon, "samples": len(top),
        "top_third_return_pct": round(t * 100, 2), "universe_return_pct": round(a * 100, 2),
        "bottom_third_return_pct": round(b * 100, 2),
        "excess_vs_universe_pct": round((t - a) * 100, 2),
        "excess_vs_universe_pa_pct": round(((1 + t) ** per_year - (1 + a) ** per_year) * 100, 2),
        "top_minus_bottom_pa_pct": round(((1 + t) ** per_year - (1 + b) ** per_year) * 100, 2),
        "periods_beating_universe_pct": round(np.mean(beats) * 100, 1),
    }


def _trend_break_part(close, horizon=60):
    rule = rulebook.optional("backtest")
    if not rule:
        return {}
    sma200 = close.rolling(200, min_periods=200).mean()
    mom6 = close / close.shift(126) - 1
    below = (close < sma200 * rule["trend_break_factor"]) & (mom6 < 0)
    event = below & ~below.shift(1, fill_value=False)
    fwd = close.shift(-horizon) / close - 1
    # worst point within the next `horizon` days
    fmin = close[::-1].rolling(horizon, min_periods=horizon).min()[::-1].shift(-1) / close - 1
    ev_f, ev_dd = fwd[event].stack().dropna(), fmin[event].stack().dropna()
    valid = sma200.notna() & fwd.notna()
    all_f, all_dd = fwd[valid].stack().dropna(), fmin[valid].stack().dropna()
    if len(ev_f) < 20:
        return {}
    return {
        "horizon_days": horizon, "events": int(len(ev_f)),
        "after_signal_return_pct": round(ev_f.mean() * 100, 2),
        "normal_return_pct": round(all_f.mean() * 100, 2),
        "after_signal_worst_dip_pct": round(ev_dd.mean() * 100, 2),
        "normal_worst_dip_pct": round(all_dd.mean() * 100, 2),
        "after_signal_vol_pct": round(ev_f.std() * 100, 2),
        "normal_vol_pct": round(all_f.std() * 100, 2),
    }


def _rsi_part(histories, horizon=20):
    from quant import wilder_rsi
    rule = rulebook.optional("backtest")
    if not rule:
        return {}
    ev, al = [], []
    for h in histories.values():
        c = h["Close"]
        r = wilder_rsi(c)
        f = (c.shift(-horizon) / c - 1).dropna()
        r = r.loc[f.index]
        ev.extend(f[r < rule["oversold_rsi"]].tolist())
        al.extend(f.tolist())
    if len(ev) < 20:
        return {}
    return {"horizon_days": horizon, "events": len(ev),
            "after_oversold_return_pct": round(np.mean(ev) * 100, 2), "normal_return_pct": round(np.mean(al) * 100, 2),
            "after_oversold_positive_pct": round(np.mean(np.array(ev) > 0) * 100, 1),
            "normal_positive_pct": round(np.mean(np.array(al) > 0) * 100, 1)}


# ---------------------------------------------------------------- runner

def run_backtest(extra_symbols=()):
    if not _RUN_LOCK.acquire(blocking=False):
        return get_stats()
    STATE.update(running=True, progress="Lade Kursdaten …", last_error=None)
    try:
        t0 = time.time()
        symbols = list(dict.fromkeys([u["symbol"] for u in UNIVERSE] + list(extra_symbols)))
        histories = {}
        for i, s in enumerate(symbols, 1):
            STATE["progress"] = f"Lade Kursdaten {i}/{len(symbols)} ({s})"
            h = load_history(s, max_age_hours=24)
            if h is not None and len(h) > 600:
                histories[s] = h
        STATE["progress"] = "Teste Swing-Signale …"
        swing_status, calib = _swing_part(histories)
        STATE["progress"] = "Teste Momentum- und Trend-Regeln …"
        close = _panel(histories)
        start = min(h.index[0] for h in histories.values())
        stats = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "duration_s": round(time.time() - t0, 1),
            "symbols": sorted(histories.keys()),
            "period_from": str(pd.Timestamp(start).date()),
            "swing_status": swing_status,
            "swing_calibration": calib,
            "momentum": _momentum_part(close),
            "trend_break": _trend_break_part(close),
            "rsi_oversold": _rsi_part(histories),
            "caveat": ("Vergangene Ergebnisse auf einer Auswahl großer Aktien; keine Garantie für die Zukunft. "
                       "Kosten pauschal 0,25 % pro Trade, Steuern nicht berücksichtigt."),
        }
        set_setting("backtest_stats", json.dumps(stats))
        _STATS_CACHE.update(data=stats, time=time.time())
        logger.info(f"Backtest finished in {stats['duration_s']} s over {len(histories)} symbols")
        return stats
    except Exception as e:
        logger.exception("Backtest failed")
        STATE["last_error"] = str(e)
        return get_stats()
    finally:
        STATE.update(running=False, progress="")
        _RUN_LOCK.release()
