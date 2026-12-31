"""Backups in the settings of the app: list, make, check, put back, and the second place (backup_place.py).

Putting one back happens in the running server. First everything else stops (quiet.py), an AI round of the simulation refuses it. Then
  1. the backup is checked and copied to a file of its own beside the database, with the kind and key of the data folder,
  2. the database as it is now is saved (vor-restore),
  3. SQLite writes the new pages over the old ones in one transaction. Whatever stops it, also a power failure, leaves the old ones.
     Only a database too damaged for that is replaced as a file, and stays beside the new one,
  4. every row is compared, and older tables are brought up to date. If that fails, the backup from step 2 is written back.
Only names from the list are taken, never a path. The password of the app stays the one of today."""
import contextlib
import logging
import os
import time
import urllib.parse
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, SecretStr

import applock
import backup_place
import database
import datakey
import dbaccess
import market_store
import paths
import quiet
import safety
import sim_agent
import simulation
import system
from i18n import t

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/backups")
KEPT = (applock.KEY, applock.WAIT_KEY)      # settings that are not part of what is put back
TABLES = {"positions", "transactions", "settings"}
WRITE_S = 60                                # so long another program may keep the database busy
_DONE = 101                                 # SQLITE_DONE

prepare = None                              # main.py: brings the tables of an older version up to date


class Refused(RuntimeError):
    """With a text for the user."""


# ---------------------------------------------------------------- the list

def _numbers(facts):
    if not facts:
        return {"positions": None, "transactions": None, "sim": None}
    return {"positions": facts["positions"], "transactions": facts["transactions"], "sim": sum(v["count"] for v in facts["ledgers"].values())}


def _facts(path):
    return safety.facts(urllib.parse.quote(path))


def view():
    try:
        now = _facts(database.DB_PATH)
    except dbaccess.Error:      # damaged: one more reason to show the backups
        now = None
    return {"backups": [{"file": b["file"], "time": b["time"].isoformat(timespec="seconds"), "reason": b["reason"], "size": b["size"],
                         "suspect": b["suspect"], **_numbers(b["facts"])} for b in reversed(safety.list_backups())],
            "now": _numbers(now), "place": backup_place.view(), "password": applock.on()}


def _listed(name):
    found = next((b for b in safety.list_backups() if b["file"] == name), None)
    if not found:
        raise HTTPException(status_code=404, detail=t("backups.unknown"))
    return found["path"]


def check(path):
    """{facts, problems} of a backup."""
    if not os.path.getsize(path):
        return {"facts": None, "problems": [t("check.backup_damaged")]}
    found = safety.check_file(path)
    if not found["problems"] and not TABLES <= _tables(path):
        found["problems"].append(t("check.backup_damaged"))
    return found


def _tables(path):
    with contextlib.closing(dbaccess.connect(urllib.parse.quote(path), readonly=True)) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


# ---------------------------------------------------------------- putting one back

def _remove(path):
    for end in ("-journal", "-wal", "-shm", ""):
        if os.path.exists(path + end):
            os.remove(path + end)


def _key(path):
    return dbaccess.key_of(path) if dbaccess.is_encrypted(path) else None


def _write(source, target, **how):
    """The content of one database into another with the same key, in one transaction: all of it or nothing."""
    end = time.monotonic() + WRITE_S

    def step(status, remaining, total):
        if status != _DONE and time.monotonic() > end:
            raise TimeoutError(t("backups.busy"))
    with contextlib.closing(dbaccess.connect(urllib.parse.quote(source), readonly=True)) as src, \
            contextlib.closing(dbaccess.connect(target, **how)) as dst:
        src.backup(dst, pages=1000, progress=step, sleep=0.05)


def _make_ready(path, new):
    """The backup as it is to become, in a file of its own."""
    live = database.DB_PATH
    key = _key(live)
    if _key(path) == key:
        _write(path, paths.ensure_private_file(new), same_as=live)
    else:
        dbaccess.convert(path, new, key)
        dbaccess.compare(path, new)
    kept = {k: database.get_setting(k) for k in KEPT}
    with contextlib.closing(dbaccess.connect(new)) as conn:
        for name, value in kept.items():
            conn.execute("DELETE FROM settings WHERE key = ?", (name,))
            if value is not None:
                conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (name, value))
        conn.commit()
    _sound(new)


