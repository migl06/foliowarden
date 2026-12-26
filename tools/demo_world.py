"""A fixed trading day and invented market prices for the pictures (tools/site_images.py). Never part of the app.

site_images.py runs the demo processes with this as their sitecustomize, so it is in place before the app is imported.
FOLIO_DEMO_NOW names the moment it is in the app; time passes from there. Every price that would come from the internet
is made up here, the same on every run."""
import datetime as dt
import math
import os
import random
import zlib

import warnings

import pandas as pd
import yfinance

with warnings.catch_warnings():     # its classes derive from date: they have to exist before the clock is replaced
    warnings.simplefilter("ignore")
    import pydantic.v1  # noqa: F401

_Date, _DateTime = dt.date, dt.datetime
FIRST, LAST = _Date(2024, 1, 1), _Date(2026, 12, 22)
_offset = dt.timedelta()

# symbol -> (price on the last day, drift per year, daily swing); the trading profile of tests/profil and the indices
PRICES = {"AAA": (64.0, .22, .011), "BBB": (142.0, .34, .016), "CCC.DE": (88.0, .18, .012), "DDD.PA": (47.0, .09, .011),
          "EEE.SW": (115.0, .12, .009), "FFF": (73.0, .05, .015), "GGG": (96.0, .16, .012), "HHH.DE": (31.0, .08, .008),
          "IDX.DE": (108.0, .10, .006)}


class _Meta(type):
    def __instancecheck__(cls, value):
        return isinstance(value, cls.__base__)


def set_clock(moment):
    """From now on the app's clock starts at `moment` ("2026-12-22T16:30:00", local time)."""
    global _offset
    _offset = _DateTime.fromisoformat(moment) - _DateTime.now()


class _DemoDate(_Date, metaclass=_Meta):
    @classmethod
    def today(cls):
        d = _DateTime.now() + _offset
        return cls(d.year, d.month, d.day)


class _DemoDateTime(_DateTime, metaclass=_Meta):
    @classmethod
    def now(cls, tz=None):
        d = _DateTime.now(tz) + _offset
        return cls(d.year, d.month, d.day, d.hour, d.minute, d.second, d.microsecond, d.tzinfo, fold=d.fold)

    @classmethod
    def today(cls):
        return cls.now()


def series(symbol):
    """{business day: close} of an invented share or index, a random walk that ends at the price above."""
    seed = zlib.crc32(symbol.encode())
    price, drift, swing = PRICES.get(symbol) or (1.0 if symbol.endswith("=X") else 50.0 + seed % 400, .08 + seed % 7 / 100, .007)
    if symbol.endswith("=X"):
        drift, swing = 0.0, 0.0
    days = [d.date() for d in pd.bdate_range(FIRST, LAST)]
    rng = random.Random(seed)
    steps = [rng.gauss(0, swing) for _ in days]
    mean = sum(steps) / len(steps)
    value, out = price, {}
    for day, step in zip(reversed(days), reversed(steps)):
        out[day] = round(value, 4)
        value /= math.exp(step - mean + drift / 261)
    return dict(sorted(out.items()))


class Ticker:
    """What the app uses of yfinance.Ticker."""

    def __init__(self, symbol, *args, **kwargs):
        self.ticker = str(symbol).upper()
        self.info, self.news, self.calendar, self.recommendations = {}, [], {}, None
        self.analyst_price_targets, self.dividends = {}, pd.Series(dtype=float)

    def history(self, period=None, start=None, end=None, interval="1d", **kwargs):
        closes = series(self.ticker)
        today = dt.date.today()
        first = _Date.fromisoformat(str(start)[:10]) if start else None
        days = [d for d in closes if d <= today and (first is None or d >= first)]
        if period and not start:
            days = days[-{"1d": 1, "5d": 5, "1mo": 22, "3mo": 64, "6mo": 128, "1y": 256, "2y": 512}.get(period, len(days)):]
        if interval.endswith(("m", "h")):       # no prices within a day: the app falls back to the daily ones
            days = []
        values = [closes[d] for d in days]
        frame = {"Open": values, "High": [v * 1.004 for v in values], "Low": [v * .996 for v in values], "Close": values,
                 "Volume": [100000] * len(days), "Dividends": [0.0] * len(days), "Stock Splits": [0.0] * len(days)}
        return pd.DataFrame(frame, index=pd.DatetimeIndex(days).tz_localize("Europe/Berlin"))

    @property
    def fast_info(self):
        closes = [v for d, v in series(self.ticker).items() if d <= dt.date.today()]
        return type("FastInfo", (), {"last_price": closes[-1], "previous_close": closes[-2], "currency": "EUR"})()


if os.environ.get("FOLIO_DEMO_NOW"):
    set_clock(os.environ["FOLIO_DEMO_NOW"])
    dt.date, dt.datetime = _DemoDate, _DemoDateTime
    yfinance.Ticker = Ticker
