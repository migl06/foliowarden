"""Portfolio history (value over time) and trading statistics, derived from transactions."""
import time
import logging
from collections import defaultdict
from datetime import datetime, timedelta

import yfinance as yf

import json
from database import get_positions, get_transactions, get_setting, set_setting
from trade_history import calculate_closed_trades, effective_price, parse_date
from market_data import resolve_symbol_from_isin, get_eur_exchange_rate

logger = logging.getLogger(__name__)

_SYMBOL_CACHE = {}      # isin -> symbol
_HISTORY_CACHE = {"key": None, "time": 0, "data": None}
HISTORY_TTL = 600


def _symbol_for(isin, positions_by_isin):
    pos = positions_by_isin.get(isin)
    if pos and pos.get("symbol"):
        return pos["symbol"]
    if isin not in _SYMBOL_CACHE:
        _SYMBOL_CACHE[isin] = resolve_symbol_from_isin(isin)
    return _SYMBOL_CACHE[isin]


def _fetch_closes(symbols, start):
    """Returns {symbol: {date(YYYY-MM-DD): close_in_EUR}}."""
    out = {}
    for sym in symbols:
        try:
            t = yf.Ticker(sym)
            hist = t.history(start=start.strftime("%Y-%m-%d"), auto_adjust=False)
            if hist.empty:
                continue
            currency = getattr(t.fast_info, "currency", "EUR") or "EUR"
            rate = get_eur_exchange_rate(currency)
            out[sym] = {d.strftime("%Y-%m-%d"): float(c) * rate for d, c in zip(hist.index, hist["Close"])}
        except Exception as e:
            logger.warning(f"History fetch failed for {sym}: {e}")
    return out


def _baseline_transactions(txs, positions):
    """
    Brokers that deliver holdings but no transactions (Beispielbank via FinTS) would appear out of nowhere on the
    last day and fake a profit. Instead their tracking starts on the day they were first seen: a synthetic
    BUY at the market value of that day, so only growth from then on counts.
    """
    tx_isins = {t["isin"] for t in txs}
    try:
        base = json.loads(get_setting("hist_baseline", "") or "{}")
    except ValueError:
        base = {}
    today = datetime.now().strftime("%d.%m.%Y")
    changed = False
    synthetic = []
    for p in positions:
        if p["isin"] in tx_isins:
            continue
        price = float(p["current_price"] or p["buy_price"] or 0)
        if p["isin"] not in base:
            base[p["isin"]] = {"date": today, "shares": float(p["shares"]), "price": price}
            changed = True
        b = base[p["isin"]]
        synthetic.append({"id": -1, "isin": p["isin"], "type": "BUY", "shares": b["shares"], "price": b["price"],
                          "total_amount": b["shares"] * b["price"], "date": b["date"], "name": p["name"], "broker": p["broker"]})
    if changed:
        set_setting("hist_baseline", json.dumps(base))
    return synthetic


def get_portfolio_history():
    txs = sorted(get_transactions(limit=5000), key=lambda t: (parse_date(t["date"]), t["id"]))
    positions = get_positions()
    if not txs:
        return {"points": []}
    txs = sorted(txs + _baseline_transactions(txs, positions), key=lambda t: (parse_date(t["date"]), t["id"]))

    cache_key = (len(txs), txs[-1]["id"], tuple((p["isin"], p["shares"]) for p in positions))
    now = time.time()
    if _HISTORY_CACHE["key"] == cache_key and now - _HISTORY_CACHE["time"] < HISTORY_TTL:
        return _HISTORY_CACHE["data"]

    by_isin_pos = {p["isin"]: p for p in positions}
    isins = sorted({t["isin"] for t in txs})
    start = parse_date(txs[0]["date"])
    symbols = {isin: _symbol_for(isin, by_isin_pos) for isin in isins}
    closes = _fetch_closes({s for s in symbols.values() if s}, start - timedelta(days=7))

    # last known transaction price as fallback price source
    tx_price = defaultdict(dict)
    for t in txs:
        tx_price[t["isin"]][parse_date(t["date"]).strftime("%Y-%m-%d")] = effective_price(t)

    closed = calculate_closed_trades()["closed_trades"]
    realized_by_day = defaultdict(float)
    for c in closed:
        if c.get("realized_profit") is not None:
            realized_by_day[parse_date(c["sell_date"]).strftime("%Y-%m-%d")] += c["realized_profit"]

    tx_by_day = defaultdict(list)
    for t in txs:
        tx_by_day[parse_date(t["date"]).strftime("%Y-%m-%d")].append(t)

    today = datetime.now().date()
    day = start.date()
    lots = defaultdict(list)       # isin -> [[shares, unit_cost]]
    last_price = {}                # isin -> last known price
    realized_cum = 0.0
    points = []
    while day <= today:
        key = day.strftime("%Y-%m-%d")
        for t in tx_by_day.get(key, []):
            sh = float(t["shares"] or 0)
            if t["type"] == "BUY":
                lots[t["isin"]].append([sh, effective_price(t)])
            elif t["type"] == "SELL":
                rem = sh
                while rem > 1e-9 and lots[t["isin"]]:
                    q = min(lots[t["isin"]][0][0], rem)
                    lots[t["isin"]][0][0] -= q
                    rem -= q
                    if lots[t["isin"]][0][0] <= 1e-9:
                        lots[t["isin"]].pop(0)
        realized_cum += realized_by_day.get(key, 0.0)
        cf_day = sum((float(t.get("total_amount") or 0) or float(t["shares"] or 0) * float(t["price"] or 0)) * (1 if t["type"] == "BUY" else -1)
                     for t in tx_by_day.get(key, []))

        value = cost = 0.0
        for isin, ls in lots.items():
            shares = sum(l[0] for l in ls)
            if shares <= 1e-9:
                continue
            sym = symbols.get(isin)
            px = closes.get(sym, {}).get(key) if sym else None
            if px is None:
                px = tx_price[isin].get(key)
            if px is None:
                px = last_price.get(isin)
            if px is None:
                px = ls[0][1]
            last_price[isin] = px
            value += shares * px
            cost += sum(l[0] * l[1] for l in ls)

        if day.weekday() < 5 or key in tx_by_day:
            points.append({"date": key, "value": value, "cost": round(cost, 2), "realized": round(realized_cum, 2), "cf": cf_day})
        day += timedelta(days=1)

    # last point = live portfolio value
    if points and positions:
        live = sum(float(p["shares"]) * float(p["current_price"] or p["buy_price"]) for p in positions)
        points[-1]["value"] = live

    # Performance without deposits: profit = value - net cash invested; TWR chains daily returns
    net_cash = 0.0
    twr = 1.0
    prev_value = 0.0
    for pt in points:
        net_cash += pt["cf"]
        if prev_value > 1e-6:
            twr *= (pt["value"] - pt["cf"]) / prev_value
        pt["profit"] = round(pt["value"] - net_cash, 2)
        pt["twr"] = round((twr - 1) * 100, 3)
        pt["net_invested"] = round(net_cash, 2)
        prev_value = pt["value"]
        pt["value"] = round(pt["value"], 2)
        del pt["cf"]

    data = {"points": points}
    _HISTORY_CACHE.update(key=cache_key, time=now, data=data)
    return data


