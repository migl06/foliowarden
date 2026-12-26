"""
Sim-Depot as an account: the same data shapes as the real depot endpoints (/api/portfolio, /api/transactions,
/api/portfolio/closed-trades, /api/portfolio/history, /api/portfolio/stats, /api/portfolio/analysis), so the app can
switch between the real depot and the simulation and reuse every view. The sim-only details (stop-loss, profit
protection, Claude's reasons and forecasts, ledger, rules) travel along under "sim".
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import market_calendar as mcal
import rulebook
import sim_agent
import simulation
from trading_calendar import position_market_closed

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


def _market_closed(symbol, day):
    """Nothing trades in this symbol that day, neither Tradegate nor its home market (rule of the real depot)."""
    ex = simulation._exchange(symbol)
    if ex == "TG":  # listed on Tradegate: the home market follows from the ISIN
        return position_market_closed(rulebook.tradegate_isin()[symbol], day)
    return not (mcal.is_trading_day("TG", day) or mcal.is_trading_day(ex, day))


def _prev_close(p, day):
    """Close before `day` of a held position; its current price if the quote says nothing about that day."""
    stale = "price_as_of" in p and str(p["price_as_of"] or "")[:10] < day.isoformat()
    q = simulation._QUOTE_CACHE.get(p["symbol"])  # the view rounds day_pct, the quote it came from does not
    pct = q["day_pct"] if q and abs(q["price"] - p["price"]) < 0.01 else p["day_pct"]
    if stale or _market_closed(p["symbol"], day) or pct <= -100:
        return p["price"]
    return p["price"] / (1 + pct / 100)


def _bought_on(entries, day):
    """{symbol: [shares, money paid]} bought that day and still held. `entries` is newest first."""
    out, sold = defaultdict(lambda: [0.0, 0.0]), set()
    for e in entries:
        if e["date"] != day.isoformat():
            continue
        if e["kind"] == "SELL":
            sold.add(e["symbol"])
        elif e["kind"] == "BUY" and e["symbol"] not in sold:
            out[e["symbol"]][0] += e["shares"]
            out[e["symbol"]][1] -= e["amount"]
    return out


def _day_change(view, entries, universe, day):
    """Today's change of the whole account in EUR: value now minus the shares held this morning at the previous close,
    minus today's cash flows. Independent of the value history, which can miss days. None if nothing trades today."""
    today = [e for e in entries if e["date"] == day.isoformat() and e["kind"] in ("BUY", "SELL", "DIV")]
    held = {p["symbol"]: p for p in view["positions"]}
    morning = defaultdict(float, {sym: p["shares"] for sym, p in held.items()})
    sell_price = {}
    for e in today:
        if e["kind"] == "BUY":
            morning[e["symbol"]] -= e["shares"]
        elif e["kind"] == "SELL":
            morning[e["symbol"]] += e["shares"]
            sell_price[e["symbol"]] = e["price"]
    symbols = set(held) | {e["symbol"] for e in today if e["kind"] != "DIV"}
    if all(_market_closed(s, day) for s in symbols) if symbols else not mcal.is_trading_day("TG", day):
        return None
    change = sum(p["shares"] * p["price"] for p in held.values()) + sum(e["amount"] for e in today)
    ccys = {u["symbol"]: u.get("ccy", "USD") for u in universe}
    for sym, shares in morning.items():
        if shares <= 1e-9:
            continue
        if sym in held:
            prev = _prev_close(held[sym], day)
        else:
            prev = (simulation._live(sym, ccys.get(sym, "USD")) or {}).get("prev_close") or sell_price[sym]
        change -= shares * prev
    return change


