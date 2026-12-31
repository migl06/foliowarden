"""Makes room for putting a backup back (backups.py): meanwhile nothing else in the server or beside it works with the data.

Whatever uses the data in the server runs as a job: every request (Middleware), the workers of scheduler.py, a sync with a phone and
the stored market data. alone() takes no new ones and waits for those under way. The watcher of the simulation is a process of its own
and holds a file lock; an AI round has one already (sim_agent.round_lock)."""
import contextlib
import html
import threading

from starlette.responses import HTMLResponse, JSONResponse

import database
import paths
import system
from i18n import t

WAIT_S = 20      # so long alone() waits for what is under way

_cond = threading.Condition()
_jobs = 0
_closed = None   # what everybody else is told meanwhile. Written before: the language is in the database


class Busy(RuntimeError):
    """Something else is working with the data. With a text for the user."""


class Closed(RuntimeError):
    """A backup is being put back. With a text for the user."""


@contextlib.contextmanager
def job():
    """Yields False if the work must not begin now."""
    global _jobs
    with _cond:
        free = not _closed
        _jobs += free
    try:
        yield free
    finally:
        if free:
            with _cond:
                _jobs -= 1
                _cond.notify_all()


@contextlib.contextmanager
def alone(own=1):
    """own: the jobs the caller itself runs in, one for a request. Busy if the others do not end in time."""
    global _closed
    text = t("backups.closed")
    with _cond:
        if _closed:
            raise Busy(text)
        _closed = text
    try:
        with _cond:
            free = _cond.wait_for(lambda: _jobs <= own, WAIT_S)
        if not free:
            raise Busy(t("backups.busy"))
        yield
    finally:
        with _cond:
            _closed = None


class Middleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        with job() as free:
            if free:
                return await self.app(scope, receive, send)
        await _refusal(scope, _closed or "")(scope, receive, send)


def _refusal(scope, text):
    headers = {"Cache-Control": "no-store", "Retry-After": "3"}
    accept = dict(scope["headers"]).get(b"accept", b"")
    if scope["method"] == "GET" and b"text/html" in accept:
        return HTMLResponse(f"<!doctype html><meta charset=utf-8><p>{html.escape(text)}</p>", 503, {**headers, "Refresh": "3"})
    return JSONResponse({"detail": text}, 503, headers)


# ---------------------------------------------------------------- the watcher, another process

@contextlib.contextmanager
def _locked(**how):
    with open(paths.ensure_private_file(paths.restore_lock_path(database.DB_PATH)), "a") as f:
        system.lock(f, **how)
        yield


def watching():
    """For the watcher while it works. Waits until a backup is back."""
    return _locked(shared=True)


@contextlib.contextmanager
def no_watcher():
    """For putting a backup back."""
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(_locked(wait=False))
        except BlockingIOError:
            raise Busy(t("backups.round"))
        yield