def get_portfolio_stats():
    txs = get_transactions(limit=5000)
    closed_data = calculate_closed_trades()
    closed = [c for c in closed_data["closed_trades"] if c.get("realized_profit") is not None]

    fees = round(sum(float(t.get("fees") or 0) for t in txs), 2)
    taxes = round(sum(float(t.get("taxes") or 0) for t in txs), 2)

    monthly = defaultdict(lambda: {"realized": 0.0, "bought": 0.0, "sold": 0.0, "fees": 0.0, "taxes": 0.0})
    for c in closed:
        monthly[parse_date(c["sell_date"]).strftime("%Y-%m")]["realized"] += c["realized_profit"]
    for t in txs:
        m = parse_date(t["date"]).strftime("%Y-%m")
        amt = float(t.get("total_amount") or 0)
        monthly[m]["bought" if t["type"] == "BUY" else "sold"] += amt
        monthly[m]["fees"] += float(t.get("fees") or 0)
        monthly[m]["taxes"] += float(t.get("taxes") or 0)
    months = [{"month": k, **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in sorted(monthly.items())]

    by_stock = defaultdict(lambda: {"profit": 0.0, "trades": 0, "cost": 0.0})
    for c in closed:
        e = by_stock[c["name"]]
        e["profit"] += c["realized_profit"]
        e["trades"] += 1
        e["cost"] += c.get("cost_basis") or 0
    stocks = sorted(
        [{"name": k, "profit": round(v["profit"], 2), "trades": v["trades"],
          "return_percent": round(v["profit"] / v["cost"] * 100, 2) if v["cost"] > 0 else 0.0}
         for k, v in by_stock.items()],
        key=lambda x: x["profit"], reverse=True)

    wins = [c["realized_profit"] for c in closed if c["realized_profit"] > 0]
    losses = [c["realized_profit"] for c in closed if c["realized_profit"] < 0]
    holding = [c["holding_days"] for c in closed if c.get("holding_days") is not None]
    best = max(closed, key=lambda c: c["realized_profit"], default=None)
    worst = min(closed, key=lambda c: c["realized_profit"], default=None)

    return {
        "fees_total": fees,
        "taxes_total": taxes,
        "costs_total": round(fees + taxes, 2),
        "buy_count": sum(1 for t in txs if t["type"] == "BUY"),
        "sell_count": sum(1 for t in txs if t["type"] == "SELL"),
        "turnover": round(sum(float(t.get("total_amount") or 0) for t in txs), 2),
        "avg_holding_days": round(sum(holding) / len(holding), 1) if holding else None,
        "avg_win": round(sum(wins) / len(wins), 2) if wins else 0.0,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
        "best_trade": best and {"name": best["name"], "profit": best["realized_profit"], "date": best["sell_date"]},
        "worst_trade": worst and {"name": worst["name"], "profit": worst["realized_profit"], "date": worst["sell_date"]},
        "months": months,
        "stocks": stocks,
    }
