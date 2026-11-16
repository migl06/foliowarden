"""Börsenkalender (Xetra/Tradegate): an Wochenenden und Feiertagen gibt es keine Tagesänderung."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return date(y, n // 31, n % 31 + 1)


def is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    e = _easter(d.year)
    closed = {date(d.year, 1, 1), e - timedelta(days=2), e + timedelta(days=1), date(d.year, 5, 1),
              date(d.year, 12, 24), date(d.year, 12, 25), date(d.year, 12, 26), date(d.year, 12, 31)}
    return d not in closed


def market_closed_today() -> bool:
    return not is_trading_day(datetime.now(ZoneInfo("Europe/Berlin")).date())
