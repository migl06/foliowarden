"""Small surprises: the banner about today while it happens or about the last completed trading day and the settings of banner and sayings
(port: frontend/src/local/surprise.js - keep both in sync; the sayings are in frontend/src/sprueche.json).

The day's gain is the change of the profit (value minus net deposits), so deposits and withdrawals never count.
settings: surprise_config = {"updated_at", "win", "loss", "quotes", "own": [{"text", "sprache"}], "hidden": [text], "off": [event]},
surprise_banner_day = last day the look back at the day before was used up on this PC,
surprise_seen = ["<date>:<tone>.<kind>"] of what this PC has shown, so that nothing comes twice in any window,
surprise_events = {depot: [event with its content and "day", the day it was shown]}, only of today. PC and phone exchange it,
so that each of them shows the same event once and on the same day, whatever its own prices say by then. An event of the real depot
is in the chosen currency (converted.py) and keeps it: "currency", and "day" then reads "2026-12-31 CHF". An older app takes that
for another day and leaves the event out, instead of showing the amount in euro.
The settings count for all depots. Day and seen are kept per depot: the real one under these names, the Sim-Depots
(sim, regel, live) with their name appended. They never leave the device."""
import json
import threading
import time
from datetime import date, datetime, timedelta
from statistics import median

import converted
import currency
import history
import simulation
import surprise_sim
from database import get_positions, get_setting, set_setting
from trading_calendar import is_trading_day
from watchlists import now_iso

KEY = "surprise_config"
DAY_KEY = "surprise_banner_day"
SEEN_KEY = "surprise_seen"
EVENTS_KEY = "surprise_events"
MAX_EVENTS = 20      # of one day and depot
BARS_TTL = 300       # hourly prices: the banner is looked for after every price update, but they are not fetched each time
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
NEEDS = {"mark": ("mark",), "recovered": ("days",), "run": ("amount", "days"), "rebound": ("amount", "days"), "drawdown": ("amount",),
         "streak": ("amount", "days"), "best_month": ("amount",), "turnaround": ("amount",), "swing": ("amount", "days")}
MIN_PRICED = 0.9     # share of the value that must rest on real closes (offline the history uses booking prices)
_lock = threading.Lock()
_BARS = {}           # depot -> (time, what it rests on, prices)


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


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and -1e15 < v < 1e15


def _is_day(v):
    try:
        return isinstance(v, str) and date.fromisoformat(v).isoformat() == v
    except ValueError:
        return False


def _occasion(raw):
    """One occasion from another device, None if it is broken or this version does not know its kind."""
    if not isinstance(raw, dict) or f'{raw.get("tone")}.{raw.get("kind")}' not in EVENTS or not _is_day(raw.get("date")):
        return None
    needs = ("change", "profit", *NEEDS.get(raw["kind"], ()))
    if not all(_number(raw.get(k)) for k in needs):
        return None
    ccy = {"currency": raw["currency"]} if isinstance(raw.get("currency"), str) and raw["currency"] in currency.CURRENCIES else {}
    return {**{k: raw[k] for k in ("tone", "kind", "date", *needs)}, **ccy, **({"live": True} if raw.get("live") is True else {})}


def _day(o, today):
    return f"{today} {o['currency']}" if o.get("currency") else today


def _event(raw, today):
    """A banner from another device or the store; only one of `today` counts."""
    o = _occasion(raw)
    if not o or raw.get("day") != _day(o, today) or not (o["date"] == today if o.get("live") else o["date"] < today):
        return None
    more, spark = raw.get("more"), raw.get("spark")
    more = [m for m in map(_occasion, more[:MAX_MORE]) if m and m["date"] == o["date"] and m.get("currency") == o.get("currency")] if isinstance(more, list) else []
    spark = spark[-SPARK - 1:] if isinstance(spark, list) and all(map(_number, spark[-SPARK - 1:])) else []
    return {**o, "more": more, "spark": spark, "day": raw["day"]}


def events(today=None):
    """{depot: [banner]} of today, shown here or on another device; this goes to the phone."""
    today = (today or date.today()).isoformat()
    try:
        data = json.loads(get_setting(EVENTS_KEY, "") or "{}")
    except ValueError:
        data = {}
    return _checked(data, today)


def _checked(data, today):
    out = {}
    for depot in DEPOTS:
        rows = data.get(depot) if isinstance(data, dict) else None
        found = [e for e in (_event(r, today) for r in rows[:MAX_EVENTS]) if e] if isinstance(rows, list) else []
        if found:
            out[depot] = list({_key(e): e for e in reversed(found)}.values())[::-1]
    return out


def _add(theirs, today):
    """Keeps what is new among these events. Call with the lock held."""
    mine, new = events(today), False
    for depot, rows in _checked(theirs, today.isoformat()).items():
        known = {_key(e) for e in mine.get(depot, [])}
        rows = [e for e in rows if _key(e) not in known][:MAX_EVENTS - len(known)]
        if rows:
            mine[depot] = mine.get(depot, []) + rows
            new = True
    if new:
        set_setting(EVENTS_KEY, json.dumps(mine))


def news():
    """Changes as soon as there is another event today, so that an open window asks at once. Names no amounts."""
    return " ".join(f"{depot}:{_key(e)}" for depot, rows in events().items() for e in rows)


