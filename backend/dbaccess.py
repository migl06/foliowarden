"""The only way into a database file. No other module imports sqlite3 or sqlcipher3.

A file is what its first bytes say: unencrypted ones are opened with sqlite3 as ever, encrypted ones with SQLCipher and the key
of their data folder (datakey.py). Callers notice no difference: same rows, same errors."""
import fcntl
import functools
import os
import sqlite3
import threading

import datakey

# Rows and errors belong to the driver that made the connection, so callers take them from here as well
Row = sqlite3.Row
Error = sqlite3.Error
_PLAIN = b"SQLite format 3\0"
_lock = threading.Lock()
_open_files = {}      # (device, inode) -> descriptor, see _head


# ---------------------------------------------------------------- what kind of file is it?

def _head(path):
    """The first 16 bytes; b"" for a missing or empty file, None if it cannot be read.

    Closing any descriptor of a file drops all locks this process holds on it (POSIX), also those of a connection in another
    thread. So the descriptor stays open as long as the file exists. Backups are written by one thread and never shared."""
    with _lock:
        try:
            if os.path.basename(os.path.dirname(os.path.abspath(path))) == "backups":
                with open(path, "rb") as f:
                    return f.read(16)
            st = os.stat(path)
            fd = _open_files.get((st.st_dev, st.st_ino))
            if fd is None:
                for key, old in list(_open_files.items()):
                    if not os.fstat(old).st_nlink:
                        os.close(_open_files.pop(key))
                fd = os.open(path, os.O_RDONLY)
                st = os.fstat(fd)
                fd = _open_files.setdefault((st.st_dev, st.st_ino), fd)
            return os.pread(fd, 16, 0)
        except FileNotFoundError:
            return b""
        except OSError:
            return None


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
        if head and head != _PLAIN:
            if not datakey.beside(path):
                raise datakey.Unavailable("key_file", path)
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


def _open_encrypted(path, key, **kwargs):
    opened, cls = _sqlcipher()
    conn = opened(path, factory=cls, **kwargs)
    try:
        conn.execute("PRAGMA cipher_log_level = NONE")
        conn.execute(f"PRAGMA key = \"x'{key}'\"")      # the key itself, not a password to derive it from
        conn.execute("PRAGMA cipher_compatibility = 4")
        conn.key = key
        return conn
    except BaseException:
        conn.close()
        raise


def _start_file(path, key):
    """The first page holds a random salt. Two processes that fill the same empty file would each make up their own."""
    guard = os.open(datakey.beside(path) or os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    try:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if not _head(path):
            conn = _open_encrypted(path, key, timeout=30)
            try:
                conn.execute("PRAGMA user_version = 0")
            finally:
                conn.close()
    finally:
        os.close(guard)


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
    key = datakey.load(like) if is_encrypted(like) else None
    if key and empty and not readonly:
        _start_file(file, key)
    if readonly:
        path = f"file:{path}?mode=ro" + ("&immutable=1" if immutable else "")
    args = {"timeout": timeout, "isolation_level": isolation_level, "uri": readonly}
    conn = _open_encrypted(path, key, **args) if key else sqlite3.connect(path, **args)
    if row_factory:
        conn.row_factory = row_factory
    return conn
