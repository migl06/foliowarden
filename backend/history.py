"""Portfolio history (value over time) and trading statistics, derived from transactions."""
import time
import logging
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta

import yfinance as yf

import json
import converted
import demo
import market_store
from database import get_positions, get_transactions, get_setting, set_setting
from trade_history import calculate_closed_trades, chronological, effective_price, parse_date
from market_data import resolve_symbol_from_isin, get_eur_exchange_rate, _MINOR_CCY

logger = logging.getLogger(__name__)

_SYMBOL_CACHE = {}      # isin -> symbol
_HISTORY_CACHE = {"key": None, "time": 0, "data": None}
HISTORY_TTL = 600
FX_TTL = 3600
SYMBOL_TTL = 30 * 86400
_BOOKED = ("id", "isin", "type", "shares", "price", "total_amount", "date")
_BROKER_CACHE = {}       # broker -> same form as _HISTORY_CACHE


def _look_up_symbol(isin):
    from analytics import KNOWN_STOCK_DATA
    # Yahoo's search does not know every ISIN (some share classes); the app's own table lists the German symbol last
    return resolve_symbol_from_isin(isin) or (KNOWN_STOCK_DATA.get(isin, {}).get("symbols") or [None])[-1]


def _found_symbol(isin):
    sym = _look_up_symbol(isin)
    return sym, bool(sym)


def _symbol_for(isin, positions_by_isin):
    pos = positions_by_isin.get(isin)
    if pos and pos.get("symbol") and len(pos["symbol"]) != 12:   # ETFs are stored with their ISIN as symbol
        return pos["symbol"]
    if isin not in _SYMBOL_CACHE:
        if market_store.showing() and not demo.is_demo(isin):
            return market_store.get("symbol", isin, SYMBOL_TTL, lambda: _found_symbol(isin))
        sym = _look_up_symbol(isin)
        if not sym:   # not remembered: without internet nothing is found
            return None
        _SYMBOL_CACHE[isin] = sym
    return _SYMBOL_CACHE[isin]


def _finite_price(c):
    """Yahoo sometimes delivers NaN / 0 bars (esp. the newest row of EU listings). NaN is not JSON compliant and would
    turn the whole depot history into HTTP 500, so such bars count as missing."""
    return c == c and c not in (float("inf"), float("-inf")) and c > 0


def _previous_weekday(today):
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _fill_recent_closes(sym, closes):
    """Yahoo's daily rows for EU listings sometimes lag a day or more. A missing day would be carried forward from
    the older close, so the curve lags the real depot and the live point then jumps by the whole missing move.
    Missing recent days are therefore taken from the last 15-minute bar of that day (same source as the intraday view)."""
    if _previous_weekday(datetime.now().date()).strftime("%Y-%m-%d") in closes:
        return
    last_bar = {}
    for ts, px in _intraday_bars(sym, "5d", "15m"):   # sorted by time, so the last bar of a day wins
        last_bar[ts.strftime("%Y-%m-%d")] = px
    for day, px in last_bar.items():
        closes.setdefault(day, px)


_FX_HISTORY = {}   # currency -> (time, {date: EUR per unit})


def _fx_history(currency):
    """EUR per unit of `currency` for every past day, so old values are converted at the rate of their own day."""
    if market_store.showing():
        return market_store.get("fx-history", currency, FX_TTL, lambda: _found_rates(currency)) or {}
    hit = _FX_HISTORY.get(currency)
    if hit and time.time() - hit[0] < FX_TTL:
        return hit[1]
    rates = {}
    try:
        h = yf.Ticker(f"EUR{currency}=X").history(period="10y", interval="1d", auto_adjust=False)
        rates = {d.strftime("%Y-%m-%d"): 1.0 / float(c) for d, c in zip(h.index, h["Close"]) if _finite_price(float(c))}
        if rates:
            _FX_HISTORY[currency] = (time.time(), rates)
    except Exception as e:
        logger.warning(f"FX history failed for {currency}: {e}")
    return rates


def _found_rates(currency):
    rates = _fx_history(currency)
    return rates, bool(rates)


