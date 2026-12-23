"""The only way into a database file. No other module imports sqlite3, so that encryption later has one place to go."""
import sqlite3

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
