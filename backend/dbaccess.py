"""The only way into a database file. No other module imports sqlite3 or sqlcipher3.

A file is what its first bytes say: unencrypted ones are opened with sqlite3 as ever, encrypted ones with SQLCipher and the key
of their data folder (datakey.py). Callers notice no difference: same rows, same errors."""
import functools
import hashlib
import itertools
import marshal
import os
import sqlite3
import subprocess
import threading

import datakey
import system

# Rows and errors belong to the driver that made the connection, so callers take them from here as well
Row = sqlite3.Row
Error = sqlite3.Error
_PLAIN = b"SQLite format 3\0"
_lock = threading.Lock()
_open_files = {}      # (device, inode) -> descriptor, see _head


# ---------------------------------------------------------------- what kind of file is it?

def _read(path, take):
    """take(descriptor) of the file; b"" for a missing one, None if it cannot be read.

    Closing any descriptor of a file drops all locks this process holds on it (POSIX), also those of a connection in another
    thread. So the descriptor stays open as long as the file exists. Backups are written by one thread and never shared.
    Windows has no such rule, but an open file could not be replaced there."""
    with _lock:
        try:
            if not system.CLOSING_DROPS_LOCKS or os.path.basename(os.path.dirname(os.path.abspath(path))) == "backups":
                with open(path, "rb") as f:
                    return take(f.fileno())
            st = os.stat(path)
            fd = _open_files.get((st.st_dev, st.st_ino))
            if fd is None:
                for key, old in list(_open_files.items()):
                    if not os.fstat(old).st_nlink:
                        os.close(_open_files.pop(key))
                fd = os.open(path, os.O_RDONLY)
                st = os.fstat(fd)
                fd = _open_files.setdefault((st.st_dev, st.st_ino), fd)
            return take(fd)
        except FileNotFoundError:
            return b""
        except OSError:
            return None


def _head(path):
    """The first 16 bytes; b"" for a missing or empty file, None if it cannot be read."""
    return _read(path, lambda fd: system.read_at(fd, 16, 0))


def fingerprint(path):
    """SHA-256 of the file. Safe while this process holds a lock on it, unlike opening and closing it anew."""
    def take(fd):
        digest, at = hashlib.sha256(), 0
        while block := system.read_at(fd, 1 << 20, at):
            digest.update(block)
            at += len(block)
        return digest.hexdigest()
    return _read(path, take)


def copy_raw(path, target):
    """The bytes of a database that is too damaged for a backup, without dropping this process's locks on it."""
    def take(fd):
        at = 0
        with open(target, "wb") as f:
            while block := system.read_at(fd, 1 << 20, at):
                f.write(block)
                at += len(block)
            f.flush()
            os.fsync(f.fileno())
        return at
    if not _read(path, take):
        raise OSError(f"{path} -> {target}")


def is_plain(path):
    return _head(path) == _PLAIN


def is_encrypted(path):
    """Without datakey.json a file with an unknown start counts as a damaged database, like before there was encryption."""
    head = _head(path)
    if head:
        return head != _PLAIN and datakey.known(path)
    return head is not None and datakey.beside(path) is not None


def is_database(path):
    return is_plain(path) or (path.endswith(".db") and bool(_head(path)) and is_encrypted(path))


def problem(path, prompt=False):
    """Why the database `path` cannot be used now, as datakey.Unavailable, or None. A new data folder gets its key here."""
    try:
        head = _head(path)
        if head == b"":
            datakey.prepare(path, is_plain, prompt)
            if datakey.beside(path):
                datakey.load(path, prompt)
        elif head == _PLAIN:
            if datakey.beside(path):                # a conversion was interrupted: other files may need the key
                datakey.load(path, prompt)
        else:
            if not datakey.known(path):
                raise datakey.Unavailable("key_file", path)
            key_of(path, prompt)
            conn = connect(path)
            try:
                conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            except sqlite3.OperationalError:       # busy: the key fits or not, that shows later
                pass
            except Error:
                raise datakey.Unavailable("wrong", path)
            finally:
                conn.close()
    except datakey.Unavailable as e:
        return e
    return None


# ---------------------------------------------------------------- SQLCipher, looking like sqlite3

