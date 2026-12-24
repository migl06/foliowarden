#!/usr/bin/env python3
"""An invented depot for trying the app out and for screenshots.

    python backend/demo.py --home <empty folder>
    DEPOTLIVE_HOME=<that folder> ./start.sh

Everything is made up and always the same: eight companies that do not exist, a year of prices and bookings. No internet is
needed. The symbols end in .DEMO; for them the app reads prices and company data from demo.json in the data folder instead of
asking anyone. A folder that already holds something is refused.
"""
import argparse
import json
import os
import random
import sys
import time
from datetime import date, timedelta

import paths

SUFFIX = ".DEMO"
ISIN_PREFIX = "XXDEMO"           # XX is no country: these numbers cannot belong to a real security
FIRST, LAST = date(2025, 12, 1), date(2026, 12, 22)
SEED = 7

# symbol, name, broker, sector, country, price at the start, drift over the year, daily swing, yearly dividend per share
STOCKS = [
    ("NORD", "Nordlicht Energie (Demo)", "musterbroker", "Energie", "Deutschland", 48.0, 0.26, 0.014, 1.60),
    ("KUPF", "Kupferfeld Maschinenbau (Demo)", "musterbroker", "Industrie", "Frankreich", 112.0, 0.19, 0.016, 2.80),
    ("BLAU", "Blauwal Software (Demo)", "musterbroker", "Technologie", "Niederlande", 205.0, 0.34, 0.021, 0.0),
    ("MORG", "Morgentau Lebensmittel (Demo)", "Beispielbank", "Basiskonsum", "Schweiz", 64.0, 0.07, 0.009, 1.90),
    ("SILB", "Silberbach Medizintechnik (Demo)", "Beispielbank", "Gesundheit", "Deutschland", 87.0, 0.15, 0.013, 1.10),
    ("TANN", "Tannenhof Logistik (Demo)", "musterbroker", "Industrie", "Deutschland", 33.0, -0.12, 0.017, 0.70),
    ("SONN", "Sonnendeck Reisen (Demo)", "musterbroker", "Konsum", "Frankreich", 26.0, -0.05, 0.022, 0.0),
    ("WELT", "Demo Welt Aktien ETF", "Beispielbank", "ETF / Sonstige", "Welt", 92.0, 0.11, 0.007, 0.0),
]
# day, symbol, BUY or SELL, amount in EUR (BUY) or share of the holding (SELL)
BOOKINGS = [
    ("2025-12-29", "WELT", "BUY", 3000), ("2026-01-05", "NORD", "BUY", 2400), ("2026-01-12", "MORG", "BUY", 1900),
    ("2026-01-19", "TANN", "BUY", 1500), ("2026-02-02", "BLAU", "BUY", 2500), ("2026-02-16", "KUPF", "BUY", 2300),
    ("2026-03-09", "SONN", "BUY", 1200), ("2026-03-23", "SILB", "BUY", 2100), ("2026-04-20", "TANN", "SELL", 1.0),
    ("2026-05-11", "BLAU", "SELL", 0.5), ("2026-06-08", "NORD", "BUY", 1100), ("2026-07-06", "SONN", "SELL", 1.0),
    ("2026-08-17", "KUPF", "SELL", 0.5), ("2026-09-07", "TANN", "BUY", 1300), ("2026-10-12", "BLAU", "BUY", 1600),
    ("2026-11-16", "MORG", "BUY", 800),
    *[(f"2026-{m:02d}-02", "WELT", "BUY", 250) for m in range(2, 13)],       # savings plan
]
WATCH = ["SONN", "BLAU", "SILB"]
_EARNINGS = {"NORD": "2027-02-11", "KUPF": "2027-02-25", "BLAU": "2027-01-28", "MORG": "2027-02-18", "SILB": "2027-02-04",
             "TANN": "2027-03-04", "SONN": "2027-03-11"}
_CACHE = {"key": None, "data": {}}


# ---------------------------------------------------------------- what the app asks instead of the internet

