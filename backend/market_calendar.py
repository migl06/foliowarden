"""
Trading calendar for the Sim-Depot: exchange holidays and opening hours.

Times are always computed in the exchange's own time zone (zoneinfo), so summer/winter time is handled
automatically, including the weeks in March and October/November in which the USA and Europe switch on
different dates (then the US exchanges open at 14:30 instead of 15:30 German time).

Half trading days are included for Euronext (24./31.12.) and the US exchanges (day after Thanksgiving, 24.12.).
"""
from datetime import date, datetime, time as dtime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from dateutil.easter import easter

BERLIN = ZoneInfo("Europe/Berlin")

# exchange -> (time zone, opens, closes, name)
EXCHANGES = {
    "TG": ("Europe/Berlin", dtime(8, 0), dtime(22, 0), "Tradegate"),
    "DE": ("Europe/Berlin", dtime(9, 0), dtime(17, 30), "Xetra"),
    "EURONEXT": ("Europe/Paris", dtime(9, 0), dtime(17, 30), "Euronext"),
    "CH": ("Europe/Zurich", dtime(9, 0), dtime(17, 30), "SIX Zürich"),
    "US": ("America/New_York", dtime(9, 30), dtime(16, 0), "NYSE/Nasdaq"),
}


def _nth_weekday(year, month, weekday, n):
    """n-th weekday (0=Mon) of a month; n=-1 is the last one."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta(days=(weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _us_observed(d):
    """NYSE: a holiday on Saturday is taken on Friday, on Sunday on Monday."""
    return d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1) if d.weekday() == 6 else d


@lru_cache(maxsize=64)
def holidays(exchange, year):
    """{date: name} of the days the exchange is closed (weekends not included)."""
    e = easter(year)
    common = {e - timedelta(days=2): "Karfreitag", e + timedelta(days=1): "Ostermontag"}
    if exchange in ("TG", "DE"):
        h = {date(year, 1, 1): "Neujahr", date(year, 5, 1): "Tag der Arbeit", date(year, 12, 24): "Heiligabend",
             date(year, 12, 25): "1. Weihnachtstag", date(year, 12, 26): "2. Weihnachtstag", date(year, 12, 31): "Silvester", **common}
    elif exchange == "EURONEXT":
        h = {date(year, 1, 1): "Neujahr", date(year, 5, 1): "Tag der Arbeit", date(year, 12, 25): "1. Weihnachtstag",
             date(year, 12, 26): "2. Weihnachtstag", **common}
    elif exchange == "CH":
        h = {date(year, 1, 1): "Neujahr", date(year, 1, 2): "Berchtoldstag", date(year, 5, 1): "Tag der Arbeit",
             e + timedelta(days=39): "Auffahrt", e + timedelta(days=50): "Pfingstmontag", date(year, 8, 1): "Bundesfeiertag",
             date(year, 12, 24): "Heiligabend", date(year, 12, 25): "Weihnachten", date(year, 12, 26): "Stephanstag",
             date(year, 12, 31): "Silvester", **common}
    elif exchange == "US":
        h = {_nth_weekday(year, 1, 0, 3): "Martin Luther King Day", _nth_weekday(year, 2, 0, 3): "Presidents' Day",
             e - timedelta(days=2): "Good Friday", _nth_weekday(year, 5, 0, -1): "Memorial Day",
             _us_observed(date(year, 6, 19)): "Juneteenth", _us_observed(date(year, 7, 4)): "Independence Day",
             _nth_weekday(year, 9, 0, 1): "Labor Day", _nth_weekday(year, 11, 3, 4): "Thanksgiving",
             _us_observed(date(year, 12, 25)): "Christmas"}
        if date(year, 1, 1).weekday() != 5:  # New Year on a Saturday is not made up on the Friday before
            h[_us_observed(date(year, 1, 1))] = "New Year's Day"
    else:
        raise ValueError(exchange)
    return h


def holiday(exchange, day):
    return holidays(exchange, day.year).get(day)


def closing_time(exchange, day):
    """Local closing time, earlier on half trading days."""
    close = EXCHANGES[exchange][2]
    if exchange == "EURONEXT" and (day.month, day.day) in ((12, 24), (12, 31)):
        return dtime(14, 5)
    if exchange == "US" and (day == _nth_weekday(day.year, 11, 3, 4) + timedelta(days=1) or (day.month, day.day) == (12, 24)):
        return dtime(13, 0)
    return close


def is_open(exchange, now=None):
    tz, opens, _, _ = EXCHANGES[exchange]
    local = (now or datetime.now(BERLIN)).astimezone(ZoneInfo(tz))
    day = local.date()
    return local.weekday() < 5 and not holiday(exchange, day) and opens <= local.time() < closing_time(exchange, day)


def is_trading_day(exchange, day):
    return day.weekday() < 5 and not holiday(exchange, day)


def next_trading_day(exchange, day):
    """First trading day after `day` (skips weekends and holidays)."""
    d = day + timedelta(days=1)
    while not is_trading_day(exchange, d):
        d += timedelta(days=1)
    return d


def session(exchange, day=None):
    """Opening hours of one exchange on a day, in German time (shows the summer/winter time shift)."""
    day = day or datetime.now(BERLIN).date()
    tz, opens, closes, name = EXCHANGES[exchange]
    z = ZoneInfo(tz)
    o = datetime.combine(day, opens, z).astimezone(BERLIN)
    c = datetime.combine(day, closing_time(exchange, day), z).astimezone(BERLIN)
    closed = "Wochenende" if day.weekday() >= 5 else holiday(exchange, day)
    return {"exchange": exchange, "name": name, "open": f"{o:%H:%M}", "close": f"{c:%H:%M}", "closed": closed,
            "short_day": closing_time(exchange, day) != closes,
            "open_now": is_open(exchange),
            # trading pause ahead: Friday -> Monday gives closed_days 2, before a holiday more
            "next_day": f"{(nxt := next_trading_day(exchange, day)):%Y-%m-%d}", "closed_days": (nxt - day).days - 1}
