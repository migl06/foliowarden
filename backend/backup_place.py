"""A second place for the backups: a folder the user names, on another disk or a network drive.

After every backup safety.py starts this file as a process of its own and does not wait for it: a network drive that does not answer
can hold up whatever touches it for minutes. Only the copying (and the check when the folder is entered, with a time limit) goes there.

Only encrypted backups are copied, and only once the recovery code is confirmed: without it nobody could open them on another computer.
Each copy is written under another name, renamed and read again. Beside them lies the key file (it holds no usable key, see datakey.py).
The names carry the start of the key's id: so copies of another computer in the same folder are told apart, and never deleted.
"""
import errno
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database  # noqa: E402
import datakey  # noqa: E402
import dbaccess  # noqa: E402
import paths  # noqa: E402
import system  # noqa: E402
from i18n import t  # noqa: E402

KEEP = 30                 # copies, and as many of the suspicious ones: those must not push out the good
STALE_S = 7 * 86400
CHECK_S = 10              # so long entering a folder may take
HANGS_S = 600             # a run that takes longer has probably lost its drive
WAIT_S = 30               # so long a run waits for the one before it
_LOCAL = re.compile(r"depot-(\d{8}-\d{6})-([\w-]{1,30})\.db")

_process = None           # the last one this process started


class Trouble(Exception):
    """kind: gone, full, differs or error"""

    def __init__(self, kind, text=""):
        super().__init__(kind)
        self.kind, self.text = kind, text


# ---------------------------------------------------------------- the setting and what is known

def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _config():
    cfg = _read(paths.backup_place_path(database.DB_PATH))
    return cfg if isinstance(cfg.get("folder"), str) and cfg["folder"] else {}


def _state(folder):
    state = _read(paths.backup_place_state_path(database.DB_PATH))
    return state if state.get("folder") == folder else {}


def missing():
    """What the data folder lacks for a second place: demo, plain or code. None: nothing."""
    db = database.DB_PATH
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(db)), paths.DEMO_NAME)):
        return "demo"
    try:
        if not dbaccess.is_encrypted(db) or not os.path.exists(paths.data_key_path(db)):
            return "plain"
        return None if datakey.recovery_state(db)["recovery"] else "code"
    except datakey.Unavailable:
        return "code"


def _running():
    if _process and _process.poll() is None:
        return True
    try:
        with open(paths.backup_place_state_path(database.DB_PATH), encoding="utf-8") as f:
            system.lock(f, shared=True, wait=False)
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def view():
    """For the interface. Never touches the second place itself."""
    cfg, lacks = _config(), missing()
    if not cfg:
        return {"folder": None, "missing": lacks}
    state, now, running = _state(cfg["folder"]), time.time(), _running()
    last, problem = _number(state.get("last")), state.get("problem")
    if running and now - _number(state.get("tried")) > HANGS_S and state:
        problem = "gone"
    text = t(f"backups.place_{problem}", error=str(state.get("error") or "")) if problem in ("gone", "full", "differs", "error") else None
    return {"folder": cfg["folder"], "missing": lacks, "same_disk": cfg.get("other_disk") is False, "running": running, "problem": text,
            "last": datetime.fromtimestamp(last).isoformat(timespec="seconds") if last else None,
            "stale": now - max(last, _number(cfg.get("since"))) > STALE_S}


# ---------------------------------------------------------------- entering a folder

def _in_time(fn):
    """fn() in a thread, ValueError if it does not answer: a dead network drive can block for minutes."""
    out = {}

    def run():
        try:
            out["value"] = fn()
        except Exception as e:
            out["error"] = e
    thread = threading.Thread(target=run, daemon=True, name="backup-place")
    thread.start()
    thread.join(CHECK_S)
    if "error" in out:
        raise out["error"]
    if "value" not in out:
        raise ValueError(t("backups.place_gone"))
    return out["value"]


def _probe(folder):
    """Can the app write there? Returns whether it is another disk than that of the data."""
    if not os.path.isdir(folder):
        raise ValueError(t("backups.place_no_folder"))
    data = os.path.realpath(os.path.dirname(os.path.abspath(database.DB_PATH)))
    if (os.path.realpath(folder) + os.sep).startswith(data + os.sep):
        raise ValueError(t("backups.place_inside"))
    test = os.path.join(folder, f"depot-test-{os.getpid()}.neu")   # i18n-ok: a file name
    try:
        with open(test, "xb") as f:
            f.write(b"x")
        os.remove(test)
    except OSError as e:
        raise ValueError(t("backups.place_error", error=e.strerror or str(e)))
    return not system.same_disk(folder, data)


def choose(text):
    """Sets the folder, or none if text is empty. ValueError with a text for the user."""
    folder, file = str(text or "").strip(), paths.backup_place_path(database.DB_PATH)
    if not folder:
        if os.path.exists(file):
            os.remove(file)
        return
    lacks = missing()
    if lacks:
        raise ValueError(t(f"backups.lacks_{lacks}"))
    folder = os.path.expanduser(folder)
    if not os.path.isabs(folder) or "\0" in folder:
        raise ValueError(t("backups.place_path"))
    folder = os.path.normpath(folder)
    other = _in_time(lambda: _probe(folder))
    paths.write_private(file, json.dumps({"folder": folder, "other_disk": other, "since": time.time()}), sync=True)
    start()


