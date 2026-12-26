"""Small surprises: the banner about today while it happens or about the last completed trading day and the settings of banner and sayings
(port: frontend/src/local/surprise.js - keep both in sync; the sayings are in frontend/src/sprueche.json).

The day's gain is the change of the profit (value minus net deposits), so deposits and withdrawals never count.
settings: surprise_config = {"updated_at", "win", "loss", "quotes", "own": [{"text", "sprache"}], "hidden": [text], "off": [event]},
surprise_banner_day = last day the look back at the day before was used up, on whichever device,
surprise_seen = ["<date>:<tone>.<kind>"] of what has been shown, so that nothing comes twice.
The settings count for all depots. Day and seen are kept per depot: the real one under these names, the Sim-Depots
(sim, regel, live) with their name appended."""
import json
import threading
from datetime import date, timedelta
from statistics import median

import history
import simulation
import surprise_sim
from database import get_setting, set_setting
from trading_calendar import is_trading_day
from watchlists import now_iso

KEY = "surprise_config"
DAY_KEY = "surprise_banner_day"
SEEN_KEY = "surprise_seen"
KEEP_SEEN = 60
SIM_DEPOTS = {"sim": "ki", "regel": "regel", "live": "live"}   # depot of the app -> book of the simulation
DEPOTS = ("real", *SIM_DEPOTS)
MIN_RANGES = 10      # earlier days with intraday prices before a swing is called the biggest
SPARK = 30           # days in the little curve of a banner
SWITCHES = ("win", "loss", "quotes")
MIN_DAYS = 20        # fewer trading days: nothing is called the best "ever"
MIN_MONTH = 5        # trading days of a month or week before its best day is worth telling
MIN_WEEK = 3
RUN = 5              # trading days of "in a short time"
STREAKS = (5, 7, 10, 15, 20, 25, 30, 40, 50)
LONG_AGO = 20        # trading days below the old high before getting back to it is its own story
DIP = 4              # a comeback is only one after a loss of this many usual daily changes
MAX_MORE = 2         # further occasions of the same day shown below the first
# what can be switched off one by one, as "<tone>.<kind>"; the order is the one of the settings
EVENTS = ("win.record", "win.recovered", "win.mark", "win.high", "win.run", "win.rebound", "win.streak", "win.best_month",
          "win.month", "win.week", "win.turnaround", "win.swing", "loss.record", "loss.run", "loss.drawdown", "loss.streak", "loss.month", "loss.week",
          "loss.turnaround", "loss.swing")
MIN_PRICED = 0.9     # share of the value that must rest on real closes (offline the history uses booking prices)
_lock = threading.Lock()


