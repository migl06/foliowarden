"""The app on Windows (experimental), called by foliowarden.ps1 and by the shortcut in the Start menu.

    install | uninstall [--dry-run|--yes]    set up for this user without administrator rights, and take exactly that back
    open (the default), start, stop, restart, status
    check, backup, encryption, password, address, window      as foliowarden.sh does them
    encrypt | decrypt                        stops the app, converts the existing data (encrypt_data.py), starts it again

The server runs without a window as a process of its own (`serve`) and writes server.log into the data folder. It holds the lock on
server.lock there while it serves: that is how the other commands know it. `stop` writes the random word of that very process
into server.stop, so it never ends anything else, whoever has the port. Its threads may go on for a while after that; `stop` also
waits for the lock on server.alive, which only the end of the process gives up.

The Windows installer (tools/windows_installer.py) brings the same files with a Python in python\\ and without the tests. There it
does what install and uninstall do here.
"""
import argparse
import contextlib
import json
import logging
import logging.handlers
import os
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import appinfo  # noqa: E402
import paths  # noqa: E402
import setup_common  # noqa: E402
import system  # noqa: E402
from i18n import t  # noqa: E402

ROOT = paths.ROOT
BACKEND = os.path.join(ROOT, "backend")
APP = "main:app"
KEPT = ("DEPOTLIVE_PORT", "DEPOTLIVE_HOME")       # chosen at install, they hold for every later command
ICON = os.path.join(BACKEND, "app.ico")
MESSAGE_ICON = os.path.join(ROOT, "fastlane", "metadata", "android", "en-US", "images", "icon.png")
LOG_BYTES = 1_000_000           # of server.log, and as much again of the one before
WAIT_S = 90                     # a first start is slow while a virus scanner reads every file
_alive = []                     # the open server.alive of this process, if it serves

SHORTCUT = """
$ErrorActionPreference = 'Stop'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:FOLIOWARDEN_LINK)
$link.TargetPath = $env:FOLIOWARDEN_TARGET
$link.Arguments = $env:FOLIOWARDEN_ARGUMENTS
$link.WorkingDirectory = $env:FOLIOWARDEN_FOLDER
$link.IconLocation = $env:FOLIOWARDEN_ICON
$link.Save()
"""


def log_path():
    return os.path.join(paths.data_dir(), "server.log")


def lock_path():
    return os.path.join(paths.data_dir(), "server.lock")


def stop_path():
    return os.path.join(paths.data_dir(), "server.stop")


def alive_path():
    return os.path.join(paths.data_dir(), "server.alive")


def port():
    return int(os.environ.get("DEPOTLIVE_PORT") or 8642)


def say(key, **values):
    print(t(key, **values), flush=True)


def notify(text):
    with contextlib.suppress(OSError):
        system.show_notice(appinfo.NAME, appinfo.NAME, text)


def fail(text):
    """Also as a message: started from the Start menu there is no window to read it in."""
    print(text, file=sys.stderr)
    notify(text)
    return 1


def python():
    """The Python of the app's environment, before the first install the one that runs this."""
    py = system.venv_python(ROOT)
    return py if os.path.exists(py) else sys.executable


def from_installer():
    return os.path.isfile(os.path.join(ROOT, "python", "python.exe"))


def has_tests():
    return os.path.isdir(os.path.join(ROOT, "tests"))


def script(name, *args, **more):
    return subprocess.run([python(), "-W", "ignore", os.path.join(BACKEND, name), *args], **more).returncode


# ---------------------------------------------------------------- which server runs

def running():
    """What the running server of this data folder wrote about itself, None if none runs. {} while it is still writing."""
    try:
        with open(lock_path(), "rb") as f:
            try:
                system.lock(f, shared=True, wait=False)
                return None
            except BlockingIOError:
                try:
                    data = json.loads(f.read(1000))
                except ValueError:
                    return {}
                return data if isinstance(data, dict) else {}
    except OSError:
        return None


def hold():
    """The lock a server keeps while it lives, None if another one has it. Tries again: running() holds it for a moment."""
    f = open(lock_path(), "a+b")
    for _ in range(20):
        try:
            system.lock(f, wait=False)
            return f
        except BlockingIOError:
            time.sleep(0.1)
    f.close()
    return None


