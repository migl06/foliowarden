"""
Quantitative building blocks shared by the swing setup, the backtest and the advisor.

Everything here works on ratios (returns, distances in %), so the price currency does not matter.
Probabilities come from a Monte-Carlo barrier model (random walk with a modest equity drift),
which the walk-forward backtest (backtest.py) validates against real outcomes.
"""
import os
import time
import logging
import threading
import numpy as np
import pandas as pd
import yfinance as yf

import demo
from paths import cache_dir, ensure_dir

logger = logging.getLogger(__name__)

TRADING_DAYS = 252
EQUITY_DRIFT_PA = 0.07          # long-run equity drift assumption for the barrier model
ROUNDTRIP_COST_PCT = 0.25       # spread + order fees for one buy + one sell, in %
TAX_RATE = 0.26375              # Abgeltungsteuer 25 % + Soli 5.5 % (ohne Kirchensteuer)
SWING_HORIZON_DAYS = 20

CACHE_DIR = cache_dir()
_HIST_MEM = {}
_HIST_LOCK = threading.Lock()


# ---------------------------------------------------------------- price history

def _demo_history(symbol):
    c = demo.closes(symbol)
    if not c:
        return None
    df = pd.DataFrame({k: list(c.values()) for k in ("Open", "High", "Low", "Close")}, index=pd.to_datetime(list(c)))
    df["Volume"] = 0
    return df


def load_history(symbol, max_age_hours=12.0):
    """Daily OHLC (split/dividend-adjusted) for up to 10 years, cached on disk + in memory."""
    if demo.is_demo(symbol):
        return _demo_history(symbol)
    now = time.time()
    with _HIST_LOCK:
        hit = _HIST_MEM.get(symbol)
        if hit and now - hit[1] < max_age_hours * 3600:
            return hit[0]
    ensure_dir(CACHE_DIR)
    path = os.path.join(CACHE_DIR, f"hist_{symbol.replace('/', '_')}.pkl")
    df = None
    if os.path.exists(path) and now - os.path.getmtime(path) < max_age_hours * 3600:
        try:
            df = pd.read_pickle(path)
        except Exception:
            df = None
    if df is None:
        try:
            df = yf.Ticker(symbol).history(period="10y", auto_adjust=True)
            if df is not None and not df.empty:
                df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
                df.to_pickle(path)
        except Exception as e:
            logger.debug(f"history download failed for {symbol}: {e}")
            df = None
        if (df is None or df.empty) and os.path.exists(path):
            df = pd.read_pickle(path)  # stale cache beats nothing
    if df is None or df.empty:
        return None
    with _HIST_LOCK:
        _HIST_MEM[symbol] = (df, now)
    return df


# ---------------------------------------------------------------- indicators

def wilder_rsi(close, n=14):
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100.0)


def wilder_atr(high, low, close, n=14):
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def features(hist):
    """Point-in-time features from the last row of `hist` (needs >= 60 rows, ideally >= 260)."""
    if hist is None or len(hist) < 60:
        return None
    close, high, low = hist["Close"], hist["High"], hist["Low"]
    px = float(close.iloc[-1])
    logret = np.log(close).diff().dropna()
    n = len(close)

    def ret(a, b):  # return from a days ago to b days ago
        return float(close.iloc[-1 - b] / close.iloc[-1 - a] - 1) if n > a else None

    sma50 = float(close.tail(50).mean())
    sma200 = float(close.tail(200).mean()) if n >= 200 else None
    high_252 = float(high.tail(252).max())
    atr = float(wilder_atr(high, low, close).iloc[-1])
    vol_d = float(logret.tail(60).std())
    return {
        "price": px,
        "sma50": sma50,
        "sma200": sma200,
        "rsi": float(wilder_rsi(close).iloc[-1]),
        "atr": atr,
        "atr_pct": atr / px * 100,
        "vol_daily": vol_d,
        "vol_annual_pct": vol_d * np.sqrt(TRADING_DAYS) * 100,
        "mom_12_1": ret(252, 21),        # classic momentum: 12 months, skipping the last month
        "mom_6m": ret(126, 0),
        "mom_1m": ret(21, 0),
        "dist_sma200_pct": (px / sma200 - 1) * 100 if sma200 else None,
        "drawdown_pct": (px / high_252 - 1) * 100,
        "uptrend": bool(sma200 and px > sma200 and sma50 > sma200),
        "day_change_pct": float(close.iloc[-1] / close.iloc[-2] - 1) * 100,
        "day_sigma": abs(float(logret.iloc[-1])) / vol_d if vol_d > 0 else 0.0,
    }