def _clean(raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {k: raw.get(k) is not False for k in SWITCHES}   # all on unless switched off
    own = [{"text": str(q.get("text") or "").strip()[:200], "sprache": "en" if q.get("sprache") == "en" else "de"}
           for q in raw.get("own") or [] if isinstance(q, dict)]
    out["own"] = list({q["text"]: q for q in own if q["text"]}.values())[:300]
    out["hidden"] = list(dict.fromkeys(str(t) for t in raw.get("hidden") or []))[:1000]
    out["off"] = [e for e in EVENTS if e in (raw.get("off") or [])]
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


def _name(key, depot):
    return key if depot == "real" else f"{key}_{depot}"


def banner_day(depot="real"):
    return get_setting(_name(DAY_KEY, depot), "")


def seen(depot="real"):
    try:
        data = json.loads(get_setting(_name(SEEN_KEY, depot), "") or "[]")
        return [str(k) for k in data] if isinstance(data, list) else []
    except ValueError:
        return []


def _key(o):
    return f'{o["date"]}:{o["tone"]}.{o["kind"]}'


def _remember(keys, depot="real"):
    old = seen(depot)
    new = sorted(set(old) | {str(k)[:40] for k in keys})[-KEEP_SEEN:]
    if new != sorted(old):
        set_setting(_name(SEEN_KEY, depot), json.dumps(new))


def _take(depot, their_day, their_seen):
    if isinstance(their_day, str) and len(their_day) == 10 and their_day > banner_day(depot):
        set_setting(_name(DAY_KEY, depot), their_day)
    if isinstance(their_seen, list):
        _remember(their_seen[-KEEP_SEEN:], depot)


def depot_states():
    """Day and seen of the Sim-Depots, for the phone."""
    return {d: {"banner_day": banner_day(d), "seen": seen(d)} for d in SIM_DEPOTS}


def merge(theirs, their_day, their_seen=None, their_depots=None):
    """From a paired phone: the newer settings win, and a banner it has shown counts here too."""
    if isinstance(theirs, dict) and (theirs.get("updated_at") or "") > (_stored().get("updated_at") or ""):
        set_setting(KEY, json.dumps({"updated_at": theirs["updated_at"], **_clean(theirs)}))
    _take("real", their_day, their_seen)
    for depot in SIM_DEPOTS:
        d = their_depots.get(depot) if isinstance(their_depots, dict) else None
        if isinstance(d, dict):
            _take(depot, d.get("banner_day"), d.get("seen"))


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


def _streak(rows, sign):
    n = 0
    while n < len(rows) and sign * rows[-1 - n][1] > 0:
        n += 1
    return n


def _comeback(rows):
    """(days, loss) of the run of losing days that the last day made up completely, else None."""
    days = _streak(rows[:-1], -1)
    loss = round(sum(c for _, c, _ in rows[-1 - days:-1]), 2)
    usual = median(abs(c) for _, c, _ in rows[-1 - LONG_AGO:-1]) if days >= 2 else 0
    if days < 2 or rows[-1][1] < -loss or -loss <= DIP * usual:
        return None
    return days, loss


def _best_month(rows):
    """Sum of the month that ended with the last day, if no full month before it was as good."""
    day = rows[-1][0]
    after = day + timedelta(days=1)
    while not is_trading_day(after):
        after += timedelta(days=1)
    if after.month == day.month:
        return None
    sums = {}
    for d, c, _ in rows:
        sums[d.year, d.month] = sums.get((d.year, d.month), 0.0) + c
    months = [round(v, 2) for v in sums.values()][1:]   # the first month of a history is rarely a full one
    if len(months) < 3 or months[-1] <= 0 or months[-1] <= max(months[:-1]):
        return None
    return months[-1]


def occasions(points, today):
    """Everything there is to say about the last completed trading day, the biggest first. A tie is no record."""
    rows = trading_days(points, today)
    if not rows or rows[-1][0] != last_completed(today):
        return []
    day, change, profit = rows[-1]
    if not change:
        return []
    sign = 1 if change > 0 else -1
    tone = "win" if sign > 0 else "loss"
    long = len(rows) >= MIN_DAYS
    base = {"tone": tone, "date": day.isoformat(), "change": change, "profit": round(profit, 2)}
    found = []

    def add(kind, **more):
        found.append({**base, "kind": kind, **more})

    def best(days, at_least):
        return len(days) >= at_least and all(sign * change > sign * c for _, c, _ in days[:-1])

    record = long and best(rows, MIN_DAYS)
    if record:
        add("record")
    if sign > 0 and long:
        high = max(p for _, _, p in rows[:-1])
        top = max(high, 0)
        below = next((i for i, r in enumerate(reversed(rows[:-1])) if r[2] >= top), 0)
        if top > 0 and profit > top and below >= LONG_AGO:
            add("recovered", days=below)
        mark = _mark(top, profit)
        if mark:
            add("mark", mark=mark)
        elif profit > top and not (found and found[-1]["kind"] == "recovered"):
            add("high")
    if long:
        runs = [round(rows[i][2] - (rows[i - RUN][2] if i >= RUN else 0.0), 2) for i in range(RUN - 1, len(rows))]
        if sign * runs[-1] > 0 and all(sign * runs[-1] > sign * r for r in runs[:-1]):
            add("run", amount=runs[-1], days=RUN)
    if sign > 0:
        comeback = _comeback(rows)
        if comeback:
            add("rebound", days=comeback[0], amount=comeback[1])
    elif long:
        high, worst, older, before = 0.0, 0.0, 0.0, 0.0
        for _, _, p in rows[:-1]:
            high = max(high, p)
            before, older = round(high - p, 2), worst
            worst = max(worst, before)
        drop = round(high - profit, 2)
        # only when the old record falls, not on every further day below it
        if drop > worst and before <= older and high > 0:
            add("drawdown", amount=-drop)
    streak = _streak(rows, sign)
    if streak in STREAKS:
        add("streak", days=streak, amount=round(sum(c for _, c, _ in rows[-streak:]), 2))
    if sign > 0:
        month = _best_month(rows)
        if month is not None:
            add("best_month", amount=month)
    if not record:
        if best([r for r in rows if (r[0].year, r[0].month) == (day.year, day.month)], MIN_MONTH):
            add("month")
        elif best([r for r in rows if r[0].isocalendar()[:2] == day.isocalendar()[:2]], MIN_WEEK):
            add("week")
    return found


def pick(found, cfg):
    """The first occasion that is switched on, with up to two further ones below `more`; None if all are off."""
    on = [o for o in found if cfg[o["tone"]] and f'{o["tone"]}.{o["kind"]}' not in cfg["off"]]
    return {**on[0], "more": on[1:1 + MAX_MORE]} if on else None


def day_ranges(intraday, today):
    """(profits of today, [swing of each earlier day]) from intraday points; a day starts at the close before it."""
    days = {}
    for p in intraday:
        days.setdefault(p["date"][:10], []).append(p["profit"])
    ranges, now, before = [], [], None
    for key in sorted(days):
        values = days[key]
        if before is not None:
            span = [before, *values]
            if key == today.isoformat():
                now = values
            elif key < today.isoformat():
                ranges.append(round(max(span) - min(span), 2))
        before = values[-1]
    return now, ranges


def today_occasions(points, series, ranges, today):
    """What is happening today, the biggest first. series: today's profit so far, the last one now."""
    rows = trading_days(points, today)
    if not is_trading_day(today) or not rows or rows[-1][0] != last_completed(today) or len(series) < 2:
        return []
    base, now = rows[-1][2], series[-1]
    change = round(now - base, 2)
    if not change:
        return []
    sign = 1 if change > 0 else -1
    long = len(rows) >= MIN_DAYS
    low, high = round(min(base, *series) - base, 2), round(max(base, *series) - base, 2)
    head = {"tone": "win" if sign > 0 else "loss", "date": today.isoformat(), "change": change, "profit": round(now, 2), "live": True}
    found = []

    def add(kind, **more):
        found.append({**head, "kind": kind, **more})

    if long and all(sign * change > sign * c for _, c, _ in rows):
        add("record")
    if sign > 0 and long:
        top = max(0, max(p for _, _, p in rows))
        below = next((i for i, r in enumerate(reversed(rows)) if r[2] >= top), 0)
        if top > 0 and now > top and below >= LONG_AGO:
            add("recovered", days=below)
        mark = _mark(top, now)
        if mark:
            add("mark", mark=mark)
        elif now > top and not (found and found[-1]["kind"] == "recovered"):
            add("high")
    if sign > 0:
        comeback = _comeback([*rows, (today, change, now)])
        if comeback:
            add("rebound", days=comeback[0], amount=comeback[1])
    if len(rows) >= MIN_WEEK + 2:
        usual = median(abs(c) for _, c, _ in rows[-LONG_AGO:])
        far = low if sign > 0 else high    # how far it had gone the other way
        if usual > 0 and -sign * far >= usual and sign * (change - far) >= 2 * usual:
            add("turnaround", amount=far)
    swing = round(high - low, 2)
    if len(ranges) >= MIN_RANGES and swing > max(ranges):
        add("swing", amount=swing, days=len(ranges))
    return found


def _spark(points, o):
    """The last days of the profit up to the day of the occasion."""
    values = [round(p["profit"], 2) for p in points if p["date"] < o["date"]][-SPARK:]
    return [*values, o["profit"]]


def _show(points, found, cfg, depot):
    picked = pick(found, cfg)
    if picked:
        _remember((_key(o) for o in [picked, *picked["more"]]), depot)
        picked["spark"] = _spark(points, picked)
    return picked


class _Real:
    def points(self):
        return history.get_portfolio_history().get("points") or []

    def priced(self, day):
        return history.priced_share(day)

    def intraday(self):
        return history.get_portfolio_intraday("1M").get("points") or []


def _source(depot, today):
    if depot == "real":
        return _Real()
    book = SIM_DEPOTS.get(depot)
    try:
        basis = surprise_sim.basis(book)
    except simulation.SimError:   # no bank connected: there is no real-money depot
        return None
    return surprise_sim.Source(book, basis, today) if basis else None


def claim(today=None, depot="real"):
    """What to show now for this depot, or None: once a day the look back at the last trading day, and what happens today
    as soon as it does. Nothing comes twice, whichever window or device asks first."""
    today = today or date.today()
    if depot not in DEPOTS:
        return None
    day_key = _name(DAY_KEY, depot)
    cfg = config()
    if not (cfg["win"] or cfg["loss"]):
        if banner_day(depot) < today.isoformat():
            set_setting(day_key, today.isoformat())
        return None
    source = _source(depot, today)
    points = source.points() if source else []
    if not points:
        return None
    # without prices (offline) the day stays open for a later try
    if banner_day(depot) < today.isoformat() and source.priced(last_completed(today).isoformat()) >= MIN_PRICED:
        with _lock:
            if banner_day(depot) < today.isoformat():
                set_setting(day_key, today.isoformat())
                shown = set(seen(depot))
                found = _show(points, [o for o in occasions(points, today) if _key(o) not in shown], cfg, depot)
                if found:
                    return found
    if not is_trading_day(today):
        return None
    series, ranges = day_ranges(source.intraday(), today)
    found = today_occasions(points, series, ranges, today)
    with _lock:
        shown = set(seen(depot))
        return _show(points, [o for o in found if _key(o) not in shown], cfg, depot)