def _to_eur(currency):
    """Converter (day "YYYY-MM-DD", price) -> EUR. A day without a rate takes the last one before it."""
    cur, divisor = _MINOR_CCY.get(currency, (currency.upper(), 1.0))
    if cur == "EUR":
        return lambda day, price: price / divisor
    rates = _fx_history(cur)
    days = sorted(rates)

    def convert(day, price):
        i = bisect_right(days, day)
        rate = rates[days[i - 1]] if i else get_eur_exchange_rate(cur)
        return price / divisor * rate

    return convert


def _load_closes(sym, start):
    """(closes in EUR by day, splits, currency) of one symbol, or None."""
    if demo.is_demo(sym):
        found = {d: c for d, c in demo.closes(sym).items() if d >= start.strftime("%Y-%m-%d")}
        return (found, [], "EUR") if found else None
    try:
        t = yf.Ticker(sym)
        hist = t.history(start=start.strftime("%Y-%m-%d"), auto_adjust=False)
        if hist.empty:
            return None
        currency = getattr(t.fast_info, "currency", "EUR") or "EUR"
        eur = _to_eur(currency)
        closes = {d.strftime("%Y-%m-%d"): eur(d.strftime("%Y-%m-%d"), float(c)) for d, c in zip(hist.index, hist["Close"]) if _finite_price(float(c))}
        _fill_recent_closes(sym, closes)
        splits = [(d.strftime("%Y-%m-%d"), float(v)) for d, v in hist["Stock Splits"].items() if float(v) > 0] if "Stock Splits" in hist else []
        return closes, splits, currency
    except Exception as e:
        logger.warning(f"History fetch failed for {sym}: {e}")
        return None


def _found_closes(sym, start):
    """A series for market_store. Closes and splits belong together, so a new series replaces the old one as a whole."""
    old = market_store.peek("closes", sym)
    if old and old["start"] < start.strftime("%Y-%m-%d"):
        start = datetime.strptime(old["start"], "%Y-%m-%d")
    found = _load_closes(sym, start)
    if not found or not found[0]:
        return None, False
    closes, splits, currency = found
    major = _MINOR_CCY.get(currency, (currency.upper(), 1.0))[0]
    good = major == "EUR" or bool(_fx_history(major))      # without rates all days were converted at today's
    if good and old and old["closes"] and len(closes) < 0.9 * len(old["closes"]):      # an answer with holes; an outdated series still goes
        good = (datetime.strptime(max(closes), "%Y-%m-%d") - datetime.strptime(max(old["closes"]), "%Y-%m-%d")).days > 7
    return {"start": start.strftime("%Y-%m-%d"), "closes": closes, "splits": splits}, good


def _stored_closes(sym, start):
    first = start.strftime("%Y-%m-%d")
    v = market_store.get("closes", sym, HISTORY_TTL, lambda: _found_closes(sym, start), lambda v: v["start"] <= first)
    return (v["closes"], [tuple(s) for s in v["splits"]]) if v else None


def _fetch_closes(symbols, start):
    """Returns ({symbol: {date(YYYY-MM-DD): close_in_EUR}}, {symbol: [(split date, new shares per old one)]})."""
    symbols = list(symbols)
    stored = market_store.showing()
    found = market_store.spread(lambda s: _stored_closes(s, start) if stored and not demo.is_demo(s) else _load_closes(s, start), symbols)
    found = {sym: r for sym, r in zip(symbols, found) if r}
    return {sym: r[0] for sym, r in found.items()}, {sym: r[1] for sym, r in found.items() if r[1]}


def _comparable(t, splits):
    """The booking in today's shares: Yahoo adjusts all past prices for later splits, so older share counts have to follow
    (1 share before a 4:1 split counts as 4). The money paid stays the same."""
    t = dict(t)
    if str(t.get("source_file") or "").endswith("Direkt-Depot") and float(t.get("price") or 0) > 0 and float(t.get("total_amount") or 0) > 0:  # i18n-ok: how it is stored
        t["shares"] = float(t["total_amount"]) / float(t["price"])   # older syncs updated the amount, but not the count
    day = parse_date(t["date"]).strftime("%Y-%m-%d")
    for ex_date, ratio in splits or []:
        if ex_date > day:
            t["shares"], t["price"] = float(t["shares"] or 0) * ratio, float(t["price"] or 0) / ratio
    return t