def rolling_positive_rate(hist, years=3):
    """Share of all historical holding periods of `years` that ended with a gain (past data, no guarantee)."""
    if hist is None:
        return None
    close = hist["Close"]
    w = int(years * TRADING_DAYS)
    if len(close) < w + TRADING_DAYS:  # want at least one extra year of start dates
        return None
    fwd = close.shift(-w) / close - 1
    fwd = fwd.dropna()
    return {"years": years, "positive_pct": round(float((fwd > 0).mean()) * 100, 1),
            "worst_pct": round(float(fwd.min()) * 100, 1), "median_pct": round(float(fwd.median()) * 100, 1),
            "samples": int(len(fwd))}


# ---------------------------------------------------------------- barrier model

_RNG_Z = np.random.default_rng(42).standard_normal((4000, 60))


def barrier_model(up_pct, down_pct, vol_daily, horizon=SWING_HORIZON_DAYS, drift_pa=EQUITY_DRIFT_PA):
    """
    Probability that the price touches +up_pct before -down_pct within `horizon` trading days,
    for a random walk with drift (Monte-Carlo, continuity-corrected for intraday touches).
    Returns probabilities in % and the expected trade return incl. costs vs. simply holding.
    """
    horizon = int(min(horizon, _RNG_Z.shape[1]))
    vol = max(float(vol_daily or 0.0), 1e-4)
    mu = drift_pa / TRADING_DAYS - 0.5 * vol * vol
    up = np.log(1 + max(up_pct, 0.05) / 100)
    dn = np.log(1 - min(max(down_pct, 0.05), 95) / 100)
    shift = 0.5826 * vol  # Broadie-Glasserman: daily closes miss intraday touches
    up_eff, dn_eff = max(up - shift, 1e-6), min(dn + shift, -1e-6)

    paths = np.cumsum(mu + vol * _RNG_Z[:, :horizon], axis=1)
    hit_up = paths >= up_eff
    hit_dn = paths <= dn_eff
    big = horizon + 1
    t_up = np.where(hit_up.any(1), hit_up.argmax(1), big)
    t_dn = np.where(hit_dn.any(1), hit_dn.argmax(1), big)
    win = t_up < t_dn
    loss = t_dn < t_up
    timeout = ~(win | loss)

    rets = np.where(win, np.exp(up) - 1, np.where(loss, np.exp(dn) - 1, np.exp(paths[:, -1]) - 1))
    days = np.where(win, t_up + 1, np.where(loss, t_dn + 1, horizon))
    exp_ret = float(rets.mean()) * 100 - ROUNDTRIP_COST_PCT
    hold_ret = float(np.exp(drift_pa / TRADING_DAYS * horizon) - 1) * 100
    return {
        "p_target": round(float(win.mean()) * 100, 1),
        "p_stop": round(float(loss.mean()) * 100, 1),
        "p_timeout": round(float(timeout.mean()) * 100, 1),
        "expected_return_pct": round(exp_ret, 2),
        "expected_days": round(float(days.mean()), 1),
        "hold_return_pct": round(hold_ret, 2),
        "edge_vs_hold_pct": round(exp_ret - hold_ret, 2),
    }


def sale_tax(shares, buy_price, price):
    """Estimated German capital-gains tax when selling (ignores Sparerpauschbetrag / Verlusttopf)."""
    gain = shares * (price - buy_price)
    return max(gain, 0.0) * TAX_RATE, gain


def touch_probability(up_pct, vol_daily, days, drift_pa=EQUITY_DRIFT_PA):
    """Probability (%) that the price touches +up_pct at least once within `days` trading days (no stop)."""
    from math import erf, exp, log, sqrt
    if up_pct <= 0:
        return 100.0
    vol = max(float(vol_daily or 0.0), 1e-4)
    m = drift_pa / TRADING_DAYS - 0.5 * vol * vol
    a = log(1 + up_pct / 100)
    s = vol * sqrt(days)
    phi = lambda x: 0.5 * (1 + erf(x / sqrt(2)))
    p = phi((m * days - a) / s) + exp(min(2 * m * a / (vol * vol), 50)) * phi((-a - m * days) / s)
    return round(min(max(p, 0.0), 1.0) * 100, 1)
