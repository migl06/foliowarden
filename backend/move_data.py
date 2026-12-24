"""Moves the user's data out of the project folder to ~/.local/share/depotlive. Stop the server first.

    python backend/move_data.py --dry-run     # checks everything, changes nothing
    python backend/move_data.py

It copies, checks the copy (same files with the same checksums, integrity and row counts of every database, checksum chain of the
sim ledgers) and only then switches over. The old folders stay as data-alt-<time> and pdf_uploads-alt-<time>. In doubt it stops and
leaves everything as it was. A plain file named data takes the old folder's place, so a program that still knows the old path
fails instead of starting an empty database there.
"""
import hashlib
import os
import shutil
import socket
import stat
import subprocess
import sys
import urllib.parse
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import appinfo
import dbaccess  # noqa: E402
import paths  # noqa: E402


class MoveError(RuntimeError):
    pass


# ---------------------------------------------------------------- is anybody using the data?

def server_answers():
    port = int(os.environ.get("DEPOTLIVE_PORT", "8642"))
    with socket.socket() as s:
        s.settimeout(0.5)
        return port if s.connect_ex(("127.0.0.1", port)) == 0 else None


def _inside(path, folders):
    return any(path == f or path.startswith(f + os.sep) for f in folders)


def users_of(root):
    """Programs of this installation (server, sim jobs, MCP server) and anything that holds one of its data files open."""
    if not os.path.isdir("/proc/self/fd"):
        raise MoveError("Laufende Programme lassen sich hier nicht prüfen (kein /proc).")
    root = os.path.realpath(root)      # /proc shows real paths
    backend = os.path.join(root, "backend")
    data = [paths.project_data_dir(root), os.path.join(root, "pdf_uploads")]
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) == os.getpid():
            continue
        proc = os.path.join("/proc", pid)
        try:
            with open(os.path.join(proc, "cmdline"), "rb") as f:
                args = [os.fsdecode(a) for a in f.read().split(b"\0") if a]
            cwd = os.readlink(os.path.join(proc, "cwd"))
            files = []
            for fd in os.listdir(os.path.join(proc, "fd")):
                try:
                    files.append(os.readlink(os.path.join(proc, "fd", fd)))
                except OSError:
                    pass
        except OSError:      # ended meanwhile, or another user's process
            continue
        python = bool(args) and "python" in os.path.basename(args[0])
        ours = python and (_inside(cwd, [backend]) or any(_inside(os.path.realpath(os.path.join(cwd, a)), [backend]) for a in args[1:]))
        if ours or _inside(cwd, data) or any(_inside(p, data) for p in files):
            found.append(f"{pid} ({' '.join(args)[:100]})")
    return found


def require_idle(root):
    port = server_answers()
    if port:
        raise MoveError(f"Auf Port {port} läuft noch ein Server. Erst beenden: ./depotlive.sh stop")
    busy = users_of(root)
    if busy:
        raise MoveError(f"Diese Programme benutzen {appinfo.NAME} noch, bitte beenden oder abwarten: " + ", ".join(busy))


# ---------------------------------------------------------------- what is there

def inventory(folder):
    """{relative path: (size, sha256)}, folders as None. Only plain files and folders are accepted."""
    out = {}

    def walk(rel):
        with os.scandir(os.path.join(folder, rel)) as entries:
            for e in sorted(entries, key=lambda e: e.name):
                name = os.path.join(rel, e.name)
                mode = e.stat(follow_symlinks=False).st_mode
                if stat.S_ISDIR(mode):
                    out[name] = None
                    walk(name)
                elif stat.S_ISREG(mode):
                    with open(e.path, "rb") as f:
                        out[name] = (os.fstat(f.fileno()).st_size, hashlib.file_digest(f, "sha256").hexdigest())
                else:
                    raise MoveError(f"{e.path} ist weder Datei noch Ordner (Verknüpfung?).")

    walk("")
    return out


def _is_database(path):
    with open(path, "rb") as f:
        return f.read(16) == b"SQLite format 3\0"


def databases(folder, files):
    """{relative path: {table: rows}} of every database, after its integrity check."""
    out = {}
    for name, info in files.items():
        path = os.path.join(folder, name)
        if info and info[0] and name.endswith(("-journal", "-wal")):
            raise MoveError(f"{path}: ein Schreibvorgang wurde nicht beendet. {appinfo.NAME} einmal starten und wieder beenden.")
        if not info or not _is_database(path):
            continue
        # immutable: reading must not leave lock or journal files behind
        conn = dbaccess.connect(urllib.parse.quote(path), readonly=True, immutable=True)
        try:
            res = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if res != "ok":
                raise MoveError(f"{path} ist beschädigt: {res}")
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            out[name] = {t: conn.execute('SELECT COUNT(*) FROM "{}"'.format(t.replace('"', '""'))).fetchone()[0] for t in tables}
        except dbaccess.Error as e:
            raise MoveError(f"{path} lässt sich nicht lesen: {e}")
        finally:
            conn.close()
    return out


def check_chain(db):
    import safety
    import simulation
    for book, rows in safety._read_ledgers(urllib.parse.quote(db)).items():
        chain = simulation.verify_chain(rows)
        if not chain["ok"]:
            raise MoveError(f"Sim-Protokoll '{book}' in {db}: {chain['message']}")


def check_folder(folder):
    files = inventory(folder)
    return files, databases(folder, files)


# ---------------------------------------------------------------- the move

