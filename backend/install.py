"""Sets the app up for the current user, for this project folder. Shows everything first.

    ./foliowarden.sh install              show, ask, do it
    ./foliowarden.sh install --dry-run    only show
    ./foliowarden.sh install --yes        without asking
    ./foliowarden.sh uninstall [--dry-run|--yes]

install: Python environment and interface if missing or outdated, the systemd user units from the templates in systemd/,
the menu entry and its icon. Nothing is enabled or started. The timer of the daily round is only written with a complete
trading profile (its time is private). Files that were there before are saved first.
A set-up under the former name (depotlive*.service and so on) is taken over: the old timers stop first, then the new ones are
switched on exactly as the old ones were. Both are never active together, or the daily round would run twice.
uninstall: takes exactly that back, from the list install keeps. It never touches data.
"""
import argparse
import contextlib
import difflib
import fcntl
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import appconfig  # noqa: E402
import appinfo  # noqa: E402
import dbaccess  # noqa: E402
import i18n  # noqa: E402
import paths  # noqa: E402
import rulebook  # noqa: E402
from i18n import t  # noqa: E402

SIM_TIMER = "foliowarden-sim.timer"
SERVER = "foliowarden.service"
WAKE = "foliowarden-wake"
# the former names, see "taking over" below
YES = ("j", "ja", "y", "yes", "o", "oui", "s", "si", "sí")
NODE_VERSION = "22.13"
OLD_SERVER = "depotlive.service"
OLD_UNITS = (OLD_SERVER, *(f"depotlive-{job}.{kind}" for job in ("sim", "simwatch", "wake") for kind in ("service", "timer")))


def unit_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user")


def share_dir():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def desktop_path():
    return os.path.join(share_dir(), "applications", "foliowarden.desktop")


def icon_path():
    return os.path.join(share_dir(), "icons", "hicolor", "scalable", "apps", "foliowarden.svg")


def _plain(text):
    return text.replace("%", "%%")      # % starts a placeholder of systemd