def known_splits(position):
    """The splits of a held share as far as they are stored; nothing is fetched. A display asks again if they are not there yet."""
    symbol = position.get("symbol") or ""
    if len(symbol) == 12:      # ETFs are stored with their ISIN as symbol
        symbol = _SYMBOL_CACHE.get(position.get("isin")) or market_store.peek("symbol", position.get("isin")) or ""
    if demo.is_demo(symbol):
        return []
    stored = market_store.peek("closes", symbol)
    if stored is None and market_store.showing():
        market_store.current().refreshing = True
    return [tuple(s) for s in (stored or {}).get("splits", [])]


def _book(lots, t):
    """Adds a purchase to the open lots [[shares, price], …] of its share or takes a sale from the oldest ones."""
    if t["type"] == "BUY":
        lots.append([float(t["shares"] or 0), effective_price(t)])
    elif t["type"] == "SELL":
        rem = float(t["shares"] or 0)
        while rem > 1e-9 and lots:
            q = min(lots[0][0], rem)
            lots[0][0] -= q
            rem -= q
            if lots[0][0] <= 1e-9:
                lots.pop(0)


def _cash(t):
    """What a booking puts into the depot, negative for what it takes out."""
    return (float(t.get("total_amount") or 0) or float(t["shares"] or 0) * float(t["price"] or 0)) * (1 if t["type"] == "BUY" else -1)


def _by_day(txs):
    out = defaultdict(list)
    for t in txs:
        out[parse_date(t["date"]).strftime("%Y-%m-%d")].append(t)
    return out


def _realized_by_day(broker, table=None):
    out = defaultdict(float)
    for c in calculate_closed_trades(broker, table)["closed_trades"]:
        if c.get("realized_profit") is not None:
            out[parse_date(c["sell_date"]).strftime("%Y-%m-%d")] += c["realized_profit"]
    return out


def _performance(points, single):
    """Profit = value - net cash invested; TWR chains daily returns, so deposits do not count. `single`: the course of one broker."""
    net_cash = 0.0
    twr = 1.0
    prev_value = 0.0
    tail = None
    for i, pt in enumerate(points):
        net_cash += pt["cf"]
        if i == len(points) - 1:  # what the live last point is chained onto (re-applied on every call)
            tail = {"twr": twr, "prev_value": prev_value, "cf": pt["cf"], "net": net_cash}
        if prev_value > 1e-6:
            twr *= (pt["value"] - pt["cf"]) / prev_value
        elif single and pt["cf"] > 1e-6:   # per broker the first day counts too, or euros and percent can disagree
            twr *= pt["value"] / pt["cf"]
        pt["profit"] = round(pt["value"] - net_cash, 2)
        pt["twr"] = round((twr - 1) * 100, 3)
        pt["net_invested"] = round(net_cash, 2)
        prev_value = pt["value"]
        pt["value"] = round(pt["value"], 2)
        del pt["cf"]
    return tail


def _in_currency(course, table, broker=None):
    """The course in the chosen currency (converted.py): each day's value at the rate of the day, deposits, purchases and sales at
    the rate of their booking. The course in euro is what is fetched and kept; `days` keeps its prices in euro."""
    points = course["data"]["points"]
    if table is None or not points:
        return course
    txs = _by_day(converted.bookings(course["txs"], table))
    realized = _realized_by_day(broker, table)
    lots, done, out, days = defaultdict(list), 0.0, [], {}
    for p in points:      # every day with a booking has a point
        booked = txs.get(p["date"], [])
        for t in booked:
            _book(lots[t["isin"]], t)
        done += realized.get(p["date"], 0.0)
        cost = round(sum(shares * price for ls in lots.values() for shares, price in ls), 2)
        last = p is points[-1]      # the value of now
        cash = sum(map(_cash, booked))
        out.append({"date": p["date"], "value": p["value"] * (table.latest() if last else table.on(p["date"]))[0], "cost": cost,
                    "realized": round(done, 2), "cf": cash})
        days[p["date"]] = {"cost": cost, "realized": round(done, 2), "cf": cash}
    _performance(out, broker is not None)
    changed, dates = {}, [p["date"] for p in out]
    for key, kept in course["days"].items():
        i = bisect_right(dates, key)      # a weekend has no point: nothing was booked
        last = days[dates[i - 1]] if i else {"cost": 0.0, "realized": 0.0}
        changed[key] = {**kept, **last, **({} if key in days else {"cf": 0.0})}
    return {**course, "data": {"points": out}, "days": changed}


