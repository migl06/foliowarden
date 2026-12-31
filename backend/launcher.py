"""Opens the running app and changes its address and window from the command line (used by foliowarden.sh and windows.py).

    python backend/launcher.py open                      opens the app
    python backend/launcher.py url                       prints the address in use
    python backend/launcher.py address [name]            shows or sets the name, e.g. depot.localhost
    python backend/launcher.py window [app|browser]      shows or sets the window
"""
import os
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import appconfig  # noqa: E402
import browser_store  # noqa: E402
import paths  # noqa: E402
import system  # noqa: E402
from i18n import t  # noqa: E402


def port():
    return int(os.environ.get("DEPOTLIVE_PORT") or 8642)


def server_accepts(host):
    """A server started before the name was set (or before this version) turns it down."""
    req = urllib.request.Request(f"http://127.0.0.1:{port()}/api/app", headers={"Host": f"{host}:{port()}"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5):
            return True
    except urllib.error.HTTPError as e:
        return e.code == 401      # locked with a password (applock.py), but the name is fine
    except OSError:
        return False


def address():
    host = appconfig.active_host()
    return appconfig.url(port(), host if host == "localhost" or server_accepts(host) else "localhost")


def handover_pending():
    """Views saved in the browser belong to the address used so far, localhost. Until a copy lies in the data folder, the
    default browser is sent there once: the page stores the copy and moves on to the new address."""
    return browser_store.pending()


def command():
    """The command that opens the app."""
    url = address()
    if url != appconfig.url(port(), "localhost") and handover_pending():
        return [system.OPENER, appconfig.url(port(), "localhost") + "?uebernehmen=1"]
    browser = appconfig.app_browser() if appconfig.load()["window"] == "app" else None
    return [browser, f"--app={url}"] if browser else [system.OPENER, url]


def open_app():
    cmd = command()
    for attempt in (cmd, [system.OPENER, cmd[-1].removeprefix("--app=")]):
        try:
            system.start_detached(attempt, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return 0
        except OSError:
            continue
    print(t("run.no_browser", url=address()))
    return 1


def main(argv):
    what, value = (argv + [None, None])[:2]
    if what == "open":
        return open_app()
    if what == "url":
        print(address())
        return 0
    if what not in ("address", "window"):
        print(__doc__)
        return 2
    if value is not None:
        try:
            appconfig.save(**{"host" if what == "address" else "window": value})
        except ValueError as e:
            print(e)
            return 1
    cfg = appconfig.load()
    if what == "address":
        print(t("run.address", url=appconfig.url(port(), cfg["host"]), port=port()))
        if not appconfig.points_here(cfg["host"]):
            print(t("run.address_elsewhere", host=cfg["host"]))
    else:
        browser = appconfig.app_browser()
        print(t("run.window_own" if cfg["window"] == "app" else "run.window_browser"))
        if cfg["window"] == "app" and not browser:
            print(t("run.no_app_browser"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
