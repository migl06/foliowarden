"""
Wakes the laptop for the AI round, only if there is one, and puts it back to sleep afterwards.

foliowarden-wake.timer runs `--plan` after login and every hour. It sets one wake-up (a transient timer with WakeSystem=true) two
minutes before the next round that will really take place: a simulation is running and an exchange is open then, or a failed
round is to be repeated. No round, no wake-up.
The wake-up starts this script without --plan. If the laptop was already on, it does nothing. If it slept, also with the lid
closed, it is kept awake until the round (foliowarden-sim.timer) is done and sleeps again, unless somebody uses it by then.

It cannot start a laptop that is switched off: the disk encryption asks for the password at boot.

Manually:  .venv/bin/python backend/sim_wake.py [--plan | --at HH:MM | --test]     (--test: no round, only wake and sleep again)
"""
import contextlib
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta

BACKEND = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BACKEND)

import appinfo
import database  # noqa: E402
import rulebook  # noqa: E402
import simulation  # noqa: E402

JUST_WOKEN_S = 120       # a resume this shortly before the start was the timer's
NETWORK_WAIT_S = 90
MIN_BATTERY_PCT = 15
SOON_S = 35 * 60         # a repetition due within this time is waited for
MAX_AWAKE_S = 75 * 60
UNITS = tuple(f"{app}-{job}.service" for app in ("foliowarden", "depotlive") for job in ("sim", "simwatch"))      # the old name until install.py has run
INHIBIT = ["systemd-inhibit", "--what=sleep:idle:handle-lid-switch", "--mode=block", f"--who={appinfo.NAME}", "--why=KI-Runde läuft"]


def log(text):
    print(text, flush=True)


# ---------------------------------------------------------------- state of the laptop

def _out(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def last_resume():
    """Unix time of the last resume from sleep, None if there was none since the start or the last event was going to sleep."""
    hits = re.findall(r"^(\d+\.\d+) .*PM: suspend (entry|exit)", _out("journalctl", "-k", "-b", "-o", "short-unix", "--no-pager"), re.M)
    return float(hits[-1][0]) if hits and hits[-1][1] == "exit" else None


def lid_open():
    for path in glob.glob("/proc/acpi/button/lid/*/state"):
        with open(path) as f:
            return "open" in f.read()
    return True


def battery_low():
    for d in glob.glob("/sys/class/power_supply/BAT*"):
        try:
            with open(f"{d}/capacity") as c, open(f"{d}/status") as s:
                return s.read().strip() == "Discharging" and int(c.read()) < MIN_BATTERY_PCT
        except (OSError, ValueError):
            pass
    return False


def seconds_without_input():
    """How long nobody has touched keyboard or mouse (X server), None if unknown."""
    class Info(ctypes.Structure):
        _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                    ("since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("mask", ctypes.c_ulong)]
    try:
        x, xss = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXss.so.1")
        x.XOpenDisplay.restype = ctypes.c_void_p
        display = x.XOpenDisplay(None)
        if not display:
            return None
        x.XDefaultRootWindow.argtypes = x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Info)]
        info = Info()
        ok = xss.XScreenSaverQueryInfo(display, x.XDefaultRootWindow(display), ctypes.byref(info))
        x.XCloseDisplay(display)
        return info.idle / 1000 if ok else None
    except (OSError, AttributeError):
        return None


def untouched(started, lid_was_open):
    """True only if surely nobody has used the laptop since the wake-up. In doubt it stays on."""
    if lid_open() and not lid_was_open:
        return False
    idle = seconds_without_input()
    return idle is not None and idle >= time.monotonic() - started


def online():
    return subprocess.run(["nm-online", "-q", "-t", str(NETWORK_WAIT_S)]).returncode == 0


def busy():
    states = _out("systemctl", "--user", "show", "-p", "ActiveState", "--value", *UNITS).split()
    return any(s in ("active", "activating") for s in states)


def round_running():
    import sim_agent
    return busy() or any(sim_agent.round_running(b) for b in simulation.BOOKS if b != "regel")


# ---------------------------------------------------------------- the round

def pending_at():
    """When a failed round is to be repeated today, else None."""
    try:
        p = json.loads(database.get_setting("sim_agent_retry", "") or "{}")
        return datetime.fromisoformat(p["not_before"]) if p.get("date") == simulation._today().isoformat() else None
    except (ValueError, KeyError):
        return None


def next_watch(at):
    """The watcher repeats rounds, every full quarter of an hour: the first one that finds the round due."""
    at = at.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return at + timedelta(minutes=-at.minute % 15)


