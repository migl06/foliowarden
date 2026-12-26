"""Sets the app up for the current user, for this project folder. Shows everything first.

    ./depotlive.sh install              show, ask, do it
    ./depotlive.sh install --dry-run    only show
    ./depotlive.sh install --yes        without asking
    ./depotlive.sh uninstall [--dry-run|--yes]

install: Python environment and interface if missing or outdated, the systemd user units from the templates in systemd/,
the menu entry and its icon. Nothing is enabled or started. The timer of the daily round is only written with a complete
trading profile (its time is private). Files that were there before are saved first.
uninstall: takes exactly that back, from the list install keeps. It never touches data.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import appconfig  # noqa: E402
import appinfo  # noqa: E402
import dbaccess  # noqa: E402
import paths  # noqa: E402
import rulebook  # noqa: E402

SIM_TIMER = "depotlive-sim.timer"


def unit_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "systemd", "user")


def share_dir():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def desktop_path():
    return os.path.join(share_dir(), "applications", "depotlive.desktop")


def icon_path():
    return os.path.join(share_dir(), "icons", "hicolor", "scalable", "apps", "depotlive.svg")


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
        notes.append(f"Ohne {SIM_TIMER} (Timer der täglichen Runde): {problem}")
    else:
        out[SIM_TIMER] = rulebook.TIMER.format(name=appinfo.NAME, at=rulebook.engine("round_time")) + "\n"
    return out, notes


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
    words = (["env", *env] if env else []) + [os.path.join(root, "depotlive.sh")]
    command = " ".join(map(_exec_word, words))
    return f"""[Desktop Entry]
Type=Application
Version=1.0
Name={appinfo.NAME}
GenericName=Depot-Tracker
Comment=Depot, Signale und Hinweise öffnen
Exec={command} open
Icon=depotlive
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
    "curl": ("Start der App", "curl", "curl"),
    "systemctl": ("Hintergrunddienst (systemd)", "systemd", "systemd"),
    "xdg-open": ("Öffnen im Browser", "xdg-utils", "xdg-utils"),
    "node": ("Bauen der Oberfläche, ab Version 22", "nodejs", "nodejs"),
    "npm": ("Bauen der Oberfläche", "npm", "npm"),
    "notify-send": ("Meldungen beim Starten und Beenden", "libnotify", "libnotify-bin"),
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
        steps.append(("Python-Umgebung anlegen", [sys.executable, "-m", "venv", *clear, ".venv"], root, True))
    if not works or not _ok([py, "-c", "import fastapi, uvicorn, iroh, yfinance, pypdf, playwright, sqlcipher3, cryptography, keyring, secretstorage"]):
        steps.append(("Python-Pakete installieren", [py, "-m", "pip", "install", "-r", "requirements.txt"], root, True))
        steps.append(("Browser für die Broker-Anmeldung laden", [py, "-m", "playwright", "install", "chromium"], root, False))
    front = os.path.join(root, "frontend")
    built = os.path.join(front, "dist", "index.html")
    sources = [os.path.join(front, n) for n in ("src", "public", "index.html", "package-lock.json", "vite.config.js")]
    if not os.path.exists(built) or _newest(*sources) > os.path.getmtime(built):
        lock = os.path.join(front, "node_modules", ".package-lock.json")
        if not os.path.exists(lock) or os.path.getmtime(os.path.join(front, "package-lock.json")) > os.path.getmtime(lock):
            steps.append(("Bausteine der Oberfläche laden", ["npm", "ci"], front, True))
        steps.append(("Oberfläche bauen", ["npm", "run", "build"], front, True))
    return steps


def missing_programs(steps):
    """(required ones that are missing, optional notes), both as text for the user."""
    need = ["curl", "systemctl", "xdg-open"] + (["node", "npm"] if any(s[1][0] == "npm" for s in steps) else [])
    def line(name):
        what, arch, debian = PACKAGES[name]
        return f"{name} fehlt ({what}). Arch: sudo pacman -S {arch} · Debian/Ubuntu: sudo apt install {debian}"
    missing = [line(n) for n in need if not shutil.which(n)]
    if sys.version_info < (3, 12):
        missing.append("Python ist zu alt, nötig ist mindestens 3.12.")
    if any("venv" in s[1] for s in steps) and not _ok([sys.executable, "-c", "import venv, ensurepip"]):
        missing.append("Das Python-Modul venv fehlt. Debian/Ubuntu: sudo apt install python3-venv")
    notes = [] if shutil.which("notify-send") else [line("notify-send")]
    if not appconfig.app_browser():
        notes.append("Kein Chromium-artiger Browser: Die App öffnet sich im Standardbrowser statt in einem eigenen Fenster.")
    if not shutil.which("claude") and not os.path.exists(os.path.expanduser("~/.local/bin/claude")):
        notes.append("Claude Code nicht gefunden: Die KI-Funktionen brauchen es, der Rest nicht.")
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
    return {"files": data.get("files", {}), "created": data.get("created", [])}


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
    shutil.copy2(path, copy)
    return {"file": copy}


def state(path, text):
    """What writing `text` to `path` would do, and the changed lines."""
    if not os.path.lexists(path):
        return "neu", text.splitlines()
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except (OSError, UnicodeDecodeError):
        old = ""
    link = os.path.islink(path)
    if old == text and not link:
        return "unverändert", []
    label = f"ersetzt die Verknüpfung auf {os.path.realpath(path)}" if link else "ändert die vorhandene Datei (Sicherung vorher)"
    return label, list(difflib.unified_diff(old.splitlines(), text.splitlines(), "bisher", "neu", lineterm="", n=1))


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
        answer = input(f"\n{question} [j/N] ")
    except EOFError:
        answer = ""
    return answer.strip().lower() in ("j", "ja", "y")


