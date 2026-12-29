"""The history of a Sim-Depot (AI, control group, the agent's real money) as the banner needs it
(port: frontend/src/local/surpriseSim.js - keep both in sync).

It only reads the ledger: nothing is booked and nothing reaches the simulation's AI. Holdings are counted in today's
shares, because Yahoo adjusts all past prices for later splits. The phone has no quotes of its own for these depots."""
import time
from bisect import bisect_right
from datetime import date, datetime, timedelta

import history
import simulation
from trading_calendar import is_trading_day

TTL = 600
QUOTE_AGE = 300
_CACHE = {}   # (book, symbols, start) -> (time, closes, splits)


def basis(book):
    """What the history is made of, or None without a running simulation. The phone gets the same from the sync."""
    with simulation.use_book(book):
        conn = simulation._conn()
        try:
            rows = simulation._load(conn)
        finally:
            conn.close()
    runs = simulation._runs(rows)
    if not runs:
        return None
    rows = sorted(runs[max(runs)], key=lambda r: (r["eff_date"], r["seq"]))
    state = simulation._replay(runs[max(runs)])
    if state["ended_at"]:
        return None
    return {"capital": state["start_capital"], "start": state["start_date"],
            "entries": [{"date": r["eff_date"], "kind": r["kind"], "symbol": r["symbol"], "shares": r["shares"],
                         "price": r["price"], "amount": r["amount"]} for r in rows]}


def _factor(splits, day):
    f = 1.0
    for ex, ratio in splits or []:
        if ex > day:
            f *= ratio
    return f


def _holdings(entries, day, splits):
    """(cash, {symbol: (shares in today's units, booking price)}) at the end of `day`."""
    cash, held = 0.0, {}
    for e in entries:
        if e["date"] > day:
            break
        if e["kind"] in ("START", "BUY", "SELL", "DIV"):
            cash += e["amount"] or 0.0
        if e["kind"] == "BUY":
            f = _factor(splits.get(e["symbol"]), e["date"])
            before = held.get(e["symbol"], (0.0, 0.0))[0]
            held[e["symbol"]] = (before + e["shares"] * f, e["price"] / f)
        elif e["kind"] == "SELL":
            held.pop(e["symbol"], None)
    return cash, held


def _close(closes, days, day):
    """(date, close) of the last close up to `day`, else (None, None)."""
    n = bisect_right(days, day)
    return (days[n - 1], closes[days[n - 1]]) if n else (None, None)


def daily(b, closes, splits, today):
    """(points of the trading days before `today`, {day: share of the value that rests on a close of that week})."""
    keys = {s: sorted(c) for s, c in closes.items()}
    day, points, priced = date.fromisoformat(b["start"]), [], {}
    while day < today:
        if is_trading_day(day):
            key, week = day.isoformat(), (day - timedelta(days=6)).isoformat()
            cash, held = _holdings(b["entries"], key, splits)
            value, total, real = cash, 0.0, 0.0
            for sym, (shares, price) in held.items():
                on, close = _close(closes.get(sym, {}), keys.get(sym, []), key)
                worth = shares * (close if on else price)
                value += worth
                total += worth
                real += worth if on and on >= week else 0.0
            points.append({"date": key, "profit": round(value - b["capital"], 2)})
            priced[key] = real / total if total else 1.0
        day += timedelta(days=1)
    return points, priced


def intraday(b, bars, closes, splits, today):
    """Points along the price bars [(stamp "yyyy-mm-ddThh:mm", price)]. Today only bars of what is held today count:
    without one, nothing trades and nothing is happening."""
    keys = {s: sorted(c) for s, c in closes.items()}
    held_today = _holdings(b["entries"], today.isoformat(), splits)[1]
    stamps = sorted({ts for s, rows in bars.items() for ts, _ in rows
                     if b["start"] <= ts[:10] < today.isoformat() or (ts[:10] == today.isoformat() and s in held_today)})
    ordered = {s: sorted(rows) for s, rows in bars.items()}
    at, last, points, day = {s: 0 for s in ordered}, {}, [], None
    for ts in stamps:
        for s, rows in ordered.items():
            while at[s] < len(rows) and rows[at[s]][0] <= ts:
                last[s] = rows[at[s]][1]
                at[s] += 1
        if ts[:10] != day:
            day = ts[:10]
            cash, held = _holdings(b["entries"], day, splits)
        value = cash
        for s, (shares, price) in held.items():
            px = last.get(s) or _close(closes.get(s, {}), keys.get(s, []), day)[1] or price
            value += shares * px
        points.append({"date": ts, "profit": round(value - b["capital"], 2)})
    return points


def _symbols(b):
    return sorted({e["symbol"] for e in b["entries"] if e["kind"] == "BUY"})


def _prices(book, b):
    key = (book, tuple(_symbols(b)), b["start"])
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1], hit[2]
    closes, splits = history._fetch_closes(key[1], date.fromisoformat(b["start"]) - timedelta(days=7))
    _CACHE[key] = (time.time(), closes, splits)
    return closes, splits


class Source:
    """Points, priced share and intraday points of one Sim-Depot."""

    def __init__(self, book, b, today):
        self.book, self.basis, self.today = book, b, today
        self.closes, self.splits = _prices(book, b)
        self.daily, self.priced_days = daily(b, self.closes, self.splits, today)

    def points(self):
        return self.daily

    def priced(self, day):
        return self.priced_days.get(day, 0.0)

    def intraday(self, kept=lambda load: load()):
        """`kept` may answer with earlier prices instead of loading them. The quotes the depot on screen has fetched come on top."""
        bars = kept(lambda: {s: [(t.strftime("%Y-%m-%dT%H:%M"), px) for t, px in history._intraday_bars(s, "1mo", "60m")]
                             for s in _symbols(self.basis)})
        now, live = datetime.now(), {}
        for s, rows in bars.items():
            q = simulation._QUOTE_CACHE.get(s)
            # only what trades today, as in the real depot
            if rows and rows[-1][0][:10] == self.today.isoformat() == now.date().isoformat() and q and q.get("price") and time.time() - q.get("time", 0) < QUOTE_AGE:
                live[s] = [*rows, (max(now.strftime("%Y-%m-%dT%H:%M"), rows[-1][0]), q["price"])]
        return intraday(self.basis, {**bars, **live}, self.closes, self.splits, self.today)