def _baseline_transactions(txs, positions):
    """
    Brokers that deliver holdings but no transactions would appear out of nowhere on the
    last day and fake a profit. Instead their tracking starts on the day they were first seen: a synthetic
    BUY at the market value of that day, so only growth from then on counts.
    Holdings from brokers with real transactions or holdings that match recorded
    transactions must never receive synthetic transactions.
    """
    booked = {t.get("broker") for t in txs}
    lots = {t.get("broker") for t in txs if t.get("order_no") == f"{t.get('broker')}-{t.get('isin')}"}   # start lots (plugin_run.save)
    only_holdings = {p.get("broker") for p in positions if p.get("broker") in lots or p.get("broker") not in booked}
    own = [t for t in txs if t.get("broker") in only_holdings]   # the same stock bought at another broker says nothing about these shares
    held = {p["isin"] for p in positions if p.get("broker") in only_holdings}
    tx_isins = {t["isin"] for t in own if t.get("isin")}
    tx_names = {(t.get("name") or "").upper().strip() for t in own if t.get("name")}
    try:
        base = json.loads(get_setting("hist_baseline", "") or "{}")
    except ValueError:
        base = {}
    today = datetime.now().strftime("%d.%m.%Y")
    changed = False

    # Clean up stale/invalid baseline entries that now exist in real transactions or are invalid
    for k in list(base.keys()):
        if k in tx_isins or ("_" in k and k not in held) or any(k in name for name in tx_names):
            del base[k]
            changed = True

    synthetic = []
    for p in positions:
        # Only brokers that lack a transaction feed use synthetic baselines
        if p.get("broker") not in only_holdings:
            continue
        if p["isin"] in tx_isins:
            continue
        if p.get("name") and p["name"].upper().strip() in tx_names:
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


def get_portfolio_history(broker=None, table=None):
    return _in_currency(_course(broker), table, broker)["data"]


def _course(broker=None):
    """The history with what it was made of: data, days, symbols, tail, close_days (see the end)."""
    txs = sorted(get_transactions(limit=None), key=chronological)
    positions = get_positions()
    if not txs:
        return {"data": {"points": []}}
    txs = sorted(txs + _baseline_transactions(txs, positions), key=chronological)
    cache = _HISTORY_CACHE
    first = parse_date(txs[0]["date"])
    if broker is not None:   # filtered only now: the baselines must see every broker
        txs = [t for t in txs if t.get("broker") == broker]
        positions = [p for p in positions if p.get("broker") == broker]
        cache = _BROKER_CACHE.setdefault(broker, {"key": None, "time": 0, "data": None})
        if not txs:
            return {"data": {"points": []}}

    today = datetime.now().date()
    cache_key = (today, tuple(tuple(t.get(k) for k in _BOOKED) for t in txs), tuple((p["isin"], p["shares"]) for p in positions))
    now = time.time()
    if cache["key"] == cache_key and now - cache["time"] < HISTORY_TTL:
        kept = dict(cache)
        _apply_live(kept["data"]["points"], kept.get("tail"), positions)
        return kept

    by_isin_pos = {p["isin"]: p for p in positions}
    isins = sorted({t["isin"] for t in txs})
    start = parse_date(txs[0]["date"])
    symbols = dict(zip(isins, market_store.spread(lambda isin: _symbol_for(isin, by_isin_pos), isins)))
    # a display asks for every broker's share from the depot's first day on, so that all of them share one stored series
    closes, splits = _fetch_closes({s for s in symbols.values() if s}, (first if market_store.showing() else start) - timedelta(days=7))
    txs = [_comparable(t, splits.get(symbols.get(t["isin"]))) for t in txs]

    # last known transaction price as fallback price source
    tx_price = defaultdict(dict)
    for t in txs:
        tx_price[t["isin"]][parse_date(t["date"]).strftime("%Y-%m-%d")] = effective_price(t)

    realized_by_day = _realized_by_day(broker)
    tx_by_day = _by_day(txs)

    day = start.date()
    lots = defaultdict(list)       # isin -> [[shares, unit_cost]]
    last_price = {}                # isin -> last known price
    realized_cum = 0.0
    points = []
    days = {}                      # date -> holdings + cash flow, for the intraday view
    while day <= today:
        key = day.strftime("%Y-%m-%d")
        for t in tx_by_day.get(key, []):
            _book(lots[t["isin"]], t)
        realized_cum += realized_by_day.get(key, 0.0)
        cf_day = sum(map(_cash, tx_by_day.get(key, [])))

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

        days[key] = {"holdings": {i: sum(l[0] for l in ls) for i, ls in lots.items() if sum(l[0] for l in ls) > 1e-9},
                     "prices": dict(last_price), "cf": cf_day, "cost": round(cost, 2), "realized": round(realized_cum, 2)}
        if day.weekday() < 5 or key in tx_by_day:
            points.append({"date": key, "value": value, "cost": round(cost, 2), "realized": round(realized_cum, 2), "cf": cf_day})
        day += timedelta(days=1)

    tail = _performance(points, broker is not None)
    data = {"points": points}
    _apply_live(points, tail, positions)
    made = {"key": cache_key, "time": now, "data": data, "days": days, "symbols": symbols, "tail": tail, "txs": txs,
            "close_days": {i: set(closes.get(s, {})) for i, s in symbols.items()},
            "splits": {s: {d for d, _ in found} for s, found in splits.items()}}
    view = market_store.current()
    if view is None:
        cache.update(made)
    elif not view.old:      # also the others, like the banner, may use it, but never what rests on old values
        cache.update(made, time=min(now, view.until - HISTORY_TTL))
    return made