def _reload():
    return subprocess.run(["systemctl", "--user", "daemon-reload"]).returncode == 0


def install(args):
    steps = setup_steps()
    missing, hints = missing_programs(steps)
    files, notes = wanted()
    print(f"Projektordner: {paths.ROOT}")
    for text in missing:
        print("FEHLT: " + text)
    for text in hints:
        print("Hinweis: " + text)
    for label, cmd, folder, _ in steps:
        print(f"\n=== {label}: {' '.join(cmd)}   (in {folder})")
    changed = {}
    for path, text in files.items():
        label, lines = state(path, text)
        print(f"\n=== {path}: {label}")
        if path != icon_path():
            for line in lines:
                print("    " + line)
        if label != "unverändert":
            changed[path] = text
    for note in notes:
        print("\n" + note)
    if dbaccess.is_plain(paths.db_path()) and not os.path.exists(paths.demo_path()):      # only ever a hint, see encrypt_data.py
        print("\nHinweis: Deine vorhandenen Daten sind nicht verschlüsselt und bleiben so. Umstellen: ./depotlive.sh encrypt")
    if args.dry_run:
        print("\nProbelauf: nichts geschrieben.")
        return 1 if missing else 0
    if missing:
        print("\nBitte erst das Fehlende installieren, dann noch einmal. Nichts geändert.")
        return 1
    manifest = load_manifest()
    # written by an earlier version without a list: ours all the same
    unlisted = [p for p in files if p not in changed and p not in manifest["files"]]
    if not changed and not steps and not unlisted:
        print("\nAlles ist schon eingerichtet.")
        return 0
    if (changed or steps) and not _confirmed(args, f"{len(steps)} Schritt(e) ausführen und {len(changed)} Datei(en) schreiben?"):
        print("Abgebrochen, nichts geschrieben.")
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
            print(f"{label} ging nicht (Meldung oben). Danach noch einmal ausführen.")
            return 1
        if not ok:
            print(f"{label} ging nicht; ohne ihn geht die Anmeldung beim Broker am PC nicht.")

    backup = os.path.join(paths.install_state_dir(), "backup", datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    for path in unlisted:
        manifest["files"][path] = {"before": None, "sha": _sha(path)}
    for path, text in changed.items():
        old = save_old(path, backup) if os.path.lexists(path) else None
        entry = manifest["files"].setdefault(path, {"before": old})     # the first state is the one to return to
        write(path, text)
        entry["sha"] = _sha(path)
        save_manifest(manifest)
    save_manifest(manifest)
    if os.path.isdir(backup):
        print(f"\nVorherige Fassungen liegen in {backup}")
    # a new installation has no views saved under localhost that would have to move along (see launcher.py)
    if not os.path.exists(paths.db_path()) and not os.path.exists(paths.browser_store_path()):
        paths.write_private(paths.browser_store_path(), "{}")
    if not _reload():
        print("Geschrieben, aber systemd ließ sich nicht neu laden: systemctl --user daemon-reload")
        return 1
    print(f"\nFertig. {appinfo.NAME} steht im Anwendungsmenü, die Adresse ist {appconfig.url(int(os.environ.get('DEPOTLIVE_PORT') or 8642))}")
    timers = [os.path.basename(p) for p in files if p.endswith(".timer")]
    if timers:
        print("Zeitpläne sind nicht eingeschaltet, das machst du selbst:")
        for name in timers:
            print(f"  systemctl --user enable --now {name}")
    return 0


def uninstall(args):
    manifest = load_manifest()
    if not manifest["files"] and not manifest["created"]:
        print("Nichts eingerichtet (keine Liste gefunden).")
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
        print(f"entfernt:       {path}")
    for path, _ in restore:
        print(f"wie vorher:     {path}")
    for path in keep:
        print(f"bleibt (von Hand geändert): {path}")
    print(f"Daten bleiben unberührt: {paths.data_dir()}")
    if args.dry_run:
        print("\nProbelauf: nichts geändert.")
        return 0
    if not _confirmed(args, "So ausführen?"):
        print("Abgebrochen, nichts geändert.")
        return 1
    units_gone = sorted(os.path.basename(p) for p in remove if os.path.dirname(p) == unit_dir())
    if units_gone:     # stops them and takes the links of `enable` away
        subprocess.run(["systemctl", "--user", "disable", "--now", *units_gone])
        if "depotlive-wake.timer" in units_gone:
            subprocess.run(["systemctl", "--user", "stop", "depotlive-wake-*.timer"])
    for path in remove:
        os.remove(path)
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
        print("systemd ließ sich nicht neu laden: systemctl --user daemon-reload")
        return 1
    print("\nEntfernt.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="depotlive.sh install|uninstall", description=f"Richtet {appinfo.NAME} für dich ein oder entfernt es.")
    ap.add_argument("action", nargs="?", choices=("install", "uninstall"), default="install")
    ap.add_argument("--dry-run", action="store_true", help="nur zeigen")
    ap.add_argument("--yes", action="store_true", help="ohne Rückfrage")
    args = ap.parse_args(argv)
    return (install if args.action == "install" else uninstall)(args)


if __name__ == "__main__":
    sys.exit(main())
