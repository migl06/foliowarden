"""Under which name the browser reaches the app, and in what kind of window it opens. Stored in app.json of the data folder.

The server only listens on this computer. The name is just what the browser shows; besides localhost and 127.0.0.1 exactly
this one name is accepted (see main.py). Names under .localhost always mean this computer. Any other name only counts while
/etc/hosts points it here, so that nobody outside can ever aim it at another machine or back.
"""
import functools
import ipaddress
import json
import os
import re
import shutil

import paths

DEFAULT_HOST = "foliowarden.localhost"
ALWAYS = ("localhost", "127.0.0.1")
WINDOWS = ("app", "browser")           # own window without address bar, or the default browser
APP_BROWSERS = ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome", "brave", "brave-browser",
                "microsoft-edge-stable", "vivaldi-stable", "vivaldi")
HOSTS_FILE = "/etc/hosts"
_LABEL = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"


def _name(value):
    """The name in its plain form, or None if it is none (no wildcard, port, scheme or IP address)."""
    name = str(value or "").strip().lower().rstrip(".")
    if len(name) > 253 or not re.fullmatch(rf"{_LABEL}(\.{_LABEL})*", name) or name.rsplit(".", 1)[-1].isdigit():
        return None
    return name


def load():
    try:
        with open(paths.app_config_path(), encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data, dict)
    except (OSError, ValueError, AssertionError):
        data = {}
    window = data.get("window")
    return {"host": _name(data.get("host")) or DEFAULT_HOST, "window": window if window in WINDOWS else WINDOWS[0]}


@functools.lru_cache(maxsize=4)
def _hosts_names(path, mtime):
    """Names that the hosts file points to this computer and nowhere else."""
    here, elsewhere = set(), set()
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            words = line.split("#", 1)[0].split()
            if len(words) < 2:
                continue
            try:
                local = ipaddress.ip_address(words[0].split("%")[0]).is_loopback
            except ValueError:
                continue
            (here if local else elsewhere).update(w.lower() for w in words[1:])
    return frozenset(here - elsewhere)


def points_here(name):
    if name == "localhost" or name.endswith(".localhost"):
        return True
    try:
        return name in _hosts_names(HOSTS_FILE, os.stat(HOSTS_FILE).st_mtime_ns)
    except OSError:
        return False


def active_host():
    """The configured name, or localhost while the name does not lead to this computer."""
    host = load()["host"]
    return host if points_here(host) else "localhost"


def allowed_hosts():
    return list(dict.fromkeys((*ALWAYS, active_host())))


def origins(port, dev_port=5173):
    """The pages that may write: the app itself under its names, and the Vite dev server on localhost."""
    return [f"http://{h}:{port}" for h in allowed_hosts()] + [f"http://{h}:{dev_port}" for h in ALWAYS]


def url(port, host=None):
    return f"http://{host or active_host()}:{port}/"


def save(host=None, window=None):
    """Writes what is given; ValueError with a text for the user if it cannot be used."""
    cfg = load()
    if host is not None:
        name = _name(host)
        if not name:
            raise ValueError("Bitte nur einen Namen eingeben, z. B. depot.localhost (ohne http://, Port oder *).")
        if not points_here(name):
            raise ValueError(f"„{name}“ zeigt nicht auf diesen Rechner. Namen auf .localhost gehen sofort. Für jeden anderen muss "
                             f"zuerst die Zeile „127.0.0.1 {name}“ in /etc/hosts stehen (braucht Administratorrechte).")
        cfg["host"] = name
    if window is not None:
        if window not in WINDOWS:
            raise ValueError("Fenster: app oder browser")
        cfg["window"] = window
    paths.write_private(paths.app_config_path(), json.dumps(cfg))
    return cfg


def app_browser():
    """A Chromium-like browser that can show the app in a window of its own, or None."""
    return next((found for found in map(shutil.which, APP_BROWSERS) if found), None)