def get_broker_histories(table=None):
    """The same course once per broker, each from its own first booking on."""
    names = sorted({row["broker"] for row in get_transactions(limit=None) + get_positions() if row.get("broker")})
    found = [{"broker": name, "points": get_portfolio_history(name, table)["points"]} for name in names]
    return {"brokers": [b for b in found if b["points"]]}


def get_stock_history():
    """What each held share was worth on every day of the course."""
    course = _course()
    points, days = course["data"]["points"], course.get("days") or {}
    names = {row["isin"]: row["name"] for row in get_transactions(limit=None) + get_positions()}   # a position's name wins
    return [{"date": p["date"], "name": names.get(isin, isin), "shares": shares, "price": price, "value": round(shares * price, 2)}
            for p in points if p["date"] in days
            for isin, shares in days[p["date"]]["holdings"].items()
            for price in [days[p["date"]]["prices"].get(isin)] if price is not None]


def priced_share(day):
    """Share of the depot's value on `day` (cached history) that rests on a close of the week up to then."""
    held = (_HISTORY_CACHE.get("days") or {}).get(day)
    if not held:
        return 0.0
    week = {f"{datetime.strptime(day, '%Y-%m-%d') - timedelta(days=n):%Y-%m-%d}" for n in range(7)}
    values = {i: sh * held["prices"].get(i, 0) for i, sh in held["holdings"].items()}
    total = sum(values.values())
    priced = sum(v for i, v in values.items() if week & _HISTORY_CACHE["close_days"].get(i, set()))
    return priced / total if total else 1.0   # nothing held: nothing to be missing


def _apply_live(points, tail, positions):
    """Last point = live depot value. Runs on every call, so the cached history follows the quotes."""
    if not points or not tail or not positions:
        return
    live = sum(float(p["shares"]) * float(p["current_price"] or p["buy_price"]) for p in positions)
    twr = tail["twr"] * ((live - tail["cf"]) / tail["prev_value"] if tail["prev_value"] > 1e-6 else 1)
    points[-1].update(value=round(live, 2), profit=round(live - tail["net"], 2), twr=round((twr - 1) * 100, 3))


# ---------------------------------------------------------------- intraday depot history

INTRADAY = {"1D": ("1d", "5m"), "1W": ("5d", "15m"), "1M": ("1mo", "60m")}
_BARS_CACHE = {}   # (symbol, period, interval) -> (time, [(datetime, close_eur)])


_BAR_SPLITS = {}    # symbol -> ex dates of the splits named by its intraday bars
_SPLIT_ASKED = {}   # (symbol, ex date) -> when the daily prices were last renewed for it
SPLIT_AGAIN = 3600  # Yahoo's daily rows may list a split late