def _portfolio(view, entries):
    s = view["summary"]
    positions = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        earnings = dict(zip([p["symbol"] for p in view["positions"]], ex.map(_earnings, [p["symbol"] for p in view["positions"]])))
    today = simulation._today()
    bought = _bought_on(entries, today)
    for p in view["positions"]:
        price, shares = p["price"], p["shares"]
        closed = _market_closed(p["symbol"], today)
        day_total = day_abs = day_pct = None
        if closed:
            p = {**p, "day_pct": None}  # a copy: the view itself stays untouched
        else:  # shares bought today count from what they cost, the others from the previous close
            new, paid = bought.get(p["symbol"], (0.0, 0.0))
            new = min(new, shares)
            old = shares - new
            day_total = (old * (price - _prev_close(p, today)) if old > 1e-9 else 0.0) + (new * price - paid if new else 0.0)
            before = shares * price - day_total
            day_abs, day_pct = day_total / shares, day_total / before * 100 if before > 0 else 0.0
        value, cost = round(shares * price, 2), p["cost"]
        positions.append({
            "id": p["symbol"], "broker": BROKER, "symbol": p["symbol"], "isin": rulebook.tradegate_isin().get(p["symbol"], p["symbol"]),
            "name": p["name"], "shares": shares, "buy_price": p["avg_price"], "current_price": price,
            "day_change_percent": None if closed else round(day_pct, 2),
            "day_change_amount": None if closed else round(day_abs, 4), "currency": "EUR",
            "total_cost": cost, "total_value": value, "profit_loss_amount": round(value - cost, 2),
            "profit_loss_percent": round((value / cost - 1) * 100, 2) if cost else 0.0,
            "day_change_total": None if closed else round(day_total, 2), "weight": p["weight_pct"],
            "earnings_date": earnings.get(p["symbol"]), "sector": p["sector"], "sim": p,
        })
    total = s["total_value"]
    cost = round(sum(p["total_cost"] for p in positions), 2)
    unreal = round(sum(p["profit_loss_amount"] for p in positions), 2)
    summary = {
        "account": "sim", "total_value": total, "cash": s["cash"], "invested_value": s["invested_value"],
        "start_capital": s["start_capital"], "total_cost": cost,
        "total_profit_loss": unreal, "total_profit_loss_percent": round(unreal / cost * 100, 2) if cost else 0.0,
        "unrealized_profit": unreal, "realized_profit": s["realized"], "total_realized_profit": s["realized"],
        "all_time_profit": s["return_eur"], "all_time_profit_percent": s["return_pct"], "all_time_return_percent": s["return_pct"],
        "annual_dividends": None, "upcoming_dividends": [],
        "day_change_amount": None, "day_change_percent": None,  # filled in by account()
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
    spread = st["run"]["rules"]["spread_pct"] / 100
    entries = simulation.ledger(rid)["entries"]
    portfolio = _portfolio(view, entries)
    txs = _transactions(entries, spread)
    closed = _closed(st["closed"])
    history = _history(simulation.equity_curve(rid)["points"], st["closed"], st["summary"]["start_capital"])
    # "today" of the whole account includes buys, sells and dividends of today
    total = portfolio["summary"]["total_value"]
    change = _day_change(view, entries, st["run"]["universe"], simulation._today())
    if change is not None:
        portfolio["summary"]["day_change_amount"] = round(change, 2)
        portfolio["summary"]["day_change_percent"] = round(change / (total - change) * 100, 2) if total - change > 0 else 0.0
    return {
        "portfolio": portfolio,
        "compare": _compare(st),
        "transactions": txs,
        "closed_trades": closed,
        "history": {"points": history},
        "stats": _stats(txs, closed["closed_trades"], history),
        "sim": {**st, "positions": [p["sim"] for p in portfolio["positions"]], "ledger": entries, "rounds": simulation.rounds(rid), "next_round": sim_agent.next_round(), **({"bot_rules": __import__("sim_bot").rules_text(st["run"]["rules"])} if st.get("book") == "regel" else {})},
    }


def analysis(run_id=None):
    """Sector/country structure of the Sim-Depot (separate call: the first lookup of each stock takes a while)."""
    st = simulation.status(run_id)
    if not st.get("run"):
        return None
    entries = simulation.ledger(st["run"]["run_id"])["entries"]
    return _analysis(_portfolio({"positions": st["positions"], "summary": st["summary"]}, entries)["positions"])