# ---------------------------------------------------------------- the copying

def start():
    """Copies in a process of its own. Does nothing without a second place."""
    global _process
    if not _config() or missing():
        return
    _process = system.start_detached([sys.executable, "-W", "ignore", os.path.abspath(__file__)], env=paths.env_same(database.DB_PATH),
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def finish(seconds):
    """For a short program whose end would end the copying too: gives it some time."""
    if _process:
        try:
            _process.wait(seconds)
        except subprocess.TimeoutExpired:
            pass


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            digest.update(block)
    return digest.hexdigest()


def _put(source, target):
    """source: an open file. The copy gets its name only when it is complete, and is then read again."""
    tmp, digest = target + ".neu", hashlib.sha256()
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        with open(paths.ensure_private_file(tmp), "wb") as out:
            while block := source.read(1 << 20):
                digest.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        system.replace(tmp, target)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    try:
        paths.sync_dir(os.path.dirname(target))
    except OSError:      # some network drives cannot
        pass
    if _digest(target) != digest.hexdigest():
        os.remove(target)
        raise Trouble("differs")


def _put_key(folder, name):
    """Beside the copies, under a name of its own: datakey.files() finds it there."""
    source, target = paths.data_key_path(database.DB_PATH), os.path.join(folder, f"datakey-{name}.json")
    with open(source, "rb") as f:
        if not os.path.exists(target) or _digest(target) != _digest(source):      # new, or another recovery code
            _put(f, target)


def _copy(cfg):
    """Everything newer than the newest copy; at first only the newest backup. Returns when the newest copy was made, None without one."""
    import safety
    folder, name = cfg["folder"], datakey.id_in(paths.data_key_path(database.DB_PATH))
    if not name or not re.fullmatch(r"\w+", name):
        raise Trouble("error", "datakey.json")
    if not os.path.isdir(folder):
        raise Trouble("gone")
    # without the drive a mount point is an empty folder of the own disk
    if cfg.get("other_disk") and system.same_disk(folder, os.path.dirname(os.path.abspath(database.DB_PATH))):
        raise Trouble("gone")
    own = re.compile(rf"depot-(\d{{8}}-\d{{6}})-[\w-]{{1,30}}\.{name[:8]}(-suspect)?\.db(\.neu)?")
    there = {}
    for file in os.listdir(folder):
        found = own.fullmatch(file)
        if found and found[3]:                      # a run that was interrupted
            os.remove(os.path.join(folder, file))
        elif found:
            there[file] = found
    _put_key(folder, name)
    last = max((m[1] for m in there.values()), default=None)
    todo = []
    for b in safety.list_backups():
        local = _LOCAL.fullmatch(b["file"])
        if local and dbaccess.is_encrypted(b["path"]):
            todo.append((local[1], b["path"], f"{b['file'][:-3]}.{name[:8]}{'-suspect' if b['suspect'] else ''}.db"))
    todo.sort()
    made = datetime.strptime(last, "%Y%m%d-%H%M%S").timestamp() if last else None
    todo = [x for x in todo if x[0] >= last and x[2] not in there] if last else todo[-1:]
    for _, path, target in todo[-KEEP:]:
        try:
            source = open(path, "rb")
        except FileNotFoundError:                   # the rotation was faster
            continue
        with source:
            _put(source, os.path.join(folder, target))
        there[target], made = own.fullmatch(target), time.time()
    for suspect in (None, "-suspect"):
        for file in sorted(f for f, m in there.items() if m and m[2] == suspect)[:-KEEP]:
            os.remove(os.path.join(folder, file))
    return made


def run():
    """One run. Returns the kind of trouble, or None."""
    cfg = _config()
    if not cfg or missing():
        return None
    file = paths.ensure_private_file(paths.backup_place_state_path(database.DB_PATH))
    with open(file, "r+", encoding="utf-8") as f:   # written in place: the lock belongs to this file
        end = time.monotonic() + WAIT_S
        while True:
            try:
                system.lock(f, wait=False)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    return None
                time.sleep(0.2)

        def note(**changes):
            state.update(changes)
            f.seek(0)
            f.truncate()
            json.dump(state, f)
            f.flush()

        state = {"folder": cfg["folder"], **_state(cfg["folder"])}
        note(tried=time.time())
        try:
            made = _copy(cfg)
            state["last"] = max(made or 0, _number(state.get("last"))) or None
            problem, text = None, ""
        except Trouble as e:
            problem, text = e.kind, e.text
        except OSError as e:
            full = e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", None))
            problem, text = "full" if full else "error" if os.path.isdir(cfg["folder"]) else "gone", e.strerror or str(e)
        except Exception as e:
            problem, text = "error", str(e) or type(e).__name__
        note(problem=problem, error=text)
        return problem


if __name__ == "__main__":
    sys.exit(1 if run() else 0)
