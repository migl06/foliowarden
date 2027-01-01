"""What the views of the real depot calculate with in the chosen currency (port: frontend/src/local/converted.js - keep both in
sync, both run tests/converted_cases.json).

The amounts are converted first, each at the rate of its day, then the same formulas run as in euro: a gain is never converted
itself. `table` is what fx.rates() gives; None means euro and changes nothing, that is also the default of every function that
takes one. Only main.py passes a table on: the simulation, real orders and everything an AI gets stay in euro.

All views of the depot use depot(): if one booking has no rate, they all stay in euro, so no sum ever mixes two currencies.
Positions without a known purchase day count from the day the app first saw them and carry `cost_day_missing`."""
import json
import math
from datetime import date, timedelta

import currency
import fx
from database import get_setting, get_transactions, originals
from i18n import t as text

BOOKED = ("price", "total_amount", "fees", "taxes")
# what the research pages show in euro, all of today
QUOTED = frozenset(("price", "market_cap", "fifty_two_week_high", "fifty_two_week_low", "target_price", "mean_target", "median_target", "high_target",
                    "low_target", "prior_target_price", "current_price", "support", "resistance", "major_support", "major_resistance", "buy_range_min",
                    "buy_range_max", "entry_range_min", "entry_range_max", "stop_loss", "max_risk_price", "target_1", "target_2", "target_3", "atr",
                    "sma20", "sma50", "sma200"))
CANDLE = ("close", "open", "high", "low")


