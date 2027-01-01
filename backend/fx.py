"""Rates for showing amounts in another currency than euro: the daily reference rates of the European Central Bank
(port: frontend/src/local/fx.js - keep both in sync, both run tests/fx_cases.json).

    table = fx.rates("CHF")
    table.convert(100, "2026-03-02")    a past amount, at the rate of its day
    table.now(100)                      an amount of today, at the newest rate

Everything stored stays in euro. There is never a guess: without a rate both answer None, and the caller shows the amount in
euro and says so. Quotes in a foreign currency become euros elsewhere (market_data.get_eur_exchange_rate), which has fixed
values to fall back on; those are never used here."""
import json
import math
import re
import urllib.request
from bisect import bisect_right
from datetime import date, timedelta

import market_store
from currency import CURRENCIES, EURO

URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{}.EUR.SP00.A?{}detail=dataonly&format=jsondata"
TTL, TIMEOUT = 3 * 3600, 20
GAP = 10      # days: weekends and holidays are shorter. In a longer pause (the krona 2008 to 2018) there was no rate


def iso(day):
    """'2026-03-02' of a date, '2026-03-02T…' or '02.03.2026 …'; None for anything else."""
    text = day.isoformat() if isinstance(day, date) else day if isinstance(day, str) else ""
    text = re.sub(r"^(\d\d)\.(\d\d)\.(\d{4})", r"\3-\2-\1", text.strip())[:10]
    try:
        return date.fromisoformat(text).isoformat() if re.fullmatch(r"\d{4}-\d\d-\d\d", text, re.ASCII) else None
    except ValueError:
        return None


class Rates:
    """rows: [[day, units per euro], …], oldest first."""

    def __init__(self, ccy, rows):
        self.ccy = ccy
        self.rows = rows
        self._days = [r[0] for r in rows]

    def on(self, day):
        """(rate, its day): of that day or the last one before; None before the first rate and in a long pause."""
        day = iso(day)
        if day is None:
            return None
        if self.ccy == EURO:
            return 1.0, day
        i = bisect_right(self._days, day)
        if not i:
            return None
        found, rate = self.rows[i - 1]
        if i < len(self.rows) and (date.fromisoformat(self.rows[i][0]) - date.fromisoformat(found)).days > GAP \
                and (date.fromisoformat(day) - date.fromisoformat(found)).days > GAP:
            return None
        return rate, found

    def near(self, day):
        """on(), but None if the last rate is more than some holidays older than the day: for what is stored for good."""
        found, day = self.on(day), iso(day)
        return found if found and (date.fromisoformat(day) - date.fromisoformat(found[1])).days <= GAP else None

    def latest(self):
        """(rate, its day), None without any. Euro has no day."""
        if self.ccy == EURO:
            return 1.0, None
        return (self.rows[-1][1], self.rows[-1][0]) if self.rows else None

    def covers(self, day):
        """Does every day from this one on have a rate?"""
        if self.ccy == EURO:
            return True
        found, today = self.on(day), date.today().isoformat()
        if not found:
            return False
        rows = [d for d in self._days if found[1] <= d <= today]
        return all((date.fromisoformat(b) - date.fromisoformat(a)).days <= GAP for a, b in zip(rows, rows[1:]))

    def _times(self, amount, found):
        if amount is None or found is None:
            return None
        return amount if self.ccy == EURO else amount * found[0]

    def convert(self, amount, day):
        return amount if self.ccy == EURO else self._times(amount, self.on(day))

    def now(self, amount):
        return self._times(amount, self.latest())

    def day_percent(self, percent):
        """A change since yesterday in percent of the euro price: yesterday's price counts at yesterday's rate."""
        before, now = self.on(date.today() - timedelta(days=1)), self.latest()
        if percent is None or self.ccy == EURO or not before or not now:
            return percent
        return round(((1 + percent / 100) * now[0] / before[0] - 1) * 100, 2)


def parse(text):
    """The rows of an answer of the ECB; what is no rate is left out, an unreadable answer has none."""
    try:
        data = json.loads(text)
        found = next(iter(data["dataSets"][0]["series"].values()))["observations"]
        days = [d["id"] for d in data["structure"]["dimensions"]["observation"][0]["values"]]
        rows = {days[int(i)]: v[0] if v else None for i, v in found.items()}
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, StopIteration):
        return []
    return [[d, float(r)] for d, r in sorted(rows.items(), key=lambda x: str(x[0]))
            if isinstance(d, str) and iso(d) == d and isinstance(r, (int, float)) and not isinstance(r, bool) and math.isfinite(r) and r > 0]


def _ask(ccy, since):
    with urllib.request.urlopen(URL.format(ccy, f"startPeriod={since}&" if since else ""), timeout=TIMEOUT) as r:
        return r.read(20_000_000).decode()


def _renewed(ccy):
    """The stored rows with what is new. The last stored day is asked for again, so a right answer is never empty."""
    old = market_store.peek("ecb", ccy) or []
    new = parse(_ask(ccy, old[-1][0] if old else None))
    if not new:
        raise ValueError("no rates")      # i18n-ok: for the log
    return [list(r) for r in sorted({**dict(old), **dict(new)}.items())], True


def fresh(ccy):
    """rates() for what is stored for good: waits for the rates of today if those at hand are of an earlier day."""
    with market_store.shown(today=True):
        return rates(ccy)


def rates(ccy):
    """The stored rates, renewed in the background. Only the first time somebody waits for them. Euro asks nobody."""
    if ccy == EURO:
        return Rates(EURO, [])
    if ccy not in CURRENCIES:
        raise ValueError(ccy)
    return Rates(ccy, market_store.get("ecb", ccy, TTL, lambda: _renewed(ccy)) or [])
