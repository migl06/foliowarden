"""Encrypts an existing data folder, its databases and the files beside them (sealed.py), or undoes that.
Nothing ever starts this but the user.

    ./foliowarden.sh encrypt                     stops the app and its timers, encrypts, starts them again
    ./foliowarden.sh decrypt                     the way back
    ./foliowarden.sh encryption [status|delete-plain|new-code]
    ./foliowarden.sh encryption show <file>      writes one encrypted file (log, PDF) unencrypted to the output

What happens: a new backup, then every database is written anew beside the old one (folder umstellung), compared table by table with
the original, and the recovery code is typed in once. Only then the new files take the place of the old ones, depot.db first.
After the databases come the files beside them, one by one: each is written anew, read back from the disk, compared and only then replaced.

Whenever it stops, even by a power failure, the data stays usable: each file is replaced in one step, and a data folder may hold both
kinds, because every file says itself what it is (dbaccess.py). Started again, it finishes what is left.
"""
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database  # noqa: E402
import datakey  # noqa: E402
import dbaccess  # noqa: E402
import move_data  # noqa: E402
import paths  # noqa: E402
import safety  # noqa: E402
import sealed  # noqa: E402
import system  # noqa: E402
from i18n import t  # noqa: E402

YES = ("j", "ja", "y", "yes", "o", "oui", "s", "si", "sí")


class Stop(RuntimeError):
    """With a text for the user."""


# ---------------------------------------------------------------- what is there

def _filled(files):
    return [p for p in files if os.path.exists(p) and os.path.getsize(p)]


def _demo(db):
    return os.path.exists(os.path.join(os.path.dirname(os.path.abspath(db)), paths.DEMO_NAME))


def plain_copies(db):
    """Unencrypted databases the app does not use itself: old backups and files put aside. Paths relative to the data folder."""
    folder, main = os.path.dirname(os.path.abspath(db)), datakey.main_files(db)
    out = []
    for place in (folder, paths.backup_dir(db)):
        for name in sorted(os.listdir(place)) if os.path.isdir(place) else []:
            path = os.path.join(place, name)
            if ".db" in name and path not in main and os.path.isfile(path) and not os.path.islink(path) and dbaccess.is_plain(path):
                out.append(os.path.relpath(path, folder))
    return out


def _elsewhere():
    """Old folders move_data.py left in the project."""
    return [p for p in (os.path.join(paths.ROOT, n) for n in sorted(os.listdir(paths.ROOT)) if n.startswith("data-alt-"))
            if dbaccess.is_plain(os.path.join(p, paths.DB_NAME))]


def command(action):
    """What to type in a terminal so that it works on the same data as this process."""
    port = os.environ.get("DEPOTLIVE_PORT", "8642")
    env = {**paths.moved_by_env(), **({"DEPOTLIVE_PORT": port} if port != "8642" else {})}
    return system.script_command(paths.ROOT, "encrypt_data.py", [action], env)


def state(db):
    """kind: demo, plain, partly or encrypted."""
    folder = os.path.dirname(os.path.abspath(db))
    files = {os.path.basename(p): not dbaccess.is_plain(p) for p in _filled(datakey.main_files(db))}
    others = [sealed.is_sealed(f.path) for f in sealed.files(db)]
    every = [*files.values(), *others]
    kind = "demo" if _demo(db) else "encrypted" if files and all(every) else "partly" if any(every) else "plain"
    copies = plain_copies(db)
    return {"kind": kind, "files": files, "others": {"all": len(others), "encrypted": sum(others)}, "recovery": datakey.recovery_state(db)["recovery"], "folder": folder,
            "open_folder": paths.open_folder(db), "copies": [{"file": n, "size": os.path.getsize(os.path.join(folder, n)),
                        "time": datetime.fromtimestamp(os.path.getmtime(os.path.join(folder, n))).isoformat(timespec="seconds")} for n in copies],
            "can_delete": bool(files) and all(files.values()), "elsewhere": _elsewhere(),
            "commands": {a: command(a) for a in ("encrypt", "decrypt")}}


# ---------------------------------------------------------------- nobody else may use the data

