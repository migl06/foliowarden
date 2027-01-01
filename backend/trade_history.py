from datetime import datetime
from database import get_transactions

def parse_date(date_str):
    try:
        if '.' in date_str:
            parts = date_str.strip().split('.')
            return datetime(int(parts[2]), int(parts[1]), int(parts[0]))
        return datetime.fromisoformat(date_str.split('T')[0])
    except Exception:
        return datetime.min

def chronological(t):
    """Sort key for FIFO matching. Bookings carry only the date, so on the same day the buy comes first: a day trade would
    otherwise be read as a sale of shares nobody owned yet."""
    typ = str(t.get("type", "")).upper()
    return (parse_date(t.get("date", "")), 0 if "BUY" in typ or "KAUF" == typ else 1, t.get("id") or 0)


def effective_price(t):
    """Per-share price incl. fees/taxes (Betrag / Stück); falls back to execution price."""
    shares = float(t.get("shares") or 0.0)
    total = float(t.get("total_amount") or 0.0)
    if shares > 0 and (total > 0 or total != total):      # NaN: without a rate, see _rated()
        return total / shares
    return float(t.get("price") or 0.0)

def open_lot_cost_basis(isin, broker=None):
    """FIFO: returns (open_shares, avg_cost_per_share) from recorded transactions."""
    txs = [t for t in get_transactions(broker=broker, limit=None) if t.get("isin") == isin]
    txs.sort(key=chronological)
    lots = []
    for t in txs:
        shares = float(t.get("shares") or 0.0)
        if str(t.get("type", "")).upper() == "BUY":
            lots.append([shares, effective_price(t)])
        elif str(t.get("type", "")).upper() == "SELL":
            rem = shares
            while rem > 1e-9 and lots:
                q = min(lots[0][0], rem)
                lots[0][0] -= q
                rem -= q
                if lots[0][0] <= 1e-9:
                    lots.pop(0)
    open_shares = sum(l[0] for l in lots)
    if open_shares <= 0:
        return 0.0, 0.0
    return open_shares, sum(l[0] * l[1] for l in lots) / open_shares

def withheld_tax(t):
    """The tax by which the payout of a sale or dividend is smaller; 0 if the amount was booked before tax."""
    taxes, total = float(t.get("taxes") or 0.0), float(t.get("total_amount") or 0.0)
    before = float(t.get("shares") or 0.0) * float(t.get("price") or 0.0) - float(t.get("fees") or 0.0)
    return 0.0 if total <= 0 or abs(before - total) < 0.02 * t.get("fx", 1) else taxes      # two cents, also in yen (converted.py)


def _rated(row, amount):
    """Bookings without a rate have NaN amounts (tax_settings.bookings). What rests on one is marked `no_rate` and names no amount."""
    lost = row[amount] != row[amount]
    return {**{k: None if v != v else v for k, v in row.items()}, "no_rate": True} if lost else {k: None if v != v else v for k, v in row.items()}


def dividends(txs=None):
    """Every dividend as it was before tax and fees. `txs`, here and below: the bookings in another currency than euro."""
    out = []
    for t in get_transactions(limit=None) if txs is None else txs:
        if "DIVIDEND" in str(t.get("type", "")).upper():
            paid = float(t.get("total_amount") or 0.0)
            gross = paid + withheld_tax(t) + float(t.get("fees") or 0.0) if paid else float(t.get("shares") or 0.0) * float(t.get("price") or 0.0)
            out.append({"date": t.get("date", ""), "isin": t.get("isin"), "name": t.get("name"), "broker": t.get("broker"),
                        "amount": round(gross, 2)})
    return [_rated(d, "amount") for d in out]