def ending():
    """Whether the process of a server of this data folder still exists, also one that serves no more."""
    try:
        with open(alive_path(), "rb") as f:
            system.lock(f, wait=False)
            return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def port_of(state):
    value = (state or {}).get("port")
    return value if isinstance(value, int) else port()


def answers(number):
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{number}/api/settings", timeout=5):
            return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False


def port_taken(number):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", number)) == 0


# ---------------------------------------------------------------- the server itself

class _ToLog:
    """A program without a window has no output: what is printed lands in the log."""

    def __init__(self, level):
        self.level = level

    def write(self, text):
        for line in str(text).rstrip().splitlines():
            logging.getLogger("output").log(self.level, "%s", line[:4000])
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False


def log_to_file():
    handler = logging.handlers.RotatingFileHandler(log_path(), maxBytes=LOG_BYTES, backupCount=1, encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
    logging.raiseExceptions = False      # a full disk: the report about it would go into the same log again
    sys.stdout, sys.stderr = _ToLog(logging.INFO), _ToLog(logging.ERROR)


def _await_stop(server, word):
    while not server.should_exit:
        with contextlib.suppress(OSError), open(stop_path(), "rb") as f:
            if f.read(100) == word.encode():
                server.should_exit = True
        time.sleep(0.3)


def serve():
    """What `start` runs."""
    paths.ensure_dir(paths.data_dir())
    lock = hold()
    if not lock:
        return 0
    with lock:
        _alive.append(open(alive_path(), "a+b"))      # never closed here: the system does that when the process has ended
        system.lock(_alive[-1], shared=True)
        word = secrets.token_hex(16)
        with contextlib.suppress(FileNotFoundError):
            os.remove(stop_path())
        lock.truncate(0)
        lock.write(json.dumps({"word": word, "port": port(), "pid": os.getpid()}).encode())
        lock.flush()
        log_to_file()
        try:
            import uvicorn
            os.chdir(BACKEND)
            server = uvicorn.Server(uvicorn.Config(APP, host="127.0.0.1", port=port(), log_config=None, access_log=False,
                                                   timeout_graceful_shutdown=10))
            threading.Thread(target=_await_stop, args=(server, word), daemon=True).start()
            # the server ends itself with the last tab by this signal, and raises it once more when it is done
            signal.signal(signal.SIGTERM, lambda *_: None)
            server.run()
        except BaseException:
            logging.getLogger(__name__).exception("the server ended with an error")
            return 1
    return 0


# ---------------------------------------------------------------- start and stop

def start():
    """Starts the server unless it runs, and waits until it answers. True if it does."""
    proc = None
    if running() is None:
        if port_taken(port()):
            print(t("win.port_busy", port=port()), file=sys.stderr)
            return False
        paths.ensure_dir(paths.data_dir())
        if from_installer():
            setup_common.keep_views_local()      # as install does
        # python.exe without a window rather than pythonw.exe: programs it starts then share the hidden window instead of opening one
        proc = system.start_detached([system.venv_python(ROOT), os.path.join(BACKEND, "windows.py"), "serve"], cwd=BACKEND,
                                     env={**os.environ, "DEPOTLIVE_AUTO_EXIT": "1", "PYTHONUTF8": "1"},
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end:
        state = running()
        if state and state.get("port") and answers(port_of(state)):
            return True
        if proc and state is None and proc.poll() is not None:
            return False
        time.sleep(0.3)
    return False


def stop(quiet=False):
    """Ends the server of this data folder in order, never any other program. 0 once its process is gone."""
    state = running()
    if state is None and not ending():
        if not quiet:
            say("win.not_running")
        return 0
    end, told = time.monotonic() + WAIT_S, None
    while (state is not None or ending()) and time.monotonic() < end:
        word = (state or {}).get("word")
        if word and word != told:
            paths.write_private(stop_path(), str(word))
            told = word
        time.sleep(0.3)
        state = running()
    if state is not None or ending():
        return fail(t("win.stop_failed", log=log_path()))
    with contextlib.suppress(OSError):
        os.remove(stop_path())
    if not quiet:
        say("run.stopped")
        notify(t("run.stopped"))
    return 0


def convert(action):
    """encrypt or decrypt: nothing of the app may have the data open meanwhile. The server's lock is held, so none starts."""
    was_running = running() is not None
    if was_running and stop(quiet=True):
        return 1
    paths.ensure_dir(paths.data_dir())
    lock = hold()
    if not lock:
        return fail(t("win.stop_failed", log=log_path()))
    try:
        with lock:
            lock.truncate(0)
            code = script("encrypt_data.py", action)
    finally:
        if was_running and not start():
            fail(t("run.no_start", log=log_path()))
    return code


def open_app():
    if running() is None:
        notify(t("run.starting"))
    if not start():
        return fail(t("run.open_failed", log=log_path()))
    os.environ["DEPOTLIVE_PORT"] = str(port_of(running()))
    import launcher
    failed = launcher.open_app()
    if failed:
        notify(t("run.no_browser", url=launcher.address()))
    return failed


def status():
    state = running()
    if state is None:
        say("win.not_running")
        return 3
    say("win.running", url=f"http://localhost:{port_of(state)}", pid=state.get("pid", "?"))
    return 0


# ---------------------------------------------------------------- checks

def _passes(args, cwd=ROOT, env=None, out=subprocess.DEVNULL, err=subprocess.DEVNULL):
    return subprocess.run([python(), "-W", "ignore", *args], cwd=cwd, env=env, stdout=out, stderr=err).returncode == 0


def preflight():
    """Everything that must be fine before new code runs, as in foliowarden.sh: it compiles, a running simulation has its rules, it
    imports, the offline tests pass."""
    code = [os.path.join(ROOT, name) for name in ("backend", *(["tests"] if has_tests() else []))]
    if not _passes(["-m", "compileall", "-q", *code], err=None):
        say("run.syntax")
        return False
    if not _passes([os.path.join(BACKEND, "safety.py"), "profile"], out=None, err=None):
        say("run.not_restarted")
        return False
    # an empty data folder: importing must not touch the real one
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
        env = {**paths.env_for(empty), "DEPOTLIVE_PLAINTEXT": "1"}
        if not _passes(["-c", "import main"], cwd=BACKEND, env=env):
            say("run.no_import")
            return False
    if has_tests() and not _passes(["-m", "unittest", "discover", "-s", "tests", "-t", "."]):
        say("run.tests_fail")
        return False
    return True


def smoke(number):
    return script("smoke.py", f"http://localhost:{number}") == 0


def restart():
    if not preflight():
        notify(t("run.aborted"))
        return 1
    script("safety.py", "backup", stdout=subprocess.DEVNULL)
    if stop(quiet=True):
        return 1
    if not start():
        return fail(t("run.no_start", log=log_path()))
    good = smoke(port_of(running()))
    say("run.restarted" if good else "run.smoke_failed")
    notify(t("run.restarted" if good else "run.smoke_failed"))
    return 0


def check():
    failed = 0
    if has_tests():
        tests = subprocess.run([python(), "-W", "ignore", "-m", "unittest", "discover", "-s", "tests", "-t", "."], cwd=ROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        print("\n".join(tests.stdout.splitlines()[-4:]), flush=True)
        failed = tests.returncode
    data = script("safety.py", "check")
    state = running()
    if state is not None and answers(port_of(state)):
        return 0 if smoke(port_of(state)) and not failed and not data else 1
    say("run.no_server")
    return 1 if failed or data else 0


# ---------------------------------------------------------------- set up and take back

def shortcut_path():
    roaming = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(roaming, "Microsoft", "Windows", "Start Menu", "Programs", appinfo.NAME + ".lnk")


def shortcut():
    """What the entry in the Start menu says. pythonw.exe: opening the app shows no window of its own."""
    return {"target": os.path.join(os.path.dirname(system.venv_python(ROOT)), "pythonw.exe"),
            "arguments": f'"{os.path.join(BACKEND, "windows.py")}" open', "folder": ROOT, "icon": ICON + ",0"}


def write_shortcut(path, spec):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd, env = system.powershell(SHORTCUT, {"FOLIOWARDEN_LINK": path, **{f"FOLIOWARDEN_{k.upper()}": v for k, v in spec.items()}})
    return setup_common.ok_with(cmd, env) and os.path.isfile(path)


def missing_programs(steps):
    """(required ones that are missing, optional notes), both as text for the user."""
    missing, notes = [], []
    if sys.version_info < (3, 12):
        missing.append(t("install.python_old"))
    if "\\windowsapps\\" in sys.base_prefix.lower():      # it keeps what it writes into AppData to itself
        missing.append(t("win.store_python"))
    if any("venv" in s[1] for s in steps) and not setup_common.ok([sys.executable, "-c", "import venv, ensurepip"]):
        missing.append(t("install.no_venv"))
    if any(s[1][0] == "npm" for s in steps):
        for name, purpose in (("node", "install.need_node"), ("npm", "install.need_npm")):
            if not system.program(name):
                missing.append(t("win.need_program", program=name, purpose=t(purpose, version=setup_common.NODE_VERSION)))
        old = system.program("node") and setup_common.old_node()
        if old:
            missing.append(t("install.node_old", found=old, version=setup_common.NODE_VERSION))
    if not system.find_browser(()):
        notes.append(t("install.no_chromium"))
    if not system.program("claude"):
        notes.append(t("install.no_claude"))
    return missing, notes


def chosen_environment():
    """Port and data folder of this call, unless they are the usual ones."""
    env = {k: os.environ[k] for k in KEPT if os.environ.get(k)}
    if env.get("DEPOTLIVE_HOME"):
        env["DEPOTLIVE_HOME"] = os.path.abspath(os.path.expanduser(env["DEPOTLIVE_HOME"]))
    if env.get("DEPOTLIVE_PORT") == "8642":
        del env["DEPOTLIVE_PORT"]
    return env


def adopt_environment():
    """The Start menu and a new terminal have none of the variables given at install."""
    try:
        env = setup_common.load_manifest().get("env")
        for key in KEPT:
            value = (env or {}).get(key)
            if isinstance(value, str) and value and not os.environ.get(key):
                os.environ[key] = value
    except (OSError, ValueError, AttributeError):      # install and uninstall say what is wrong with the list
        pass


def install(args):
    manifest = setup_common.load_manifest()
    env, steps = chosen_environment(), setup_common.setup_steps()
    missing, notes = missing_programs(steps)
    link, spec = shortcut_path(), shortcut()
    entry = manifest["files"].get(link)
    same = bool(entry) and entry.get("spec") == spec and setup_common.sha(link) == entry.get("sha")
    kind = "same" if same else "changes" if os.path.lexists(link) else "new"
    print(t("install.folder", folder=ROOT))
    for text in missing:
        print(t("install.missing", text=text))
    for text in notes:
        print(t("install.hint", text=text))
    setup_common.show_steps(steps)
    print(f"\n=== {link}: {t(f'install.state_{kind}', target=link)}")
    for key, value in spec.items():
        print(f"    {key}: {value}")
    print("\n" + t("win.registry", entry=r"HKCU\Software\Classes\AppUserModelId\foliowarden"))
    in_use = running() is not None
    if in_use and steps:
        print("\n" + t("win.stops"))
    if args.dry_run:
        print("\n" + t("install.dry_run"))
        return 1 if missing else 0
    if missing:
        print("\n" + t("install.missing_first"))
        return 1
    if same and not steps and manifest.get("registered") and manifest.get("env", {}) == env:
        print("\n" + t("install.already"))
        return 0
    if not setup_common.confirmed(args, t("install.question", steps=len(steps), files=int(not same))):
        print(t("install.cancelled_write"))
        return 1
    # Windows cannot replace a file a running program has loaded
    if steps and stop(quiet=True):
        return 1
    if not setup_common.run_steps(steps, manifest):
        return 1
    if not same:
        backup = os.path.join(paths.install_state_dir(), "backup", time.strftime("%Y%m%d-%H%M%S"))
        before = setup_common.save_old(link, backup) if os.path.lexists(link) else None
        entry = manifest["files"].setdefault(link, {"before": before})     # the first state is the one to return to
        written = write_shortcut(link, spec)
        entry.update(sha=setup_common.sha(link), spec=spec if written else None)      # a failed one is written again
        setup_common.save_manifest(manifest)
        if not written:
            print(t("win.shortcut_failed", path=link))
            return 1
    manifest["registered"] = True      # noted first: whatever got into the registry is taken back
    manifest["env"] = env
    setup_common.save_manifest(manifest)
    system.register_app(appinfo.NAME, MESSAGE_ICON)
    setup_common.keep_views_local()
    print("\n" + t("win.done", url=f"http://localhost:{port()}"))
    return 0


def _inside(path, folder):
    path, folder = (os.path.normcase(os.path.realpath(p)) for p in (path, folder))
    return path == folder or path.startswith(folder + os.sep)


def _writable(function, path, _):
    """git and npm leave read-only files, which Windows does not delete."""
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    function(path)


def uninstall(args):
    manifest = setup_common.load_manifest()
    if not manifest["files"] and not manifest["created"] and not manifest.get("registered"):
        print(t("install.nothing"))
        return 0
    if _inside(sys.prefix, os.path.join(ROOT, ".venv")):      # Windows does not delete the program that runs
        print(t("win.in_venv"))
        return 1
    remove, restore, keep = setup_common.removal_plan(manifest)
    # only the folders install may have made, whatever else the list says
    names = tuple(os.sep + os.path.basename(n) for n in setup_common.CREATED)
    created = [p for p in manifest["created"] if p.endswith(names) and os.path.isdir(p) and not os.path.islink(p)]
    for path in remove + created:
        print(f"{t('install.removed'):<15} {path}")
    for path, _ in restore:
        print(f"{t('install.restored'):<15} {path}")
    for path in keep:
        print(t("install.keeps", path=path))
    print(t("install.data_stays", folder=paths.data_dir()))
    data = (paths.data_dir(), os.path.dirname(os.path.abspath(paths.db_path())), paths.pdf_dir())
    for folder in created:
        if any(_inside(d, folder) for d in data):
            print(t("win.data_inside", folder=folder))
            return 1
    if running() is not None:
        print("\n" + t("win.stops"))
    if args.dry_run:
        print("\n" + t("install.dry_run_uninstall"))
        return 0
    if not setup_common.confirmed(args, t("install.confirm")):
        print(t("install.cancelled_change"))
        return 1
    if stop(quiet=True):
        return 1
    try:
        for path in remove:
            os.remove(path)
        for path, before in restore:
            setup_common.bring_back(path, before)
        for path in created:
            shutil.rmtree(path, onexc=_writable)
        if manifest.get("registered"):
            system.unregister_app()
    except OSError as e:
        print(t("win.remove_failed", error=e))      # the list stays, so it can be run again
        return 1
    with contextlib.suppress(FileNotFoundError):
        os.remove(setup_common.manifest_path())
    print("\n" + t("install.removed_all"))
    return 0


# ---------------------------------------------------------------- the commands

def main(argv=None):
    for name in ("stdout", "stderr"):      # pythonw.exe has none
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
    argv = sys.argv[1:] if argv is None else list(argv)
    command, rest = (argv[0].lower(), argv[1:]) if argv else ("open", [])
    adopt_environment()
    if command in ("install", "uninstall"):
        if from_installer():
            say("win.from_installer")
            return 1
        parser = argparse.ArgumentParser(prog=f"foliowarden.ps1 {command}", description=t("install.about"))
        setup_common.add_flags(parser)
        return (install if command == "install" else uninstall)(parser.parse_args(rest))
    if command == "open":
        try:
            return open_app()
        except Exception as e:      # from the Start menu nobody sees a traceback
            return fail(f"{t('run.open_failed', log=log_path())} {e}")
    if command == "serve":
        return serve()
    if command == "start":
        return 0 if start() else fail(t("run.no_start", log=log_path()))
    if command == "stop":
        return stop()
    if command == "restart":
        return restart()
    if command == "status":
        return status()
    if command == "check":
        return check()
    if command == "backup":
        return script("safety.py", "backup")
    if command in ("encrypt", "decrypt"):
        return convert(command)
    if command == "encryption":
        return script("encrypt_data.py", *rest)
    if command == "password":
        return script("applock.py", *rest)
    if command in ("address", "window"):
        return script("launcher.py", command, *rest)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
