"""Is there a newer release? Only asked on request, or once a week if the user switched that on (frontend/src/local/updateCheck.js
is the same for the phone - keep both in sync). Nothing is downloaded or installed."""
import json
import os
import re
import threading
import time
import urllib.request

import paths
from database import get_setting, set_setting

LATEST = "https://api.github.com/repos/migl06/foliowarden/releases/latest"
RELEASE = "https://github.com/migl06/foliowarden/releases/tag/v"   # the link is built here, never taken from the answer
KEY = "update_check"
DAY, WEEK, TIMEOUT = 86400, 7 * 86400, 5

_asking, _writing = threading.Lock(), threading.Lock()


def version(text):
    """(major, minor, patch), or None for anything else."""
    m = re.fullmatch(r"v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})", text, re.ASCII) if isinstance(text, str) else None
    return tuple(int(n) for n in m.groups()) if m else None


def installed():
    try:
        with open(os.path.join(paths.ROOT, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, UnicodeError):
        return ""


def _state():
    try:
        state = json.loads(get_setting(KEY) or "{}")
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def _keep(**changes):
    with _writing:
        set_setting(KEY, json.dumps({**_state(), **changes}))


def _fetch():
    with urllib.request.urlopen(LATEST, timeout=TIMEOUT) as r:
        return r.read(1_000_000)


def _recent(at, span):
    # a time in the future comes from a clock that was wrong and holds nothing back
    return isinstance(at, (int, float)) and 0 <= time.time() - at < span


def _due(state):
    return state.get("weekly") is True and not _recent(state.get("checked"), WEEK) and not _recent(state.get("tried"), DAY)


def check():
    """Asks now."""
    now = time.time()
    _keep(tried=now, failed=True)          # first, so that whatever goes wrong counts as a try
    try:
        answer = json.loads(_fetch())
    except Exception:                      # offline, refused, not JSON: what was known before stays
        return
    found = version(answer.get("tag_name")) if isinstance(answer, dict) else None
    if found:
        _keep(latest=".".join(map(str, found)), checked=now, failed=False)
    else:
        _keep(latest=None)


def view():
    """What the interface shows; asks first if the weekly check is due."""
    if _due(_state()) and _asking.acquire(blocking=False):
        try:
            if _due(_state()):
                check()
        finally:
            _asking.release()
    state, here = _state(), installed()
    mine, latest = version(here), version(state.get("latest"))
    text = ".".join(map(str, latest)) if latest else None
    newer = bool(mine and latest and latest > mine)
    if newer:
        status = "newer"
    elif not state.get("tried"):
        status = "none"
    else:
        status = "current" if mine and latest and not state.get("failed") else "unknown"
    return {"installed": here, "weekly": state.get("weekly") is True, "latest": text, "status": status, "newer": newer,
            "url": RELEASE + text if newer else None}


def set_weekly(on):
    _keep(weekly=bool(on))
    return view()


def check_now():
    with _asking:
        check()
    return view()
