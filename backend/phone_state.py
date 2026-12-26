"""What a phone would get from a sync, boiled down to one stamp: while it stays the same, the full package isn't sent again.

Only things that change through a broker fetch, a statement, an edit, an alarm or a simulation round count. Prices are left
out on purpose (the phone fetches its own quotes, and they would change the stamp every few minutes)."""
import hashlib
import json
from datetime import datetime

import alert_rules
import broker
import plugin_run
import rulebook
import simulation
import watchlists
from database import get_connection

# settings the phone uses; the rest are caches and bookkeeping of the PC
SETTINGS = ("broker_last_sync", "sparerpauschbetrag", "ui_config", "dashboards", "ntfy_server", "ntfy_topic",
            "watchlist_extra", "app_url", "notify_config",
            "surprise_config", "surprise_seen", "comparisons_config", "depot_marks",
            "surprise_seen_sim", "surprise_seen_regel", "surprise_seen_live")


def _rows(conn, sql):
    return [list(r) for r in conn.execute(sql).fetchall()]


def _epoch(text, fmt=None):
    try:
        return (datetime.strptime(text, fmt) if fmt else datetime.fromisoformat(text)).timestamp()
    except (TypeError, ValueError):
        return 0


def stamp():
    """(stamp, depot_at): depot_at is when the depot data was last fetched from a broker or imported, as epoch seconds."""
    conn = get_connection()
    try:
        settings = dict(_rows(conn, "SELECT key, value FROM settings"))
        tables = {r[0] for r in _rows(conn, "SELECT name FROM sqlite_master WHERE type = 'table'")}
        state = {
            "positions": _rows(conn, "SELECT broker, isin, symbol, wkn, name, shares, buy_price, currency FROM positions"
                                     " ORDER BY broker, isin"),
            "transactions": _rows(conn, "SELECT * FROM transactions ORDER BY id"),
            "alerts": _rows(conn, "SELECT id, active FROM alerts ORDER BY id") if "alerts" in tables else [],
            # a ledger only ever grows, its last hash stands for all of it
            "ledgers": {b["table"]: _rows(conn, f"SELECT id, hash FROM {b['table']} ORDER BY id DESC LIMIT 1")
                        for b in list(simulation.BOOKS.values()) if b["table"] in tables},
        }
        booked = conn.execute("SELECT MAX(created_at) FROM transactions").fetchone()[0]
    finally:
        conn.close()
    state.update(settings={k: v for k, v in settings.items() if k in SETTINGS or k.startswith("alerts_")},
                 watchlists=watchlists.load(), alert_rules=alert_rules.load(), device_rules=rulebook.device_rules(),
                 live=broker.public_status(), snapshot=2)   # raised when the package gains a field: fetch once more
    depot_at = max([_epoch(booked)] + [_epoch(when, "%d.%m.%Y %H:%M") for when in plugin_run.last_syncs().values()])
    text = json.dumps(state, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest(), int(depot_at)
