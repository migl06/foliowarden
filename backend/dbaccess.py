"""The only way into a database file. No other module imports sqlite3, so that encryption later has one place to go."""
import sqlite3
import time

# Rows and errors belong to the driver that made the connection, so callers take them from here as well
Row = sqlite3.Row
Error = sqlite3.Error


def connect(path, *, timeout=5.0, isolation_level="", row_factory=None, readonly=False, immutable=False):
    """Opens `path`; without further arguments like sqlite3.connect. isolation_level=None leaves the transactions to the caller.

    readonly puts the path into a file: URI exactly as given, so a caller whose path may hold %, ? or # quotes it first.
    immutable (only with readonly) is for a file nobody writes to: reading it leaves no lock or journal files behind."""
    if immutable and not readonly:
        raise ValueError("immutable needs readonly")
    if readonly:
        path = f"file:{path}?mode=ro" + ("&immutable=1" if immutable else "")
    conn = sqlite3.connect(path, timeout=timeout, isolation_level=isolation_level, uri=readonly)
    if row_factory:
        conn.row_factory = row_factory
    return conn


# what a query written by an AI may do: select, read a column, call a function, recurse (33, unnamed before Python 3.11)
_READING = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, 33)
QUERY_ERRORS = (sqlite3.Error, sqlite3.Warning)


def scratch():
    """An empty database in memory; no file behind it."""
    return sqlite3.connect(":memory:")


def only_reading(conn, seconds, on_read):
    """From here on `conn` can only read, for at most `seconds`; on_read(table) is told what was read."""
    def allow(action, first, *_):
        if action == sqlite3.SQLITE_READ:
            on_read(first)
        return sqlite3.SQLITE_OK if action in _READING else sqlite3.SQLITE_DENY

    conn.set_authorizer(allow)
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
    end = time.monotonic() + seconds
    conn.set_progress_handler(lambda: time.monotonic() > end, 1000)