def open_lots(positions, with_cost=False, txs=None):
    """What is still held of each position, by purchase day (FIFO). `unknown` = shares without a recorded purchase."""
    txs = sorted(get_transactions(limit=None) if txs is None else txs, key=chronological)
    out = []
    for p in positions:
        lots = []
        for t in txs:
            if t.get("broker") != p.get("broker") or t.get("isin") != p.get("isin"):
                continue
            typ = str(t.get("type", "")).upper()
            shares = float(t.get("shares") or 0.0)
            if "BUY" in typ or "KAUF" == typ:
                lots.append([t.get("date", ""), shares, effective_price(t)])
            elif "SELL" in typ or "VERKAUF" in typ:
                _drop_oldest(lots, shares)
        held = float(p.get("shares") or 0.0)
        _drop_oldest(lots, sum(lot[1] for lot in lots) - held)  # sold, but the sale was never booked
        out.append({"broker": p.get("broker"), "isin": p.get("isin"), "name": p.get("name"), "shares": held,
                    "unknown": round(max(0.0, held - sum(lot[1] for lot in lots)), 4),
                    "lots": [{"date": d, "shares": round(s, 4), **({"cost": c} if with_cost else {})} for d, s, c in lots]})
    return out


def _drop_oldest(lots, shares):
    while shares > 1e-4 and lots:
        taken = min(lots[0][1], shares)
        lots[0][1] -= taken
        shares -= taken
        if lots[0][1] <= 1e-4:
            lots.pop(0)


def average_trades(old_until=lambda t: None, fees=True, txs=None):
    """For countries that take the moving average of the purchase prices of a depot: (sales, holdings), sales as calculate_closed_trades()
    has them. Purchases before the day old_until(booking) gives are tax-free: they stay apart with their own price and are sold first.
    Without `fees` the pure prices count. holdings: {(broker, isin): (old purchases [[day, shares, price]], first day, shares, average)}."""
    from tax import r2
    closed, held = [], {}
    for t in sorted(get_transactions(limit=None) if txs is None else txs, key=chronological):
        kind, shares = str(t.get("type", "")).upper(), float(t.get("shares") or 0.0)
        sold = "SELL" in kind or "VERKAUF" in kind
        if shares <= 0 or not (sold or "BUY" in kind or kind == "KAUF"):
            continue
        pure = 0.0 if fees else float(t.get("price") or 0.0)
        price, day = pure or effective_price(t), t.get("date", "")
        h = held.setdefault((t.get("broker"), t.get("isin") or t.get("name")), {"old": [], "since": "", "shares": 0.0, "price": 0.0})
        if not sold:
            before = old_until(t)
            if before and datetime.min < parse_date(day) < before:
                h["old"].append([day, shares, price])
            else:
                h["price"] = (h["shares"] * h["price"] + shares * price) / (h["shares"] + shares)
                h["shares"] += shares
                h["since"] = h["since"] or day
            continue
        parts, rest = [], shares
        while rest > 1e-4 and h["old"]:
            n = min(h["old"][0][1], rest)
            parts.append((h["old"][0][0], n, h["old"][0][2]))
            _drop_oldest(h["old"], n)
            rest -= n
        n = min(h["shares"], rest)
        if n > 1e-4:
            parts.append((h["since"], n, h["price"]))
            rest -= n
            h["shares"] -= n
            if h["shares"] <= 1e-4:
                h.update(since="", shares=0.0, price=0.0)
        if rest > 1e-4:
            parts.append(("", rest, None))
        for bought, n, cost in parts:
            closed.append({"name": t.get("name"), "isin": t.get("isin") or "", "broker": t.get("broker") or "?", "buy_date": bought, "sell_date": day,
                           "shares": round(n, 4), "cost_basis": None if cost is None else r2(n * cost), "proceeds": r2(n * price),
                           "realized_profit": None if cost is None else r2(n * price - n * cost), "taxes": 0.0 if pure else r2(withheld_tax(t) * n / shares)})
    closed.sort(key=lambda c: parse_date(c["sell_date"]), reverse=True)
    return [_rated(c, "realized_profit") for c in closed], {k: (h["old"], h["since"], h["shares"], h["price"]) for k, h in held.items()}


def average_lots(holdings, position):
    """The holding of a position as tax.sale() wants it, or None where purchases are missing."""
    old, since, shares, price = holdings.get((position.get("broker"), position.get("isin")), ([], "", 0.0, 0.0))
    held = float(position.get("shares") or 0.0)
    known = sum(lot[1] for lot in old) + shares
    if known <= 0 or known < held - 1e-4:
        return None
    _drop_oldest(old, known - held)     # sold, but the sale was never booked
    rest = held - sum(lot[1] for lot in old)
    return [*(tuple(lot) for lot in old), *([(since, rest, price)] if shares > 0 and rest > 0 else [])] or None