def _sound(path):
    with contextlib.closing(dbaccess.connect(urllib.parse.quote(path), readonly=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Refused(t("check.backup_damaged"))


def _save_now():
    """(file with today's state, whether it can be written back). A damaged database cannot be backed up, but kept as a file."""
    live = database.DB_PATH
    try:
        file = safety.backup("vor-restore")
        if file and not safety.check_file(file)["problems"]:
            return file, True
        problem = t("check.backup_broken")
    except (dbaccess.Error, RuntimeError, MemoryError) as e:      # MemoryError: SQLCipher's word for a page it cannot read
        problem = str(e) or type(e).__name__
    log.warning("%s", t("check.not_saved_first", error=problem))
    aside = f"{live}.defekt-{datetime.now():%Y%m%d-%H%M%S}"
    try:
        dbaccess.copy_raw(live, paths.ensure_private_file(aside))
        if dbaccess.fingerprint(aside) != dbaccess.fingerprint(live):
            raise OSError(problem)
    except OSError:
        _remove(aside)
        raise
    return aside, False


def _swap(new, live, aside):
    """In place of a damaged database, which cannot be written to. It is already kept as `aside`."""
    mark = dbaccess.fingerprint(new)
    for end in ("-journal", "-wal"):      # belongs to the damaged one
        if os.path.exists(live + end):
            system.replace(live + end, aside + end)
    system.replace(new, live)
    paths.sync_dir(os.path.dirname(os.path.abspath(live)))
    if dbaccess.fingerprint(live) != mark:
        raise OSError(live)


@contextlib.contextmanager
def _no_round():
    """Refuses while an AI round runs, and lets none begin."""
    simulation.refresh_books()
    with contextlib.ExitStack() as held:
        for book in simulation.BOOKS:
            if book != "regel" and not held.enter_context(sim_agent.round_lock(book)):
                raise quiet.Busy(t("backups.round"))
        yield


def forget():
    """What the server remembers of the database, like a restart."""
    import backtest
    import i18n
    import ki_dashboard
    import ki_phone
    applock._cached = (None, 0.0, None)
    i18n._cached = (None, 0.0, i18n.FALLBACK)
    safety._STATUS_CACHE.update(time=0.0, data=None)
    backtest._STATS_CACHE.update(data=None, time=0.0)
    ki_dashboard._cache.clear()
    ki_phone._loading.clear()
    market_store.forget()


def restore(name):
    """Puts the backup back. Refused, quiet.Busy, OSError, dbaccess.Error: the data is as before, unless the text says otherwise."""
    path, live = _listed(name), database.DB_PATH
    new = live + ".zurueck"
    with quiet.alone(), quiet.no_watcher(), _no_round():
        try:
            _remove(new)
            found = check(path)
            if found["problems"]:
                raise Refused(" ".join(map(str, found["problems"])))
            _make_ready(path, new)      # before the next backup: its rotation may remove this one
            saved, good = _save_now()
            if good:
                _write(new, live)
            try:
                dbaccess.compare(new, live) if good else _swap(new, live, saved)
                _sound(live)
                if prepare:
                    prepare()
            except BaseException as e:
                log.exception("Restored backup not usable")
                _take_back(saved, good, e)
        finally:
            try:
                forget()
            finally:
                _remove(new)
    return {"file": name, "saved": os.path.basename(saved), **_numbers(found["facts"])}


def _take_back(saved, good, error):
    try:
        if not good:
            raise error
        _write(saved, database.DB_PATH)
        dbaccess.compare(saved, database.DB_PATH)
    except Exception as e:
        raise Refused(t("backups.half", error=str(e) or type(e).__name__, file=saved)) from error
    if not isinstance(error, Exception):
        raise error
    raise Refused(t("backups.taken_back", error=str(error) or type(error).__name__)) from error


# ---------------------------------------------------------------- the interface

class Name(BaseModel):
    file: str


class Restore(Name):
    password: SecretStr | None = None      # never shown in a log or an error


class Place(BaseModel):
    folder: str = ""


@contextlib.contextmanager
def _told(key):
    """Errors as an answer with a text."""
    try:
        yield
    except (quiet.Busy, Refused, datakey.Unavailable) as e:
        raise HTTPException(status_code=409, detail=str(e))
    except (OSError, RuntimeError, MemoryError, dbaccess.Error) as e:
        log.exception("Backups: %s", key)
        raise HTTPException(status_code=409, detail=t(key, error=getattr(e, "strerror", None) or str(e) or type(e).__name__))


@router.get("")
def backups_get():
    with _told("backups.failed"):
        return view()


@router.post("")
def backups_make():
    with _told("backups.failed"):
        safety.backup("manuell")
        return view()


@router.post("/check")
def backups_check(body: Name):
    path = _listed(body.file)
    with _told("backups.failed"):
        found = check(path)
        return {"file": body.file, "problems": [str(p) for p in found["problems"]], **_numbers(found["facts"])}


@router.post("/restore")
def backups_restore(body: Restore):
    if applock.on():
        if body.password is None:
            raise HTTPException(status_code=403, detail=t("lock.wrong"))
        applock.check(body.password)
    with _told("backups.unchanged"):
        return restore(body.file)


@router.post("/place")
def backups_place(body: Place):
    try:
        with _told("backups.failed"):
            backup_place.choose(body.folder)
            return view()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