@functools.cache
def _sqlcipher():
    """The connection class for encrypted files. Loaded on first use."""
    try:
        import sqlcipher3.dbapi2 as driver
    except ImportError:
        raise datakey.Unavailable("package")

    def same_errors(method):
        @functools.wraps(method)
        def call(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except driver.Error as e:
                error = getattr(sqlite3, type(e).__name__, Error)(*e.args)
                for name in ("sqlite_errorcode", "sqlite_errorname"):
                    if hasattr(e, name):
                        setattr(error, name, getattr(e, name))
            raise error
        return call

    def own_row(value):
        return driver.Row if value is Row else value

    class Cursor(driver.Cursor):
        def __setattr__(self, name, value):
            super().__setattr__(name, own_row(value) if name == "row_factory" else value)

    class Connection(driver.Connection):
        key = None

        def __setattr__(self, name, value):
            super().__setattr__(name, own_row(value) if name == "row_factory" else value)

        def cursor(self, factory=Cursor):
            return super().cursor(factory)

        def backup(self, target, **kwargs):
            """Only into a file with the same key: SQLite copies pages, it does not convert."""
            if getattr(target, "key", None) != self.key:
                raise Error("backup needs a target with the same key")
            return super().backup(target, **kwargs)

    for cls, names in ((Cursor, "execute executemany executescript fetchone fetchmany fetchall close __next__"),
                       (Connection, "execute executemany executescript commit rollback close cursor backup __enter__ __exit__")):
        for name in names.split():
            setattr(cls, name, same_errors(getattr(cls, name)))
    return same_errors(driver.connect), Connection


def _raw(key):
    return f"x'{key}'"      # the key itself, not a password to derive it from


def _open_encrypted(path, key, **kwargs):
    """Without a key SQLCipher opens unencrypted files, only for convert()."""
    opened, cls = _sqlcipher()
    conn = opened(path, factory=cls, **kwargs)
    try:
        conn.execute("PRAGMA cipher_log_level = NONE")
        if key:
            conn.execute(f"PRAGMA key = \"{_raw(key)}\"")
            conn.execute("PRAGMA cipher_compatibility = 4")
        conn.key = key
        return conn
    except BaseException:
        conn.close()
        raise


def _opens(path, key):
    conn = _open_encrypted(path, key)
    try:
        conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
    except sqlite3.OperationalError:       # busy
        pass
    except Error:
        return False
    finally:
        conn.close()
    return True


def key_of(path, prompt=False):
    """The key of an encrypted database. If several come into question, the one that opens it."""
    files = datakey.files(path)
    if len(files) < 2:
        return datakey.load(path, prompt)
    problem = None
    for file in files:
        try:
            key = datakey.load(path, prompt, file)
        except datakey.Unavailable as e:
            problem = e if not problem or problem.kind == "key_file" else problem
            continue
        if _opens(path, key):
            return key
    raise problem or datakey.Unavailable("wrong", path)


def _start_file(path, key):
    """The first page holds a random salt. Two processes that fill the same empty file would each make up their own."""
    with system.guarded(datakey.beside(path) or os.path.dirname(os.path.abspath(path))):
        if not _head(path):
            conn = _open_encrypted(path, key, timeout=30)
            try:
                conn.execute("PRAGMA user_version = 0")
            finally:
                conn.close()


def connect(path, *, timeout=5.0, isolation_level="", row_factory=None, readonly=False, immutable=False, same_as=None):
    """Opens `path`; without further arguments like sqlite3.connect. isolation_level=None leaves the transactions to the caller.

    readonly puts the path into a file: URI exactly as given, so a caller whose path may hold %, ? or # quotes it first.
    immutable (only with readonly) is for a file nobody writes to: reading it leaves no lock or journal files behind.
    same_as: an empty file becomes the same kind as this other database, with the same key (for backups).
    datakey.Unavailable: the file is encrypted, or would have to be, and the key cannot be had."""
    if immutable and not readonly:
        raise ValueError("immutable needs readonly")
    file = datakey.file_of_uri(path) if readonly else path
    empty = _head(file) == b""
    if empty and not readonly and same_as is None:
        datakey.prepare(file, is_plain)
    like = same_as if empty and same_as is not None else file
    key = key_of(like) if is_encrypted(like) else None
    if key and empty and not readonly:
        _start_file(file, key)
    if readonly:
        path = f"file:{path}?mode=ro" + ("&immutable=1" if immutable else "")
    args = {"timeout": timeout, "isolation_level": isolation_level, "uri": readonly}
    conn = _open_encrypted(path, key, **args) if key else sqlite3.connect(path, **args)
    if row_factory:
        conn.row_factory = row_factory
    return conn


# what a query written by an AI may do: select, read a column, call a function, recurse (33, unnamed before Python 3.11)
_READING = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, 33)
QUERY_ERRORS = (sqlite3.Error, sqlite3.Warning)
MAX_RESULT = 4_000_000      # bytes a query may answer with
_START = 3                  # seconds a busy computer may need to start and load on top of the query's own time