def simulation_running():
    for book in simulation.BOOKS:
        if book != "regel":
            with simulation.use_book(book), contextlib.closing(simulation._conn()) as conn:
                if simulation._active_state(simulation._load(conn), required=False):
                    return True
    return False


def next_needed(after):
    """The next round after `after` that will really take place, None if there is none."""
    import sim_agent
    if not rulebook.current() or not simulation_running():
        return None
    due = pending_at()
    if due:
        again = next_watch(max(due, after))
        if simulation.any_market_open(again):
            return again
    at = sim_agent.next_round(after)
    return datetime.fromisoformat(at) if at else None


def plan(after=None):
    """Exactly one wake-up, for the next round that is needed."""
    now = simulation._now()
    at = next_needed(max(after or now, now))
    wake = at - timedelta(minutes=2) if at else None
    if wake and wake <= now:
        return   # about to start, the wake-up for it is set or no longer needed
    unit = f"foliowarden-wake-{wake:%Y%m%d-%H%M}" if wake else None
    old = re.findall(r"^((?:foliowarden|depotlive)-wake-\d{8}-\d{4})\.timer", _out("systemctl", "--user", "list-units", "--plain", "--no-legend",
                                                                               "foliowarden-wake-*.timer", "depotlive-wake-*.timer"), re.M)
    for name in old:
        if name != unit:
            subprocess.run(["systemctl", "--user", "stop", f"{name}.timer"])
    if unit and unit not in old:
        subprocess.run(["systemd-run", "--user", "--collect", "--quiet", f"--unit={unit}", f"--on-calendar={wake:%Y-%m-%d %H:%M:%S}",
                        "--timer-property=WakeSystem=true", "--timer-property=AccuracySec=1s",
                        sys.executable, os.path.abspath(__file__), "--at", f"{at:%H:%M}"], check=True)
    log(f"Nächstes Wecken: {wake:%d.%m.%Y %H:%M} Uhr." if wake else "Keine Runde in Sicht, der Laptop wird nicht geweckt.")


def wait_for_round(target, started):
    """Waits until the round that starts at `target` is done, including a repetition that is due soon."""
    while True:
        # systemd may start a timer up to a minute late
        while simulation._now() < target + timedelta(seconds=70):
            time.sleep(5)
        while round_running():
            if time.monotonic() - started > MAX_AWAKE_S:
                log("Runde dauert zu lange, es wird nicht weiter gewartet.")
                return
            time.sleep(5)
        due = pending_at()
        if not due:
            return
        target = next_watch(max(due, simulation._now()))
        if not simulation.any_market_open(target):
            return
        if (target - simulation._now()).total_seconds() > SOON_S or time.monotonic() - started > MAX_AWAKE_S / 2:
            return   # plan() sets another wake-up for it
        log(f"Die Runde wird um {target:%H:%M} Uhr wiederholt, der Laptop bleibt so lange wach.")


def main(target, test=False):
    started, lid_was_open = time.monotonic(), lid_open()
    resumed = last_resume()
    slept = resumed is not None and time.time() - resumed < JUST_WOKEN_S
    if not slept:
        log("Der Laptop ist schon an, nichts zu tun.")
        if not test:
            plan(target)
        return 0
    log(f"Der Laptop wurde aus dem Schlaf geweckt, Deckel {'offen' if lid_was_open else 'zu'}.")
    keep_awake = subprocess.Popen([*INHIBIT, "sleep", str(MAX_AWAKE_S + 600)])
    try:
        if test:
            log("Test: Internet " + ("da" if online() else "nicht da"))
            time.sleep(20)
        elif not simulation.any_market_open(target):
            log("Börsen geschlossen, keine Runde.")
        elif battery_low():
            log("Akku fast leer, keine Runde.")
        elif not online():
            log("Kein Internet. Die Runde wird nachgeholt, sobald der Laptop benutzt wird.")
        else:
            wait_for_round(target, started)
        if not test:
            plan(target)   # before going to sleep, else nothing would wake it the next time
    finally:
        keep_awake.terminate()
        keep_awake.wait()
    if not untouched(started, lid_was_open):
        log("Fertig, der Laptop wird gerade benutzt und bleibt an.")
    else:
        log("Fertig, der Laptop schläft wieder.")
        return subprocess.run(["systemctl", "suspend"]).returncode
    return 0


if __name__ == "__main__":
    database.require()
    if "--plan" in sys.argv:
        sys.exit(plan())
    at = tuple(map(int, sys.argv[sys.argv.index("--at") + 1].split(":"))) if "--at" in sys.argv else rulebook.round_time()
    if not at:
        sys.exit(rulebook.problem())
    hour, minute = at
    sys.exit(main(simulation._now().replace(hour=hour, minute=minute, second=0, microsecond=0), test="--test" in sys.argv))
