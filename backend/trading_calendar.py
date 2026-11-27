"""Börsenkalender (Xetra/Tradegate): an Wochenenden und Feiertagen gibt es keine Tagesänderung.
US- und Schweizer Aktien folgen dem Kalender ihrer Heimatbörse (Thanksgiving, Auffahrt, ...): dann zeigt Tradegate
nur Market-Maker-Kurse mit breiter Spanne, und es gibt keine Tagesänderung."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import market_calendar as mcal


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


def home_exchange(isin):
    """Calendar of a position's home market (see market_calendar.EXCHANGES): US and Swiss stocks have their own
    holidays, everything else (German/European stocks, ETFs on Xetra) follows the German one ("TG")."""
    prefix = (isin or "")[:2].upper()
    return "US" if prefix == "US" else "CH" if prefix == "CH" else "TG"


def position_market_closed(isin, day=None):
    """True if nothing trades in this position that day: neither Tradegate (where the broker's quote comes from)
    nor its home market. On a US holiday Tradegate still quotes US stocks and they stay tradable at the broker, so
    their price and day change are real; only weekends and days when both are shut have no day change."""
    day = day or datetime.now(ZoneInfo("Europe/Berlin")).date()
    return not (mcal.is_trading_day("TG", day) or mcal.is_trading_day(home_exchange(isin), day))


def tradegate_usable(isin, day=None):
    """Tradegate is the price while it trades, also for US/Swiss stocks on their own holidays. Only when Tradegate is
    shut on a weekday (German holiday) but the US/Swiss exchange trades, Tradegate's price is stale: those stocks
    then take Yahoo, which is live. Weekends and everything else stay on Tradegate."""
    day = day or datetime.now(ZoneInfo("Europe/Berlin")).date()
    if day.weekday() >= 5 or mcal.is_trading_day("TG", day):
        return True
    return not mcal.is_trading_day(home_exchange(isin), day)