def active_units():
    """Services and timers of the app that run now."""
    try:
        res = subprocess.run(["systemctl", "--user", "list-units", "--plain", "--no-legend", "--state=active,activating", "foliowarden*", "depotlive*"],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return []
    names = [line.split()[0] for line in res.stdout.splitlines() if line.strip()]
    return [n for n in names if n.endswith((".service", ".timer"))]


def _users(db):
    """Who else uses the data folder. Where an open file blocks, it is asked file by file, so this process must not hold any."""
    if system.OPEN_FILES_BLOCK:
        return [p for p in (*datakey.main_files(db), *(f.path for f in sealed.files(db))) if system.in_use(p)]
    return move_data.users_of(paths.ROOT, [os.path.dirname(os.path.abspath(db))])


def require_idle(db):
    port = move_data.server_answers()
    if port:
        raise Stop(t("crypt.server", port=port))
    units = active_units()
    if units:
        raise Stop(t("crypt.units", names=", ".join(units)))
    busy = _users(db)
    if busy:
        raise Stop(t("crypt.busy", names=", ".join(busy)))


# ---------------------------------------------------------------- the change

def _discard(db):
    """Removes what an interrupted attempt left behind, also its key, unless that one is in use."""
    stage = paths.conversion_dir(db)
    if not os.path.isdir(stage):
        return
    name = datakey.id_in(paths.data_key_path(os.path.join(stage, os.path.basename(db))))
    in_use = [datakey.id_in(p) for p in (paths.data_key_path(db), os.path.join(paths.backup_dir(db), paths.DATA_KEY_NAME))]
    if name and name not in in_use and not os.path.exists(paths.old_data_key_path(db, name)):
        datakey.forget(name)
    shutil.rmtree(stage)


def _settle(files):
    """Opening a database finishes a write that a crash interrupted. What is still there then belongs to somebody."""
    for path in files:
        conn = dbaccess.connect(path, timeout=5)
        try:
            conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        finally:
            conn.close()
        if _filled([path + "-journal", path + "-wal"]):
            raise Stop(t("crypt.journal", file=path))


def _save(db, todo, reason):
    """A new backup of depot.db, and beside it the other databases as they are."""
    file = safety.backup(reason, second_place=False)      # nobody else may read the folder now, see require_idle
    problems = safety.check_file(file)["problems"] if file else [t("safety.no_file")]
    if problems:
        raise Stop(t("crypt.backup_bad", text="; ".join(problems)))
    saved = [file]
    for path in todo:
        if path != os.path.abspath(db) and dbaccess.fingerprint(path) != dbaccess.fingerprint(file):
            stem = os.path.splitext(os.path.basename(path))[0]
            target = os.path.join(paths.backup_dir(db), f"{stem}-{datetime.now():%Y%m%d-%H%M%S}-{reason}.db")
            shutil.copyfile(path, paths.ensure_private_file(target))
            if dbaccess.fingerprint(target) != dbaccess.fingerprint(path):
                raise Stop(t("crypt.backup_bad", text=target))
            saved.append(target)
    return saved


def _stage_key(db, stage):
    """The key the new files get: the one of the folder, the one its encrypted backups already have, or a new one. True if the
    recovery code still has to be made and typed in."""
    target = paths.data_key_path(stage)
    active, earlier = paths.data_key_path(db), os.path.join(paths.backup_dir(db), paths.DATA_KEY_NAME)
    if os.path.exists(active):
        shutil.copyfile(active, paths.ensure_private_file(target))
        datakey.load(stage, prompt=True)
        return False
    if datakey.id_in(earlier):
        shutil.copyfile(earlier, paths.ensure_private_file(target))
        try:
            datakey.load(stage, prompt=True)
            return True
        except datakey.Unavailable as e:
            if e.kind not in ("missing", "missing_no_code"):
                raise
            os.remove(target)          # copy_to_backups keeps the old file under another name
    datakey.create(stage, prompt=True)
    return True


def _confirm_code(stage, say, ask):
    code = datakey.new_recovery_code(stage)
    say("\n" + t("crypt.code_is") + f"\n\n    {code}\n")
    for _ in range(3):
        try:
            return datakey.confirm_recovery_code(stage, ask(t("crypt.type_code") + " "))
        except ValueError as e:
            say(str(e))
    raise Stop(t("crypt.no_code"))


def _swap(db, todo, stage, marks, encrypt):
    """The only part that touches the data in use. Until depot.db is replaced, everything is taken back on an error.

    Where an open file cannot be replaced (Windows), the locks have to go first. Whoever opens a file then makes replacing it
    fail, and each file is compared once more right before."""
    folder, guards, swapped, placed = os.path.dirname(os.path.abspath(db)), [], [], False
    key_file, new_key = paths.data_key_path(db), paths.data_key_path(stage)
    try:
        for path in todo:
            conn = dbaccess.connect(path, timeout=5, isolation_level=None)
            guards.append(conn)
            conn.execute("BEGIN IMMEDIATE")        # nobody can write from here on
        if system.OPEN_FILES_BLOCK:
            while guards:
                guards.pop().close()
        require_idle(db)
        if any(dbaccess.fingerprint(p) != marks[p] for p in todo):
            raise Stop(t("crypt.changed"))
        if encrypt and not os.path.exists(key_file):
            os.rename(new_key, key_file)
            placed = True
            paths.sync_dir(folder)
        for path in todo:
            if system.OPEN_FILES_BLOCK and dbaccess.fingerprint(path) != marks[path]:
                raise Stop(t("crypt.changed"))
            system.replace(os.path.join(os.path.dirname(stage), os.path.basename(path)), path)
            swapped.append(path)
            paths.sync_dir(folder)
    except BaseException as e:
        if placed and not swapped:
            os.rename(key_file, new_key)
        if swapped and isinstance(e, Exception):
            raise Stop(t("crypt.half", error=str(e)))
        raise
    finally:
        for conn in guards:
            conn.close()


def _retire_key(db):
    """The folder is unencrypted again. Its encrypted backups still need the key, so the file goes on living beside them."""
    if os.path.exists(paths.data_key_path(db)):
        datakey.copy_to_backups(db)
        os.remove(paths.data_key_path(db))
        paths.sync_dir(os.path.dirname(os.path.abspath(db)))


def _others(db, encrypt):
    """The files beside the databases that still have to change. Each is opened once, so that a damaged one stops everything
    before anything has changed."""
    rest = [f for f in sealed.files(db) if sealed.is_sealed(f.path) != encrypt]
    for f in rest:
        try:
            sealed.read(*f)
            if not os.access(os.path.dirname(os.path.realpath(f.path)), os.W_OK):
                raise PermissionError(f.path)
        except (OSError, sealed.Damaged) as e:
            raise Stop(str(e))
    return rest


def _change_others(db, rest, encrypt, say):
    """Each file in one step, so it can stop anywhere: what is left is done the next time."""
    try:
        for file in rest:
            sealed.convert(file, encrypt, db)
        for file in sealed.files(db):
            _remove_leftovers(file.path)
        if not encrypt:
            _retire_key(db)
    except Exception as e:
        raise Stop(t("crypt.half", error=str(e)))
    if rest:
        say("  " + t("crypt.same_files", n=len(rest)))


def _remove_leftovers(path):
    """New versions of this file that a crash kept from taking its place. They can be unencrypted."""
    folder, name = os.path.split(path)
    for other in os.listdir(folder):
        if other == "device_sync.json.tmp" or re.fullmatch(re.escape(name) + r"\.\d+\.neu", other):
            os.remove(os.path.join(folder, other))


def change(encrypt, say=print, ask=input):
    """Encrypts (True) or decrypts (False) the data folder in use. False if there was nothing to do."""
    db = os.path.abspath(database.DB_PATH)
    if _demo(db):
        raise Stop(t("crypt.demo"))
    if os.path.islink(db):
        raise Stop(t("crypt.link", file=db))
    require_idle(db)
    files = _filled(datakey.main_files(db))
    if db not in files:
        raise Stop(t("safety.no_file"))
    if datakey.beside(db):
        datakey.load(db, prompt=True)
    todo = [p for p in files if dbaccess.is_plain(p) == encrypt]
    rest = _others(db, encrypt)
    _discard(db)
    if not todo and not rest:
        if not encrypt:
            _retire_key(db)
        say(t("crypt.nothing_encrypt") if encrypt else t("crypt.nothing_decrypt"))
        return False
    if not encrypt and ask(t("crypt.sure_decrypt") + " ").strip().lower() not in YES:
        raise Stop(t("crypt.declined"))
    biggest = max([os.path.getsize(f.path) for f in rest], default=0)
    if shutil.disk_usage(os.path.dirname(db)).free < 3 * sum(map(os.path.getsize, todo)) + biggest + 50e6:
        raise Stop(t("crypt.space"))
    if todo:
        _change_databases(db, todo, encrypt, say, ask)
    _change_others(db, rest, encrypt, say)
    say(t("crypt.done_encrypt") if encrypt else t("crypt.done_decrypt"))
    if encrypt:
        _tell_copies(db, say)
    return True


def _change_databases(db, todo, encrypt, say, ask):
    _settle(todo)
    say(t("crypt.step_backup"))
    for file in _save(db, todo, "vor-verschluesselung" if encrypt else "vor-entschluesselung"):
        say("  " + file)
    marks = {p: dbaccess.fingerprint(p) for p in todo}
    folder = paths.conversion_dir(db)
    stage = os.path.join(folder, os.path.basename(db))      # stands for the data folder to be
    os.mkdir(folder, 0o700)
    try:
        need_code = _stage_key(db, stage) if encrypt else False
        key = datakey.load(stage) if encrypt else None
        say(t("crypt.step_write"))
        for path in todo:
            new = os.path.join(folder, os.path.basename(path))
            dbaccess.convert(path, new, key)
            if dbaccess.is_plain(new) == encrypt:
                raise Stop(t("crypt.differs", file=path, error="kind"))
            try:
                rows = dbaccess.compare(path, new)
            except dbaccess.Error as e:
                raise Stop(t("crypt.differs", file=path, error=str(e)))
            result = safety.check_file(new)
            if result["problems"] or result["facts"] != safety.check_file(path)["facts"]:
                raise Stop(t("crypt.differs", file=path, error="; ".join(result["problems"]) or "facts"))
            say("  " + t("crypt.same", file=os.path.basename(path), tables=len(rows), rows=sum(rows.values())))
        if need_code:
            _confirm_code(stage, say, ask)
        for name in os.listdir(folder):
            with open(os.path.join(folder, name), "rb+") as f:      # Windows flushes only what may be written
                os.fsync(f.fileno())
        paths.sync_dir(folder)
        say(t("crypt.step_swap"))
        _swap(db, todo, stage, marks, encrypt)
    except BaseException:
        _discard(db)
        raise
    if encrypt:
        datakey.copy_to_backups(db)
    _discard(db)
    found = database.problem()
    if found:
        raise Stop(str(found))
    safety.backup("verschluesselt" if encrypt else "entschluesselt")


def _tell_copies(db, say):
    copies = plain_copies(db)
    if copies:
        say(t("crypt.copies", n=len(copies)))
        for name in copies:
            say("  " + os.path.join(os.path.dirname(os.path.abspath(db)), name))
    for folder in _elsewhere():
        say("  " + folder)
    say(t("crypt.foreign"))


# ---------------------------------------------------------------- the old unencrypted copies

def delete_plain(names, db):
    """Deletes these of plain_copies(), once the encrypted data and an encrypted backup are proven good and the code is confirmed."""
    now = state(db)
    if not now["can_delete"] or not now["recovery"]:
        raise Stop(t("crypt.delete_early"))
    good = [b["path"] for b in safety.list_backups() if not dbaccess.is_plain(b["path"]) and not b["suspect"]]
    if not good or any(safety.check_file(p)["problems"] for p in (db, good[-1])):
        raise Stop(t("crypt.delete_no_backup"))
    gone = 0
    for name in set(names) & set(plain_copies(db)):
        path = os.path.join(now["folder"], name)
        os.remove(path)
        gone += 1
        if name.endswith(".db") and os.path.exists(path[:-3] + ".json"):
            os.remove(path[:-3] + ".json")
    return gone


# ---------------------------------------------------------------- command line

def _ask(question):
    try:
        return input(question)
    except EOFError:
        return ""


def _status(db, say):
    now = state(db)
    say({"demo": t("crypt.is_demo"), "plain": t("crypt.is_plain"), "partly": t("crypt.is_partly"), "encrypted": t("crypt.is_encrypted")}[now["kind"]])
    for name, encrypted in now["files"].items():
        say(f"  {os.path.join(now['folder'], name)}: " + (t("crypt.word_encrypted") if encrypted else t("crypt.word_plain")))
    if now["others"]["all"]:
        say("  " + t("crypt.others_state", n=now["others"]["all"], done=now["others"]["encrypted"]))
    if now["kind"] == "encrypted":
        say(t("crypt.has_code") if now["recovery"] else t("crypt.lacks_code"))
        _tell_copies(db, say)


def main(argv):
    action = argv[0] if len(argv) == 1 or argv[:1] == ["show"] and len(argv) == 2 else "status" if not argv else ""
    db = database.DB_PATH
    try:
        if action in ("encrypt", "decrypt"):
            change(action == "encrypt", ask=_ask)
        elif action == "status":
            _status(db, print)
        elif action == "show" and len(argv) == 2:
            file = next((f for f in sealed.files(db) if os.path.realpath(f.path) == os.path.realpath(argv[1])), None)
            if not file:
                raise Stop(t("safety.no_file"))
            sys.stdout.buffer.write(sealed.read(*file))
        elif action == "delete-plain":
            copies = plain_copies(db)
            _tell_copies(db, print)
            if copies:
                if _ask(t("crypt.sure_delete", n=len(copies)) + " ").strip().lower() not in YES:
                    raise Stop(t("crypt.declined"))
                print(t("crypt.deleted", n=delete_plain(copies, db)))
        elif action == "new-code":
            if not datakey.recovery_state(db)["encrypted"]:
                raise Stop(t("crypt.is_plain"))
            _confirm_code(db, print, _ask)
            print(t("crypt.code_changed"))
        else:
            print(__doc__)
            return 2
    except KeyboardInterrupt:
        print("\n" + t("crypt.stopped", error="Ctrl+C"))
        return 1
    except Exception as e:      # whatever it was, the data is usable, see change()
        print(t("crypt.stopped", error=str(e) or type(e).__name__), file=sys.stderr if action == "show" else sys.stdout)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