def is_demo(symbol_or_isin):
    s = str(symbol_or_isin or "").upper()
    return s.endswith(SUFFIX) or s.startswith(ISIN_PREFIX)


def _stock(symbol_or_isin):
    path = paths.demo_path()
    try:
        key = (path, os.stat(path).st_mtime_ns)
        if _CACHE["key"] != key:
            with open(path, encoding="utf-8") as f:
                _CACHE.update(data=json.load(f), key=key)
    except (OSError, ValueError):
        return None
    s = str(symbol_or_isin or "").upper()
    return next((x for x in _CACHE["data"].get("stocks", []) if s in (x["symbol"], x["isin"])), None)


def symbol(symbol_or_isin):
    s = _stock(symbol_or_isin)
    return s["symbol"] if s else None


def closes(symbol_or_isin):
    """{day: price in EUR}"""
    s = _stock(symbol_or_isin)
    return s["closes"] if s else {}


def quote(symbol_or_isin):
    """The last invented price in the shape of market_data.fetch_live_quote."""
    s = _stock(symbol_or_isin)
    if not s:
        return None
    before, last = list(s["closes"].values())[-2:]
    return {"symbol": s["symbol"], "name": s["name"], "price": last, "currency": "EUR", "raw_price": last, "raw_currency": "EUR",
            "day_change_amount": round(last - before, 2), "day_change_percent": round((last / before - 1) * 100, 2), "time": time.time()}


def chart(symbol_or_isin):
    """The daily prices in the shape of Yahoo's chart answer, for the engine that runs in the browser."""
    s = _stock(symbol_or_isin)
    if not s:
        return None
    ts = [int(time.mktime(date.fromisoformat(d).timetuple())) + 17 * 3600 for d in s["closes"]]
    values = list(s["closes"].values())
    meta = {"symbol": s["symbol"], "currency": "EUR", "longName": s["name"], "regularMarketPrice": values[-1],
            "chartPreviousClose": values[-2], "regularMarketTime": ts[-1], "gmtoffset": 0, "instrumentType": "EQUITY"}
    return {"chart": {"result": [{"meta": meta, "timestamp": ts,
                                  "indicators": {"quote": [{k: values for k in ("open", "high", "low", "close")}]}}], "error": None}}


def metadata(symbol_or_isin):
    """Company data in the shape of analytics.fetch_live_stock_metadata."""
    s = _stock(symbol_or_isin)
    if not s:
        return None
    ex = s["next_ex_date"]
    return {"sector": s["sector"], "country": s["country"], "live_country": s["country"], "currency": "EUR",
            "dividend_rate": s["dividend"] or None, "next_ex_date": ex, "next_pay_date": None, "days_until_pay": None,
            "dividend_yield": round(s["dividend"] / list(s["closes"].values())[-1] * 100, 2) if s["dividend"] else None,
            "days_until_ex": (date.fromisoformat(ex) - date.today()).days if ex else None}


# ---------------------------------------------------------------- creating the depot

def _days():
    d = FIRST
    while d <= LAST:
        if d.weekday() < 5:
            yield d.isoformat()
        d += timedelta(days=1)


def _prices(rng, start, drift, swing, days):
    """A random walk that ends where the drift says, so winners and losers are the intended ones."""
    steps = [rng.gauss(0, swing) for _ in days[1:]]
    mean = sum(steps) / len(steps)
    price, out = start, [start]
    for step in steps:
        price *= 1 + step - mean + drift / len(steps)
        out.append(round(price, 2))
    return dict(zip(days, out))


def data():
    rng, days = random.Random(SEED), list(_days())
    stocks = [{"symbol": sym + SUFFIX, "isin": f"{ISIN_PREFIX}{i:06d}", "name": name, "broker": broker, "sector": sector,
               "country": country, "dividend": div, "next_ex_date": f"2027-0{3 + i % 4}-{10 + i:02d}" if div else None,
               "earnings": _EARNINGS.get(sym), "closes": _prices(rng, start, drift, swing, days)}
              for i, (sym, name, broker, sector, country, start, drift, swing, div) in enumerate(STOCKS, 1)]
    return {"note": "Invented data, see backend/demo.py", "stocks": stocks}