def calculate_closed_trades(broker=None, table=None, txs=None):
    import converted
    txs = converted.bookings(get_transactions(broker=broker, limit=None), table) if txs is None else txs
    
    # Sort chronologically (oldest first)
    txs_sorted = sorted(txs, key=chronological)
    
    # Group by instrument
    by_instrument = {}
    for t in txs_sorted:
        key = (t.get("broker"), t.get("isin") or t.get("name"))   # FIFO applies per depot
        if key not in by_instrument:
            by_instrument[key] = []
        by_instrument[key].append(t)
        
    closed_trades = []
    total_realized_profit = 0.0
    
    for key, inst_txs in by_instrument.items():
        buy_lots = []
        for t in inst_txs:
            tx_type = str(t.get("type", "")).upper()
            shares = float(t.get("shares") or 0.0)
            price = effective_price(t)
            withheld = withheld_tax(t)
            date_str = t.get("date", "")
            name = t.get("name", key[1])
            isin = t.get("isin", "")
            t_broker = t.get("broker") or "?"
            
            if "BUY" in tx_type or "KAUF" in tx_type:
                buy_lots.append({
                    "date": date_str,
                    "date_dt": parse_date(date_str),
                    "shares": shares,
                    "price": price,
                    "name": name,
                    "isin": isin,
                    "broker": t_broker
                })
            elif "SELL" in tx_type or "VERKAUF" in tx_type:
                rem_sell = shares
                while rem_sell > 0 and buy_lots:
                    oldest_buy = buy_lots[0]
                    matched_qty = min(oldest_buy["shares"], rem_sell)
                    
                    buy_cost = matched_qty * oldest_buy["price"]
                    sell_revenue = matched_qty * price
                    pnl = sell_revenue - buy_cost
                    pnl_pct = round((pnl / buy_cost * 100), 2) if buy_cost > 0 else 0.0
                    
                    holding_days = max(0, (parse_date(date_str) - oldest_buy["date_dt"]).days)
                    
                    closed_trades.append({
                        "name": name,
                        "isin": isin,
                        "broker": t_broker,
                        "buy_date": oldest_buy["date"],
                        "sell_date": date_str,
                        "shares": round(matched_qty, 4),
                        "buy_price": round(oldest_buy["price"], 2),
                        "sell_price": round(price, 2),
                        "cost_basis": round(buy_cost, 2),
                        "proceeds": round(sell_revenue, 2),
                        "realized_profit": round(pnl, 2),
                        "realized_profit_percent": pnl_pct,
                        "taxes": round(withheld * matched_qty / shares, 2),
                        "holding_days": holding_days
                    })
                    
                    total_realized_profit += pnl
                    oldest_buy["shares"] -= matched_qty
                    rem_sell -= matched_qty
                    
                    if oldest_buy["shares"] <= 0.0001:
                        buy_lots.pop(0)
                        
                # If sold shares exceeded logged buys (bought before sync start)
                if rem_sell > 0:
                    closed_trades.append({
                        "name": name,
                        "isin": isin,
                        "broker": t_broker,
                        "buy_date": "Vor Sync-Beginn",
                        "sell_date": date_str,
                        "shares": round(rem_sell, 4),
                        "buy_price": None,
                        "sell_price": round(price, 2),
                        "cost_basis": None,
                        "proceeds": round(rem_sell * price, 2),
                        "realized_profit": None,
                        "realized_profit_percent": None,
                        "holding_days": None
                    })
                    
    # Sort closed trades by sell_date descending
    closed_trades.sort(key=lambda t: parse_date(t.get("sell_date", "")), reverse=True)
    
    winning = [t for t in closed_trades if t.get("realized_profit") is not None and t["realized_profit"] > 0]
    losing = [t for t in closed_trades if t.get("realized_profit") is not None and t["realized_profit"] < 0]
    evaluated = len(winning) + len(losing)
    win_rate = round((len(winning) / evaluated * 100), 1) if evaluated > 0 else 0.0
    
    return {
        "summary": {
            "total_realized_profit": round(total_realized_profit, 2),
            "closed_trades_count": len(closed_trades),
            "winning_trades_count": len(winning),
            "losing_trades_count": len(losing),
            "win_rate": win_rate
        },
        "closed_trades": [_rated(c, "realized_profit") for c in closed_trades]
    }