def copy_tree(src, dst, files):
    os.mkdir(dst, 0o700)
    for name, info in files.items():
        target = os.path.join(dst, name)
        if info is None:
            os.mkdir(target, 0o700)
        else:
            paths.ensure_private_file(target)
            shutil.copyfile(os.path.join(src, name), target)
            st = os.stat(os.path.join(src, name))
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))      # the backup rotation goes by the file time


def data_dir_of_a_new_process(root):
    """What the installation itself answers now, not this process."""
    res = subprocess.run([sys.executable, os.path.join(root, "backend", "paths.py")], capture_output=True, text=True, timeout=60)
    return res.stdout.strip()


def switch(root, partial, target, renames, note):
    """Every step can be undone; the last rename decides which folder the app uses."""
    done = []
    try:
        if os.path.isdir(target):
            os.rmdir(target)         # checked before: empty
        os.rename(partial, target)
        done.append((partial, target))
        for old, new in renames:
            os.rename(old, new)
            done.append((old, new))
        data = paths.project_data_dir(root)
        with open(data, "x", encoding="utf-8") as f:
            f.write(note)
        now = data_dir_of_a_new_process(root)
        if now != target:
            raise MoveError(f"Nach dem Umschalten würde {appinfo.NAME} {now or 'keinen Ordner'} benutzen.")
    except BaseException:
        if any(old == paths.project_data_dir(root) for old, _ in done) and os.path.isfile(paths.project_data_dir(root)):
            os.remove(paths.project_data_dir(root))
        for old, new in reversed(done):
            os.rename(new, old)
        raise


def move(root=paths.ROOT, dry_run=False, say=print):
    for var in ("DEPOTLIVE_HOME", "DEPOTLIVE_DB"):
        if os.environ.get(var):
            raise MoveError(f"{var} ist gesetzt, damit ist der Ort schon festgelegt.")
    src, target = paths.project_data_dir(root), paths.default_dir()
    pdfs = os.path.join(root, "pdf_uploads")
    if not os.path.isfile(os.path.join(src, paths.DB_NAME)):
        raise MoveError(f"In {src} liegt keine {paths.DB_NAME}. Benutzt wird {paths.data_dir(root)}.")
    if os.path.islink(src) or os.path.islink(pdfs):
        raise MoveError("data/ oder pdf_uploads/ ist eine Verknüpfung.")
    if os.path.lexists(target) and (os.path.islink(target) or not os.path.isdir(target) or os.listdir(target)):
        raise MoveError(f"{target} gibt es schon und ist nicht leer.")
    if os.path.lexists(os.path.join(src, "pdf_uploads")):
        raise MoveError(f"{src} enthält schon einen Ordner pdf_uploads.")
    require_idle(root)

    sources = [(src, "")] + ([(pdfs, "pdf_uploads")] if os.path.isdir(pdfs) else [])
    before = {folder: check_folder(folder) for folder, _ in sources}
    if paths.DB_NAME not in before[src][1]:
        raise MoveError(f"{os.path.join(src, paths.DB_NAME)} ist keine Datenbank.")
    check_chain(os.path.join(src, paths.DB_NAME))
    size = sum(i[0] for files, _ in before.values() for i in files.values() if i)
    for folder, sub in sources:
        files, dbs = before[folder]
        say(f"{folder} -> {os.path.join(target, sub) if sub else target}: {sum(1 for i in files.values() if i)} Dateien, {len(dbs)} Datenbanken geprüft")
    say("Hinweis: Der Arbeitsordner der Sim-KI zieht mit um (sim_agent/). Anweisung, Werkzeuge und Regeln bleiben gleich.")
    parent = os.path.dirname(target)
    probe = parent
    while not os.path.isdir(probe):
        probe = os.path.dirname(probe)
    if shutil.disk_usage(probe).free < size * 1.2 + 50e6:
        raise MoveError(f"Zu wenig Platz in {probe}.")
    if dry_run:
        say(f"Probelauf: alles in Ordnung, {size / 1e6:.1f} MB würden umziehen. Nichts geändert.")
        return target

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    renames = [(folder, f"{folder}-alt-{stamp}") for folder, _ in reversed(sources)]      # data/ last
    if any(os.path.lexists(new) for _, new in renames):
        raise MoveError("Ein Ordner mit dem neuen Namen besteht schon.")
    partial = f"{target}.umzug-{stamp}"
    paths.ensure_dir(parent)
    try:
        for folder, sub in sources:
            copy = os.path.join(partial, sub) if sub else partial
            copy_tree(folder, copy, before[folder][0])
            if check_folder(copy) != before[folder]:      # data/ is compared before pdf_uploads/ is copied into it
                raise MoveError(f"Die Kopie von {folder} stimmt nicht mit dem Original überein.")
        check_chain(os.path.join(partial, paths.DB_NAME))
        os.sync()
        if any(inventory(folder) != before[folder][0] for folder, _ in sources):
            raise MoveError("Die Daten haben sich während des Kopierens geändert.")
        require_idle(root)           # a job may have started meanwhile
        old_data = renames[-1][1]
        switch(root, partial, target, renames, f"Die Daten von {appinfo.NAME} liegen jetzt in {target}\nDer alte Stand liegt in {old_data}\n")
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    say(f"Umgezogen nach {target}. Der alte Stand bleibt in: " + ", ".join(new for _, new in renames))
    return target


def main(argv):
    if set(argv) - {"--dry-run"}:
        print(__doc__)
        return 2
    try:
        move(dry_run="--dry-run" in argv)
    except Exception as e:      # whatever it was, move() has undone its steps
        print(f"Abgebrochen, es bleibt alles beim Alten: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