def _intraday_bars(sym, period, interval):
    k = (sym, period, interval)
    hit = _BARS_CACHE.get(k)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    bars = []
    if demo.is_demo(sym):      # invented companies have daily prices only: one bar a day stands in
        days = {"1d": 2, "5d": 5, "1mo": 22}.get(period, 5)
        return [(datetime.strptime(d, "%Y-%m-%d").replace(hour=17, minute=30), c) for d, c in list(demo.closes(sym).items())[-days:]]
    try:
        t = yf.Ticker(sym)
        h = t.history(period=period, interval=interval, auto_adjust=False)
        if not h.empty:
            if "Stock Splits" in h:
                _BAR_SPLITS.setdefault(sym, set()).update(d.strftime("%Y-%m-%d") for d, v in h["Stock Splits"].items() if float(v) > 0)
            eur = _to_eur(getattr(t.fast_info, "currency", "EUR") or "EUR")
            bars = [(d.to_pydatetime().astimezone().replace(tzinfo=None), eur(d.strftime("%Y-%m-%d"), float(c))) for d, c in zip(h.index, h["Close"])
                    if _finite_price(float(c))]
    except Exception as e:
        logger.warning(f"Intraday fetch failed for {sym}: {e}")
    view = market_store.current()
    if not (view and view.old):      # the banner reads this too: nothing converted at old rates
        _BARS_CACHE[k] = (time.time(), bars)
    return bars


def _renew_for_splits(symbols, known, since):
    """The bars are in the shares after a split at once. Renews the daily closes of a symbol whose bars name a split that the
    course (`known`: symbol -> ex dates) does not have, after its first day `since`; True if the course has to be made again. Costs nothing without a split."""
    again = False
    for sym in symbols:
        new = {d for d in _BAR_SPLITS.get(sym, set()) - known.get(sym, set()) if d > since}
        now = time.time()
        if all(now - _SPLIT_ASKED.get((sym, d), 0) < SPLIT_AGAIN for d in new):      # also: nothing new
            continue
        _SPLIT_ASKED.update({(sym, d): now for d in new})
        again = True
        for k in [k for k in list(_BARS_CACHE) if k[0] == sym]:      # also bars asked for just before
            _BARS_CACHE.pop(k, None)

        def listed(v):
            return new <= {d for d, _ in v["splits"]}

        stored = market_store.peek("closes", sym)
        if stored and not listed(stored):
            start = datetime.strptime(stored["start"], "%Y-%m-%d")
            if not market_store.renew_now("closes", sym, lambda: _found_closes(sym, start), listed):      # no answer: soon again
                _SPLIT_ASKED.update({(sym, d): now - SPLIT_AGAIN + market_store.RETRY for d in new})
    if again:
        for cache in (_HISTORY_CACHE, *_BROKER_CACHE.values()):
            cache["key"] = None
    return again


