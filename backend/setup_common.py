"""What setting up needs on Linux (install.py) and on Windows (windows.py): the Python environment, the interface, the list of what
was written and the questions. Only the standard library, it runs before anything is installed."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

import paths
import system
from i18n import t

YES = ("j", "ja", "y", "yes", "o", "oui", "s", "si", "sí")
NODE_VERSION = "22.13"
# fails while the discontinued bleach is installed in place of third_party/bleach: both can be imported
OWN_BLEACH = "from importlib.metadata import version; raise SystemExit(not version('bleach').endswith('+foliowarden'))"
CREATED = (".venv", "frontend/node_modules", "frontend/dist")      # the folders setting up may make


def add_flags(parser):
    parser.add_argument("--dry-run", action="store_true", help=t("install.help_dry"))
    parser.add_argument("--yes", action="store_true", help=t("install.help_yes"))


def confirmed(args, question):
    if args.yes:
        return True
    try:
        answer = input(f"\n{question} " + t("install.yes_no") + " ")
    except EOFError:
        answer = ""
    return answer.strip().lower() in YES


# ---------------------------------------------------------------- what the program needs

def _newest(*files):
    newest = 0
    for top in files:
        if os.path.isfile(top):
            newest = max(newest, os.path.getmtime(top))
        for folder, _, names in os.walk(top):
            newest = max([newest, *(os.path.getmtime(os.path.join(folder, n)) for n in names)])
    return newest


def ok(cmd):
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def ok_with(cmd, env):
    """As ok, with this environment and with its messages shown."""
    try:
        return subprocess.run(cmd, env=env).returncode == 0
    except OSError:
        return False


def setup_steps(root=paths.ROOT):
    """[(label, command, folder, required)] for what is missing or outdated."""
    steps, py = [], system.venv_python(root)
    works = os.path.exists(py) and ok([py, "-c", ""])
    if not works:
        clear = ["--clear"] if os.path.lexists(os.path.join(root, ".venv")) else []
        steps.append((t("install.step_venv"), [sys.executable, "-m", "venv", *clear, ".venv"], root, True))
    needed = f"import fastapi, uvicorn, iroh, yfinance, pypdf, playwright, sqlcipher3, cryptography, keyring, {system.KEY_PACKAGE}"
    if not works or not ok([py, "-c", needed]) or not ok([py, "-c", OWN_BLEACH]):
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


def show_steps(steps):
    for label, cmd, folder, _ in steps:
        print("\n=== " + t("install.step_line", label=label, command=" ".join(cmd), folder=folder))


def run_steps(steps, manifest, root=paths.ROOT):
    """Runs them and notes which of the folders in CREATED are new. False if a required one failed."""
    # what did not exist before is ours to remove again
    fresh = [os.path.join(root, *n.split("/")) for n in CREATED]      # as uninstall looks for them
    fresh = [p for p in fresh if not os.path.lexists(p)]
    for label, cmd, folder, required in steps:
        print(f"\n{label} …", flush=True)
        try:
            done = subprocess.run(system.runnable(cmd), cwd=folder).returncode == 0
        except OSError as e:
            print(e)
            done = False
        manifest["created"] += [p for p in fresh if os.path.lexists(p) and p not in manifest["created"]]
        save_manifest(manifest)
        if not done and required:
            print(t("install.step_failed", label=label))
            return False
        if not done:
            print(t("install.step_optional", label=label))
    return True


def old_node():
    """The version of node if it is too old for the interface. None if it is new enough or does not say."""
    try:
        res = subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return None
    found = re.match(r"v(\d+)\.(\d+)\.\d+", res.stdout)
    needed = tuple(int(n) for n in NODE_VERSION.split("."))
    return found[0][1:] if found and (int(found[1]), int(found[2])) < needed else None


# ---------------------------------------------------------------- the list of what was written

def manifest_path():
    return os.path.join(paths.install_state_dir(), "manifest.json")


def load_manifest():
    try:
        with open(manifest_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    known = {"files": data.get("files", {}), "created": data.get("created", []), "moving": data.get("moving")}
    return {**data, **known}


def save_manifest(manifest):
    paths.write_private(manifest_path(), json.dumps(manifest, indent=1))


def sha(path):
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


def removal_plan(manifest):
    """(to remove, [(path, what was there before)], to keep because changed by hand) of the files in the list."""
    remove, restore, keep = [], [], []
    for path, entry in manifest["files"].items():
        if not os.path.lexists(path):
            if entry["before"]:
                restore.append((path, entry["before"]))
        elif os.path.islink(path) or sha(path) != entry.get("sha"):
            keep.append(path)
        elif entry["before"]:
            restore.append((path, entry["before"]))
        else:
            remove.append(path)
    return remove, restore, keep


def bring_back(path, before):
    if os.path.lexists(path):
        os.remove(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if "link" in before:
        os.symlink(before["link"], path)
    else:
        shutil.copy2(before["file"], path)


def keep_views_local():
    """A new installation has no views saved under localhost that would have to move along (see launcher.py)."""
    if not os.path.exists(paths.db_path()) and not os.path.exists(paths.browser_store_path()):
        paths.write_private(paths.browser_store_path(), "{}")
