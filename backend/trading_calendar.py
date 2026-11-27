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


def home_market_closed(isin, day=None):
    """True if the position's home market does not trade on that day (default: today, German date)."""
    day = day or datetime.now(ZoneInfo("Europe/Berlin")).date()
    return not mcal.is_trading_day(home_exchange(isin), day)


def tradegate_usable(isin, day=None):
    """Tradegate's price is only a real price while its home market trades too. On a US/Swiss holiday Tradegate has
    only market-maker quotes with wide spreads, and on a German holiday it does not trade at all, so US/Swiss stocks
    then take Yahoo (live while their exchange is open, otherwise the last close). Everything else, and the weekend,
    stays on Tradegate."""
    ex = home_exchange(isin)
    day = day or datetime.now(ZoneInfo("Europe/Berlin")).date()
    if ex == "TG" or day.weekday() >= 5:  # at the weekend nothing trades anywhere: Tradegate's last trade is the close
        return True
    return mcal.is_trading_day("TG", day) and mcal.is_trading_day(ex, day)