def _baseline():
    """{isin: {date, shares, price}}: when the app first saw what no booking explains (history._baseline_transactions)."""
    try:
        data = json.loads(get_setting("hist_baseline", "") or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def newest():
    """The rates for what is of today, None for euro or without any."""
    table = fx.rates(currency.current())
    return table if table.ccy != currency.EURO and table.latest() else None


def asked(ccy):
    """The rates of a currency a request names, None for euro."""
    return fx.rates(ccy) if ccy in currency.CURRENCIES else None


def missing():
    """Why the depot is shown in euro although another currency is chosen: {currency, day}, day None if there is no rate at all."""
    ccy = currency.current()
    if ccy == currency.EURO:
        return None
    table = fx.rates(ccy)
    if not table.latest():
        return {"currency": ccy, "day": None}
    days = [t.get("date") for t in get_transactions(limit=None)] + [b.get("date") for b in _baseline().values() if isinstance(b, dict)]
    known = [fx.iso(d) for d in days]
    if None in known:
        return {"currency": ccy, "day": str(days[known.index(None)] or "")}
    first = min(known, default=None)
    return None if first is None or table.covers(first) else {"currency": ccy, "day": first}


def depot():
    """The rates for the views of the depot, None for euro."""
    return None if missing() else newest()


def marked(answer, table):
    """An answer names its currency. In euro it is exactly what it was before there was a choice."""
    return answer if table is None else {**answer, "currency": table.ccy}


def bookings(txs, table, without=None):
    """Each amount at the rate of its booking day; `fx` is that rate. `without` stands for the rate of a day that has none.
    What the broker wrote in this very currency is shown as it was written, not converted there and back."""
    if table is None:
        return txs
    out, own = [], {r["id"]: r for r in originals("transactions", table.ccy)}
    for t in txs:
        if o := own.get(t.get("id")):
            out.append({**t, "price": o["orig_price"] or 0.0, "total_amount": o["orig_amount"] or 0.0, "fees": o["orig_fees"] or 0.0,
                        "taxes": o["orig_taxes"] or 0.0, "currency": table.ccy, "fx": o["orig_rate"]})
            continue
        rate = (table.on(t["date"]) or (without,))[0]
        out.append({**t, **{k: float(t[k]) * rate for k in BOOKED if t.get(k)}, "currency": table.ccy, "fx": rate})
    return out


def from_broker(tx, ccy, rate, source):
    """A booking in another currency as it is stored: in euro at `rate` (units per euro), with the amounts of the broker beside it.
    source: "bank" if the rate is from the statement, "ecb" for the one of the European Central Bank."""
    return {**tx, "price": rounded(tx["price"] / rate, 6), **{k: rounded(tx[k] / rate, 2) for k in ("total_amount", "fees", "taxes")},
            "orig_currency": ccy, "orig_amount": tx["total_amount"], "orig_price": tx["price"], "orig_fees": tx["fees"],
            "orig_taxes": tx["taxes"], "orig_rate": rate, "orig_source": source}


def rounded(value, digits):
    return math.floor(value * 10 ** digits + 0.5) / 10 ** digits       # like the phone, round() differs at .5


def typed(amount, ccy=None):
    """What the user typed as it is stored: (euros, None), or for another currency (euros of today, [amount, currency, these euros]).
    The euros are what older apps and an AI read, as_typed() gives the amount back. ValueError with a text for the user."""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        amount = math.nan
    if not math.isfinite(amount):
        raise ValueError(text("rule.value_ui"))
    if ccy in (None, "", currency.EURO):
        return amount, None
    if not isinstance(ccy, str) or ccy not in currency.CURRENCIES:
        raise ValueError(text("err.currency"))
    now = fx.rates(ccy).latest()
    if not now:
        raise ValueError(text("currency.no_rate_of", currency=ccy))
    euros = rounded(amount / now[0], 6)
    return euros, [amount, ccy, euros]


def as_typed(euros, kept):
    """(amount, currency) of a stored limit or target. If its euros were changed since, by an older app or an AI, they count."""
    if isinstance(kept, list) and len(kept) == 3 and isinstance(kept[1], str) and kept[1] in currency.CURRENCIES and kept[2] == euros \
            and isinstance(kept[0], (int, float)) and not isinstance(kept[0], bool):
        return kept[0], kept[1]
    return euros, currency.EURO


def price_in(ccy, euros, raw=None, raw_currency=None):
    """A price of now in the currency of a limit: the one the stock is quoted at if it is the same currency. None without a rate."""
    if euros is None or ccy == currency.EURO:
        return euros
    return raw if raw and raw_currency == ccy else fx.rates(ccy).now(euros)


def _cost(p, txs, table, told):
    """(rate of the purchase price, is the day of every purchase known): the rates of what is still held, weighted with the money paid.
    told: {booking: the rate of its broker}."""
    from history import _comparable, known_splits
    from trade_history import _drop_oldest, chronological, effective_price
    held, lots, days_known = float(p.get("shares") or 0), [], True      # lot: day, shares, price, the rate of its broker
    splits = known_splits(p) if txs else []
    for t in sorted(txs, key=chronological):
        t = _comparable(t, splits)
        if t.get("type") == "BUY":
            lots.append([t["date"], float(t.get("shares") or 0), effective_price(t), told.get(t.get("id"))])
            days_known = days_known and t.get("order_no") != f"{t.get('broker')}-{t.get('isin')}"      # a start lot (plugin_run.save)
        elif t.get("type") == "SELL":
            _drop_oldest(lots, float(t.get("shares") or 0))
    known = sum(lot[1] for lot in lots)
    _drop_oldest(lots, known - held)      # sold, but the sale was never booked
    if held - known > 0.001 * held:
        seen = min((fx.iso(t["date"]) for t in txs), default=None) or (_baseline().get(p.get("isin")) or {}).get("date") or date.today()
        lots.append([seen, held - known, float(p.get("buy_price") or 0), None])
        days_known = False
    rated = [(shares, shares * price, rate or table.on(day)[0]) for day, shares, price, rate in lots]
    for weight in (1, 0):      # the money; for what cost nothing the shares
        total = sum(r[weight] for r in rated)
        if total > 0:
            return sum(r[weight] * r[2] for r in rated) / total, days_known
    return table.latest()[0], days_known


def holdings(positions, table):
    """The purchase price at the rates of the purchases, the price at the newest one, yesterday's price at yesterday's. A purchase
    price the broker told in this very currency stays what it is, whatever the day."""
    if table is None:
        return positions
    own, told = {}, {r["id"]: r["orig_rate"] for r in originals("transactions", table.ccy)}
    costs = {(r["broker"], r["isin"]): r["orig_buy_price"] for r in originals("positions", table.ccy)}
    for t in get_transactions(limit=None):
        own.setdefault((t.get("broker"), t.get("isin")), []).append(t)
    now, before = table.latest()[0], (table.on(date.today() - timedelta(days=1)) or table.latest())[0]
    out = []
    for p in positions:
        rate, days_known = _cost(p, own.get((p.get("broker"), p.get("isin")), []), table, told)
        price, change = p.get("current_price"), p.get("day_change_amount")
        q = {**p, "buy_price": float(p.get("buy_price") or 0) * rate, "currency": table.ccy}
        if costs.get((p.get("broker"), p.get("isin"))):
            q["buy_price"] = costs[p["broker"], p["isin"]]
        elif not days_known:
            q["cost_day_missing"] = True
        if price:
            q["current_price"] = float(price) * now
            if change is not None:
                q["day_change_amount"] = float(price) * now - (float(price) - float(change)) * before
                q["day_change_percent"] = table.day_percent(p.get("day_change_percent"))
        out.append(q)
    return out


def quoted(data, table, rate=None):
    """A copy of research data with every amount at the newest rate (or at `rate`)."""
    if table is None:
        return data
    rate = rate or table.latest()[0]
    if isinstance(data, list):
        return [quoted(x, table, rate) for x in data]
    if not isinstance(data, dict):
        return data
    return {k: v * rate if k in QUOTED and isinstance(v, (int, float)) and not isinstance(v, bool) else quoted(v, table, rate) for k, v in data.items()}


def listed(rows, table):
    """Rows of the lists of the research pages. `rate` is for the amounts in their finished sentences."""
    if table is None:
        return rows
    return [{**quoted(r, table), "day_change_percent": table.day_percent(r.get("day_change_percent")), "currency": table.ccy, "rate": table.latest()[0]}
            for r in rows]


def traded(data, table):
    """The most traded stocks: rows in euro follow the choice, those quoted in dollars stay as they are."""
    if table is None:
        return data
    return {region: [{**{k: v for k, v in r.items() if k != "turnover_fmt"}, "price": table.now(r["price"]), "turnover": table.now(r["turnover"]),
                      "day_change_percent": table.day_percent(r["day_change_percent"]), "currency": table.ccy} if r.get("currency") == currency.EURO else r
                     for r in rows] for region, rows in data.items()}


def stock(data, table):
    """The page of one stock. Where it is traded in the chosen currency, its own prices count, not the way over the euro."""
    if table is None or not data:
        return data
    own = data.get("original_currency") == table.ccy and (data.get("eur_rate") or 0) > 0
    rate = 1 / data["eur_rate"] if own else table.latest()[0]
    out = {**quoted({k: v for k, v in data.items() if k != "chart_points"}, table, rate), "currency": table.ccy, "rate": rate}
    if own:
        out.update({k: data[f"{k}_orig"] for k in ("price", "fifty_two_week_high", "fifty_two_week_low", "target_price") if data.get(f"{k}_orig")})
    else:
        out["day_change_percent"] = table.day_percent(data.get("day_change_percent"))
    every, points = data.get("chart_points") or [], []
    for p in every:
        found = (rate, None) if own or p is every[-1] else table.on(p.get("full_date"))      # the last one is the price of now
        if found:
            points.append({**p, **{k: p.get(f"{k}_orig") if own else None if p.get(k) is None else p[k] * found[0] for k in CANDLE}})
    return {**out, "chart_points": points}


def line(data, table):
    """The line of a comparison, each point at the rate of its day. An index has no currency and stays as it is."""
    if table is None or str(data.get("symbol") or "").startswith("^"):
        return data
    rated = [(p, table.on(p["date"])) for p in data["points"]]
    return marked({**data, "points": [{**p, "close": p["close"] * found[0]} for p, found in rated if found]}, table)


def advised(answer, rows, table):
    """The advisor's rows, with the values of its last run. A finished gain is never converted: it is left out."""
    if table is None:
        return answer
    out = []
    for r in answer.get(rows) or []:
        r = {k: v for k, v in r.items() if k != "unrealized_gain"}
        out.append({**r, **{k: table.now(r[k]) for k in ("value", "total_value", "tax_if_sold") if r.get(k) is not None}})
    more = {"total_value": table.now(answer["total_value"])} if answer.get("total_value") is not None else {}
    return marked({**answer, **more, rows: out}, table)


def amount(euros, table, digits=2):
    """An amount of now as a value of a msg(): what is stored keeps its currency."""
    if table is None or euros is None:
        return {"eur": euros, "d": digits}
    return {"n": table.now(euros), "c": table.ccy, "d": digits}
