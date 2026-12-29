"""
Queries an AI writes itself: for cards of their own (AI dashboard) and, if the user lets the AI read values, for what the other
tools cannot answer.

The query never sees the app's database. For each run an empty SQLite database in memory gets the tables the query names,
filled with the same rows the other AI cards use. It may only read there; settings, keys and logins are never in it. The query
itself runs in a process of its own with little time and memory (dbaccess.read_apart), so that a bad one cannot harm the server.
"""
import functools
import math
import re

import dbaccess
from ai_provider import AskError
from i18n import t

MAX_VIEWS, MAX_SQL, MAX_COLUMNS, MAX_SERIES = 4, 4000, 8, 8
MAX_ROWS = {"line": 5000}          # any other kind: 200
MAX_SECONDS = 2.0
MAX_MEMORY = 64_000_000           # bytes on top of the rows it reads
TYPES = ("text", "date", "month", "eur", "pct", "num", "int")
NUMERIC = ("eur", "pct", "num", "int")
KINDS = ("number", "bar", "column", "line", "donut", "table")

# courses over time that no ready-made card reads: name -> (label, description, {column: type})
EXTRA = {  # i18n-ok
    "broker_history": ("Verlauf je Broker", "Echtgeld, eine Zeile je Broker und Tag seit dessen erster Buchung; profit in Euro und twr in Prozent laufen auf",  # i18n-ok
                       {"date": "date", "broker": "text", "value": "eur", "net_invested": "eur", "profit": "eur", "twr": "pct"}),
    "stock_history": ("Verlauf je Aktie", "Echtgeld, eine Zeile je gehaltener Aktie und Handelstag",  # i18n-ok
                      {"date": "date", "name": "text", "shares": "num", "price": "eur", "value": "eur"}),
}  # i18n-ok


def tables(catalog):
    """{name: {column: type}} of everything a query may read."""
    out = {name: {f: spec[0] for f, spec in c["fields"].items()} for name, c in catalog.items()}
    out.update({name: cols for name, (_, _, cols) in EXTRA.items()})
    return out


def _cell(value):
    if isinstance(value, bool) or value is None:
        return None if value is None else int(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return value if isinstance(value, (int, str)) else str(value)


def run(sql, schema, read=None, limit=200):
    """(column names, rows, tables read). Without `read` the tables stay empty: that checks a query."""
    sql = str(sql or "").strip()
    if not sql or len(sql) > MAX_SQL:
        raise AskError(t("kid.sql_shape"))
    conn = dbaccess.scratch()
    try:
        words = set(re.findall(r"\w+", sql.lower()))
        for name, cols in schema.items():
            spec = ", ".join(f'"{c}" {"REAL" if kind in NUMERIC else "TEXT"}' for c, kind in cols.items())
            conn.execute(f'CREATE TABLE "{name}" ({spec})')
            if read and name in words:
                conn.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(cols))})',
                                 [[_cell(row.get(c)) for c in cols] for row in read(name)])
        conn.commit()
        columns, rows, used = dbaccess.read_apart(conn, sql, limit=limit, seconds=MAX_SECONDS, memory=MAX_MEMORY, names=schema)
        if not columns:
            raise AskError(t("kid.sql_shape"))
        return columns, rows, used
    except MemoryError:
        raise AskError(t("kid.sql_error", why=t("kid.sql_memory")))
    except (*dbaccess.QUERY_ERRORS, ValueError, OverflowError) as e:
        raise AskError(t("kid.sql_error", why=str(e)[:200]))
    finally:
        conn.close()


@functools.lru_cache(256)
def _tried(sql, schema):
    """(number of columns, tables read) of a query against empty tables. Every view of a dashboard is checked each time it opens."""
    names, _, used = run(sql, {name: dict(cols) for name, cols in schema})
    return len(names), used


def query(sql, schema, read, limit=100):
    """(column names, rows) for an AI that may read values."""
    return run(sql, schema, read, limit)[:2]


def check(card, schema):
    """The card's views with only known settings, each query tried against the empty tables."""
    kind = card.get("kind")
    views, used = [], set()
    if kind not in KINDS or not isinstance(card.get("views"), list) or not 1 <= len(card["views"]) <= MAX_VIEWS:
        raise AskError(t("kid.sql_shape"))
    for view in card["views"]:
        columns = [{"label": str(c.get("label") or "").strip()[:60], "type": c.get("type"), "signed": bool(c.get("signed"))} for c in view.get("columns") or []]
        types = [c["type"] for c in columns]
        if not columns or len(columns) > MAX_COLUMNS or any(x not in TYPES for x in types):
            raise AskError(t("kid.sql_shape"))
        series = kind == "line" and len(types) == 3 and types[1] == "text"
        fits = (kind == "table" or (kind == "number" and len(types) == 1 and types[0] in NUMERIC)
                or (kind in ("bar", "column", "donut") and len(types) == 2 and types[1] in NUMERIC)
                or (kind == "line" and 2 <= len(types) <= 6 and types[0] in ("date", "month") and all(x in NUMERIC for x in types[2 if series else 1:])))
        if not fits:
            raise AskError(t("kid.sql_shape"))
        count, read = _tried(str(view.get("sql") or "").strip(), tuple((name, tuple(cols.items())) for name, cols in schema.items()))
        if count != len(columns):
            raise AskError(t("kid.sql_shape"))
        used.update(read)
        views.append({"name": str(view.get("name") or "").strip()[:30], "sql": str(view["sql"]).strip(), "columns": columns})
    return views, sorted(used)


def _value(value, kind):
    if kind in NUMERIC:
        return value if isinstance(value, (int, float)) and math.isfinite(value) else None
    return None if value is None else str(value)[:200]


def calculate(card, schema, read):
    """[{name, columns, rows}] per view of a checked card."""
    out = []
    for view in card["views"]:
        kind, cols = card["kind"], view["columns"]
        names, raw, _ = run(view["sql"], schema, read, MAX_ROWS.get(kind, 200))
        if len(names) != len(cols):
            raise AskError(t("kid.sql_shape"))
        values = [[_value(v, c["type"]) for v, c in zip(row, cols)] for row in raw]
        if kind == "line" and len(cols) == 3 and cols[1]["type"] == "text":   # one line per name in the second column
            names = list(dict.fromkeys(r[1] for r in values if r[1] is not None))[:MAX_SERIES]
            by_date = {}
            for when, name, value in values:
                if when is not None and name in names:
                    by_date.setdefault(when, {})[f"s{names.index(name)}"] = value
            columns = [{**cols[0], "key": "c0"}] + [{**cols[2], "key": f"s{i}", "label": name} for i, name in enumerate(names)]
            rows = [{"c0": when, **{f"s{i}": by_date[when].get(f"s{i}") for i in range(len(names))}} for when in sorted(by_date)]
        else:
            columns = [{**c, "key": "value" if kind == "number" else f"c{i}"} for i, c in enumerate(cols)]
            rows = [{c["key"]: v for c, v in zip(columns, r)} for r in values]
            if kind == "number":
                rows = [r for r in rows[:1] if r["value"] is not None]
            elif kind == "line":
                rows.sort(key=lambda r: r["c0"] or "")
        out.append({"name": view["name"], "columns": columns, "rows": rows})
    return out
