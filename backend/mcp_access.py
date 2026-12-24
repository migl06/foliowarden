"""Who may ask for what through the MCP access for other AIs (mcp_share.py): the shares the user has set up, and the log.

Without a share nobody gets anything. A share is a name, the areas ticked, whether amounts are included and a last day. Its
token is shown once; stored is only its checksum. The log holds who asked, when and with which tool, never what was asked or
answered.

It is a file of its own beside the database: putting back an old backup of the depot must not bring back a revoked share."""
import hashlib
import json
import os
import secrets
import uuid
from datetime import date, datetime

import database
import dbaccess
import paths

SCOPES = {
    "overview": ("Überblick", "Depotwert, Gewinn und Rendite im Ganzen, je Broker"),
    "positions": ("Positionen", "Welche Aktien du hast, mit Anteil und Gewinn"),
    "transactions": ("Umsätze", "Käufe, Verkäufe und Gewinne daraus"),
    "history": ("Verlauf", "Depotwert und Rendite je Tag, Woche oder Monat"),
    "allocation": ("Verteilung", "Branchen, Länder und Klumpen"),
    "dividends": ("Dividenden", "Erwartete Dividenden je Aktie und Monat"),
    "taxes": ("Steuern", "Gewinne, Verluste, Freibetrag und Steuer je Jahr"),
    "watchlists": ("Watchlisten", "Alle Listen, die nicht als privat markiert sind"),
    "comparisons": ("Vergleiche", "Rendite deines Depots neben deinen Vergleichen"),
    "simulation": ("Sim-Depots", "Spielgeld-Depots: Stand, Positionen und Trades"),
    "sim_rounds": ("Runden der Simulation", "Was in jeder Runde geschah, mit Begründungen und Berichten der KI"),
}
MAX_SHARES = 30
LOG_ROWS, LOG_DAYS = 5000, 90
PREFIX = "folio_"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shares (id TEXT PRIMARY KEY, name TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, scopes TEXT NOT NULL,
    amounts INTEGER NOT NULL, created_at TEXT NOT NULL, expires_on TEXT, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, share_id TEXT NOT NULL,
    name TEXT NOT NULL, tool TEXT NOT NULL, outcome TEXT NOT NULL);
"""


class Denied(Exception):
    """The token opens nothing. The reason is for the log; the caller only learns that it is not valid."""


def _path():
    return paths.mcp_access_path(database.DB_PATH)


def _connect():
    path = _path()
    paths.ensure_dir(os.path.dirname(path))
    conn = dbaccess.connect(paths.ensure_private_file(path), timeout=15, row_factory=dbaccess.Row)
    conn.executescript(_SCHEMA)
    return conn


def _query(sql, args=()):
    if not os.path.exists(_path()):      # looking does not create anything
        return []
    conn = _connect()
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def _write(*statements):
    conn = _connect()
    try:
        for sql, args in statements:
            changed = conn.execute(sql, args).rowcount
        conn.commit()
        return changed
    finally:
        conn.close()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _hash(token):
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()   # 256 random bits need no slow hash


def _state(row):
    if row["revoked_at"]:
        return "revoked"
    return "expired" if row["expires_on"] and row["expires_on"] < date.today().isoformat() else "active"


def _public(row):
    known = json.loads(row["scopes"])
    return {"id": row["id"], "name": row["name"], "scopes": [s for s in SCOPES if s in known], "amounts": bool(row["amounts"]),
            "created_at": row["created_at"], "expires_on": row["expires_on"], "state": _state(row)}


# ---------------------------------------------------------------- managing (only the app's own page)

def _checked(name, scopes, amounts, expires_on):
    """The settings as they are stored; ValueError with a text for the user."""
    name = " ".join(str(name or "").split())[:40]
    if not name or not name.isprintable():
        raise ValueError("Gib dem Zugang einen Namen, z. B. den der KI.")
    scopes = [s for s in SCOPES if isinstance(scopes, list) and s in scopes]
    if not scopes:
        raise ValueError("Wähle mindestens einen Bereich.")
    if expires_on:
        try:
            last = date.fromisoformat(str(expires_on))
        except ValueError:
            raise ValueError("Das Ablaufdatum ist ungültig.")
        if last < date.today():
            raise ValueError("Das Ablaufdatum liegt in der Vergangenheit.")
        expires_on = last.isoformat()
    return name, json.dumps(scopes), int(amounts is True), expires_on or None


def create(name, scopes, amounts=False, expires_on=None):
    """(share, token). The token cannot be shown again."""
    values = _checked(name, scopes, amounts, expires_on)
    if len(_query("SELECT id FROM shares")) >= MAX_SHARES:
        raise ValueError("Es gibt schon sehr viele Zugänge. Entferne erst alte.")
    token, sid = PREFIX + secrets.token_urlsafe(32), uuid.uuid4().hex[:12]
    _write(("INSERT INTO shares (id, hash, created_at, name, scopes, amounts, expires_on) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sid, _hash(token), _now(), *values)))
    return next(s for s in shares() if s["id"] == sid), token


def update(sid, name, scopes, amounts=False, expires_on=None):
    """Changes an active share; the token stays the same. A revoked one stays revoked."""
    return _write(("UPDATE shares SET name = ?, scopes = ?, amounts = ?, expires_on = ? WHERE id = ? AND revoked_at IS NULL",
                   (*_checked(name, scopes, amounts, expires_on), str(sid)))) > 0


def revoke(sid):
    return _write(("UPDATE shares SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (_now(), str(sid)))) > 0


def remove(sid):
    """Takes a share that no longer works off the list. Its log entries stay until they are too old."""
    row = next((s for s in shares() if s["id"] == sid), None)
    return bool(row) and row["state"] != "active" and _write(("DELETE FROM shares WHERE id = ?", (sid,))) > 0


def shares():
    last = {r["share_id"]: r["ts"] for r in _query("SELECT share_id, MAX(ts) AS ts FROM calls WHERE outcome = 'ok' GROUP BY share_id")}
    return [{**_public(r), "last_used": last.get(r["id"])} for r in _query("SELECT * FROM shares ORDER BY created_at, rowid")]


def calls(limit=200):
    return _query("SELECT ts, name, tool, outcome FROM calls ORDER BY id DESC LIMIT ?", (min(max(int(limit), 1), 1000),))


# ---------------------------------------------------------------- checking and logging (every request)

def check(token):
    """The share a token opens right now, or Denied."""
    row = next(iter(_query("SELECT * FROM shares WHERE hash = ?", (_hash(token),))), None) if token else None
    if not row:
        raise Denied("unknown")
    share = _public(row)
    if share["state"] != "active":
        last = _query("SELECT outcome FROM calls WHERE share_id = ? AND ts > ? ORDER BY id DESC LIMIT 1",
                      (share["id"], datetime.now().replace(minute=0, second=0).isoformat(timespec="seconds")))
        if not last or last[0]["outcome"] != share["state"]:     # a client that keeps trying must not fill the log
            log(share, "", share["state"])
        raise Denied(share["state"])
    return share


def log(share, tool, outcome):
    """outcome: ok, refused (area not shared), error, expired, revoked."""
    oldest = datetime.fromtimestamp(datetime.now().timestamp() - LOG_DAYS * 86400).isoformat(timespec="seconds")
    _write(("INSERT INTO calls (ts, share_id, name, tool, outcome) VALUES (?, ?, ?, ?, ?)", (_now(), share["id"], share["name"], tool, outcome)),
           ("DELETE FROM calls WHERE ts < ? OR id <= (SELECT MAX(id) FROM calls) - ?", (oldest, LOG_ROWS)))
