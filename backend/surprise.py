"""Small surprises: the banner about the last completed trading day and the settings of banner and sayings
(port: frontend/src/local/surprise.js - keep both in sync; the sayings are in frontend/src/sprueche.json).

The day's gain is the change of the profit (value minus net deposits), so deposits and withdrawals never count.
settings: surprise_config = {"updated_at", "win", "loss", "quotes", "own": [{"text", "sprache"}], "hidden": [text]},
surprise_banner_day = last day the one banner of a day was used up, on whichever device."""
import json
import threading
from datetime import date, timedelta

import history
from database import get_setting, set_setting
from trading_calendar import is_trading_day
from watchlists import now_iso

KEY = "surprise_config"
DAY_KEY = "surprise_banner_day"
SWITCHES = ("win", "loss", "quotes")
MIN_DAYS = 20        # fewer trading days: nothing is called the best "ever"
MIN_MONTH = 5        # trading days of a month or week before its best day is worth telling
MIN_WEEK = 3
MIN_PRICED = 0.9     # share of the value that must rest on real closes (offline the history uses booking prices)
_lock = threading.Lock()


def _clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {k: raw.get(k) is not False for k in SWITCHES}   # all on unless switched off
    own = [{"text": str(q.get("text") or "").strip()[:200], "sprache": "en" if q.get("sprache") == "en" else "de"}
           for q in raw.get("own") or [] if isinstance(q, dict)]
    out["own"] = list({q["text"]: q for q in own if q["text"]}.values())[:300]
    out["hidden"] = list(dict.fromkeys(str(t) for t in raw.get("hidden") or []))[:1000]
    return out


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def config():
    return _clean(_stored())


def raw():
    return {"updated_at": _stored().get("updated_at") or "", **config()}


def save(changes):
    new = _clean({**config(), **(changes or {})})
    set_setting(KEY, json.dumps({"updated_at": now_iso(), **new}))
    return new


def banner_day():
    return get_setting(DAY_KEY, "")


def merge(theirs, their_day):
    """From a paired phone: the newer settings win, and a banner it has shown counts here too."""
    if isinstance(theirs, dict) and (theirs.get("updated_at") or "") > (_stored().get("updated_at") or ""):
        set_setting(KEY, json.dumps({"updated_at": theirs["updated_at"], **_clean(theirs)}))
    if isinstance(their_day, str) and len(their_day) == 10 and their_day > banner_day():
        set_setting(DAY_KEY, their_day)


def last_completed(today):
    day = today - timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


def trading_days(points, today):
    """[(date, change of the profit, profit)] of the completed trading days. What happened on other days counts to the next."""
    rows, before = [], 0.0
    for p in points:
        day = date.fromisoformat(p["date"])
        if day < today and is_trading_day(day):
            rows.append((day, round(p["profit"] - before, 2), p["profit"]))
            before = p["profit"]
    return rows


def _mark(before, now):
    """Highest round mark (1, 2, 5 x 10^n from 1,000) passed for the first time, else None."""
    marks = [m * 10 ** n for n in range(3, 10) for m in (1, 2, 5)]
    return max((m for m in marks if before < m <= now), default=None)


def occasion(points, today):
    """The biggest thing to say about the last completed trading day, or None. A tie is no record."""
    rows = trading_days(points, today)
    if not rows or rows[-1][0] != last_completed(today):
        return None
    day, change, profit = rows[-1]
    if not change:
        return None
    sign = 1 if change > 0 else -1
    long = len(rows) >= MIN_DAYS

    def best(days, at_least):
        return len(days) >= at_least and all(sign * change > sign * c for _, c, _ in days[:-1])

    out = {"tone": "win" if sign > 0 else "loss", "date": day.isoformat(), "change": change, "profit": round(profit, 2)}
    if long and best(rows, MIN_DAYS):
        return {**out, "kind": "record"}
    if long and sign > 0:
        high = max(p for _, _, p in rows[:-1])
        mark = _mark(max(high, 0), profit)
        if mark:
            return {**out, "kind": "mark", "mark": mark}
        if profit > max(high, 0):
            return {**out, "kind": "high"}
    if best([r for r in rows if (r[0].year, r[0].month) == (day.year, day.month)], MIN_MONTH):
        return {**out, "kind": "month"}
    if best([r for r in rows if r[0].isocalendar()[:2] == day.isocalendar()[:2]], MIN_WEEK):
        return {**out, "kind": "week"}
    return None


def claim(today=None):
    """The banner for this opening of the app. At most one call a day gets one, whichever window or device asks first."""
    today = today or date.today()
    cfg = config()
    if banner_day() >= today.isoformat() or not (cfg["win"] or cfg["loss"]):
        return None
    points = history.get_portfolio_history().get("points") or []
    # no depot yet or no prices (offline): the day stays open for a later try
    if not points or history.priced_share(last_completed(today).isoformat()) < MIN_PRICED:
        return None
    found = occasion(points, today)
    with _lock:
        if banner_day() >= today.isoformat():
            return None
        set_setting(DAY_KEY, today.isoformat())
    return found if found and cfg[found["tone"]] else None
