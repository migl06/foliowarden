import os
import json
import sys
from datetime import datetime

import dbaccess
import paths

# DEPOTLIVE_DB lets tests and restore drills work on a copy; never set in production.
DB_PATH = paths.db_path()

def db_file():
    """The database to open. A new one starts as an empty file only the user can read."""
    if not os.path.exists(DB_PATH):
        paths.ensure_dir(os.path.dirname(os.path.abspath(DB_PATH)))
        paths.ensure_private_file(DB_PATH)
    return DB_PATH

def get_connection():
    # a commit can take many seconds while the disk is busy (system update): wait instead of failing with "database is locked"
    return dbaccess.connect(db_file(), timeout=30, row_factory=dbaccess.Row)


def problem(prompt=False):
    """Why the database cannot be opened (no key, see datakey.py), or None."""
    return dbaccess.problem(DB_PATH, prompt)


def require():
    """For programs without a window: they end with the reason instead of working without their data."""
    found = problem()
    if found:
        sys.exit(str(found))


_POSITIONS_TABLE = """
    CREATE TABLE IF NOT EXISTS positions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker TEXT NOT NULL,
        symbol TEXT NOT NULL,
        isin TEXT NOT NULL,
        wkn TEXT,
        name TEXT NOT NULL,
        shares REAL NOT NULL,
        buy_price REAL NOT NULL,
        current_price REAL,
        day_change_percent REAL,
        day_change_amount REAL,
        currency TEXT DEFAULT 'EUR',
        updated_at TEXT,
        next_earnings_date TEXT,
        orig_currency TEXT,
        orig_buy_price REAL,
        orig_rate REAL,
        UNIQUE(broker, isin)
    )
"""


def _isin_alone_is_unique(conn):
    for ix in conn.execute("PRAGMA index_list(positions)").fetchall():
        if ix["unique"] and [c["name"] for c in conn.execute(f"PRAGMA index_info({ix['name']})").fetchall()] == ["isin"]:
            return True
    return False


def _allow_isin_per_broker(conn):
    """Older databases allowed each ISIN once, so the same stock at a second broker replaced the first broker's position.
    SQLite cannot drop such a constraint: the table is rebuilt in one transaction, after a backup."""
    if not _isin_alone_is_unique(conn):
        return
    from safety import backup
    backup("vor-umbau-positionen")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if _isin_alone_is_unique(conn):   # another process may have done it while this one waited
            cols = "id, broker, symbol, isin, wkn, name, shares, buy_price, current_price, day_change_percent, day_change_amount, currency, updated_at, next_earnings_date"
            conn.execute("ALTER TABLE positions RENAME TO positions_old")
            conn.execute(_POSITIONS_TABLE)
            conn.execute(f"INSERT INTO positions ({cols}) SELECT {cols} FROM positions_old")
            conn.execute("DROP TABLE positions_old")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


_ADDED_COLUMNS = (("transactions", "taxes", "REAL DEFAULT 0.0"), ("transactions", "order_no", "TEXT"),
                  ("positions", "next_earnings_date", "TEXT"),
                  # what the broker wrote where it was not in euro, empty otherwise; orig_rate: units per euro, orig_source: bank or ecb
                  ("transactions", "orig_currency", "TEXT"), ("transactions", "orig_amount", "REAL"), ("transactions", "orig_price", "REAL"),
                  ("transactions", "orig_fees", "REAL"), ("transactions", "orig_taxes", "REAL"), ("transactions", "orig_rate", "REAL"),
                  ("transactions", "orig_source", "TEXT"), ("positions", "orig_currency", "TEXT"), ("positions", "orig_buy_price", "REAL"),
                  ("positions", "orig_rate", "REAL"))
_ORIG = tuple(name for table, name, _ in _ADDED_COLUMNS if table == "transactions" and name.startswith("orig_"))


def _missing_columns(conn):
    return [(table, name, kind) for table, name, kind in _ADDED_COLUMNS
            if name not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}]