def merge(theirs, their_events=None, today=None):
    """From a paired phone: the newer settings win, and what it shows today is shown here, too. What an older app says it has
    shown (banner_day, seen, surprise_depots) does not count for this PC."""
    if isinstance(theirs, dict) and (theirs.get("updated_at") or "") > (_stored().get("updated_at") or ""):
        set_setting(KEY, json.dumps({"updated_at": theirs["updated_at"], **_clean(theirs)}))
    with _lock:
        _add(their_events, today or date.today())


def phone_settings(settings, request):
    """The settings for the phone without what only this PC has shown. An older app keeps its own among the settings and
    overwrites them with these: it gets back what it has sent."""
    own = {_name(k, d) for k in (DAY_KEY, SEEN_KEY) for d in DEPOTS} | {EVENTS_KEY}
    out = {k: v for k, v in settings.items() if k not in own}
    depots = request.get("surprise_depots")
    for depot, state in {**(depots if isinstance(depots, dict) else {}), "real": request}.items():
        if depot not in DEPOTS or not isinstance(state, dict):
            continue
        if isinstance(state.get("banner_day"), str):
            out[_name(DAY_KEY, depot)] = state["banner_day"][:10]
        if isinstance(state.get("seen"), list):
            out[_name(SEEN_KEY, depot)] = json.dumps([str(k)[:40] for k in state["seen"][-KEEP_SEEN:]])
    return out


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


def _show(points, found, cfg, depot, today, ccy=None):
    """Picks what this PC has not shown yet and passes it on to the phone. Call with the lock held."""
    shown = set(seen(depot))
    found = [{**o, "currency": ccy} for o in found] if ccy else found
    picked = pick([o for o in found if _key(o) not in shown], cfg)
    if picked:
        _remember((_key(o) for o in [picked, *picked["more"]]), depot)
        picked["spark"] = _spark(points, picked)
        _add({depot: [{**picked, "day": _day(picked, today.isoformat())}]}, today)
    return picked


def _received(cfg, depot, today):
    """What another device shows today and this PC has not shown yet, the look back first."""
    with _lock:
        shown = set(seen(depot))
        for e in sorted(events(today).get(depot, []), key=lambda e: bool(e.get("live"))):
            first = {k: v for k, v in e.items() if k not in ("more", "spark", "day")}
            picked = pick([o for o in [first, *e["more"]] if _key(o) not in shown], cfg)
            if picked:
                _remember((_key(o) for o in [picked, *picked["more"]]), depot)
                if not e.get("live") and banner_day(depot) < today.isoformat():
                    set_setting(_name(DAY_KEY, depot), today.isoformat())
                return {**picked, "spark": e["spark"]}
    return None


def _bars(depot, basis, load):
    """The intraday prices, fetched at most every five minutes (sooner after a booking or if there were none)."""
    hit = _BARS.get(depot)
    if hit and hit[1] == basis and time.time() - hit[0] < (BARS_TTL if hit[2] else 60):
        return hit[2]
    _BARS[depot] = (time.time(), basis, load())
    return _BARS[depot][2]


class _Real:
    def __init__(self):
        self.table = converted.depot()
        self.currency = self.table and self.table.ccy

    def points(self):
        self.last = history.get_portfolio_history(table=self.table).get("points") or []
        return self.last

    def priced(self, day):
        return history.priced_share(day)

    def intraday(self, today):
        basis = (today, self.currency, self.last[-1].get("net_invested"), sorted((p["isin"], p["shares"]) for p in get_positions()))
        found = _bars("real", basis, lambda: history.get_portfolio_intraday("1M", self.table).get("points") or [])
        now = self.last[-1]   # follows the quotes
        if found and found[-1]["date"][:10] == now["date"] == today.isoformat():   # something trades today
            found = [*found, {"date": f"{now['date']}T{datetime.now():%H:%M}", "profit": now["profit"]}]
        return found


class _Sim(surprise_sim.Source):
    currency = None      # the simulation stays in euro

    def intraday(self, today):
        return super().intraday(lambda load: _bars(self.book, (today, self.basis["entries"]), load))


def _basis(depot):
    try:
        return surprise_sim.basis(SIM_DEPOTS[depot])
    except simulation.SimError:   # no bank connected: there is no real-money depot
        return None


def claim(today=None, depot="real"):
    """What to show now for this depot, or None: what the phone shows today, once a day the look back at the last trading day,
    and what happens today as soon as it does. Nothing comes twice on this PC, whichever window asks first."""
    today = today or date.today()
    if depot not in DEPOTS:
        return None
    day_key = _name(DAY_KEY, depot)
    cfg = config()
    if not (cfg["win"] or cfg["loss"]):
        if banner_day(depot) < today.isoformat():
            set_setting(day_key, today.isoformat())
        return None
    basis = depot == "real" or _basis(depot)
    if not basis:
        return None
    found = _received(cfg, depot, today)
    if found:
        return found
    source = _Real() if depot == "real" else _Sim(SIM_DEPOTS[depot], basis, today)
    points = source.points()
    if not points:
        return None
    # without prices (offline) the day stays open for a later try
    if banner_day(depot) < today.isoformat() and source.priced(last_completed(today).isoformat()) >= MIN_PRICED:
        with _lock:
            if banner_day(depot) < today.isoformat():
                set_setting(day_key, today.isoformat())
                found = _show(points, occasions(points, today), cfg, depot, today, source.currency)
                if found:
                    return found
    if not is_trading_day(today):
        return None
    series, ranges = day_ranges(source.intraday(today), today)
    found = today_occasions(points, series, ranges, today)
    with _lock:
        return _show(points, found, cfg, depot, today, source.currency)
