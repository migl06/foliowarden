"""Market data for the displays that outlives a restart: old values at once, renewed in the background.

Only inside `with shown() as view:` (the depot's own pages, main.py), and the rates of fx.py. Everything else, above all the
simulation, the MCP servers and the banner, never gets here and fetches as ever. The table is a cache of this PC: it belongs neither into the export for the
phone nor into the stamp of phone_state.py nor into the AI's data catalogue."""
import contextlib
import contextvars
import json
import logging
import threading
import time
import zlib
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import database
import dbaccess
import quiet

logger = logging.getLogger(__name__)

RETRY = 240        # seconds until a failed fetch is tried again
WORKERS = 6
_TABLE = "CREATE TABLE IF NOT EXISTS market_store (key TEXT PRIMARY KEY, time REAL NOT NULL, good INTEGER NOT NULL, data BLOB NOT NULL)"

_view = contextvars.ContextVar("market_view", default=None)
_lock = threading.Lock()
_entries = {}      # database -> {key: Entry}
_busy = {}         # (database, key) -> Event of the fetch under way
_queue = deque()
_workers = 0


class View:
    """What one answer rests on. refreshing: newer values are on their way. old: a value was past its time or missing.
    until: when the first value is past its time. today: values of an earlier day are renewed first instead of afterwards."""

    def __init__(self, today=False):
        self.refreshing = self.old = False
        self.today = today
        self.until = float("inf")


class Entry:
    """good: a real answer. Otherwise the best there is without one (defaults or None), kept so that nobody waits for it again."""

    def __init__(self, value, at, good):
        self.value, self.time, self.good = value, at, good
        self.failed = 0.0


@contextlib.contextmanager
def shown(today=False):
    view = View(today)
    token = _view.set(view)
    try:
        yield view
    finally:
        _view.reset(token)


def current():
    return _view.get()


def showing():
    return current() is not None


def spread(fn, items, workers=WORKERS):
    """[fn(item)] in parallel; the threads know whether this is for a display."""
    items = list(items)
    view = _view.get()

    def one(item):
        token = _view.set(view)
        try:
            return fn(item)
        finally:
            _view.reset(token)

    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, items))


# ---------------------------------------------------------------- the table

def _load(path):
    """All stored entries. Unreadable rows, or no access at all, only mean that the values are fetched."""
    found = {}
    try:
        conn = database.get_connection()
        try:
            conn.execute(_TABLE)
            rows = conn.execute("SELECT key, time, good, data FROM market_store").fetchall()
        finally:
            conn.close()
    except dbaccess.Error as e:
        logger.warning(f"Stored market data not readable: {e}")
        return found
    now = time.time()
    for r in rows:
        try:
            found[r["key"]] = Entry(json.loads(zlib.decompress(r["data"])), min(float(r["time"]), now), bool(r["good"]))
        except (ValueError, TypeError, zlib.error):
            logger.warning(f"Stored market data damaged: {r['key']}")
    return found


def _save(key, entry):
    try:
        data = zlib.compress(json.dumps(entry.value, separators=(",", ":")).encode())
        with quiet.job() as free, contextlib.closing(database.get_connection()) as conn:
            if not free:
                return
            conn.execute(_TABLE)
            conn.execute("INSERT INTO market_store (key, time, good, data) VALUES (?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
                         " time = excluded.time, good = excluded.good, data = excluded.data", (key, entry.time, entry.good, data))
            conn.commit()
    except (dbaccess.Error, TypeError) as e:
        logger.warning(f"Market data not stored: {e}")


def _all():
    path = database.DB_PATH
    with _lock:
        if path not in _entries:
            _entries[path] = _load(path)
        return path, _entries[path]


def forget():
    """What a restart does to the memory."""
    with _lock:
        _entries.clear()


# ---------------------------------------------------------------- reading and fetching

def _fetch(path, entries, key, fetch):
    """fetch() -> (value, good). A failed or empty answer never replaces a good one."""
    token = _view.set(None)      # what is stored rests on fresh values only
    try:
        old = entries.get(key)
        try:
            value, good = fetch()
        except Exception as e:
            logger.warning(f"Fetch failed for {key}: {e}")
            value, good = None, False
        if good:
            entry = Entry(value, time.time(), True)
        else:
            entry = old if old and (old.good or value is None) else Entry(value, 0.0, False)
            entry.failed = time.time()
        entries[key] = entry
        if entry is not old and database.DB_PATH == path:
            _save(key, entry)
    finally:
        _view.reset(token)
        with _lock:
            done = _busy.pop((path, key), None)
        if done:
            done.set()


def _work():
    global _workers
    while True:
        with _lock:
            if not _queue:
                _workers -= 1
                return
            job = _queue.popleft()
        try:
            _fetch(*job)
        except Exception as e:
            logger.warning(f"Background fetch failed for {job[2]}: {e}")


def _claim(path, key):
    """(event, mine): mine if nobody else fetches this key now."""
    with _lock:
        if (path, key) in _busy:
            return _busy[path, key], False
        event = _busy[path, key] = threading.Event()
        return event, True


def _renew(path, entries, key, fetch):
    global _workers
    if not _claim(path, key)[1]:
        return
    with _lock:
        _queue.append((path, entries, key, fetch))
        start = _workers < WORKERS
        _workers += start
    if start:      # daemon: a slow network does not hold up the end of the server
        threading.Thread(target=_work, daemon=True, name="market-store").start()


def _of_earlier_day(entry, ttl):
    now = time.time()
    return entry.good and now - entry.time > ttl and now - entry.failed > RETRY and date.fromtimestamp(entry.time) != date.today()


def get(kind, name, ttl, fetch, enough=None):
    """The stored value of `name`, for a display. Past `ttl` seconds, or if enough(value) says no, it is renewed in the background
    and view.refreshing is set. Only what was never asked for is waited for, and with view.today what is of an earlier day."""
    view = _view.get() or View()
    path, entries = _all()
    key = f"{kind}:{name}"
    entry = entries.get(key)
    if entry is None:
        event, mine = _claim(path, key)
        if mine and key not in entries:
            _fetch(path, entries, key, fetch)
        elif mine:                 # another request was just done with it
            with _lock:
                _busy.pop((path, key), None)
            event.set()
        else:
            event.wait()
        entry = entries[key]
    elif view.today and _of_earlier_day(entry, ttl):
        event, mine = _claim(path, key)
        if mine:
            _fetch(path, entries, key, fetch)
        else:
            event.wait()
        entry = entries[key]
    fits = entry.good and (enough is None or enough(entry.value))
    if not fits or time.time() - entry.time > ttl:
        view.old = True
        if time.time() - entry.failed > RETRY:
            _renew(path, entries, key, fetch)
            view.refreshing = True
        elif (path, key) in _busy:
            view.refreshing = True
    view.until = min(view.until, entry.time + ttl)
    return entry.value


def renew_now(kind, name, fetch, enough):
    """Renews a value that is known to be outdated and waits for it; a fetch under way will do if enough(value) says yes.
    False if there was no good answer: then the old value stays."""
    path, entries = _all()
    key = f"{kind}:{name}"
    began = time.time()
    event, mine = _claim(path, key)
    if not mine:
        event.wait()
        entry = entries.get(key)
        if entry and entry.good and enough(entry.value):
            return True
        event, mine = _claim(path, key)
    if mine:
        _fetch(path, entries, key, fetch)
    else:
        event.wait()
    entry = entries.get(key)
    return bool(entry and entry.good and entry.failed < began)


def peek(kind, name):
    entry = _all()[1].get(f"{kind}:{name}")
    return entry.value if entry and entry.good else None