def _add_missing_columns(conn):
    """Columns that older databases lack. Several processes may start at once, so the look that counts is the one under the
    write lock."""
    if not _missing_columns(conn):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table, name, kind in _missing_columns(conn):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_POSITIONS_TABLE)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker TEXT NOT NULL,
        isin TEXT NOT NULL,
        name TEXT NOT NULL,
        type TEXT NOT NULL,
        shares REAL NOT NULL,
        price REAL NOT NULL,
        total_amount REAL NOT NULL,
        fees REAL DEFAULT 0.0,
        date TEXT NOT NULL,
        source_file TEXT,
        created_at TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sync_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broker TEXT NOT NULL,
        status TEXT NOT NULL,
        message TEXT,
        timestamp TEXT
    )
    """)

    conn.commit()
    _add_missing_columns(conn)
    _allow_isin_per_broker(conn)

    # Default settings
    default_settings = {
        "sync_mode": "manual", # "manual", "15m", "1h", "4h"
    }
    for k, v in default_settings.items():
        cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()

def row_of(r, originals=False):
    """Without the amounts as the broker wrote them (orig_*): everything that calculates in euro, and every AI, sees what it always did.
    With `originals` those that are there."""
    return {k: r[k] for k in r.keys() if not k.startswith("orig_") or (originals and r[k] is not None)}


def originals(table, ccy):
    """The rows a broker wrote in this currency."""
    conn = get_connection()
    try:
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE orig_currency = ? AND orig_rate > 0", (ccy,))]
    finally:
        conn.close()


def get_positions(broker=None, originals=False):
    conn = get_connection()
    cursor = conn.cursor()
    if broker:
        cursor.execute("SELECT * FROM positions WHERE broker = ? ORDER BY name ASC", (broker,))
    else:
        cursor.execute("SELECT * FROM positions ORDER BY name ASC")
    rows = cursor.fetchall()
    conn.close()
    return [row_of(r, originals) for r in rows]

def get_position_by_id(position_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM positions WHERE id = ?", (position_id,))
    row = cursor.fetchone()
    conn.close()
    return row_of(row) if row else None

def get_position_by_isin(isin):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM positions WHERE isin = ?", (isin,))
    row = cursor.fetchone()
    conn.close()
    return row_of(row) if row else None

_UPSERT_POSITION = """
    INSERT INTO positions (broker, symbol, isin, wkn, name, shares, buy_price, current_price, day_change_percent, day_change_amount, currency, updated_at, next_earnings_date,
                           orig_currency, orig_buy_price, orig_rate)
    VALUES (:broker, :symbol, :isin, :wkn, :name, :shares, :buy_price, :current_price, :day_change_percent, :day_change_amount, :currency, :updated_at, :next_earnings_date,
            :orig_currency, :orig_buy_price, :orig_rate)
    ON CONFLICT(broker, isin) DO UPDATE SET
        symbol = excluded.symbol,
        wkn = excluded.wkn,
        name = excluded.name,
        shares = excluded.shares,
        buy_price = excluded.buy_price,
        current_price = COALESCE(excluded.current_price, positions.current_price),
        day_change_percent = COALESCE(excluded.day_change_percent, positions.day_change_percent),
        day_change_amount = COALESCE(excluded.day_change_amount, positions.day_change_amount),
        currency = excluded.currency,
        updated_at = excluded.updated_at,
        next_earnings_date = COALESCE(excluded.next_earnings_date, positions.next_earnings_date),
        orig_currency = excluded.orig_currency,
        orig_buy_price = excluded.orig_buy_price,
        orig_rate = excluded.orig_rate
"""
_EMPTY = {"next_earnings_date": None, "orig_currency": None, "orig_buy_price": None, "orig_rate": None}


def save_position(pos_data):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_UPSERT_POSITION, {**_EMPTY, **pos_data, "updated_at": datetime.now().isoformat()})
    conn.commit()
    conn.close()


def replace_positions(broker, positions):
    """Replaces all positions of one broker in ONE transaction: either the complete new list is stored or nothing
    changes. (Before, the broker's rows were deleted first and saved one by one afterwards, so an error in between
    left the depot empty.) An empty list is refused, since a broken portal answer must not wipe the depot."""
    if not positions:
        from i18n import t
        raise ValueError(t("err.empty_positions", broker=broker))
    from safety import backup
    backup("vor-sync", min_interval_s=600)
    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        previous = {r["isin"]: dict(r) for r in conn.execute("SELECT * FROM positions WHERE broker = ?", (broker,))}
        conn.execute("DELETE FROM positions WHERE broker = ?", (broker,))
        for pos in positions:
            row = {**_EMPTY, "wkn": "", "day_change_percent": None, "day_change_amount": None,
                   "currency": "EUR", "current_price": None, **pos, "broker": broker, "updated_at": now}
            old = previous.get(row["isin"])
            if old:  # keep what the sync does not deliver (earnings date, last quote) like the upsert did
                for k in ("next_earnings_date", "current_price", "day_change_percent", "day_change_amount"):
                    if row.get(k) is None:
                        row[k] = old.get(k)
            conn.execute(_UPSERT_POSITION, row)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_position_prices(quotes):
    """quotes: [(isin, price, day change %, day change amount)]. One commit for all of them, because every commit locks the
    database until the disk has confirmed it."""
    if not quotes:
        return
    conn = get_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.executemany("""
    UPDATE positions SET
        current_price = ?,
        day_change_percent = ?,
        day_change_amount = ?,
        updated_at = ?
    WHERE isin = ?
    """, [(price, pct, amount, now, isin) for isin, price, pct, amount in quotes])
    conn.commit()
    conn.close()

def update_position_earnings_date(isin, next_earnings_date):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE positions SET next_earnings_date = ? WHERE isin = ?
    """, (next_earnings_date, isin))
    conn.commit()
    conn.close()