# The other process of read_apart(). SQLite's hard_heap_limit counts for a whole process, so the server cannot set it for one query.
# The system's limit on top holds what SQLite does not count: rows in Python, or an SQLite built without counting. limit_time and
# limit_memory come from system.py.
_APART = """
import marshal, os, sqlite3, sys, time
sql, limit, seconds, memory, most, reading, names = marshal.load(sys.stdin.buffer)
limit_time(int(seconds) + 5)
data = sys.stdin.buffer.read()
conn = sqlite3.connect(":memory:")
conn.execute("PRAGMA temp_store = MEMORY")
conn.deserialize(data)
own = len(data)
del data
used, columns, rows, size = set(), None, [], 0

def allow(action, first, *_):
    if action == sqlite3.SQLITE_READ and first in names:
        used.add(first)
    return sqlite3.SQLITE_OK if action in reading else sqlite3.SQLITE_DENY

try:
    conn.execute(f"PRAGMA hard_heap_limit = {own + memory}").fetchall()
    limit_memory(own + memory + 32_000_000)       # 32 MB: Python and the answer
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
    conn.set_authorizer(allow)
    end = time.monotonic() + seconds
    conn.set_progress_handler(lambda: time.monotonic() > end, 1000)
    cursor = conn.execute(sql)
    if cursor.description:
        columns = [d[0] for d in cursor.description]
        while len(rows) < limit and (row := cursor.fetchone()):
            size += len(marshal.dumps(row))
            if size > most:
                raise MemoryError
            rows.append(row)
    out = marshal.dumps(("ok", columns, rows, sorted(used)))
except Exception as e:
    rows = row = None
    full = isinstance(e, MemoryError) or getattr(e, "sqlite_errorcode", 0) == sqlite3.SQLITE_NOMEM
    out = marshal.dumps(("memory",) if full else ("error", str(e)[:1000]))
sys.stdout.buffer.write(out)
sys.stdout.buffer.flush()
os._exit(0)
"""


def scratch():
    """An empty database in memory; no file behind it."""
    return sqlite3.connect(":memory:")


def read_apart(conn, sql, *, limit, seconds, memory, names):
    """(column names or None, rows, which of the tables `names` were read) of a query nobody has checked.

    It runs in a short-lived process on a copy of the scratch database `conn`, can only read there, for at most `seconds` and with
    at most `memory` bytes on top of the copy. MemoryError: it wanted more."""
    task = marshal.dumps((sql, limit, seconds, memory, MAX_RESULT, _READING, tuple(names)))

    def fill(f):
        f.write(task)
        f.write(conn.serialize())
    try:
        code, out = system.run_apart(_APART, fill, seconds + _START)
    except subprocess.TimeoutExpired:      # inside one long step SQLite does not look at the clock
        raise Error("interrupted")
    except OSError as e:
        raise Error(str(e))
    if code or not out:
        if code == system.OUT_OF_TIME:
            raise Error("interrupted")
        raise MemoryError                  # not even enough left for an answer, or ended by the system
    kind, *rest = marshal.loads(out)
    if kind == "memory":
        raise MemoryError
    if kind == "error":
        raise Error(*rest)
    return tuple(rest)


# ---------------------------------------------------------------- from one kind to the other

def convert(source, target, key):
    """Writes a new file with everything in `source`, encrypted with `key` or, with None, unencrypted. The source is only read.
    This process must not hold a lock on the source: closing the second SQLite library's file would drop it."""
    old = key_of(source) if is_encrypted(source) else None
    os.close(system.create_private(target))
    conn = _open_encrypted(source, old, timeout=30, isolation_level=None)
    try:
        conn.execute("ATTACH DATABASE ? AS target KEY ?", (target, _raw(key) if key else ""))
        conn.execute("SELECT sqlcipher_export('target')").fetchall()
        for name in ("user_version", "application_id"):       # the only two the export leaves out
            conn.execute(f"PRAGMA target.{name} = {int(conn.execute(f'PRAGMA main.{name}').fetchone()[0])}")
        conn.execute("DETACH DATABASE target")
    finally:
        conn.close()


def compare(a, b):
    """{table: rows} if both databases hold exactly the same, whatever their kind. Otherwise Error names the difference."""
    one = connect(a)
    try:
        two = connect(b)
    except BaseException:
        one.close()      # Windows does not delete a file that is still open
        raise
    try:
        for conn in (one, two):
            conn.text_factory = lambda raw: ("text", raw)       # text and bytes must not pass for each other
        def both(sql):
            return one.execute(sql), two.execute(sql)
        for what in ("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name", "PRAGMA user_version", "PRAGMA application_id"):
            x, y = both(what)
            if x.fetchall() != y.fetchall():
                raise Error("schema")
        out = {}
        for (_, raw), in one.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall():
            name = raw.decode()
            select = 'SELECT * FROM "{}"'.format(name.replace('"', '""'))
            try:
                rows = both(select + " ORDER BY rowid")
            except sqlite3.OperationalError:                     # a table WITHOUT ROWID is in the order of its key
                rows = both(select)
            count = 0
            for x, y in itertools.zip_longest(*rows):
                if repr(x) != repr(y):                           # repr: 1 is not 1.0
                    raise Error(f"table {name}, row {count + 1}")
                count += 1
            out[name] = count
        return out
    finally:
        one.close()
        two.close()