def bookings(stocks):
    """(transactions, positions) that fit together: the holding is what was bought minus what was sold."""
    by_symbol = {s["symbol"]: s for s in stocks}
    held, txs = {}, []
    for n, (day, sym, kind, size) in enumerate(sorted(BOOKINGS), 1):
        s = by_symbol[sym + SUFFIX]
        day = next(d for d in s["closes"] if d >= day)      # a savings plan day on a weekend moves to Monday
        price = s["closes"][day]
        shares, cost = held.get(s["symbol"], (0, 0.0))
        fees = 0.99 if s["broker"] == "musterbroker" else 4.90
        taxes = 0.0
        if kind == "BUY":
            qty = max(1, int(size / price))
            total = round(qty * price + fees, 2)
            held[s["symbol"]] = (shares + qty, cost + total)
        else:
            qty = max(1, int(shares * size))
            part = cost / shares * qty
            taxes = round(max(0.0, qty * price - fees - part) * 0.26375, 2)
            total = round(qty * price - fees - taxes, 2)
            held[s["symbol"]] = (shares - qty, cost - part)
        txs.append({"broker": s["broker"], "isin": s["isin"], "name": s["name"], "type": kind, "shares": float(qty), "price": price,
                    "total_amount": total, "fees": fees, "taxes": taxes, "order_no": f"DEMO-{n:03d}",
                    "date": date.fromisoformat(day).strftime("%d.%m.%Y"), "source_file": "Demo"})
    positions = []
    for s in stocks:
        shares, cost = held.get(s["symbol"], (0, 0.0))
        if shares:
            before, last = list(s["closes"].values())[-2:]
            positions.append({"broker": s["broker"], "symbol": s["symbol"], "isin": s["isin"], "wkn": "", "name": s["name"],
                              "shares": float(shares), "buy_price": round(cost / shares, 4), "current_price": last,
                              "day_change_percent": round((last / before - 1) * 100, 2), "day_change_amount": round(last - before, 2),
                              "currency": "EUR", "next_earnings_date": s["earnings"]})
    return txs, positions


def create(home):
    """Fills the empty folder `home`, which must be the data folder of this process."""
    content = data()
    txs, positions = bookings(content["stocks"])
    paths.ensure_dir(home)
    with open(paths.ensure_private_file(paths.demo_path()), "w", encoding="utf-8") as f:
        json.dump(content, f, ensure_ascii=False)
    import database
    import watchlists
    import comparisons
    import i18n
    database.init_db()
    comparisons.migrate(classic=False)   # an invented depot is not one from before the editable list
    i18n.migrate(used_before=False)
    for t in txs:
        database.add_transaction(t)
    for p in positions:
        database.save_position(p)
    for key, value in (("musterbroker_last_sync", "Beispieldaten"), ("bank_last_sync", "Beispieldaten")):
        database.set_setting(key, value)
    wl = watchlists.create("Beobachten (Demo)")
    for s in content["stocks"]:
        if s["symbol"].removesuffix(SUFFIX) in WATCH:
            watchlists.add_item(wl["id"], s["symbol"], s["name"])
    return len(positions), len(txs)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Creates an invented depot in an empty data folder.")
    ap.add_argument("--home", required=True, help="empty or new folder for the demo data")
    home = os.path.abspath(os.path.expanduser(ap.parse_args(argv).home))
    if os.path.exists(home) and (not os.path.isdir(home) or os.listdir(home)):
        print(f"{home} ist nicht leer. Die Demo schreibt nur in einen neuen oder leeren Ordner.", file=sys.stderr)
        return 1
    if "database" in sys.modules:
        sys.exit("demo.create must run before the database module is loaded")
    paths.use_home(home)
    positions, txs = create(home)
    print(f"Beispieldepot in {home}: {positions} Positionen, {txs} Umsätze. Alles erfunden.\n"
          f"Starten:  DEPOTLIVE_HOME={home} ./start.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