def delete_position(pos_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM positions WHERE id = ?", (pos_id,))
    conn.commit()
    conn.close()

def clear_all_positions(confirm=False):
    """Wipes positions AND transactions. Not reachable from the API (positions are read-only); the explicit flag keeps
    a stray call from emptying the depot, and a backup is taken first."""
    if confirm is not True:
        raise PermissionError("clear_all_positions braucht confirm=True")
    from safety import backup
    backup("vor-loeschen")
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM positions")
    cursor.execute("DELETE FROM transactions")
    conn.commit()
    conn.close()

def _tx_date_key(date_str):
    try:
        if '.' in date_str:
            d, m, y = date_str.strip().split('.')
            return f"{y}-{m}-{d}"
    except ValueError:
        pass
    return (date_str or "")[:10]

_SET_ORIG = ", ".join(f"{c} = :{c}" for c in _ORIG)


def add_transaction(tx):
    tx = {"taxes": 0.0, "order_no": None, "fees": 0.0, **dict.fromkeys(_ORIG), **tx}
    conn = get_connection()
    cursor = conn.cursor()
    existing = None
    if tx["order_no"]:
        cursor.execute("""
        SELECT id FROM transactions WHERE broker = ? AND order_no = ? AND isin = ?
        """, (tx["broker"], tx["order_no"], tx["isin"]))
        existing = cursor.fetchone()
    if not existing:
        # Fallback dedupe: legacy/PDF rows without order number
        cursor.execute("""
        SELECT id FROM transactions
        WHERE broker = ? AND isin = ? AND type = ? AND shares = ? AND date = ? AND order_no IS NULL
        """, (tx["broker"], tx["isin"], tx["type"], tx["shares"], tx["date"]))
        existing = cursor.fetchone()
        if existing and not (tx.get("price") or 0) > 0:
            conn.close()
            return
    if existing:
        # Portal data is authoritative: refresh the stored row
        cursor.execute(f"""
        UPDATE transactions SET name = :name, shares = :shares, price = :price, total_amount = :total_amount,
            fees = :fees, taxes = :taxes, order_no = COALESCE(:order_no, order_no),
            date = :date, source_file = :source_file, {_SET_ORIG}
        WHERE id = :id
        """, {**tx, "id": existing["id"]})
        conn.commit()
        conn.close()
        return
    now = datetime.now().isoformat()
    cursor.execute(f"""
    INSERT INTO transactions (broker, isin, name, type, shares, price, total_amount, fees, taxes, order_no, date, source_file, created_at, {", ".join(_ORIG)})
    VALUES (:broker, :isin, :name, :type, :shares, :price, :total_amount, :fees, :taxes, :order_no, :date, :source_file, :created_at, {", ".join(f":{c}" for c in _ORIG)})
    """, {**tx, "created_at": now})
    conn.commit()
    conn.close()

def correct_transaction(row_id, tx):
    """Replaces what a stored booking says, its type included."""
    conn = get_connection()
    try:
        conn.execute(f"""
        UPDATE transactions SET name = :name, type = :type, shares = :shares, price = :price, total_amount = :total_amount,
            fees = :fees, taxes = :taxes, order_no = :order_no, date = :date, source_file = :source_file, {_SET_ORIG}
        WHERE id = :id
        """, {**dict.fromkeys(_ORIG), **tx, "id": row_id})
        conn.commit()
    finally:
        conn.close()

def get_transactions(broker=None, limit=500, originals=False):
    """Newest first. `limit=None` gives every booking, which anything that calculates needs. originals: see row_of()."""
    conn = get_connection()
    cursor = conn.cursor()
    if broker:
        cursor.execute("SELECT * FROM transactions WHERE broker = ?", (broker,))
    else:
        cursor.execute("SELECT * FROM transactions")
    rows = [row_of(r, originals) for r in cursor.fetchall()]
    conn.close()
    rows.sort(key=lambda r: (_tx_date_key(r["date"]), r["id"]), reverse=True)
    return rows[:limit]

def get_setting(key, default=None):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else default

def set_setting(key, value):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT INTO settings (key, value) VALUES (?, ?)
    ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (key, str(value)))
    conn.commit()
    conn.close()

def log_sync(broker, status, message=""):
    conn = get_connection()
    cursor = conn.cursor()
    now = datetime.now().isoformat()
    cursor.execute("""
    INSERT INTO sync_logs (broker, status, message, timestamp)
    VALUES (?, ?, ?, ?)
    """, (broker, status, message, now))
    conn.commit()
    conn.close()

def get_latest_sync_logs(limit=20):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sync_logs ORDER BY id DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

# Auto-initialize database on import. Without its key the server still starts and says what to do (key_page.py).
if not problem():
    init_db()