def get_portfolio_intraday(rng, table=None):
    """Depot value in 5-min (1D), 15-min (1W) or hourly (1M) steps with the holdings of each day,
    same fields as get_portfolio_history() so the chart can show gain / TWR without deposits."""
    course = _in_currency(_course(), table)
    pts, days, symbols = course["data"]["points"], course.get("days") or {}, course.get("symbols") or {}
    if not pts or rng not in INTRADAY:
        return {"points": []}
    period, interval = INTRADAY[rng]
    isins = sorted({i for d in days.values() for i in d["holdings"]})
    bars = dict(zip(isins, market_store.spread(lambda i: _intraday_bars(symbols.get(i), period, interval) if symbols.get(i) else [], isins)))
    if _renew_for_splits({symbols[i] for i in isins if symbols.get(i)}, course.get("splits") or {}, min(days, default="")):
        course = _in_currency(_course(), table)
        pts, days = course["data"]["points"], course.get("days") or {}
    stamps = sorted({ts for b in bars.values() for ts, _ in b})
    if not stamps:
        return {"points": []}
    if rng == "1D":  # only the latest trading day (US bars of yesterday would otherwise lead the chart)
        last_day = stamps[-1].date()
        stamps = [t for t in stamps if t.date() == last_day]
    by_day = {p["date"]: p for p in pts}
    day_keys = sorted(days)
    first_day = stamps[0].strftime("%Y-%m-%d")
    prev = [p for p in pts if p["date"] < first_day]
    twr = 1 + (prev[-1]["twr"] / 100 if prev else 0.0)
    prev_value = prev[-1]["value"] if prev else 0.0
    idx = {i: 0 for i in isins}
    last_px = {}
    out, cur_day = [], None
    for ts in stamps:
        key = ts.strftime("%Y-%m-%d")
        dk = key if key in days else max((d for d in day_keys if d <= key), default=None)
        if dk is None:
            continue
        d = days[dk]
        for i in isins:  # forward-fill each instrument's last bar up to ts
            b = bars[i]
            while idx[i] < len(b) and b[idx[i]][0] <= ts:
                last_px[i] = b[idx[i]][1]
                idx[i] += 1
        value = sum(sh * (last_px.get(i) or d["prices"].get(i) or 0) for i, sh in d["holdings"].items())
        if table:
            value = table.convert(value, key)
        cf = d["cf"] if key != cur_day and key in days else 0.0
        cur_day = key
        if prev_value > 1e-6:
            twr *= (value - cf) / prev_value
        prev_value = value
        dp = by_day.get(key) or by_day.get(dk) or {}
        net = dp.get("net_invested", 0.0)
        out.append({"date": ts.strftime("%Y-%m-%dT%H:%M"), "value": round(value, 2), "cost": d["cost"], "realized": d["realized"],
                    "net_invested": net, "profit": round(value - net, 2), "twr": round((twr - 1) * 100, 3)})
    # live point: the positions' current quotes
    positions = get_positions()
    if out and positions:
        live = sum(float(p["shares"]) * float(p["current_price"] or p["buy_price"]) for p in positions)
        if table:
            live = table.now(live)
        now_s = datetime.now().strftime("%Y-%m-%dT%H:%M")
        if now_s > out[-1]["date"] and now_s[:10] == out[-1]["date"][:10]:
            twr *= live / prev_value if prev_value > 1e-6 else 1
            net = out[-1]["net_invested"]
            out.append({**out[-1], "date": now_s, "value": round(live, 2), "profit": round(live - net, 2), "twr": round((twr - 1) * 100, 3)})
    if rng == "1D" and prev and out:  # start at yesterday's close like a broker's day chart
        out.insert(0, {**prev[-1], "date": prev[-1]["date"] + "T22:00"})
    return {"points": out, "interval": interval}


def get_portfolio_stats(table=None):
    txs = converted.bookings(get_transactions(limit=None), table)
    closed_data = calculate_closed_trades(table=table)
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

    try:
        hist = get_portfolio_history(table=table)
        pts = hist.get("points") or []
        by_m = defaultdict(list)
        for p in pts:
            m_key = (p.get("date") or "")[:7]
            if len(m_key) == 7:
                by_m[m_key].append(p)
        prev_pt = None
        m_twr_gain = {}
        for m_key in sorted(by_m.keys()):
            m_pts = by_m[m_key]
            last_pt = m_pts[-1]
            base_twr = prev_pt["twr"] if prev_pt else 0.0
            base_profit = prev_pt["profit"] if prev_pt else 0.0
            base_val = prev_pt["value"] if prev_pt else m_pts[0]["value"]
            m_twr = ((1 + (last_pt.get("twr") or 0.0) / 100.0) / (1 + base_twr / 100.0) - 1.0) * 100.0
            m_gain = (last_pt.get("profit") or 0.0) - base_profit
            m_twr_gain[m_key] = {
                "twr": round(m_twr, 2),
                "gain": round(m_gain, 2),
                "start_value": round(base_val, 2),
                "end_value": round(last_pt.get("value") or 0.0, 2),
                "days": len(m_pts)
            }
            prev_pt = last_pt

        for item in months:
            m_k = item["month"]
            if m_k in m_twr_gain:
                item.update(m_twr_gain[m_k])
            else:
                item.setdefault("twr", 0.0)
                item.setdefault("gain", 0.0)
                item.setdefault("start_value", 0.0)
                item.setdefault("end_value", 0.0)
                item.setdefault("days", 0)

        existing_m = {item["month"] for item in months}
        for m_k, data in sorted(m_twr_gain.items()):
            if m_k not in existing_m:
                months.append({
                    "month": m_k,
                    "realized": 0.0,
                    "bought": 0.0,
                    "sold": 0.0,
                    "fees": 0.0,
                    "taxes": 0.0,
                    **data
                })
        months.sort(key=lambda x: x["month"])
    except Exception as e:
        logger.warning(f"Could not enrich monthly stats: {e}")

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


