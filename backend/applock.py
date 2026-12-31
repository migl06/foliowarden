"""The optional password of the app on the PC (on the phone: AppLock.java and frontend/src/local/lock.js, keep them in sync).
Off until the user switches it on; then every way in needs a session.

The server enforces it: while a request brings no valid session, gate() answers 401 to everything but OPEN and the empty pages of
the interface. A session is a random cookie; what it may still do is only known here, in memory, so a restart ends all of them. It ends
  - after N minutes without a click, key or scrolling (the interface reports those, its own reloading does not count),
  - when its last tab is closed, so that opening the app asks again although the server kept running,
  - when anybody locks the app, or the password changes.

What does not come in over HTTP goes on: AI rounds, stops, phone sync, notifications (without amounts, see hide_amounts). The accesses
of other AIs bring tokens of their own. It keeps people at an open computer out, not programs of the same user.

    ./foliowarden.sh password [status|reset|off]      reset: a new password with the recovery code
"""
import asyncio
import getpass
import json
import math
import os
import re
import secrets
import sys
import threading
import time
import unicodedata
from dataclasses import dataclass, field

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, SecretStr
from starlette.routing import Match

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database  # noqa: E402
import datakey  # noqa: E402
import i18n  # noqa: E402
from i18n import t  # noqa: E402

KEY, WAIT_KEY = "app_lock", "app_lock_wait"      # settings: {hash, minutes} and {failed, until}
MINUTES = (1, 5, 15, 30, 60, 0)                  # 0: only at the start
DEFAULT_MINUTES = 5
MIN_LENGTH, MAX_LENGTH = 6, 1024
FREE_TRIES, FIRST_WAIT_S, MAX_WAIT_S = 3, 5, 300
TAB_TIMEOUT_S = 180       # a hidden tab reports about once a minute
RELOAD_S = 10             # so long the last tab may be gone, for a reload
FETCH_S = 600             # so long a fetch from a broker keeps the session: the user is busy in the broker's window or with a TAN
HEADERS = {"Cache-Control": "no-store", "X-App-Locked": "1"}

router = APIRouter(prefix="/api/lock")
OPEN = {("GET", "/api/lock"), ("POST", "/api/lock/login"), ("POST", "/api/lock/reset"), ("GET", "/api/language"), ("POST", "/api/language"),
        ("POST", "/api/heartbeat"),
        ("POST", "/api/ki/chat/tool")}           # called by a program with the token of the running question, never by the page
PAGES = {"/assets", "/{full_path:path}", "/mcp"}  # routes: the interface without data, and the AI access with its own tokens

_cached = (None, 0.0, None)      # database, when, config
_guess = threading.Lock()        # one try at a time
_change = threading.Lock()
_sessions = {}


