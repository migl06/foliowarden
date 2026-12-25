"""
Sim-Depot as an account: the same data shapes as the real depot endpoints (/api/portfolio, /api/transactions,
/api/portfolio/closed-trades, /api/portfolio/history, /api/portfolio/stats, /api/portfolio/analysis), so the app can
switch between the real depot and the simulation and reuse every view. The sim-only details (stop-loss, profit
protection, Claude's reasons and forecasts, ledger, rules) travel along under "sim".
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import rulebook
import sim_agent
import simulation

BROKER = "Sim-Depot"


def _de(iso):
    """ISO date -> dd.mm.yyyy like the broker transactions."""
    return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")


def _earnings(symbol):
    try:
        from market_data import get_earnings_date
        d = get_earnings_date(symbol)
    except Exception:
        return None
    return d if d and d >= date.today().isoformat() else None  # Yahoo sometimes still reports the last one


def _portfolio(view):
    s = view["summary"]
    positions, day_total = [], 0.0
    with ThreadPoolExecutor(max_workers=6) as ex:
        earnings = dict(zip([p["symbol"] for p in view["positions"]], ex.map(_earnings, [p["symbol"] for p in view["positions"]])))
    today = simulation._today().isoformat()
    for p in view["positions"]:
        price, shares = p["price"], p["shares"]
        if p["opened_date"] == today:  # bought today: today's change is the change since the purchase, not since yesterday
            day_abs, day_pct = price - p["avg_price"], (price / p["avg_price"] - 1) * 100 if p["avg_price"] else 0.0
        else:
            day_pct = p["day_pct"]
            day_abs = price - price / (1 + day_pct / 100) if day_pct > -100 else 0.0
        value, cost = round(shares * price, 2), p["cost"]
        day_total += shares * day_abs
        positions.append({
            "id": p["symbol"], "broker": BROKER, "symbol": p["symbol"], "isin": rulebook.tradegate_isin().get(p["symbol"], p["symbol"]),
            "name": p["name"], "shares": shares, "buy_price": p["avg_price"], "current_price": price,
            "day_change_percent": round(day_pct, 2), "day_change_amount": round(day_abs, 4), "currency": "EUR",
            "total_cost": cost, "total_value": value, "profit_loss_amount": round(value - cost, 2),
            "profit_loss_percent": round((value / cost - 1) * 100, 2) if cost else 0.0,
            "day_change_total": round(shares * day_abs, 2), "weight": p["weight_pct"],
            "earnings_date": earnings.get(p["symbol"]), "sector": p["sector"], "sim": p,
        })
    total = s["total_value"]
    cost = round(sum(p["total_cost"] for p in positions), 2)
    unreal = round(sum(p["profit_loss_amount"] for p in positions), 2)
    base = total - day_total
    summary = {
        "account": "sim", "total_value": total, "cash": s["cash"], "invested_value": s["invested_value"],
        "start_capital": s["start_capital"], "total_cost": cost,
        "total_profit_loss": unreal, "total_profit_loss_percent": round(unreal / cost * 100, 2) if cost else 0.0,
        "unrealized_profit": unreal, "realized_profit": s["realized"], "total_realized_profit": s["realized"],
        "all_time_profit": s["return_eur"], "all_time_profit_percent": s["return_pct"], "all_time_return_percent": s["return_pct"],
        "annual_dividends": None, "upcoming_dividends": [],
        "day_change_amount": round(day_total, 2), "day_change_percent": round(day_total / base * 100, 2) if base > 0 else 0.0,
        "benchmark_name": s["benchmark_name"], "benchmark_return_pct": s["benchmark_return_pct"], "vs_benchmark_pct": s["vs_benchmark_pct"],
        "by_broker": {BROKER: {"value": round(total, 2), "cost": cost, "profit_loss": unreal, "count": len(positions),
                               "profit_loss_percent": round(unreal / cost * 100, 2) if cost else 0.0}},
    }
    return {"summary": summary, "positions": positions}


def _transactions(entries, spread):
    out = []
    for e in entries:
        if e["kind"] not in ("BUY", "SELL"):
            continue
        amount = abs(e["amount"])
        out.append({
            "id": e["id"], "date": _de(e["date"]), "type": e["kind"], "name": e["name"], "symbol": e["symbol"],
            "isin": rulebook.tradegate_isin().get(e["symbol"], e["symbol"]), "shares": e["shares"], "price": e["price"],
            "total_amount": round(amount, 2), "fees": round(amount * spread, 2), "taxes": 0.0,
            "broker": BROKER, "order_no": f"SIM-{e['seq']}", "trigger": e.get("trigger"), "reason": e.get("reason"),
        })
    return out  # newest first, like the real endpoint


def _closed(closed):
    trades = [{
        "name": c["name"], "symbol": c["symbol"], "isin": rulebook.tradegate_isin().get(c["symbol"], c["symbol"]), "broker": BROKER,
        "buy_date": _de(c["opened_date"]), "sell_date": _de(c["closed_date"]), "shares": c["shares"],
        "buy_price": round(c["buy_value"] / c["shares"], 2), "sell_price": round(c["sell_value"] / c["shares"], 2),
        "cost_basis": c["buy_value"], "proceeds": c["sell_value"], "realized_profit": c["profit"],
        "realized_profit_percent": c["profit_pct"], "holding_days": c["days"],
        "trigger": c["trigger"], "buy_reason": c["buy_reason"], "sell_reason": c["sell_reason"],
    } for c in closed]  # newest first
    wins = [t for t in trades if t["realized_profit"] > 0]
    losses = [t for t in trades if t["realized_profit"] < 0]
    return {"summary": {"total_realized_profit": round(sum(t["realized_profit"] for t in trades), 2),
                        "closed_trades_count": len(trades), "winning_trades_count": len(wins),
                        "losing_trades_count": len(losses),
                        "win_rate": round(len(wins) / (len(wins) + len(losses)) * 100, 1) if wins or losses else 0.0},
            "closed_trades": trades}


def _history(curve, closed, start_capital):
    out = []
    for pt in curve:
        realized = sum(c["profit"] for c in closed if c["closed_date"] <= pt["date"])
        out.append({"date": pt["date"], "value": pt["value"], "profit": round(pt["value"] - start_capital, 2),
                    "twr": round((pt["value"] / start_capital - 1) * 100, 3) if start_capital else 0.0,
                    "net_invested": start_capital, "cost": start_capital, "realized": round(realized, 2),
                    "benchmark": pt.get("benchmark")})
    return out


def _stats(txs, trades, history):
    monthly = defaultdict(lambda: {"realized": 0.0, "bought": 0.0, "sold": 0.0, "fees": 0.0, "taxes": 0.0})
    for t in trades:
        monthly[date.fromisoformat("-".join(reversed(t["sell_date"].split("."))))
                .strftime("%Y-%m")]["realized"] += t["realized_profit"]
    for t in txs:
        m = monthly["-".join(reversed(t["date"].split(".")))[:7]]
        m["bought" if t["type"] == "BUY" else "sold"] += t["total_amount"]
        m["fees"] += t["fees"]
    by_m = defaultdict(list)
    for p in history:
        by_m[p["date"][:7]].append(p)
    prev = None
    for key in sorted(by_m):
        pts, last = by_m[key], by_m[key][-1]
        base_v = prev["value"] if prev else pts[0]["net_invested"]
        monthly[key].update({"twr": round((last["value"] / base_v - 1) * 100, 2) if base_v else 0.0,
                             "gain": round(last["value"] - base_v, 2), "start_value": round(base_v, 2),
                             "end_value": last["value"], "days": len(pts)})
        prev = last
    months = [{"month": k, "twr": 0.0, "gain": 0.0, "start_value": 0.0, "end_value": 0.0, "days": 0,
               **{kk: round(vv, 2) for kk, vv in v.items()}} for k, v in sorted(monthly.items())]

    by_stock = defaultdict(lambda: {"profit": 0.0, "trades": 0, "cost": 0.0})
    for t in trades:
        e = by_stock[t["name"]]
        e["profit"] += t["realized_profit"]
        e["trades"] += 1
        e["cost"] += t["cost_basis"]
    wins = [t["realized_profit"] for t in trades if t["realized_profit"] > 0]
    losses = [t["realized_profit"] for t in trades if t["realized_profit"] < 0]
    best = max(trades, key=lambda t: t["realized_profit"], default=None)
    worst = min(trades, key=lambda t: t["realized_profit"], default=None)
    fees = round(sum(t["fees"] for t in txs), 2)
    return {
        "fees_total": fees, "taxes_total": 0.0, "costs_total": fees,
        "buy_count": sum(1 for t in txs if t["type"] == "BUY"), "sell_count": sum(1 for t in txs if t["type"] == "SELL"),
        "turnover": round(sum(t["total_amount"] for t in txs), 2),
        "avg_holding_days": round(sum(t["holding_days"] for t in trades) / len(trades), 1) if trades else None,
        "avg_win": round(sum(wins) / len(wins), 2) if wins else 0.0,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0.0,
        "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
        "best_trade": best and {"name": best["name"], "profit": best["realized_profit"], "date": best["sell_date"]},
        "worst_trade": worst and {"name": worst["name"], "profit": worst["realized_profit"], "date": worst["sell_date"]},
        "months": months,
        "stocks": sorted([{"name": k, "profit": round(v["profit"], 2), "trades": v["trades"],
                           "return_percent": round(v["profit"] / v["cost"] * 100, 2) if v["cost"] else 0.0}
                          for k, v in by_stock.items()], key=lambda x: -x["profit"]),
    }


def _analysis(positions):
    from market_data import get_portfolio_analysis
    try:
        a = get_portfolio_analysis([{"symbol": p["symbol"], "isin": p["isin"], "name": p["name"], "shares": p["shares"],
                                     "buy_price": p["buy_price"], "current_price": p["current_price"],
                                     "day_change_percent": p["day_change_percent"]} for p in positions])
    except Exception:
        return None
    # the simulation books no dividends; don't show any as income
    a["dividends"] = {"total_annual": 0.0, "yield_portfolio": 0.0, "yield_cost": 0.0, "monthly_average": 0.0,
                      "monthly_calendar": [], "stocks": []}
    a["estimated_annual_dividends"] = 0.0
    return a


def _compare(st):
    """AI agent vs. control group without AI vs. MSCI World, for the account currently shown and the other one."""
    me = simulation.current_book()
    out = {"benchmark": {"name": st["summary"]["benchmark_name"], "return_pct": st["summary"]["benchmark_return_pct"]}}
    viewing_old = st["run"]["run_id"] != max(r["run_id"] for r in st["runs"])
    for book in simulation.BOOKS:
        if viewing_old and book != me:
            continue  # the other depot's current run has nothing to do with an earlier run of this one
        s = st if book == me else None
        if s is None:
            try:
                with simulation.use_book(book):
                    s = simulation.status(with_tick=False)
            except Exception:
                s = None
        if s and s.get("run"):
            out[book] = {"name": simulation.BOOKS[book]["name"], "return_pct": s["summary"]["return_pct"],
                         "return_eur": s["summary"]["return_eur"], "total_value": s["summary"]["total_value"],
                         "positions": len(s["positions"]), "active": s["run"]["active"], "start_date": s["run"]["start_date"]}
    return out


def account(run_id=None, with_tick=True):
    """Everything the app needs to show the Sim-Depot as an account, in one call. with_tick=False only looks: no stop or
    dividend that is due gets booked."""
    st = simulation.status(run_id, with_tick)
    if not st.get("run"):
        return {"sim": st, "portfolio": None}
    rid = st["run"]["run_id"]
    view = {"positions": st["positions"], "summary": st["summary"]}
    portfolio = _portfolio(view)
    spread = st["run"]["rules"]["spread_pct"] / 100
    entries = simulation.ledger(rid)["entries"]
    txs = _transactions(entries, spread)
    closed = _closed(st["closed"])
    history = _history(simulation.equity_curve(rid)["points"], st["closed"], st["summary"]["start_capital"])
    # "today" of the whole account = value now vs. yesterday's close (start capital on the first day), so it
    # includes buys and sells of today and matches the chart and the total gain
    today = simulation._today().isoformat()
    before = [p for p in history if p["date"] < today]
    base = before[-1]["value"] if before else st["summary"]["start_capital"]
    total = portfolio["summary"]["total_value"]
    portfolio["summary"]["day_change_amount"] = round(total - base, 2)
    portfolio["summary"]["day_change_percent"] = round((total / base - 1) * 100, 2) if base else 0.0
    return {
        "portfolio": portfolio,
        "compare": _compare(st),
        "transactions": txs,
        "closed_trades": closed,
        "history": {"points": history},
        "stats": _stats(txs, closed["closed_trades"], history),
        "sim": {**st, "ledger": entries, "rounds": simulation.rounds(rid), "next_round": sim_agent.next_round(), **({"bot_rules": __import__("sim_bot").rules_text(st["run"]["rules"])} if st.get("book") == "regel" else {})},
    }


def analysis(run_id=None):
    """Sector/country structure of the Sim-Depot (separate call: the first lookup of each stock takes a while)."""
    st = simulation.status(run_id)
    if not st.get("run"):
        return None
    return _analysis(_portfolio({"positions": st["positions"], "summary": st["summary"]})["positions"])
