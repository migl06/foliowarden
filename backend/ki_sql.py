"""Queries an AI writes itself, for what the other tools cannot answer.

A query never sees the app's database. For each one an empty SQLite database in memory gets the tables it names, filled with the
same rows the AI cards use. It may only read there; settings, keys and logins are never in it.
"""
import math
import re

import dbaccess
from ai_provider import AskError
from i18n import t

MAX_SQL, MAX_ROWS, MAX_SECONDS = 4000, 100, 2.0
NUMERIC = ("eur", "pct", "num", "int")


def tables(catalog):
    """{name: {column: type}} of everything a query may read."""
    return {name: {f: spec[0] for f, spec in c["fields"].items()} for name, c in catalog.items()}


def _cell(value):
    if isinstance(value, bool) or value is None:
        return None if value is None else int(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return value if isinstance(value, (int, str)) else str(value)


def run(sql, schema, read, limit=MAX_ROWS):
    """(column names, rows). read(table) delivers the rows of a table."""
    sql = str(sql or "").strip()
    if not sql or len(sql) > MAX_SQL:
        raise AskError(t("kid.sql_shape"))
    words = set(re.findall(r"\w+", sql.lower()))
    conn = dbaccess.scratch()
    try:
        for name, cols in schema.items():
            spec = ", ".join(f'"{c}" {"REAL" if kind in NUMERIC else "TEXT"}' for c, kind in cols.items())
            conn.execute(f'CREATE TABLE "{name}" ({spec})')
            if name in words:
                conn.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(cols))})',
                                 [[_cell(row.get(c)) for c in cols] for row in read(name)])
        conn.commit()
        dbaccess.only_reading(conn, MAX_SECONDS)
        cursor = conn.execute(sql)
        if not cursor.description:
            raise AskError(t("kid.sql_shape"))
        return [d[0] for d in cursor.description], cursor.fetchmany(limit)
    except (*dbaccess.QUERY_ERRORS, OverflowError, MemoryError) as e:
        raise AskError(t("kid.sql_error", why=str(e)[:200]))
    finally:
        conn.close()