def _word(text):
    """One word of a command or environment line."""
    text = _plain(text)
    if not re.search(r"""[\s"'\\]""", text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(template, root, port=8642, home=None):
    out = []
    for line in template.splitlines():
        key, eq, value = line.partition("=")
        values = {"@ROOT@": root, "@PYTHON@": os.path.join(root, ".venv", "bin", "python"), "@PORT@": str(port)}
        if key == "ExecStart":
            line = key + eq + " ".join(w if "@" not in w else _word(_fill(w, values)).replace("$", "$$") for w in value.split(" "))
        else:
            line = _fill(line, {k: _plain(v) for k, v in values.items()})
        out.append(line)
        if line == "[Service]" and home:
            out.append("Environment=" + _word(f"DEPOTLIVE_HOME={home}"))
    return "\n".join(out) + "\n"


def _fill(text, values):
    return re.sub("|".join(values), lambda m: values[m.group()], text)


def units(root=paths.ROOT):
    """{file name: content} for this folder, and notes about what is left out."""
    port = int(os.environ.get("DEPOTLIVE_PORT") or 8642)
    home = os.environ.get("DEPOTLIVE_HOME")
    home = os.path.abspath(os.path.expanduser(home)) if home else None
    source, out, notes = os.path.join(root, "systemd"), {}, []
    for name in sorted(os.listdir(source)):
        with open(os.path.join(source, name), encoding="utf-8") as f:
            out[name] = render(f.read(), root, port, home)
    problem = rulebook.problem()
    if problem:
        notes.append(t("install.no_sim_timer", timer=SIM_TIMER, reason=_profile_reason(problem)))
    else:
        out[SIM_TIMER] = rulebook.TIMER.format(name=appinfo.NAME, at=rulebook.engine("round_time")) + "\n"
    return out, notes


def _profile_reason(problem):
    """The rulebook speaks German and stays as it is; others get the gist, and its details only for a profile that exists."""
    if i18n.current() == "de":
        return problem
    text = t("install.no_profile", folder=paths.profile_dir())
    return text + (" " + t("install.details_german", text=problem) if os.path.isdir(paths.profile_dir()) else "")


def _exec_word(text):
    """One argument of an Exec line in a desktop file."""
    text = text.replace("%", "%%")
    if re.search(r"""[\s"'\\><~|&;$*?#()`]""", text):
        text = '"' + re.sub(r'(["`$\\])', r"\\\1", text) + '"'
    return text.replace("\\", "\\\\")       # the file format reads backslashes once before the command line does


def desktop_entry(root=paths.ROOT):
    """The menu entry. Port and data folder go along if they are not the default ones, like in the units."""
    usual = {"DEPOTLIVE_PORT": "8642"}
    env = [f"{k}={os.environ[k]}" for k in ("DEPOTLIVE_PORT", "DEPOTLIVE_HOME") if os.environ.get(k) not in (None, "", usual.get(k))]
    words = (["env", *env] if env else []) + [os.path.join(root, "foliowarden.sh")]
    command = " ".join(map(_exec_word, words))
    return f"""[Desktop Entry]
Type=Application
Version=1.0
Name={appinfo.NAME}
GenericName=Depot-Tracker
Comment=Depot, Signale und Hinweise öffnen
Exec={command} open
Icon=foliowarden
Terminal=false
Categories=Office;Finance;
Keywords=Aktien;Depot;Portfolio;
StartupNotify=false
StartupWMClass=chrome-{appconfig.load()["host"]}__-Default
Actions=restart;stop;

[Desktop Action restart]
Name=Neu starten
Exec={command} restart

[Desktop Action stop]
Name=Beenden
Exec={command} stop
"""


def wanted(root=paths.ROOT):
    """{path: content} of everything install writes, and the notes about what is left out."""
    files, notes = units(root)
    out = {os.path.join(unit_dir(), name): text for name, text in files.items()}
    with open(os.path.join(root, "frontend", "public", "icon.svg"), encoding="utf-8") as f:
        out[icon_path()] = f.read()
    out[desktop_path()] = desktop_entry(root)
    return out, notes


# ---------------------------------------------------------------- what the program needs

PACKAGES = {      # program: (what for, Arch package, Debian/Ubuntu package)
    "curl": ("install.need_curl", "curl", "curl"),
    "systemctl": ("install.need_systemctl", "systemd", "systemd"),
    "xdg-open": ("install.need_xdg", "xdg-utils", "xdg-utils"),
    "node": ("install.need_node", "nodejs", "nodejs"),
    "npm": ("install.need_npm", "npm", "npm"),
    "notify-send": ("install.need_notify", "libnotify", "libnotify-bin"),
}


def _newest(*files):
    newest = 0
    for top in files:
        if os.path.isfile(top):
            newest = max(newest, os.path.getmtime(top))
        for folder, _, names in os.walk(top):
            newest = max([newest, *(os.path.getmtime(os.path.join(folder, n)) for n in names)])
    return newest


def venv_python(root=paths.ROOT):
    return os.path.join(root, ".venv", "bin", "python")


def _ok(cmd):
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def setup_steps(root=paths.ROOT):
    """[(label, command, folder, required)] for what is missing or outdated."""
    steps, py = [], venv_python(root)
    works = os.path.exists(py) and _ok([py, "-c", ""])
    if not works:
        clear = ["--clear"] if os.path.lexists(os.path.join(root, ".venv")) else []
        steps.append((t("install.step_venv"), [sys.executable, "-m", "venv", *clear, ".venv"], root, True))
    if not works or not _ok([py, "-c", "import fastapi, uvicorn, iroh, yfinance, pypdf, playwright, sqlcipher3, cryptography, keyring, secretstorage"]):
        steps.append((t("install.step_packages"), [py, "-m", "pip", "install", "-r", "requirements.txt"], root, True))
        steps.append((t("install.step_browser"), [py, "-m", "playwright", "install", "chromium"], root, False))
    front = os.path.join(root, "frontend")
    built = os.path.join(front, "dist", "index.html")
    sources = [os.path.join(front, n) for n in ("src", "public", "index.html", "package-lock.json", "vite.config.js")]
    if not os.path.exists(built) or _newest(*sources) > os.path.getmtime(built):
        lock = os.path.join(front, "node_modules", ".package-lock.json")
        if not os.path.exists(lock) or os.path.getmtime(os.path.join(front, "package-lock.json")) > os.path.getmtime(lock):
            steps.append((t("install.step_front_packages"), ["npm", "ci"], front, True))
        steps.append((t("install.step_front_build"), ["npm", "run", "build"], front, True))
    return steps


def old_node():
    """The version of node if it is too old for the interface. None if it is new enough or does not say."""
    try:
        res = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    found = re.match(r"v(\d+)\.(\d+)\.\d+", res.stdout)
    needed = tuple(int(n) for n in NODE_VERSION.split("."))
    return found[0][1:] if found and (int(found[1]), int(found[2])) < needed else None


def missing_programs(steps):
    """(required ones that are missing, optional notes), both as text for the user."""
    need = ["curl", "systemctl", "xdg-open"] + (["node", "npm"] if any(s[1][0] == "npm" for s in steps) else [])
    def line(name):
        what, arch, debian = PACKAGES[name]
        return t("install.program_missing", program=name, purpose=t(what, version=NODE_VERSION), arch=arch, debian=debian)
    missing = [line(n) for n in need if not shutil.which(n)]
    old = "node" in need and shutil.which("node") and old_node()
    if old:
        missing.append(t("install.node_old", found=old, version=NODE_VERSION))
    if sys.version_info < (3, 12):
        missing.append(t("install.python_old"))
    if any("venv" in s[1] for s in steps) and not _ok([sys.executable, "-c", "import venv, ensurepip"]):
        missing.append(t("install.no_venv"))
    notes = [] if shutil.which("notify-send") else [line("notify-send")]
    if not appconfig.app_browser():
        notes.append(t("install.no_chromium"))
    if not shutil.which("claude") and not os.path.exists(os.path.expanduser("~/.local/bin/claude")):
        notes.append(t("install.no_claude"))
    return missing, notes


# ---------------------------------------------------------------- the list of what was written

def manifest_path():
    return os.path.join(paths.install_state_dir(), "manifest.json")


def load_manifest():
    try:
        with open(manifest_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    return {"files": data.get("files", {}), "created": data.get("created", []), "moving": data.get("moving")}


def save_manifest(manifest):
    paths.write_private(manifest_path(), json.dumps(manifest, indent=1))


def _sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def save_old(path, folder):
    """Keeps what lies at `path` and says how to bring it back."""
    if os.path.islink(path):
        return {"link": os.readlink(path)}
    copy = os.path.join(paths.ensure_dir(folder), os.path.basename(path))
    if os.path.lexists(copy):      # override.conf of several units
        copy = os.path.join(folder, f"{os.path.basename(os.path.dirname(path))}-{os.path.basename(path)}")
    shutil.copy2(path, copy)
    return {"file": copy}


def state(path, text):
    """What writing `text` to `path` would do (new, same, link, changes), and the changed lines."""
    if not os.path.lexists(path):
        return "new", text.splitlines()
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except (OSError, UnicodeDecodeError):
        old = ""
    link = os.path.islink(path)
    if old == text and not link:
        return "same", []
    return "link" if link else "changes", _diff(old, text)


def _diff(old, new):
    return list(difflib.unified_diff(old.splitlines(), new.splitlines(), t("install.diff_old"), t("install.diff_new"), lineterm="", n=1))


def write(path, text):
    """Replaces the file itself; a symlink is not followed, so the file it points to stays as it is."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def _confirmed(args, question):
    if args.yes:
        return True
    try:
        answer = input(f"\n{question} " + t("install.yes_no") + " ")
    except EOFError:
        answer = ""
    return answer.strip().lower() in YES


def _reload():
    return subprocess.run(["systemctl", "--user", "daemon-reload"]).returncode == 0


# ---------------------------------------------------------------- taking over a set-up under the former name

class Unreachable(Exception):
    """systemd does not answer, so nobody knows what is active."""


def renamed(text):
    """A file of the old set-up with the new names, nothing else changed."""
    text = re.sub(r"\bdepotlive((?:-sim|-simwatch|-wake)?\.(?:service|timer)|\.sh)\b", r"foliowarden\1", text)
    return re.sub(r"(?m)^Icon=depotlive$", "Icon=foliowarden", text)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def old_files():
    """{old path: new path} of what lies on the disk, with the user's own additions (depotlive-sim.timer.d/*.conf)."""
    out = {}
    for name in OLD_UNITS:
        path = os.path.join(unit_dir(), name)
        for p in [path, *sorted(glob.glob(os.path.join(glob.escape(path + ".d"), "*.conf")))]:
            out[p] = os.path.join(unit_dir(), renamed(os.path.relpath(p, unit_dir())))
    out[os.path.join(share_dir(), "applications", "depotlive.desktop")] = desktop_path()
    out[os.path.join(share_dir(), "icons", "hicolor", "scalable", "apps", "depotlive.svg")] = icon_path()
    return {old: new for old, new in out.items() if os.path.lexists(old)}


def enable_links(name):
    """The links that `systemctl --user enable` makes. They also count if the unit file itself is gone."""
    folder = glob.escape(unit_dir())
    return [p for kind in ("wants", "requires") for p in glob.glob(os.path.join(folder, f"*.{kind}", name)) if os.path.lexists(p)]


def _planned_wakes():
    """Files of the single wake-ups that sim_wake.py plans with systemd-run."""
    run = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return glob.glob(os.path.join(glob.escape(run), "systemd", "transient", "depotlive-wake-*.timer"))


def active_old():
    """The old units that are active now, with the planned wake-ups."""
    try:
        res = subprocess.run(["systemctl", "--user", "list-units", "--plain", "--no-legend", "--state=active,activating,reloading,deactivating",
                              "depotlive*"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Unreachable(str(e)) from None
    if res.returncode:
        raise Unreachable((res.stderr or "").strip())
    names = [w for line in res.stdout.splitlines() for w in line.split()[:2] if w.startswith("depotlive")]
    return [n for n in names if n in OLD_UNITS or re.fullmatch(r"depotlive-wake-\d{8}-\d{4}\.(service|timer)", n)]


def working(active):
    """What must not be interrupted: jobs that run right now and AI rounds (they hold a lock, whoever started them)."""
    out = [n for n in active if n.endswith(".service") and n != OLD_SERVER]
    for path in (paths.agent_log_dir(), paths.agent_log_dir() + "_live"):
        try:
            with open(os.path.join(path, "round.lock"), encoding="utf-8") as f:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            out.append(t("takeover.round"))
        except OSError:
            pass
    return out


def adopt_environment():
    """Port and data folder of the installed service stay unless this call names others. Returns what was taken over."""
    taken = {}
    text = _read(os.path.join(unit_dir(), OLD_SERVER)) or _read(os.path.join(unit_dir(), SERVER)) or ""
    for line in text.splitlines():
        if line.startswith("Environment="):
            try:
                words = shlex.split(line.partition("=")[2])
            except ValueError:
                continue
            for key, _, value in (w.partition("=") for w in words):
                if key in ("DEPOTLIVE_PORT", "DEPOTLIVE_HOME") and value and not os.environ.get(key):
                    taken[key] = value.replace("%h", os.path.expanduser("~")).replace("%%", "%")
    os.environ.update(taken)
    return taken


def look_at_old(manifest):
    """What there is to take over, None if nothing. Only looks."""
    files = old_files()
    links = {name: enable_links(name) for name in OLD_UNITS}
    before = manifest["moving"] or {"enabled": [], "started": []}      # an earlier attempt was interrupted
    if not files and not any(links.values()) and not _planned_wakes() and not manifest["moving"]:
        return None
    active = active_old()
    return {"files": files, "active": active,
            "enabled": sorted({*before["enabled"], *(renamed(n) for n in links if links[n])}),
            "started": sorted({*before["started"], *(renamed(n) for n in active if n in OLD_UNITS and (n == OLD_SERVER or n.endswith(".timer")))}),
            "wakes": [n for n in active if n not in OLD_UNITS and n.endswith(".timer")]}


def takeover_problems(old, files):
    out = []
    busy = working(old["active"])
    if busy:
        out.append(t("takeover.busy", names=", ".join(busy)))
    for name in sorted({*old["enabled"], *old["started"]}):
        if os.path.join(unit_dir(), name) not in files:
            out.append(t("takeover.no_successor", old=renamed_back(name), new=name))
    return out


def renamed_back(name):
    return "depotlive" + name.removeprefix("foliowarden")


def show_takeover(old):
    print("\n=== " + t("takeover.title"))
    active = [n for n in old["active"] if n.endswith(".timer")] + [n for n in old["active"] if n == OLD_SERVER]
    steps = [("stop", n) for n in active]
    steps += [("remove", p) for p in old["files"]]
    steps += [("disable", n) for n in OLD_UNITS if enable_links(n)]
    steps += [("enable", n) for n in old["enabled"]]
    steps += [("start", n) for n in old["started"]]
    steps += [("plan", f"{WAKE}.service")] if old["wakes"] or f"{WAKE}.timer" in old["started"] else []
    for i, (what, name) in enumerate(steps, 1):
        print(f"    {i:2}. " + t(f"takeover.{what}", name=name))


def _systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args]).returncode == 0


def _retire(path, new_text, manifest, backup):
    """Takes one old file away. What install itself wrote is gone for good, anything else comes back with uninstall."""
    entry = manifest["files"].get(path)
    if entry and not os.path.islink(path) and _sha(path) == entry.get("sha"):
        before = entry["before"]
    elif not os.path.exists(path) or (not path.endswith(".conf") and not os.path.islink(path) and renamed(_read(path) or "") == new_text):
        before = entry["before"] if entry else None      # a link into nowhere, or written by a version without a list
    else:
        before = save_old(path, backup)
    if before:
        manifest["files"][path] = {"before": before, "sha": None}
        save_manifest(manifest)
    os.remove(path)
    if not before and manifest["files"].pop(path, None):
        save_manifest(manifest)
    if path.endswith(".conf") and not os.listdir(os.path.dirname(path)):
        os.rmdir(os.path.dirname(path))


def _carry_stamp(name):
    """When a timer with Persistent=true last ran. Without it a round that falls due during the change would be lost."""
    old, new = (os.path.join(share_dir(), "systemd", "timers", "stamp-" + n) for n in (renamed_back(name), name))
    with contextlib.suppress(OSError):
        if not os.path.exists(new) or os.path.getmtime(new) < os.path.getmtime(old):
            shutil.copy2(old, new)


def take_over(old, files, manifest, backup):
    """The new files are written, but off. First everything old goes off, only then the new units go on. True if all went well."""
    earlier = manifest["moving"]
    timers = [n for n in old["active"] if n.endswith(".timer")]
    manifest["moving"] = {"enabled": old["enabled"], "started": old["started"]}      # a second run can finish from here
    save_manifest(manifest)
    print("\n" + t("takeover.begin"), flush=True)
    stopped = not timers or _systemctl("stop", *timers)
    now = active_old()
    left, busy = [n for n in now if n.endswith(".timer")], working(now)
    if not stopped or left or busy:      # a job may have started since the first look: it is not interrupted
        back = [n for n in timers if n in OLD_UNITS and not _systemctl("is-active", "--quiet", renamed(n))]
        if back:
            _systemctl("start", *back)
        if old["wakes"] or "depotlive-wake.timer" in back:
            _systemctl("start", "--no-block", "depotlive-wake.service")
        manifest["moving"] = earlier
        save_manifest(manifest)
        print(t("takeover.kept", names=", ".join(left + busy) or "systemctl stop"))
        return False
    if OLD_SERVER in now:
        _systemctl("stop", OLD_SERVER)
    for path, new in old["files"].items():
        if os.path.lexists(path):
            _retire(path, files.get(new), manifest, backup)
    for name in OLD_UNITS:
        for link in enable_links(name):
            os.remove(link)
    reloaded = _reload()
    left = active_old()
    if left or not reloaded:
        print(t("takeover.unfinished", names=", ".join(left) or "systemctl daemon-reload"))
        return False
    for name in old["started"]:
        if name.endswith(".timer"):
            _carry_stamp(name)
    on = sorted({*old["enabled"], *old["started"]})
    ok = not old["enabled"] or _systemctl("enable", *old["enabled"])
    ok = (not old["started"] or _systemctl("start", *old["started"])) and ok
    if old["wakes"] or f"{WAKE}.timer" in old["started"]:
        _systemctl("start", "--no-block", f"{WAKE}.service")
    if not ok:
        print(t("takeover.not_on", names=", ".join(on)))
        return False
    manifest["moving"] = None
    save_manifest(manifest)
    print(t("takeover.done") + (" " + t("takeover.on_again", names=", ".join(on)) if on else ""))
    return True


def install(args):
    manifest = load_manifest()
    adopted = adopt_environment()
    steps = setup_steps()
    missing, hints = missing_programs(steps)
    files, notes = wanted()
    try:
        old = look_at_old(manifest)
    except Unreachable as e:
        print(t("takeover.unreachable", error=e))
        return 1
    origin = {}
    if old:
        for path, new in old["files"].items():
            text = _read(path)
            if text is not None:
                origin[new] = renamed(text)
                if new.endswith(".conf"):
                    files[new] = origin[new]
    print(t("install.folder", folder=paths.ROOT))
    for text in missing:
        print(t("install.missing", text=text))
    for text in hints:
        print(t("install.hint", text=text))
    for key, value in adopted.items():
        print(t("takeover.adopted", value=f"{key}={value}"))
    for label, cmd, folder, _ in steps:
        print("\n=== " + t("install.step_line", label=label, command=" ".join(cmd), folder=folder))
    changed = {}
    for path, text in files.items():
        kind, lines = state(path, text)
        label = t(f"install.state_{kind}", target=os.path.realpath(path))
        if kind == "new" and path in origin:
            label, lines = t("takeover.file"), _diff(origin[path], text)
        print(f"\n=== {path}: {label}")
        if path != icon_path():
            for line in lines:
                print("    " + line)
        if kind != "same":
            changed[path] = text
    for note in notes:
        print("\n" + note)
    problems = []
    if old:
        show_takeover(old)
        problems = takeover_problems(old, files)
        for text in problems:
            print("\n" + t("takeover.not_yet", reason=text))
    if dbaccess.is_plain(paths.db_path()) and not os.path.exists(paths.demo_path()):      # only ever a hint, see encrypt_data.py
        print("\n" + t("install.not_encrypted"))
    if args.dry_run:
        print("\n" + t("install.dry_run"))
        return 1 if missing or problems else 0
    if missing:
        print("\n" + t("install.missing_first"))
        return 1
    if problems:
        print("\n" + t("takeover.unchanged"))
        return 1
    # written by an earlier version without a list: ours all the same
    unlisted = [p for p in files if p not in changed and p not in manifest["files"]]
    if not changed and not steps and not unlisted and not old:
        print("\n" + t("install.already"))
        return 0
    question = t("install.question", steps=len(steps), files=len(changed)) + (" " + t("takeover.question") if old else "")
    if (changed or steps or old) and not _confirmed(args, question):
        print(t("install.cancelled_write"))
        return 1

    # what did not exist before is ours to remove again
    fresh = [os.path.join(paths.ROOT, n) for n in (".venv", "frontend/node_modules", "frontend/dist")]
    fresh = [p for p in fresh if not os.path.lexists(p)]
    for label, cmd, folder, required in steps:
        print(f"\n{label} …", flush=True)
        ok = subprocess.run(cmd, cwd=folder).returncode == 0
        manifest["created"] += [p for p in fresh if os.path.lexists(p) and p not in manifest["created"]]
        save_manifest(manifest)
        if not ok and required:
            print(t("install.step_failed", label=label))
            return 1
        if not ok:
            print(t("install.step_optional", label=label))

    backup = os.path.join(paths.install_state_dir(), "backup", datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    for path in unlisted:
        manifest["files"][path] = {"before": None, "sha": _sha(path)}
    for path, text in changed.items():
        before = save_old(path, backup) if os.path.lexists(path) else None
        entry = manifest["files"].setdefault(path, {"before": before})     # the first state is the one to return to
        write(path, text)
        entry["sha"] = _sha(path)
        save_manifest(manifest)
    save_manifest(manifest)
    done = _reload()
    if old and done:
        try:
            moved = take_over(old, files, manifest, backup)
        except Unreachable as e:
            print(t("takeover.unfinished", names=f"systemctl list-units {e}"))
            moved = False
        if not moved:
            return 1
    if os.path.isdir(backup):
        print("\n" + t("install.backup_in", folder=backup))
    # a new installation has no views saved under localhost that would have to move along (see launcher.py)
    if not os.path.exists(paths.db_path()) and not os.path.exists(paths.browser_store_path()):
        paths.write_private(paths.browser_store_path(), "{}")
    if not done:
        print(t("install.no_reload"))
        return 1
    print("\n" + t("install.done", url=appconfig.url(int(os.environ.get("DEPOTLIVE_PORT") or 8642))))
    timers = [os.path.basename(p) for p in files if p.endswith(".timer")]
    timers = [n for n in timers if not enable_links(n) and not (old and n in old["enabled"])]
    if timers:
        print(t("install.timers_off"))
        for name in timers:
            print(f"  systemctl --user enable --now {name}")
    return 0


def uninstall(args):
    manifest = load_manifest()
    if not manifest["files"] and not manifest["created"]:
        print(t("install.nothing"))
        return 0
    remove, restore, keep = [], [], []
    for path, entry in manifest["files"].items():
        if not os.path.lexists(path):
            if entry["before"]:
                restore.append((path, entry["before"]))
        elif os.path.islink(path) or _sha(path) != entry.get("sha"):
            keep.append(path)
        elif entry["before"]:
            restore.append((path, entry["before"]))
        else:
            remove.append(path)
    created = [p for p in manifest["created"] if os.path.isdir(p) and not os.path.islink(p)]
    for path in remove + created:
        print(f"{t('install.removed'):<15} {path}")
    for path, _ in restore:
        print(f"{t('install.restored'):<15} {path}")
    if any(os.path.basename(path) in OLD_UNITS for path, _ in restore):
        print(t("takeover.restored_off"))
    for path in keep:
        print(t("install.keeps", path=path))
    print(t("install.data_stays", folder=paths.data_dir()))
    if args.dry_run:
        print("\n" + t("install.dry_run_uninstall"))
        return 0
    if not _confirmed(args, t("install.confirm")):
        print(t("install.cancelled_change"))
        return 1
    units_gone = sorted(os.path.basename(p) for p in remove if os.path.dirname(p) == unit_dir())
    if units_gone:     # stops them and takes the links of `enable` away
        subprocess.run(["systemctl", "--user", "disable", "--now", *units_gone])
        if {f"{WAKE}.timer", "depotlive-wake.timer"} & set(units_gone):
            subprocess.run(["systemctl", "--user", "stop", f"{WAKE}-*.timer", "depotlive-wake-*.timer"])
    for path in remove:
        os.remove(path)
        if path.endswith(".conf") and not os.listdir(os.path.dirname(path)):
            os.rmdir(os.path.dirname(path))
    for path, before in restore:
        if os.path.lexists(path):
            os.remove(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if "link" in before:
            os.symlink(before["link"], path)
        else:
            shutil.copy2(before["file"], path)
    for path in created:     # only the three folders install may have made
        if path.endswith((os.sep + ".venv", os.sep + "node_modules", os.sep + "dist")):
            shutil.rmtree(path)
    os.remove(manifest_path())
    if not _reload():
        print(t("install.reload_failed"))
        return 1
    print("\n" + t("install.removed_all"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="foliowarden.sh install|uninstall", description=t("install.about"))
    ap.add_argument("action", nargs="?", choices=("install", "uninstall"), default="install")
    ap.add_argument("--dry-run", action="store_true", help=t("install.help_dry"))
    ap.add_argument("--yes", action="store_true", help=t("install.help_yes"))
    args = ap.parse_args(argv)
    return (install if args.action == "install" else uninstall)(args)


if __name__ == "__main__":
    sys.exit(main())
