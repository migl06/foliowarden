"""The values of the saved AI cards for the phone, which only shows them: calculated here at a sync, never by an AI.

A sync must not fail or wait because of a card: the whole calculation has a time limit, and a card that is late, broken or
too big only loses its own value. Every value carries the time its data were loaded (ms since 1970).
Counterpart: frontend/src/local/kiValues.js."""
import hashlib
import json
import logging
import threading
import time
from concurrent.futures import Future

import dashboards
import ki_dashboard as ki
from i18n import t

log = logging.getLogger("ki_phone")

BUDGET_S = 10                # for all cards together
QUERY_S = 4                  # a card with queries of its own starts no further one after this time
MAX_CARDS = 200
MAX_CARD = 1_000_000         # bytes of JSON; the phone takes 64 MB for the whole package
MAX_TOTAL = 8_000_000
RENEW_S = 30 * 60            # an unchanged depot: younger values are not calculated again ...
SMALL = 300_000              # ... and more than this only goes along once a day
DAY_S = 24 * 3600
REUSE_S = 15 * 60            # data that came too late serve the next sync

_queries = threading.BoundedSemaphore(4)
_loading = {}                # source -> Future of (loaded at, rows)
_lock = threading.Lock()
_size = 0                    # bytes of the last package


class _Late(Exception):
    pass


def _cards():
    """The definitions of all saved AI cards, each one once."""
    found = {}
    for boards in dashboards.view()["depots"].values():
        for board in boards:
            for card in board["cards"]:
                if card["type"] == "ki":
                    found.setdefault(json.dumps(card["ki"], sort_keys=True), card["ki"])
    return list(found.values())


def _fill(source, future):
    try:
        future.set_result((time.time(), ki._reader()(source)))
    except BaseException as e:
        future.set_exception(e)


def _load(source):
    """A source that hangs is waited for by the next sync instead of being asked a second time."""
    with _lock:
        future = _loading.get(source)
        fresh = future and future.done() and getattr(future, "missed", False) and not future.exception() \
            and time.time() - future.result()[0] < REUSE_S
        if future is None or (future.done() and not fresh):
            future = _loading[source] = Future()
            threading.Thread(target=_fill, args=(source, future), daemon=True).start()
        return future


def _needs(spec):
    try:
        return [s for s in ki._sources(spec) if s in ki.TABLES]
    except TypeError:        # a damaged card: the check says so
        return []


def _calculate(spec, load, end):
    """(value, loaded at) of one card. "late": the phone keeps an older value it has."""
    at = [time.time()]
    limit = end

    def read(source):
        left = limit - time.monotonic()
        future = load(source)
        if left <= 0:
            raise _Late
        try:
            loaded, rows = future.result(left)
        except TimeoutError:
            if future.done():
                raise        # the source itself ran into a timeout
            future.missed = True
            raise _Late from None
        at.append(loaded)
        return rows

    own = spec.get("source") == "sql"
    held = False
    try:
        for source in _needs(spec):
            read(source)
        if own:
            held = _queries.acquire(timeout=max(0, end - time.monotonic()))
            if not held:
                raise _Late
            limit = min(end, time.monotonic() + QUERY_S)
        try:
            card = ki.check({**spec, "id": "x"})
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            return {"error": t("kid.broken")}, at[0]
        value = ki.calculate(card, read)
        text = json.dumps(value, default=str)
        if len(text) > MAX_CARD:
            return {"error": t("kid.phone_too_big")}, at[0]
        return json.loads(text, parse_constant=lambda _: None), min(at)
    except ki.AskError as e:
        return {"error": str(e)}, at[0]
    except _Late:
        return {"error": t("kid.phone_late"), "late": True}, at[0]
    except Exception:
        log.exception("KI-Karte fürs Handy nicht berechenbar")
        return {"error": t("kid.unavailable"), "late": True}, at[0]
    finally:
        if held:
            _queries.release()


def values():
    """[{card, saved_at, value}] of all saved AI cards, after BUDGET_S at the latest."""
    end = time.monotonic() + BUDGET_S
    futures, lock = {}, threading.Lock()

    def load(source):        # all cards of one package see the same data
        with lock:
            if source not in futures:
                futures[source] = _load(source)
            return futures[source]

    def one(spec, result):
        try:
            result.set_result(_calculate(spec, load, end))
        except BaseException as e:
            result.set_exception(e)

    jobs = []
    for spec in _cards()[:MAX_CARDS]:
        jobs.append((spec, Future()))
        threading.Thread(target=one, args=jobs[-1], daemon=True).start()
    out, total = [], 0
    for spec, result in jobs:
        try:
            value, at = result.result(max(0, end - time.monotonic()))
        except TimeoutError:
            value, at = {"error": t("kid.phone_late"), "late": True}, time.time()
        except Exception:
            log.exception("KI-Karte fürs Handy nicht berechenbar")
            value, at = {"error": t("kid.unavailable"), "late": True}, time.time()
        size = len(json.dumps(value))
        if total + size > MAX_TOTAL:
            value, size = {"error": t("kid.phone_too_big")}, 0
        total += size
        out.append({"card": spec, "saved_at": int(at * 1000), "value": value})
    return out


def package(theirs, full):
    """What a sync adds to its answer: {} or {"ki_values": {hash, saved_at, late, cards or times}}.

    `theirs` is what the phone says about its values (hash, saved_at, late); an older app says nothing and gets nothing.
    `full`: the depot goes along too. Otherwise prices alone must not cost a calculation and a transfer at every sync, so
    values are renewed every RENEW_S at most, and big ones once a day. `times` instead of `cards`: nothing but the time is new."""
    global _size
    if not isinstance(theirs, dict):
        return {}
    try:
        has = theirs.get("hash")
        saved = theirs.get("saved_at")
        age = time.time() - saved / 1000 if isinstance(saved, (int, float)) else -1
        known = bool(has) and age >= 0           # below zero: the clock was set back
        if not full and known and (age < RENEW_S and theirs.get("late") is not True or age < DAY_S and _size > SMALL):
            return {}
        now = time.time()
        cards = values()
        text = json.dumps([[c["card"], c["value"]] for c in cards], sort_keys=True)
        _size = len(text)
        out = {"hash": hashlib.sha256(text.encode()).hexdigest(), "saved_at": int(now * 1000),
               "late": any(c["value"].get("late") for c in cards)}
        if has == out["hash"]:
            return {"ki_values": {**out, "times": [None if c["value"].get("late") else c["saved_at"] for c in cards]}}
        if not full and known and age < DAY_S and _size > SMALL:
            return {}
        return {"ki_values": {**out, "cards": cards}}
    except Exception:
        log.exception("Werte der KI-Karten fürs Handy fehlen")
        return {}