def _idle_clock():
    """Goes on while the computer sleeps, and nobody can set it back."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) if hasattr(time, "CLOCK_BOOTTIME") else time.monotonic()


def _tab_clock():
    """Stands still while the computer sleeps, as the tabs do."""
    return time.monotonic()


@dataclass
class Session:
    hash: str
    last: float = field(default_factory=lambda: _idle_clock())
    hold: float = 0.0                                # a fetch from a broker is running until then at most
    tabs: dict = field(default_factory=dict)         # tab -> valid until
    alone: float = field(default_factory=lambda: _tab_clock() + TAB_TIMEOUT_S)      # so long it lives without a tab

    def left(self, minutes):
        """Seconds until it locks by itself, None: never."""
        return max(self.last + minutes * 60, self.hold) - _idle_clock() if minutes else None

    def valid(self, cfg):
        now, left = _tab_clock(), self.left(cfg["minutes"])
        return self.hash == cfg["hash"] and (left is None or left > 0) and (self.alone > now or any(x > now for x in list(self.tabs.values())))


# ---------------------------------------------------------------- the setting

def config():
    """{hash, minutes}, or None while no password is set. An unreadable entry counts as a password nobody knows."""
    global _cached
    path = database.DB_PATH
    if _cached[0] == path and time.monotonic() - _cached[1] < 2:      # the command may change it in another process
        return _cached[2]
    text = database.get_setting(KEY) if os.path.exists(path) else None      # asking must not create a depot
    cfg = None
    if text:
        try:
            data = json.loads(text)
            cfg = {"hash": str(data["hash"]), "minutes": data["minutes"] if data["minutes"] in MINUTES else DEFAULT_MINUTES}
        except (ValueError, KeyError, TypeError):
            cfg = {"hash": "", "minutes": DEFAULT_MINUTES}
    _cached = (path, time.monotonic(), cfg)
    return cfg


def _store(cfg):
    global _cached
    database.set_setting(KEY, json.dumps(cfg) if cfg else "")
    _cached = (None, 0.0, None)


def on():
    return config() is not None


async def _config():
    path, at, cfg = _cached
    if path == database.DB_PATH and time.monotonic() - at < 2:
        return cfg
    try:
        return await asyncio.to_thread(config)
    except Exception:
        if path == database.DB_PATH:      # busy for a moment: what was true a moment ago
            return cfg
        raise


# ---------------------------------------------------------------- the password

def _bytes(password):
    return unicodedata.normalize("NFC", password).encode()


def _hash(password):
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ValueError(t("lock.length", n=MIN_LENGTH))
    return Argon2id(salt=secrets.token_bytes(16), length=32, iterations=3, lanes=4, memory_cost=64 * 1024).derive_phc_encoded(_bytes(password))


def _fits(password, cfg):
    from cryptography.exceptions import InvalidKey
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
    try:
        if len(password) > MAX_LENGTH:
            return False
        Argon2id.verify_phc_encoded(_bytes(password), cfg["hash"])
        return True
    except (InvalidKey, ValueError):
        return False


class Wait(Exception):
    def __init__(self, seconds):
        super().__init__(t("lock.wait", n=seconds))
        self.seconds = seconds


def _waiting():
    """(wrong tries so far, seconds until the next one may be made). Kept in the database: a restart does not shorten it."""
    try:
        data = json.loads(database.get_setting(WAIT_KEY, "") or "{}")
        failed, until = int(data.get("failed", 0)), float(data.get("until", 0))
    except (ValueError, TypeError, AttributeError):
        failed, until = 0, 0
    # a clock that was set back must not lock the user out for longer
    return failed, max(0, math.ceil(min(until - time.time(), MAX_WAIT_S)))


def _attempt(check):
    """Runs one try. False: wrong. Wait: too early, nothing was looked at."""
    with _guess:
        failed, left = _waiting()
        if left:
            raise Wait(left)
        if check():
            if failed:
                database.set_setting(WAIT_KEY, "")
            return True
        failed += 1
        pause = min(FIRST_WAIT_S * 2 ** min(failed - FREE_TRIES, 10), MAX_WAIT_S) if failed >= FREE_TRIES else 0
        database.set_setting(WAIT_KEY, json.dumps({"failed": failed, "until": time.time() + pause}))
        return False


def set_password(password, minutes=None):
    """A new password ends every session."""
    old = config()
    _store({"hash": _hash(password), "minutes": minutes if minutes is not None else old["minutes"] if old else DEFAULT_MINUTES})


# ---------------------------------------------------------------- sessions

def _cookie(request):
    return f"foliowarden_session_{request.url.port or 80}"      # cookies do not know ports


def _session(request, cfg):
    token = request.cookies.get(_cookie(request))
    found = _sessions.get(token) if token else None
    if found and not found.valid(cfg):
        _sessions.pop(token, None)
        return None
    return found


def _begin(request, response):
    cfg = config()
    with _change:
        for token, s in list(_sessions.items()):
            if not s.valid(cfg):
                _sessions.pop(token, None)
        token = secrets.token_urlsafe(32)
        _sessions[token] = Session(cfg["hash"])
    response.set_cookie(_cookie(request), token, httponly=True, samesite="strict", path="/")
    return _view(_sessions[token], cfg)


def tab(request, name, bye):
    """From the sign of life of each tab. It never extends the time without use."""
    cfg = _cached[2]
    s = _session(request, cfg) if cfg else None
    if not s or not name:
        return
    if not bye:
        s.tabs[name] = _tab_clock() + TAB_TIMEOUT_S
        s.alone = 0
    elif s.tabs.pop(name, None) and not s.tabs:
        s.alone = _tab_clock() + RELOAD_S


def fetching(request, busy):
    """A fetch from a broker begins or ends."""
    cfg = _cached[2]
    s = _session(request, cfg) if cfg else None
    if s and busy:
        s.hold = _idle_clock() + FETCH_S
    elif s and s.hold:
        s.last, s.hold = _idle_clock(), 0


# ---------------------------------------------------------------- the gate

def _is_open(request):
    path = request.scope["path"]
    if (request.method, path) in OPEN:
        return True
    if path == "/api" or path.startswith("/api/"):
        return False
    route = next((r for r in request.app.router.routes if r.matches(dict(request.scope))[0] != Match.NONE), None)
    return getattr(route, "path", None) in PAGES


async def gate(request, call_next):
    """Middleware behind key_page.gate, which answers while the database cannot be opened at all."""
    import key_page
    if key_page.closed():
        return await call_next(request)
    try:
        cfg = await _config()
    except Exception:
        if _is_open(request):
            return await call_next(request)
        return JSONResponse({"detail": t("common.failed")}, status_code=503, headers={"Cache-Control": "no-store"})
    if not cfg:
        return await call_next(request)
    if not _is_open(request) and not _session(request, cfg):
        return JSONResponse({"detail": t("lock.locked")}, status_code=401, headers=HEADERS)
    response = await call_next(request)
    if request.scope["path"].startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# ---------------------------------------------------------------- the interface

class Password(BaseModel):
    password: SecretStr      # never shown in a log or an error


class Change(Password):
    old: SecretStr


class Reset(Password):
    code: SecretStr


class After(BaseModel):
    minutes: int


def _view(session, cfg):
    left = session.left(cfg["minutes"]) if session and cfg else None
    return {"on": bool(cfg), "locked": bool(cfg) and not session, "minutes": cfg["minutes"] if cfg else DEFAULT_MINUTES,
            "remaining": None if left is None else round(left, 1), "choices": MINUTES, "min_length": MIN_LENGTH}


def _answer(fn, *args):
    try:
        return fn(*args)
    except Wait as e:
        raise HTTPException(status_code=429, detail=str(e), headers={"Retry-After": str(e.seconds)})
    except datakey.Unavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def check(password):
    """HTTPException unless it is the password of the app. A wrong one counts as a try."""
    cfg = config()
    if not cfg:
        raise HTTPException(status_code=409, detail=t("lock.is_off"))
    if not _answer(_attempt, lambda: _fits(password.get_secret_value(), cfg)):
        raise HTTPException(status_code=403, detail=t("lock.wrong"))
    return cfg


def _has_code():
    try:
        return datakey.recovery_state(database.DB_PATH)["recovery"]
    except datakey.Unavailable:
        return False


@router.get("")
def state(request: Request):
    cfg = config()
    return JSONResponse({**_view(_session(request, cfg) if cfg else None, cfg), "code": _has_code()}, headers={"Cache-Control": "no-store"})


@router.post("/login")
def login(body: Password, request: Request, response: Response):
    check(body.password)
    return _begin(request, response)


@router.post("/reset")
def reset(body: Reset, request: Request, response: Response):
    """Forgotten: a new password with the recovery code."""
    if not config():
        raise HTTPException(status_code=409, detail=t("lock.is_off"))
    _answer(reset_with_code, body.code.get_secret_value(), body.password.get_secret_value())
    return _begin(request, response)


@router.post("/on")
def switch_on(body: Password, request: Request, response: Response):
    if config():
        raise HTTPException(status_code=409, detail=t("lock.is_on"))
    _answer(set_password, body.password.get_secret_value())
    return _begin(request, response)


@router.post("/off")
def switch_off(body: Password):
    check(body.password)
    _store(None)
    _sessions.clear()
    return _view(None, None)


@router.post("/password")
def change(body: Change, request: Request, response: Response):
    check(body.old)
    _answer(set_password, body.password.get_secret_value())
    return _begin(request, response)


@router.post("/minutes")
def minutes(body: After, request: Request):
    cfg = config()
    if not cfg or body.minutes not in MINUTES:
        raise HTTPException(status_code=400, detail=t("common.failed"))
    _store({**cfg, "minutes": body.minutes})
    return _view(_session(request, config()), config())


@router.post("/activity")
def activity(request: Request):
    """A click, a key or scrolling."""
    cfg = config()
    s = _session(request, cfg) if cfg else None
    if s:
        s.last = _idle_clock()
    return _view(s, cfg)


@router.post("/now")
def now():
    """Locks every window, also in other browsers."""
    _sessions.clear()
    return {"locked": on()}


def reset_with_code(code, password):
    hashed = _hash(password)      # first: a new password that is too short must not cost a try
    if not _attempt(lambda: datakey.is_recovery_code(database.DB_PATH, code)):
        raise ValueError(t("key.code_wrong"))
    _store({"hash": hashed, "minutes": config()["minutes"] if config() else DEFAULT_MINUTES})


# ---------------------------------------------------------------- notifications

_PLAIN = r"\d+(?:[.,'’]\d+)*"
_NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|" + _PLAIN)
_KEPT = re.compile(r"\d{4}-\d\d-\d\d(?!\d)|\d\d[./]\d\d[./]\d{4}(?!\d)|\d\d/\d\d(?![\d/])|\d\d?:\d\d(?!\d)|" + _PLAIN + r"(?=[ \u00a0\u202f]*%)")
_KEPT_DE = re.compile(r"[0-3]\d\.[01]\d\.(?!\d)")      # 05.11. in German only, elsewhere it could be an amount


def hide_amounts(text):
    """Every number but percentages, dates and times becomes dots: rather one too many than an amount on the screen."""
    german, out, at, text = i18n.current() == "de", [], 0, str(text)
    while found := _NUMBER.search(text, at):
        kept = _KEPT.match(text, found.start()) or german and _KEPT_DE.match(text, found.start())
        out += [text[at:found.start()], kept[0] if kept else "•••"]
        at = (kept or found).end()
    return "".join(out) + text[at:]


def for_notification(alerts):
    """Alerts as they may appear outside the app."""
    try:
        if not on():
            return alerts
    except Exception:      # not known: rather without
        pass
    return [{**a, "title": hide_amounts(a["title"]), "message": hide_amounts(a["message"])} for a in alerts]


# ---------------------------------------------------------------- command line

def _new_password():
    first = getpass.getpass(t("lock.new") + ": ")
    if first != getpass.getpass(t("lock.repeat") + ": "):
        raise ValueError(t("lock.differ"))
    return first


def main(argv):
    action = argv[0] if len(argv) == 1 else "" if argv else "status"
    try:
        if action == "status":
            print(t("lock.is_on" if on() else "lock.is_off"))
        elif action not in ("reset", "off"):
            print(__doc__)
            return 2
        elif not on():
            print(t("lock.is_off"))
        elif action == "off":
            if not _attempt(lambda: _fits(getpass.getpass(t("lock.password") + ": "), config())):
                raise ValueError(t("lock.wrong"))
            _store(None)
            print(t("lock.is_off"))
        else:
            if _has_code():
                reset_with_code(input(t("key.code_label") + ": "), _new_password())
            else:      # nothing to prove it with; whoever may run this could also change the database
                print(t("lock.no_code"))
                set_password(_new_password())
                database.set_setting(WAIT_KEY, "")
            print(t("lock.changed"))
    except (KeyboardInterrupt, EOFError):
        print()
        return 1
    except (ValueError, Wait, datakey.Unavailable) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