INTRADAY_BM = {
    "1D": ("2d", "5m"),
    "1W": ("7d", "15m"),
    "1M": ("1mo", "60m"),
}
_BENCHMARK_CACHE = {}  # cache_key -> {"time": ts, "points": [...]}
BENCHMARK_TTL = 1800  # 30 min default


def _in_euros(points, rates):
    """Divides each close by the currency's daily rate per euro (the last one at or before that day)."""
    days = [(d.strftime("%Y-%m-%d"), float(c)) for d, c in zip(rates.index, rates["Close"]) if float(c) > 0]
    if not days:
        raise ValueError("no exchange rate")
    out, i = [], 0
    for p in points:
        while i + 1 < len(days) and days[i + 1][0] <= p["date"][:10]:
            i += 1
        out.append({"date": p["date"], "close": round(p["close"] / days[i][1], 4)})
    return out


def get_benchmark_history(benchmark_id="sp500", range_mode=None, start_date=None):
    """
    Close points of the chart line of one comparison (see comparisons.py), in euros for prices in another currency
    (an index stays in its own unit). Supports range_mode in ('1D', '1W', '1M') for intraday resolution.
    An unknown id gets no points: another index must never show up under its name.
    """
    import comparisons
    b_id = benchmark_id or "sp500"
    if b_id not in comparisons.CATALOG:
        b_id = {"msci-world": "msci_world"}.get(b_id.lower(), b_id)
    label, source = comparisons.line_source(b_id)
    if not source:
        return {"id": b_id, "symbol": "", "label": label, "points": []}
    sym = source["symbol"]
    ccy = "" if sym.startswith("^") else source.get("ccy", "").upper()

    rng = (range_mode or "").upper()
    cache_key = f"{sym}_{ccy}_{rng}"
    ttl = 60 if rng in INTRADAY_BM else BENCHMARK_TTL

    now = time.time()
    cached = _BENCHMARK_CACHE.get(cache_key)
    if cached and (now - cached["time"]) < ttl:
        return {"id": b_id, "symbol": sym, "label": label, "points": cached["points"]}

    def finite(c):  # Yahoo sometimes delivers NaN / 0 bars (not JSON compliant, would break the whole response)
        return c == c and c not in (float("inf"), float("-inf")) and c > 0

    try:
        t = yf.Ticker(sym)
        points = []
        if rng in INTRADAY_BM:
            period, interval = INTRADAY_BM[rng]
            hist = t.history(period=period, interval=interval, auto_adjust=False)
            for d, c in zip(hist.index, hist["Close"]):
                if not finite(float(c)):
                    continue
                local_dt = d.to_pydatetime().astimezone().replace(tzinfo=None)
                points.append({
                    "date": local_dt.strftime("%Y-%m-%dT%H:%M"),
                    "close": round(float(c), 2),
                })
        else:
            start_str = "2015-01-01"
            if start_date:
                if hasattr(start_date, "strftime"):
                    start_str = start_date.strftime("%Y-%m-%d")
                elif isinstance(start_date, str):
                    start_str = start_date[:10]

            hist = t.history(start=start_str, auto_adjust=False)
            for d, c in zip(hist.index, hist["Close"]):
                if not finite(float(c)):
                    continue
                points.append({
                    "date": d.strftime("%Y-%m-%d"),
                    "close": round(float(c), 2),
                })

        if ccy and ccy != "EUR":
            points = _in_euros(points, yf.Ticker(f"EUR{ccy}=X").history(start=points[0]["date"][:10] if points else None,
                                                                       auto_adjust=False))
        if not points:
            raise ValueError("no data")
        _BENCHMARK_CACHE[cache_key] = {"time": now, "points": points}
        return {"id": b_id, "symbol": sym, "label": label, "points": points}
    except Exception as e:
        logger.warning(f"Benchmark fetch failed for {sym} ({rng}): {e}")
        # an empty or failed answer must not replace good data and must not be cached: serve the last good points
        # and retry on the next request
        return {"id": b_id, "symbol": sym, "label": label, "points": cached["points"] if cached else []}

