"""
Sim-Depot: paper-trading simulation in which an AI (Claude via the MCP server, started once per trading
day) buys and sells under fixed rules, so its decisions can be judged before real money is involved.

Tamper resistance
- Every event (start, buy, sell, stop change, dividend, rule change, note, end) is one row in `sim_ledger`. SQLite triggers
  forbid UPDATE/DELETE, and each row carries a SHA-256 hash over its content plus the previous row's
  hash, so a later edit of the database file breaks the chain (verify_chain).
- Cash, positions and results are never stored, only derived by replaying the ledger.
- Prices are fetched here, never passed in by the caller. Orders only during exchange hours.
- The rules are frozen into the START entry; other rules mean a new simulation.
- The web API is read-only (plus start/end). Only the MCP tools can trade, and only within the rules.

Two books with identical rules run side by side: "ki" (the AI agent) and "regel" (the control group without AI,
see sim_bot.py), each with its own append-only ledger table and hash chain. `with use_book("regel"):` switches.

Stops behave like real broker orders: every tick replays the 15-minute bars since the last event, so a stop or
the trailing profit protection triggers even while the PC was off (fill at the stop, at the bar open on a gap).
"""
import contextlib
import contextvars
import hashlib
import json
import os
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

import ai_models
import broker
import database
import dbaccess
import rulebook
import safety
import market_calendar as mcal
from quant import load_history, features, TAX_RATE

logger = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")

_LOCK = threading.Lock()
_FIELDS = ("run_id", "seq", "ts", "eff_date", "kind", "symbol", "name", "sector", "shares", "price", "amount", "stop", "data")
_REAL_DIGITS = {"shares": 6, "price": 4, "amount": 2, "stop": 2}


class SimError(Exception):
    """A rule violation or an impossible action. The (German) message goes to the AI / the user as is."""


def default_rules():
    """The rules a new run starts with, from the user's private profile (rulebook.py). There are none in the code."""
    try:
        return rulebook.default_rules()
    except rulebook.ProfileError as e:
        raise SimError(str(e))


def _engine():
    """The profile's values outside the run's rules. Whatever trades goes through here: no profile, no trading."""
    try:
        return rulebook.require().engine
    except rulebook.ProfileError as e:
        raise SimError(str(e))


def _profit_rules_text(r):
    """How the profit is protected in this run: trailing by the app (v3) or break-even only (v2)."""
    tp = r["take_profit_review_pct"]
    step = rulebook.engine("review_step_pct")
    if r.get("trailing_from_pct") is not None:
        return [f"Gewinnsicherung (automatisch): ab +{r['trailing_from_pct']:.0f} % springt der Stop mindestens auf Einstand und "
                f"läuft dann unter dem Höchstkurs mit – Abstand {r['trailing_atr_mult']:.0f}× die normale Tagesschwankung der "
                f"Aktie, mindestens {r['trailing_min_pct']:.0f} %. Dreht die Aktie, verkauft die App automatisch; steigt sie, "
                "läuft der Gewinn weiter.",
                f"Zielzone: erreicht eine Aktie +{tp:.0f} %, startet die App eine zusätzliche Runde des KI-Agenten "
                "(höchstens eine pro Tag): halten oder in einen klar besseren Kandidaten tauschen."
                + (f" Hält er die Position, ruft die App ihn erneut, wenn sie {step:.0f} Prozentpunkte weiter steigt oder "
                   f"{step:.0f} Prozentpunkte unter ihr Hoch fällt (ebenfalls höchstens eine Zusatzrunde pro Tag)." if step else "")]
    return [f"Gewinnmitnahme: ab +{tp:.0f} % (nach Spread) ist Verkaufen und Tauschen der Standard – "
            "Der KI-Agent muss begründen, wenn er trotzdem hält.",
            f"Ab +{r['breakeven_stop_at_pct']:.0f} % zieht die App den Stop automatisch auf Einstand: aus einem Gewinner wird "
            "kein Verlierer."]


def rules_text(r):
    capital = f"{r['start_capital_eur']:,.0f}".replace(",", ".")
    spread = f"{r['spread_pct']:.1f}".replace(".", ",")
    live = r.get("mode") == "live"
    crash = rulebook.engine("crash_example_pct")
    return [
        *(["ECHTGELD: Jede Order geht an den Broker, wird mit echtem Geld ausgeführt und lässt sich nicht rückgängig machen. "
           "Dieses Depot hat seinen eigenen Lauf des KI-Agenten: gleiche Regeln wie in der Simulation, eigene Entscheidungen."] if live else []),
        f"{'Einsatz' if live else 'Startkapital'} {capital} € {'Echtgeld' if live else 'Spielgeld'}. Kein Kredit, kein Leerverkauf.",
        f"Nur Aktien aus der {rulebook.text('list_name', 'Aktienliste')} ({len(r['universe'])} Werte) mit höchstens {r['max_volatility_pct']:.0f} % "
        "Jahresschwankung (letzte 12 Monate) zum Kaufzeitpunkt"
        + (f" – keine Werte, die in wenigen Tagen {crash:.0f} % fallen." if crash else "."),
        f"Jeder Kauf und jeder Verkauf mindestens {r['min_order_eur']:.0f} € (Ausnahme: Stop-Loss). Nur ganze Stücke.",
        "Keine Teilverkäufe: verkauft wird immer die ganze Position.",
        f"Pro Aktie höchstens {r['max_position_pct']:.0f} %, pro Branche höchstens {r['max_sector_pct']:.0f} % des Sim-Depots "
        "(geprüft beim Kauf).",
        "Verkauf nur im Plus (nach Spread). Verluste entstehen nur über den Stop-Loss.",
        f"Jeder Kauf braucht einen Stop-Loss {r['stop_min_pct']:.0f}–{r['stop_max_pct']:.0f} % unter dem Kaufkurs. Er wird "
        "automatisch ausgeführt, bei einer Kurslücke zum Eröffnungskurs.",
        f"Stops dürfen nur nachgezogen werden, nie gesenkt. Zwischen −{r['stop_min_pct']:.0f} % und Einstand ist kein Stop "
        "erlaubt (normale Schwankung).",
        *_profit_rules_text(r),
        "Handelszeiten (deutsche Zeit, Sommer-/Winterzeit wird automatisch umgerechnet): US-Aktien über Tradegate "
        "8:00–22:00 Uhr (auch vorbörslich, wie gettex), europäische Aktien zu ihren Börsenzeiten. An Börsenfeiertagen "
        "wird nicht gehandelt; an US-Feiertagen auch keine US-Aktien über Tradegate. Live-Kurs mit "
        f"{spread} % Spread und "
        f"{r['fee_eur']:.0f} € Gebühr (wie musterbroker über gettex).",
        "Dividenden schreibt die App zum Ex-Tag brutto gut, wie ein Broker. Am Ex-Tag fällt der Kurs etwa um die Dividende; "
        "das ist kein Verlust, kann aber einen engen Stop auslösen. Die Steuer wird nur geschätzt (26,375 % auf realisierte "
        "Gewinne und Dividenden)." if r.get("credit_dividends") else
        "Dividenden werden nicht gutgeschrieben. Die Steuer wird nur geschätzt (26,375 % auf realisierte Gewinne).",
    ]


# ---------------------------------------------------------------- books (AI agent / control group)

BOOKS = {
    "ki": {"table": "sim_ledger", "name": "KI-Agent"},
    "regel": {"table": "sim_ledger_regel", "name": "Regel-Depot (ohne KI)"},
}
# a live agent round starts its MCP server with DEPOTLIVE_SIM_BOOK=live; everything else (simulation, web) stays on "ki"
_BOOK = contextvars.ContextVar("sim_book", default=os.environ.get("DEPOTLIVE_SIM_BOOK", "ki"))


def refresh_books():
    """The real-money book exists only while the live connection is set up (python backend/broker.py setup)."""
    BOOKS.pop(broker.LIVE_BOOK, None)
    if broker.configured():
        BOOKS[broker.LIVE_BOOK] = {"table": "sim_ledger_live", "name": "Echtgeld-Depot"}


refresh_books()


@contextlib.contextmanager
def use_book(book):
    """Run the enclosed simulation calls on another book (ledger table)."""
    if book == broker.LIVE_BOOK and book not in BOOKS:
        refresh_books()
        init_sim_tables()
    if book not in BOOKS:
        raise SimError(f"Unbekanntes Sim-Depot: {book}")
    token = _BOOK.set(book)
    try:
        yield
    finally:
        _BOOK.reset(token)


def current_book():
    return _BOOK.get()


def _table():
    return BOOKS[_BOOK.get()]["table"]


# ---------------------------------------------------------------- storage

def _conn():
    return dbaccess.connect(database.db_file(), timeout=30, isolation_level=None, row_factory=dbaccess.Row)


def init_sim_tables():
    conn = _conn()
    try:
        for b in BOOKS.values():
            t = b["table"]
            conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS {t} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                seq INTEGER NOT NULL,
                ts TEXT NOT NULL,
                eff_date TEXT NOT NULL,
                kind TEXT NOT NULL,
                symbol TEXT,
                name TEXT,
                sector TEXT,
                shares REAL,
                price REAL,
                amount REAL,
                stop REAL,
                data TEXT NOT NULL,
                prev_hash TEXT NOT NULL,
                hash TEXT NOT NULL,
                UNIQUE(run_id, seq)
            );
            CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t}
            BEGIN SELECT RAISE(ABORT, 'Das Sim-Protokoll ist unveränderlich'); END;
            CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t}
            BEGIN SELECT RAISE(ABORT, 'Das Sim-Protokoll ist unveränderlich'); END;
            """)
    finally:
        conn.close()


def _norm(e):
    """The row exactly as SQLite will return it (REAL columns as floats), so the hash can be re-checked."""
    out = {}
    for f in _FIELDS:
        v = e.get(f)
        if f in _REAL_DIGITS and v is not None:
            v = float(round(float(v), _REAL_DIGITS[f]))
        elif f in ("run_id", "seq"):
            v = int(v)
        elif f == "data":
            v = v if isinstance(v, str) else json.dumps(v or {}, ensure_ascii=False, sort_keys=True)
        elif v is not None:
            v = str(v)
        out[f] = v
    return out


def _digest(prev_hash, row):
    payload = json.dumps([row[f] for f in _FIELDS], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(f"{prev_hash}|{payload}".encode()).hexdigest()


def _load(conn):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {_table()} ORDER BY id").fetchall()]


def _append(conn, entries):
    t = _table()
    last = conn.execute(f"SELECT hash FROM {t} ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["hash"] if last else "GENESIS"
    out = []
    for e in entries:
        seq = conn.execute(f"SELECT COALESCE(MAX(seq), -1) + 1 FROM {t} WHERE run_id = ?", (e["run_id"],)).fetchone()[0]
        row = _norm({**e, "seq": seq, "ts": e.get("ts") or _now().isoformat(timespec="seconds")})
        h = _digest(prev, row)
        conn.execute(f"INSERT INTO {t} ({', '.join(_FIELDS)}, prev_hash, hash) VALUES ({', '.join('?' * (len(_FIELDS) + 2))})",
                     [row[f] for f in _FIELDS] + [prev, h])
        out.append({**row, "hash": h})
        prev = h
    return out


def _execute(entries):
    """Simulation books: the plan is the fill, nothing to do. Live book: each BUY/SELL/STOP goes through the broker (guard rails,
    write-ahead log, adapter) and the entry is rewritten with what really happened. A refusal aborts the whole action."""
    b = broker.for_book(_BOOK.get())
    if not b.is_live:
        return entries, None
    out, notes = [], []
    for e in entries:
        if e["kind"] not in ("BUY", "SELL", "STOP"):
            out.append(e)
            continue
        order = broker.Order(client_id=broker.new_client_id(), side=e["kind"], symbol=e["symbol"], shares=e.get("shares"),
                             ref_price=e.get("price"), stop=e.get("stop"), ccy=(e.get("data") or {}).get("ccy"), run_id=e["run_id"])
        try:
            fill = b.execute(order)
        except broker.OrderRejected as ex:
            raise SimError(str(ex))
        e = {**e, "data": {**e["data"], "broker": {"mode": "live", "dry_run": b.dry_run, "client_id": order.client_id,
                                                     "broker_ref": fill.broker_ref if fill else ""}}}
        if fill and e["kind"] in ("BUY", "SELL"):
            e["shares"], e["price"] = float(fill.shares), float(fill.price)
            gross = round(fill.shares * fill.price, 2)
            e["amount"] = -round(gross + fill.fees, 2) if e["kind"] == "BUY" else round(gross - fill.fees, 2)
            notes.append(f"{'Ausgeführt' if not fill.simulated else 'Trockenlauf, nichts gesendet'}: {fill.shares:g} × {e['name']} zu {fill.price:.2f} €"
                         + (f", Gebühr {fill.fees:.2f} €" if fill.fees else "") + ".")
        out.append(e)
    return out, " ".join(notes) or None


def _transact(planner, attempts=4, execute=True):
    """planner(rows) -> (entries, result). Price lookups happen outside the write lock; the entries are only
    appended if no other process (web server vs. MCP server) wrote in between, otherwise it plans again.
    Real orders (live book) are sent only after that check, exactly once, while the write lock is held.
    Without a complete profile nothing is planned at all; only fills the broker reports (execute=False) are still booked."""
    if execute:
        _engine()
    with _LOCK:
        for _ in range(attempts):
            conn = _conn()
            try:
                rows = _load(conn)
                last_id = rows[-1]["id"] if rows else 0
                entries, result = planner(rows)
                if not entries:
                    return result
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {_table()}").fetchone()[0] != last_id:
                    conn.execute("ROLLBACK")
                    continue
                try:
                    summary = None
                    if execute:
                        entries, summary = _execute(entries)
                    written = _append(conn, entries)
                    conn.execute("COMMIT")
                except BaseException:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
                if isinstance(result, dict):
                    result["entry_hash"] = written[-1]["hash"][:16]
                    if summary:
                        result["message"] = f"{result.get('message', '')} {summary}".strip()
                return result
            finally:
                conn.close()
    raise SimError("Gleichzeitige Änderung am Sim-Depot – bitte noch einmal versuchen.")


def verify_chain(rows=None):
    if rows is None:
        conn = _conn()
        try:
            rows = _load(conn)
        finally:
            conn.close()
    prev = "GENESIS"
    for r in rows:
        if r["prev_hash"] != prev or _digest(prev, _norm(r)) != r["hash"]:
            return {"ok": False, "entries": len(rows), "broken_at_id": r["id"],
                    "message": f"Protokoll ab Eintrag {r['id']} verändert – Ergebnisse nicht mehr vertrauenswürdig."}
        prev = r["hash"]
    return {"ok": True, "entries": len(rows), "last_hash": prev[:16],
            "message": f"{len(rows)} Einträge, Prüfsummen-Kette intakt."}


# ---------------------------------------------------------------- replay

def _runs(rows):
    runs = {}
    for r in rows:
        runs.setdefault(r["run_id"], []).append(r)
    return runs


def _replay(run_rows):
    st = {"run_id": run_rows[0]["run_id"], "rules": None, "cash": 0.0, "positions": {}, "closed": [], "realized": 0.0,
          "ended_at": None, "notes": [], "events": len(run_rows), "buys": 0, "sells": 0, "rule_changes": []}
    for r in run_rows:
        d = json.loads(r["data"] or "{}")
        k, sym = r["kind"], r["symbol"]
        if k == "START":
            st.update(rules=d["rules"], cash=r["amount"], start_capital=r["amount"], started_at=r["ts"],
                      start_date=r["eff_date"], benchmark_start=d.get("benchmark_price"))
        elif k == "BUY":
            p = st["positions"].get(sym)
            if not p:
                p = st["positions"][sym] = {"symbol": sym, "name": r["name"], "sector": r["sector"], "ccy": d.get("ccy", "USD"),
                                            "shares": 0.0, "cost": 0.0, "stop": None, "opened_at": r["ts"],
                                            "opened_date": r["eff_date"], "buys": 0, "reason": d.get("reason"), "plan": d.get("plan")}
            p["trail_pct"] = max(p.get("trail_pct") or 0, d.get("trail_pct") or 0) or None
            p["shares"] += r["shares"]
            p["cost"] += -r["amount"]
            p["stop"] = r["stop"]
            p["last_event_date"] = r["eff_date"]
            p["checked_from"] = d.get("as_of") or r["ts"]
            p["buys"] += 1
            st["cash"] += r["amount"]
            st["buys"] += 1
        elif k == "STOP" and sym in st["positions"]:
            p = st["positions"][sym]
            p["stop"] = r["stop"]
            p["last_event_date"] = r["eff_date"]
            p["checked_from"] = d.get("as_of") or r["ts"]
        elif k == "SELL" and sym in st["positions"]:
            p = st["positions"].pop(sym)
            st["cash"] += r["amount"]
            profit = r["amount"] - p["cost"]
            st["realized"] += profit
            st["sells"] += 1
            st["closed"].append({
                "symbol": sym, "name": p["name"], "sector": p["sector"], "shares": p["shares"],
                "buy_value": round(p["cost"], 2), "sell_value": round(r["amount"], 2), "profit": round(profit, 2),
                "profit_pct": round(profit / p["cost"] * 100, 2) if p["cost"] else 0.0,
                "opened_date": p["opened_date"], "closed_date": r["eff_date"],
                "days": (date.fromisoformat(r["eff_date"]) - date.fromisoformat(p["opened_date"])).days,
                "trigger": d.get("trigger", "manual"), "buy_reason": p.get("reason"), "sell_reason": d.get("reason"),
            })
        elif k == "RULES":
            # valid from this entry on; trades, stops and sales before it keep the rules they were made under, and
            # price bars before it are never replayed under the new rules (tick() settles them right before)
            st["rules"] = {**st["rules"], **d["changes"]}
            st["rule_changes"].append({"ts": r["ts"], "changes": d["changes"], "before": d.get("before"), "reason": d.get("reason")})
            for p in st["positions"].values():
                p["checked_from"] = d.get("as_of") or r["ts"]
        elif k == "SPLIT" and sym in st["positions"]:
            p = st["positions"][sym]
            p["shares"], p["stop"] = r["shares"], r["stop"]
        elif k == "DIV":
            # only cash; the keys appear with the first dividend, so runs without one replay exactly as before
            st["cash"] += r["amount"]
            st["dividends"] = round(st.get("dividends", 0.0) + r["amount"], 2)
            if sym in st["positions"]:
                p = st["positions"][sym]
                p["dividends"] = round(p.get("dividends", 0.0) + r["amount"], 2)
        elif k == "NOTE":
            st["notes"].append({"ts": r["ts"], "text": d.get("text")})
        elif k == "END":
            st["ended_at"] = r["ts"]
    st["cash"] = round(st["cash"], 2)
    return st


def _active_state(rows, required=True):
    runs = _runs(rows)
    for run_id in sorted(runs, reverse=True):
        st = _replay(runs[run_id])
        if not st["ended_at"]:
            return st
        break
    if required:
        raise SimError("Es läuft keine Simulation. Starte sie im Konto „Simulation“ unter „KI-Agent“.")
    return None


# ---------------------------------------------------------------- market data

def _now():
    return datetime.now(BERLIN)


def _today():
    return _now().date()


def _uni(rules):
    return {u["symbol"]: u for u in rules["universe"]}


def _exchange(symbol):
    """Where a symbol trades in the simulation (see market_calendar.EXCHANGES)."""
    if symbol in rulebook.tradegate_isin():
        return "TG"
    if symbol.endswith(".SW"):
        return "CH"
    if symbol.endswith(".DE"):
        return "DE"
    return "EURONEXT" if "." in symbol else "US"


def _tradegate_open(now=None):
    return mcal.is_open("TG", now or _now())


def _closed_reason(symbol, day):
    """Holiday that closes this symbol's market on a day; US stocks on Tradegate also rest on US holidays
    (without the home exchange there is no real price, only market-maker quotes with wide spreads)."""
    ex = _exchange(symbol)
    h = mcal.holiday(ex, day)
    if not h and ex == "TG":
        h = mcal.holiday("US", day)
    return h


def market_open(symbol, now=None):
    """US stocks with a Tradegate ISIN trade 8:00-22:00 (like gettex, also pre-market), the rest at their exchange.
    Exchange holidays included; summer/winter time via the exchange time zones."""
    return _exchange_open(_exchange(symbol), now)


def _exchange_open(ex, now=None):
    now = now or _now()
    return mcal.is_open(ex, now) and not (ex == "TG" and mcal.holiday("US", now.astimezone(BERLIN).date()))


def any_market_open(now=None):
    """True while at least one market of the simulation is open (Tradegate, Xetra, Euronext or SIX)."""
    return any(_exchange_open(ex, now) for ex in ("TG", "DE", "EURONEXT", "CH"))


def market_hours(symbol):
    """Opening hours in German time for today, with the holiday if the market is closed."""
    ex = _exchange(symbol)
    sess = mcal.session(ex, _today())
    text = f"{sess['name']}, Mo–Fr {sess['open']}–{sess['close']} Uhr deutscher Zeit"
    h = _closed_reason(symbol, _today())
    return f"{text}, heute Feiertag ({h})" if h else text


QUOTE_MAX_AGE_S = 15 * 60   # an older price (no internet) is only shown, marked as old, never traded on
_QUOTE_CACHE = {}
_BAR_CACHE = {}


def _fx_rate(ccy):
    """EUR per 1 unit of `ccy`."""
    if ccy == "EUR":
        return 1.0
    import market_data
    return market_data.get_eur_exchange_rate(ccy)


def _tradegate_isin(symbol):
    """ISIN for a real-time Tradegate price right now: US stocks while Tradegate trades and the US exchange is not on
    holiday, European stocks while their home exchange is open. Outside that Tradegate only has market-maker quotes
    with wide spreads (e.g. on Thanksgiving), so the price is the home exchange's last close from Yahoo instead."""
    isin = rulebook.tradegate_isin().get(symbol) or rulebook.europe_isin().get(symbol)
    return isin if isin and market_open(symbol) else None


def _closed_all_day(symbol):
    """True on weekends and on holidays of the symbol's home exchange (US stocks: the US exchange, not Tradegate):
    nothing trades, so there is no day change."""
    today = _today()
    home = "US" if symbol in rulebook.tradegate_isin() else _exchange(symbol)
    return today.weekday() >= 5 or bool(mcal.holiday(home, today))


def _is_old(q):
    return time.time() - q.get("time", time.time()) > QUOTE_MAX_AGE_S


def _tradable_quote(symbol, ccy, max_age_s=20):
    """The current price for orders and stops, None if there is only an old one."""
    q = _live(symbol, ccy, max_age_s=max_age_s)
    return None if not q or _is_old(q) else q


def _live(symbol, ccy, max_age_s=20):
    """Current price in EUR. Tradegate (real time, EUR) first, otherwise Yahoo: real time for US stocks,
    ~15 min delayed for European exchanges, so those only come from Yahoo while their exchange is closed."""
    import market_data
    hit = _QUOTE_CACHE.get(symbol)
    if hit and time.time() - hit["time"] < max_age_s:
        return hit
    isin = _tradegate_isin(symbol)
    if isin:
        tg = market_data.fetch_tradegate_quote(isin)
        if tg and tg.get("price"):
            # mid of the live bid/ask: the last trade can be minutes old in quieter stocks
            px = float(tg.get("mid") or tg["price"])
            prev = tg.get("prev_close")
            q = {"price": px, "prev_close": prev, "day_pct": (px / prev - 1) * 100 if prev else float(tg.get("day_change_percent") or 0.0),
                 "time": time.time(), "source": "tradegate"}
            _QUOTE_CACHE[symbol] = q
            return q
    yq = market_data.yahoo_quote(symbol)
    if yq:
        last, prev, rate = yq["price"], yq["prev_close"], _fx_rate(yq["currency"])
    else:
        try:
            fi = yf.Ticker(symbol).fast_info
            last, prev, rate = getattr(fi, "last_price", None), getattr(fi, "previous_close", None), _fx_rate(ccy)
        except Exception as e:
            logger.warning(f"sim quote failed for {symbol}: {e}")
            last = prev = None
    if not last:
        return hit
    q = {"price": float(last) * rate, "prev_close": float(prev) * rate if prev else None,
         "day_pct": 0.0 if not prev or _closed_all_day(symbol) else (float(last) / float(prev) - 1) * 100, "time": time.time(),
         "source": "yahoo_delayed" if yq and yq["delayed"] else "yahoo"}
    _QUOTE_CACHE[symbol] = q
    return q


def _bars_eur(symbol, ccy, since):
    """Unadjusted daily OHLC in EUR from `since` on (index = exchange-local dates), incl. today's partial bar."""
    key = (symbol, since.isoformat())
    hit = _BAR_CACHE.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    start = (since - timedelta(days=7)).isoformat()
    df = yf.Ticker(symbol).history(start=start, interval="1d", auto_adjust=False)
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close"])
    df = df[["Open", "High", "Low", "Close"]].dropna()
    df.index = pd.Index([ts.date() for ts in df.index])
    df = df.groupby(level=0).last()
    if ccy != "EUR":
        fx = yf.Ticker(f"EUR{ccy}=X").history(start=start, interval="1d", auto_adjust=False)["Close"]
        fx.index = pd.Index([ts.date() for ts in fx.index])
        fx = fx.groupby(level=0).last()
        rate = fx.reindex(df.index).ffill().bfill()
        df = df.div(rate, axis=0)
    _BAR_CACHE[key] = (time.time(), df)
    return df


def _fx_daily(ccy, start):
    key = ("fx", ccy, start.isoformat())
    hit = _BAR_CACHE.get(key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    fx = yf.Ticker(f"EUR{ccy}=X").history(start=start.isoformat(), interval="1d", auto_adjust=False)["Close"]
    fx.index = pd.Index([ts.date() for ts in fx.index])
    fx = fx.groupby(level=0).last()
    _BAR_CACHE[key] = (time.time(), fx)
    return fx


def _parse_ts(value):
    t = datetime.fromisoformat(value)
    return t if t.tzinfo else t.replace(tzinfo=BERLIN)


def _bars_intraday_eur(symbol, ccy, since):
    """Price bars in EUR that start at or after `since`: 15 minutes (Yahoo keeps them ~60 days), 60 minutes for
    older checkpoints, daily as the last resort. Index = bar start in German time, column `end` = bar end.
    Bars with impossible ranges (bad ticks) are dropped so they cannot trigger a stop."""
    age = _now() - since
    for interval, step in (("15m", timedelta(minutes=15)), ("60m", timedelta(hours=1)), ("1d", timedelta(days=1))):
        if (interval == "15m" and age > timedelta(days=55)) or (interval == "60m" and age > timedelta(days=700)):
            continue
        key = (interval, symbol, since.isoformat())
        hit = _BAR_CACHE.get(key)
        if hit and time.time() - hit[0] < 90:
            return hit[1]
        start = (since.astimezone(BERLIN) - timedelta(days=1)).date()
        try:
            df = yf.Ticker(symbol).history(start=start.isoformat(), interval=interval, auto_adjust=False)
        except Exception as e:
            logger.warning(f"sim {interval} bars failed for {symbol}: {e}")
            continue
        if df is None or df.empty:
            out = pd.DataFrame(columns=["Open", "High", "Low", "Close", "end"])
        else:
            df = df[["Open", "High", "Low", "Close"]].dropna()
            if interval == "1d":  # daily bars: the whole day counts from the exchange's midnight
                df.index = pd.DatetimeIndex([datetime.combine(ts.date(), datetime.min.time(), BERLIN) for ts in df.index])
            else:
                df.index = df.index.tz_convert(BERLIN)
            if ccy != "EUR":
                fx = _fx_daily(ccy, start)
                days = sorted(set(fx.index) | {ts.date() for ts in df.index})
                fxd = fx.reindex(days).ffill().bfill()
                df = df.div(np.array([fxd[ts.date()] for ts in df.index]), axis=0)
            df = df[(df["Low"] > df["Close"] * 0.7) & (df["High"] < df["Close"] * 1.3)]
            df["end"] = df.index + step
            out = df[df.index >= since] if interval != "1d" else df[df.index.date > since.astimezone(BERLIN).date()]
        _BAR_CACHE[key] = (time.time(), out)
        return out
    return None


def _metrics(symbol):
    h = load_history(symbol, max_age_hours=6)
    if h is None or len(h) < 260:
        return None
    f = features(h.tail(400))
    c = h["Close"]
    lr = np.log(c).diff().dropna()

    def ret(n):
        return float(c.iloc[-1] / c.iloc[-1 - n] - 1) * 100

    return {
        "vol_1y_pct": round(float(lr.tail(252).std() * np.sqrt(252) * 100), 1),
        "mom_6m_pct": round(ret(126), 1), "mom_3m_pct": round(ret(63), 1), "mom_1m_pct": round(ret(21), 1),
        "ret_5d_pct": round(ret(5), 1), "rsi": round(f["rsi"], 0), "uptrend": f["uptrend"],
        "dist_sma200_pct": round(f["dist_sma200_pct"], 1) if f["dist_sma200_pct"] is not None else None,
        "dist_high20_pct": round(float(c.iloc[-1] / h["High"].tail(20).max() - 1) * 100, 1),
        "worst_day_1y_pct": round(float((c / c.shift(1) - 1).tail(252).min()) * 100, 1),
        "atr_pct": round(f["atr_pct"], 2),
    }


def _breakeven(p, rules):
    """Stop level at which a stop sale returns the money paid (spread and fee included)."""
    s = rules["spread_pct"] / 100
    return math.ceil((p["cost"] + rules["fee_eur"]) / p["shares"] / (1 - s) * 100) / 100


def _stop_range(p, price, rules):
    """The corridor in which a stop may be raised (what raise_stop enforces): from break-even (money paid back incl.
    spread) up to stop_gap_pct below the current price, and above the stop that is set now. None if there is no room."""
    gap = rulebook.engine("stop_gap_pct")
    if gap is None:
        return None
    lo = max(_breakeven(p, rules), round(p["stop"] + 0.01, 2))
    hi = math.floor(price * (1 - gap / 100) * 100) / 100
    return (lo, hi) if lo <= hi else None


# ---------------------------------------------------------------- stock splits

def _splits(symbol):
    """Stock splits of the last two years: [(ex-date, ratio)], ratio = new shares per old one. None if the lookup failed."""
    key = ("split", symbol)
    hit = _BAR_CACHE.get(key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    try:
        df = yf.Ticker(symbol).history(period="2y", interval="1d", auto_adjust=False, actions=True)
    except Exception as e:
        logger.warning(f"sim splits failed for {symbol}: {e}")
        return None
    if df is None or "Stock Splits" not in df:
        return None
    out = [(ts.date(), float(v)) for ts, v in df["Stock Splits"].items() if v and float(v) > 0]
    _BAR_CACHE[key] = (time.time(), out)
    return out


def _split_factor(splits, day):
    """By how much the shares held on `day` have multiplied since. Yahoo adjusts all past prices for later splits, so
    old share counts need this factor to fit them."""
    f = 1.0
    for ex, ratio in splits or []:
        if ex > day:
            f *= ratio
    return f


def _split_entries(st, run_rows):
    """SPLIT entries for splits of held positions that are not in the ledger yet: more (or fewer) shares, the stop scaled
    the other way, the money paid unchanged. Applies the split to `st` so the bar replay compares like with like."""
    done = {(r["symbol"], json.loads(r["data"] or "{}").get("ex_date")) for r in run_rows if r["kind"] == "SPLIT"}
    out = []
    for sym, p in st["positions"].items():
        bought = max(date.fromisoformat(r["eff_date"]) for r in run_rows if r["kind"] == "BUY" and r["symbol"] == sym)
        for ex, ratio in _splits(sym) or []:
            if not bought < ex <= _today() or (sym, ex.isoformat()) in done:
                continue
            p["shares"] = round(p["shares"] * ratio, 6)
            p["stop"] = round(p["stop"] / ratio, 2)
            out.append({"run_id": st["run_id"], "kind": "SPLIT", "eff_date": ex.isoformat(), "symbol": sym, "name": p["name"],
                        "sector": p["sector"], "shares": p["shares"], "stop": p["stop"],
                        "data": {"trigger": "split", "ex_date": ex.isoformat(), "ratio": ratio,
                                 "reason": f"Aktiensplit {ratio:g}:1 am {ex:%d.%m.%Y}: jetzt {p['shares']:g} Stück, Stop {p['stop']:.2f} €"}})
    return out


# ---------------------------------------------------------------- dividends

def _dividends(symbol):
    """Cash dividends per share in the listing currency of the last two years: [(ex-date, amount)], exchange-local
    dates (Yahoo). None if the lookup failed, so the next tick tries again."""
    key = ("div", symbol)
    hit = _BAR_CACHE.get(key)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    try:
        df = yf.Ticker(symbol).history(period="2y", interval="1d", auto_adjust=False, actions=True)
    except Exception as e:
        logger.warning(f"sim dividends failed for {symbol}: {e}")
        return None
    if df is None or "Dividends" not in df:
        return None
    out = [(ts.date(), float(v)) for ts, v in df["Dividends"].items() if v and float(v) > 0]
    _BAR_CACHE[key] = (time.time(), out)
    return out


def _dividends_from(run_rows):
    """Ex-dates after this day are credited: the start day of a run that has the rule from the beginning, or the day of
    the RULES entry that switched it on. None while it is off."""
    since = None
    for r in run_rows:
        d = json.loads(r["data"] or "{}")
        if r["kind"] == "START":
            since = date.fromisoformat(r["eff_date"]) if d["rules"].get("credit_dividends") else None
        elif r["kind"] == "RULES" and "credit_dividends" in d.get("changes", {}):
            since = date.fromisoformat(r["eff_date"]) if d["changes"]["credit_dividends"] else None
    return since


def _holdings(run_rows):
    """Every holding period of a stock in the run: opened, closed (None while held) and its buys (date, shares)."""
    held, out = {}, []
    for r in run_rows:
        sym = r["symbol"]
        if r["kind"] == "BUY":
            h = held.get(sym)
            if not h:
                h = held[sym] = {"symbol": sym, "name": r["name"], "sector": r["sector"], "opened": r["eff_date"], "closed": None,
                                 "ccy": json.loads(r["data"] or "{}").get("ccy", "USD"), "buys": []}
                out.append(h)
            h["buys"].append((r["eff_date"], r["shares"]))
        elif r["kind"] == "SPLIT" and sym in held:
            ratio = json.loads(r["data"])["ratio"]
            held[sym]["buys"] = [(d, n * ratio) for d, n in held[sym]["buys"]]
        elif r["kind"] == "SELL" and sym in held:
            held.pop(sym)["closed"] = r["eff_date"]
    return out


def _dividend_entries(st, run_rows):
    """DIV entries for dividends that are due: ex-date after the rule was switched on, the stock bought before the ex-date
    and still held at the close before it (sold on the ex-date or later). Gross amount in EUR at the ex-date's exchange
    rate, only for the shares bought before the ex-date; each (stock, ex-date) once."""
    since = _dividends_from(run_rows)
    if since is None:
        return []
    today = _today()
    done = {(r["symbol"], json.loads(r["data"] or "{}").get("ex_date")) for r in run_rows if r["kind"] == "DIV"}
    out = []
    for h in _holdings(run_rows):
        opened = date.fromisoformat(h["opened"])
        last = date.fromisoformat(h["closed"]) if h["closed"] else today
        if (today - last).days > 30:   # sold long ago: anything due was credited back then
            continue
        due = [(ex, v) for ex, v in _dividends(h["symbol"]) or []
               if since < ex <= min(last, today) and ex > opened and (h["symbol"], ex.isoformat()) not in done]
        for ex, per_share in due:
            shares = sum(n for d, n in h["buys"] if date.fromisoformat(d) < ex)
            rate = 1.0
            if h["ccy"] != "EUR":
                try:
                    fx = _fx_daily(h["ccy"], ex - timedelta(days=10))
                    fx = fx[[d <= ex for d in fx.index]]
                    rate = float(fx.iloc[-1]) if len(fx) else None   # units of the currency per 1 EUR
                except Exception as e:
                    logger.warning(f"sim dividend fx failed for {h['ccy']}: {e}")
                    rate = None
            if not rate or shares <= 0:
                continue   # no exchange rate yet: the next tick tries again
            per_share_eur = per_share / rate
            amount = round(shares * per_share_eur, 2)
            if amount <= 0:
                continue
            ccy = {"USD": "$", "EUR": "€", "CHF": "CHF"}.get(h["ccy"], h["ccy"])
            out.append({"run_id": st["run_id"], "kind": "DIV", "eff_date": ex.isoformat(), "symbol": h["symbol"], "name": h["name"],
                        "sector": h["sector"], "shares": shares, "price": per_share_eur, "amount": amount,
                        "data": {"trigger": "dividend", "ex_date": ex.isoformat(), "per_share": round(per_share, 6), "ccy": h["ccy"],
                                 "fx": round(rate, 6),
                                 "reason": f"Dividende {per_share:.4g} {ccy} je Aktie, Ex-Tag {ex:%d.%m.%Y}: {shares:.0f} Stück = "
                                           f"{amount:.2f} € brutto, gutgeschrieben zum Ex-Tag"}})
            done.add((h["symbol"], ex.isoformat()))
    return out


# ---------------------------------------------------------------- automatic stop handling

_LIVE_TICK = {"t": 0.0}


def _tick_live(b):
    """Live book: the broker holds the stops, so nothing is simulated. Stops that triggered there come in as fills, and the
    broker's own account is compared with the ledger. At most every 30 s (the UI polls often)."""
    if time.time() - _LIVE_TICK["t"] < 30:
        return []
    _LIVE_TICK["t"] = time.time()

    def planner(rows):
        st = _active_state(rows, required=False)
        if not st:
            return [], []
        known = {(json.loads(r["data"] or "{}").get("broker") or {}).get("broker_ref") for r in rows}
        entries = []
        for f in b.poll_fills(st["started_at"]):
            p = st["positions"].get(f.symbol)
            if not p or f.broker_ref in known:
                continue
            trig = "profit_stop" if p["stop"] >= _breakeven(p, st["rules"]) - 0.005 else "stop"
            when = (_parse_ts(f.ts) if f.ts else _now()).astimezone(BERLIN)
            entries.append({"run_id": st["run_id"], "symbol": f.symbol, "name": p["name"], "sector": p["sector"], "kind": "SELL",
                            "eff_date": when.date().isoformat(), "shares": p["shares"], "price": f.price,
                            "amount": round(f.shares * f.price - f.fees, 2), "stop": p["stop"],
                            "data": {"trigger": trig, "reason": f"Stop beim Broker ausgelöst: {f.shares:g} Stück zu {f.price:.2f} €",
                                     "as_of": when.isoformat(timespec="seconds"),
                                     "broker": {"mode": "live", "broker_ref": f.broker_ref}}})
        return entries, entries
    try:
        out = _transact(planner, execute=False)   # fills are facts, not orders
        conn = _conn()
        try:
            st = _active_state(_load(conn), required=False)
        finally:
            conn.close()
        if st:
            b.reconcile({s: p["shares"] for s, p in st["positions"].items()})
        return out
    except SimError:
        return []
    except Exception as e:   # broker not reachable: the next call tries again, the stops stand at the broker
        logger.warning(f"live tick failed: {e}")
        return []


def _warm_tick(st, uni):
    """Loads what tick() needs per position into the caches in parallel; tick() itself then works through them in order."""
    def warm(item):
        sym, p = item
        ccy = uni.get(sym, {}).get("ccy", p["ccy"])
        since = _parse_ts(p.get("checked_from") or p["opened_at"])
        for fn, args in ((_dividends, (sym,)), (_splits, (sym,)), (_bars_intraday_eur, (sym, ccy, since)), (_live, (sym, ccy))):
            with contextlib.suppress(Exception):   # tick() asks again and handles the failure
                fn(*args)
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(warm, list(st["positions"].items())))


def tick():
    """Executes stop-losses and moves the trailing profit protection like stop orders at a broker: the price bars
    since each position's last event are replayed (so it also works for the hours the PC was off), then the live
    quote (Tradegate, also pre-market). Idempotent: without a new event the next call replays the same bars."""
    b = broker.for_book(_BOOK.get())
    if b.is_live:
        return _tick_live(b)

    def planner(rows):
        st = _active_state(rows, required=False)
        if not st:
            return [], []
        R = st["rules"]
        s = R["spread_pct"] / 100
        now = _now()
        uni = _uni(R)
        trail_from = R.get("trailing_from_pct")
        be_from = R.get("breakeven_stop_at_pct")
        _warm_tick(st, uni)
        # dividends first: whoever held at the close before the ex-date is entitled, even if the ex-date gap stops it out
        run_rows = [r for r in rows if r["run_id"] == st["run_id"]]
        entries = _dividend_entries(st, run_rows)
        entries += _split_entries(st, run_rows)
        for sym, p in st["positions"].items():
            ccy = uni.get(sym, {}).get("ccy", p["ccy"])
            avg = p["cost"] / p["shares"]
            be = _breakeven(p, R)
            trail = p.get("trail_pct") if trail_from is not None else None
            stop0 = stop = p["stop"]
            raised = None  # (high, time, checked until) of the last raise
            base = {"run_id": st["run_id"], "symbol": sym, "name": p["name"], "sector": p["sector"]}
            since = _parse_ts(p.get("checked_from") or p["opened_at"])
            bars = _bars_intraday_eur(sym, ccy, since)
            steps = [] if bars is None else [(ts, b["end"], float(b["Open"]), float(b["High"]), float(b["Low"]), "bar")
                                             for ts, b in bars.iterrows()]
            q = _tradable_quote(sym, ccy)
            if q and market_open(sym):
                steps.append((now, now, q["price"], q["price"], q["price"], "live"))
            sell = None
            for ts, end, o, h, low, src in steps:
                upto = min(end, now)
                # A split shows up in Yahoo's data only once the home exchange has traded that day, but Tradegate already
                # quotes the new price before. A price far below the stop waits for that instead of being sold.
                if src == "live" and o < stop * 0.65 and not any(x[5] == "bar" and x[0].astimezone(BERLIN).date() == now.date() for x in steps):
                    break
                if low <= stop:  # first the stop that was valid before this bar (order within a bar is unknown)
                    gap = o < stop
                    px = o if gap else stop
                    fill = px * (1 - s)
                    kind_txt, trig = ("Gewinnsicherung", "profit_stop") if stop >= be - 0.005 else ("Stop-Loss", "stop")
                    when = ts.astimezone(BERLIN)
                    reason = (f"{kind_txt} bei {stop:.2f} € ausgelöst am {when:%d.%m.%Y um %H:%M} Uhr"
                              + (f" (Kurs {o:.2f} €)" if src == "live" else f" – Kurslücke, Kurs {o:.2f} €" if gap else ""))
                    sell = {**base, "kind": "SELL", "eff_date": when.date().isoformat(), "shares": p["shares"], "price": fill,
                            "amount": round(p["shares"] * fill - R["fee_eur"], 2), "stop": stop,
                            "data": {"trigger": trig, "reason": reason, "as_of": upto.isoformat(timespec="seconds"),
                                     "bar": {"start": when.isoformat(timespec="minutes"), "open": round(o, 4),
                                             "high": round(h, 4), "low": round(low, 4)} if src == "bar" else None}}
                    break
                new = stop
                if trail and h >= avg * (1 + trail_from / 100):
                    new = max(stop, be, math.floor(h * (1 - trail / 100) * 100) / 100)
                elif not trail and be_from and stop < be and h >= avg * (1 + be_from / 100):
                    new = be
                if new > stop + 0.005:
                    stop, raised = new, (h, ts.astimezone(BERLIN), upto)
            # one stop entry per call at most, and only for a noticeable move (or right before a sale)
            if raised and (stop > stop0 + max(0.01, stop0 * 0.002) or sell):
                h, when, upto = raised
                reason = (f"Gewinnsicherung: Hoch {h:.2f} € am {when:%d.%m. um %H:%M} Uhr – Stop {trail:.1f} % darunter "
                          "(mindestens Einstand) nachgezogen" if trail else
                          f"+{be_from:.0f} % erreicht ({h:.2f} € am {when:%d.%m. um %H:%M} Uhr) – Stop automatisch auf Einstand")
                entries.append({**base, "kind": "STOP", "eff_date": when.date().isoformat(), "stop": stop,
                                "data": {"trigger": "trailing" if trail else "auto_breakeven", "reason": reason,
                                         "as_of": upto.isoformat(timespec="seconds")}})
            if sell:
                entries.append(sell)
        return entries, entries
    try:
        return _transact(planner)
    except SimError:
        return []


# ---------------------------------------------------------------- actions (MCP tools / web API)

def start(capital=None):
    safety.backup("vor-sim-start")

    def planner(rows):
        if _active_state(rows, required=False):
            raise SimError("Es läuft bereits eine Simulation. Beende sie zuerst, wenn du neu starten willst.")
        b = broker.for_book(_BOOK.get())
        if b.is_live:
            try:
                b.assert_ready()
                if not capital:
                    raise SimError("Im Echtgeld-Depot den Einsatz angeben: so viel Geld darf der KI-Agent verwalten, der Rest deines Kontos bleibt unberührt.")
                if not b.dry_run and float(capital) > float(b.adapter().account().get("cash") or 0) + 0.005:
                    raise SimError(f"Der Einsatz von {float(capital):.0f} € ist höher als das freie Guthaben beim Broker.")
            except broker.OrderRejected as ex:
                raise SimError(str(ex))
        R = default_rules()
        if b.is_live:
            R["mode"] = b.mode   # only the live book: the simulation's rules (which the AI agent sees) get no new field
        if capital:
            R["start_capital_eur"] = float(capital)
        bq = _live(R["benchmark"]["symbol"], R["benchmark"]["ccy"])
        if not bq:
            raise SimError("Kein Kurs für den Vergleichs-ETF – bitte später erneut versuchen.")
        run_id = max([r["run_id"] for r in rows], default=0) + 1
        e = {"run_id": run_id, "kind": "START", "eff_date": _today().isoformat(), "amount": R["start_capital_eur"],
             "data": {"rules": R, "rules_text": rules_text(R), "benchmark_price": round(bq["price"], 4)}}
        return [e], {"ok": True, "run_id": run_id, "message": f"Simulation {run_id} mit {R['start_capital_eur']:.0f} € gestartet."}
    return _transact(planner)


def end(reason="Vom Nutzer beendet"):
    safety.backup("vor-sim-ende")
    tick()

    def planner(rows):
        st = _active_state(rows)
        if broker.for_book(_BOOK.get()).is_live and st["positions"]:
            raise SimError("Im Echtgeld-Depot erst alle Positionen verkaufen: die Stops beim Broker bleiben sonst ohne Protokoll bestehen.")
        view = _valuation(st)
        e = {"run_id": st["run_id"], "kind": "END", "eff_date": _today().isoformat(),
             "data": {"reason": reason, "final_value": view["summary"]["total_value"], "return_pct": view["summary"]["return_pct"]}}
        return [e], {"ok": True, "message": f"Simulation {st['run_id']} beendet."}
    return _transact(planner)


ALLOWED_RULE_CHANGES = {"version", "breakeven_stop_at_pct", "trailing_from_pct", "trailing_atr_mult", "trailing_min_pct",
                        "credit_dividends"}


def change_rules(changes, reason, replay_from=None):
    """Changes rules inside the running simulation (ledger entry RULES). Only from this entry on: earlier trades, stops and
    sales are not touched. Stop-losses and trailing stops that are due under the old rules are settled first.
    replay_from: ISO time from which the price bars are replayed under the new rules (default: now). Used to take a change
    back, so that stops that would have moved in the meantime are not missed."""
    why = _clean_reason(reason, "Regeländerung")
    safety.backup("vor-sim-regeln")
    bad = set(changes) - ALLOWED_RULE_CHANGES
    if bad:
        raise SimError(f"Diese Regeln lassen sich im laufenden Lauf nicht ändern: {', '.join(sorted(bad))}.")
    tick()

    def planner(rows):
        st = _active_state(rows)
        R = st["rules"]
        diff = {k: v for k, v in changes.items() if R.get(k) != v}
        if not diff:
            raise SimError("Die Regeln sind schon so eingestellt.")
        e = {"run_id": st["run_id"], "kind": "RULES", "eff_date": _today().isoformat(),
             "data": {"changes": diff, "before": {k: R.get(k) for k in diff}, "reason": why,
                      "as_of": replay_from or _now().isoformat(timespec="seconds"),
                      "rules_text": rules_text({**R, **diff})}}
        return [e], {"ok": True, "message": f"Regeln in Simulation {st['run_id']} geändert: {', '.join(sorted(diff))}."}
    return _transact(planner)


def _clean_reason(reason, what):
    reason = (reason or "").strip()
    if len(reason) < 15:
        raise SimError(f"{what}: bitte eine echte Begründung angeben (mind. ein Satz).")
    return reason[:3000]


def buy(symbol, amount_eur, stop_loss_pct=None, stop_loss_eur=None, reason="", plan=None):
    tick()
    sym = (symbol or "").strip().upper()

    def planner(rows):
        st = _active_state(rows)
        R = st["rules"]
        u = _uni(R).get(sym)
        if not u:
            raise SimError(f"{sym} ist nicht in der erlaubten {rulebook.text('list_name', 'Aktienliste')} der Simulation.")
        why = _clean_reason(reason, "Kauf")
        if not market_open(sym):
            raise SimError(f"{u['name']}: Börse geschlossen ({market_hours(sym)}). Gehandelt wird nur zu Börsenzeiten.")
        m = _metrics(sym)
        if not m:
            raise SimError(f"{u['name']}: keine ausreichenden Kursdaten.")
        if m["vol_1y_pct"] > R["max_volatility_pct"]:
            raise SimError(f"{u['name']} ist zu riskant: {m['vol_1y_pct']:.0f} % Jahresschwankung (erlaubt ≤ {R['max_volatility_pct']:.0f} %).")
        q = _tradable_quote(sym, u["ccy"], max_age_s=5)
        if not q:
            raise SimError(f"{u['name']}: kein aktueller Kurs.")
        ask = q["price"] * (1 + R["spread_pct"] / 100)
        try:
            amount = float(amount_eur)
        except (TypeError, ValueError):
            raise SimError("Betrag fehlt.")
        shares = math.floor(amount / ask)
        cost = round(shares * ask + R["fee_eur"], 2)
        if shares < 1 or cost < R["min_order_eur"]:
            raise SimError(f"Order zu klein: {shares} Stück = {cost:.2f} € (Minimum {R['min_order_eur']:.0f} €, 1 Aktie ≈ {ask:.2f} €).")
        if cost > st["cash"] + 0.005:
            raise SimError(f"Nicht genug Geld: {cost:.2f} € nötig, {st['cash']:.2f} € frei.")
        if stop_loss_eur:
            stop = float(stop_loss_eur)
        elif stop_loss_pct:
            stop = ask * (1 - abs(float(stop_loss_pct)) / 100)
        else:
            raise SimError(f"Ohne Stop-Loss kein Kauf: stop_loss_pct ({R['stop_min_pct']:.0f}–{R['stop_max_pct']:.0f}) oder stop_loss_eur angeben.")
        stop = round(stop, 2)
        dist = (1 - stop / ask) * 100
        if dist < R["stop_min_pct"] - 0.05 or dist > R["stop_max_pct"] + 0.05:
            raise SimError(f"Stop-Loss {stop:.2f} € liegt {dist:.1f} % unter dem Kaufkurs {ask:.2f} € – erlaubt sind "
                           f"{R['stop_min_pct']:.0f}–{R['stop_max_pct']:.0f} %.")
        values = _live_values(st)
        equity = st["cash"] + sum(values.values())
        pos_after = values.get(sym, 0.0) + shares * q["price"]
        if pos_after / equity * 100 > R["max_position_pct"] + 0.01:
            room = max(0.0, equity * R["max_position_pct"] / 100 - values.get(sym, 0.0))
            raise SimError(f"{u['name']} wäre {pos_after / equity * 100:.0f} % des Sim-Depots (max {R['max_position_pct']:.0f} %). "
                           f"Möglich sind noch ca. {room:.0f} €.")
        in_sector = sum(v for s, v in values.items() if st["positions"][s]["sector"] == u["sector"])
        sec_after = in_sector + shares * q["price"]
        if sec_after / equity * 100 > R["max_sector_pct"] + 0.01:
            room = max(0.0, equity * R["max_sector_pct"] / 100 - in_sector)
            raise SimError(f"Branche {u['sector']} wäre {sec_after / equity * 100:.0f} % (max {R['max_sector_pct']:.0f} %). "
                           f"Möglich sind noch ca. {room:.0f} € in dieser Branche.")
        existing = st["positions"].get(sym)
        if existing and existing["stop"]:
            stop = max(stop, existing["stop"])
        e = {"run_id": st["run_id"], "kind": "BUY", "eff_date": _today().isoformat(), "symbol": sym, "name": u["name"],
             "sector": u["sector"], "shares": float(shares), "price": ask, "amount": -cost, "stop": stop,
             "data": {"reason": why, "plan": plan or None, "ccy": u["ccy"], "quote_eur": round(q["price"], 4),
                      "trail_pct": round(max(R["trailing_min_pct"], R["trailing_atr_mult"] * m["atr_pct"]), 1)
                      if R.get("trailing_from_pct") is not None else None,
                      "stop_pct": round(dist, 2), "metrics": m}}
        return [e], {"ok": True, "message": f"Gekauft: {shares} × {u['name']} zu {ask:.2f} € = {cost:.2f} €. "
                                            f"Stop-Loss {stop:.2f} € (−{dist:.1f} %). Frei: {st['cash'] - cost:.2f} €."}
    return _transact(planner)


def sell(symbol, reason=""):
    tick()
    sym = (symbol or "").strip().upper()

    def planner(rows):
        st = _active_state(rows)
        R = st["rules"]
        p = st["positions"].get(sym)
        if not p:
            raise SimError(f"{sym} ist nicht im Sim-Depot (evtl. schon per Stop-Loss verkauft).")
        why = _clean_reason(reason, "Verkauf")
        if not market_open(sym):
            raise SimError(f"{p['name']}: Börse geschlossen ({market_hours(sym)}).")
        q = _tradable_quote(sym, p["ccy"], max_age_s=5)
        if not q:
            raise SimError(f"{p['name']}: kein aktueller Kurs.")
        bid = q["price"] * (1 - R["spread_pct"] / 100)
        proceeds = round(p["shares"] * bid - R["fee_eur"], 2)
        if proceeds < R["min_order_eur"]:
            raise SimError(f"Verkaufswert {proceeds:.2f} € liegt unter {R['min_order_eur']:.0f} € – nur noch per Stop-Loss möglich.")
        if R["sell_only_in_profit"] and proceeds <= p["cost"]:
            raise SimError(f"{p['name']} liegt im Minus ({(proceeds / p['cost'] - 1) * 100:+.2f} %). Verkauf nur im Plus erlaubt – "
                           f"nach unten sichert der Stop-Loss bei {p['stop']:.2f} € ab.")
        profit = proceeds - p["cost"]
        e = {"run_id": st["run_id"], "kind": "SELL", "eff_date": _today().isoformat(), "symbol": sym, "name": p["name"],
             "sector": p["sector"], "shares": p["shares"], "price": bid, "amount": proceeds, "stop": p["stop"],
             "data": {"reason": why, "trigger": "manual", "quote_eur": round(q["price"], 4)}}
        return [e], {"ok": True, "message": f"Verkauft: {p['shares']:.0f} × {p['name']} zu {bid:.2f} € = {proceeds:.2f} € "
                                            f"(Gewinn {profit:+.2f} €, {profit / p['cost'] * 100:+.2f} %). "
                                            f"Frei: {st['cash'] + proceeds:.2f} €."}
    return _transact(planner)


def raise_stop(symbol, new_stop_eur, reason=""):
    tick()
    sym = (symbol or "").strip().upper()

    def planner(rows):
        st = _active_state(rows)
        R = st["rules"]
        p = st["positions"].get(sym)
        if not p:
            raise SimError(f"{sym} ist nicht im Sim-Depot.")
        why = _clean_reason(reason, "Stop nachziehen")
        try:
            new = round(float(new_stop_eur), 2)
        except (TypeError, ValueError):
            raise SimError("Neuer Stop fehlt.")
        if new <= p["stop"] + 0.005:
            raise SimError(f"Stops dürfen nur steigen (aktuell {p['stop']:.2f} €).")
        q = _tradable_quote(sym, p["ccy"], max_age_s=5)
        if not q:
            raise SimError(f"{p['name']}: kein aktueller Kurs.")
        rng = _stop_range(p, q["price"], R)
        rng_txt = (f"Erlaubter Bereich jetzt: {rng[0]:.2f} € bis {rng[1]:.2f} €." if rng else
                   f"Aktuell ist kein Platz zum Nachziehen (Einstand {_breakeven(p, R):.2f} €, Kurs {q['price']:.2f} €).")
        gap = _engine()["stop_gap_pct"]
        if new > q["price"] * (1 - gap / 100):
            raise SimError(f"Der Stop muss mindestens {gap:g} % unter dem aktuellen Kurs ({q['price']:.2f} €) liegen. {rng_txt}")
        avg = p["cost"] / p["shares"]
        low, be = avg * (1 - R["stop_min_pct"] / 100), _breakeven(p, R)
        if low < new < be:
            raise SimError(f"Zwischen {low:.2f} € (−{R['stop_min_pct']:.0f} %) und Einstand {be:.2f} € ist kein Stop erlaubt "
                           f"(normale Schwankung). Entweder darunter lassen oder mindestens auf Einstand ziehen. {rng_txt}")
        e = {"run_id": st["run_id"], "kind": "STOP", "eff_date": _today().isoformat(), "symbol": sym, "name": p["name"],
             "sector": p["sector"], "stop": new, "data": {"reason": why, "trigger": "manual"}}
        dist = (1 - new / q["price"]) * 100
        atr = (_metrics(sym) or {}).get("atr_pct")
        dist_txt = f" Abstand zum Kurs {dist:.1f} %" + (f" = {dist / atr:.1f} normale Tagesschwankungen (ATR {atr:.1f} %)." if atr else ".")
        return [e], {"ok": True, "message": f"Stop für {p['name']} von {p['stop']:.2f} € auf {new:.2f} € nachgezogen.{dist_txt}"}
    return _transact(planner)


def note(text):
    text = (text or "").strip()
    if len(text) < 10:
        raise SimError("Notiz ist leer.")

    def planner(rows):
        st = _active_state(rows)
        e = {"run_id": st["run_id"], "kind": "NOTE", "eff_date": _today().isoformat(), "data": {"text": text[:6000]}}
        return [e], {"ok": True, "message": "Notiz gespeichert."}
    return _transact(planner)


# ---------------------------------------------------------------- views

def _de(x, digits=1):
    return f"{x:.{digits}f}".replace(".", ",")


def _payoff(closed, positions, R):
    """The arithmetic behind every sell decision: what one stop-out costs compared with one win, and which share of the
    trades has to win to come out ahead. From the run's closed trades where there are any, otherwise from the open stops
    (loss) and the review zone (win). Information for the agent, no rule."""
    wins = [c["profit_pct"] for c in closed if c["profit"] > 0]
    losses = [c["profit_pct"] for c in closed if c["profit"] < 0]
    at_risk = [p["stop_result_pct"] for p in positions if p["stop_result_pct"] < 0]
    if wins:
        win, win_src = float(np.mean(wins)), f"Ø der {len(wins)} Gewinner bisher" if len(wins) > 1 else "der eine Gewinner bisher"
    else:
        win, win_src = float(R["take_profit_review_pct"]), f"Zielzone +{R['take_profit_review_pct']:.0f} %"
    if losses:
        loss, loss_src = (abs(float(np.mean(losses))),
                          f"Ø der {len(losses)} Verlierer bisher" if len(losses) > 1 else "der eine Verlierer bisher")
    elif at_risk:
        loss, loss_src = abs(float(np.mean(at_risk))), f"was die {len(at_risk)} offenen Stops unter Einstand im Schnitt kosten"
    else:
        loss, loss_src = (R["stop_min_pct"] + R["stop_max_pct"]) / 2, "Mitte des Stop-Bereichs"
    need = loss / (loss + win) * 100 if win > 0 else 100.0
    ref = rulebook.engine("payoff_win_pct")
    need_ref = loss / (loss + ref) * 100 if ref else None
    per_stop = loss / win if win > 0 else None
    actual = len(wins) / len(closed) * 100 if closed else None
    text = (f"Ein Stop kostet {_de(loss)} % ({loss_src}), ein Gewinner bringt {_de(win)} % ({win_src}). "
            + (f"Ein Stop frisst also {_de(per_stop)} Gewinner. " if per_stop else "")
            + f"Damit das Depot vorne liegt, müssen {need:.0f} % der Trades aufgehen"
            + (f" (bisher {actual:.0f} % von {len(closed)})" if actual is not None else "")
            + (f". Brächte ein Gewinner im Schnitt +{ref:g} %, reichten {need_ref:.0f} %." if ref else "."))
    return {"avg_win_pct": round(win, 2), "win_source": win_src, "avg_loss_pct": round(-loss, 2), "loss_source": loss_src,
            "stop_costs_wins": round(per_stop, 1) if per_stop else None, "needed_win_rate_pct": round(need, 1),
            **({f"needed_win_rate_at_{ref:g}pct": round(need_ref, 1)} if ref else {}), "actual_win_rate_pct": round(actual, 1) if actual is not None else None,
            "text": text}


def stop_distance_atr(positions):
    """Adds to each position how many normal daily ranges (ATR, 14 days) its stop lies below the price. Uses the cached
    price history per stock, so it is meant for the agent's sim_status, not for every page view."""
    syms = [p["symbol"] for p in positions]
    with ThreadPoolExecutor(max_workers=6) as ex:
        mets = dict(zip(syms, ex.map(_metrics, syms)))
    for p in positions:
        atr = (mets.get(p["symbol"]) or {}).get("atr_pct")
        p["atr_pct"] = atr
        p["stop_dist_atr"] = round((1 - p["stop"] / p["price"]) * 100 / atr, 1) if atr and p.get("price") else None
    return positions


def _live_values(st):
    """Current value (mid price) of every open position."""
    uni = _uni(st["rules"])
    syms = list(st["positions"])
    with ThreadPoolExecutor(max_workers=6) as ex:
        quotes = dict(zip(syms, ex.map(lambda s: _live(s, uni.get(s, {}).get("ccy", st["positions"][s]["ccy"])), syms)))
    out = {}
    for s in syms:
        q = quotes.get(s)
        p = st["positions"][s]
        out[s] = p["shares"] * q["price"] if q else p["cost"]
    return out


def _valuation(st):
    R = st["rules"]
    uni = _uni(R)
    s = R["spread_pct"] / 100
    today = _today()
    near = rulebook.engine("stop_near_pct")
    syms = list(st["positions"])
    with ThreadPoolExecutor(max_workers=6) as ex:
        quotes = dict(zip(syms, ex.map(lambda x: _live(x, uni.get(x, {}).get("ccy", st["positions"][x]["ccy"])), syms)))
    positions, invested = [], 0.0
    for sym, p in st["positions"].items():
        q = quotes.get(sym) or {}
        price = q.get("price") or p["cost"] / p["shares"]
        value = p["shares"] * price
        exit_value = p["shares"] * price * (1 - s) - R["fee_eur"]
        gain = exit_value - p["cost"]
        gain_pct = gain / p["cost"] * 100 if p["cost"] else 0.0
        opened = date.fromisoformat(p["opened_date"])
        tdays = int(np.busday_count(opened, today))
        flags = []
        if gain_pct >= R["take_profit_review_pct"]:
            flags.append("ZIEL_ERREICHT")
            if tdays <= R["quick_win_days"]:
                flags.append("SCHNELLGEWINN")
        if near is not None and price <= p["stop"] * (1 + near / 100):
            flags.append("STOP_NAH")
        sell_block = None
        if not market_open(sym):
            sell_block = f"Börse geschlossen ({market_hours(sym)})"
        elif exit_value < R["min_order_eur"]:
            sell_block = f"Verkaufswert unter {R['min_order_eur']:.0f} €"
        elif R["sell_only_in_profit"] and gain <= 0:
            sell_block = "im Minus – nur Stop-Loss"
        invested += value
        plan = p.get("plan") or {}
        avg_px = p["cost"] / p["shares"]
        tp_price = math.ceil((p["cost"] * (1 + R["take_profit_review_pct"] / 100) + R["fee_eur"]) / p["shares"] / (1 - s) * 100) / 100
        stop_result = p["shares"] * p["stop"] * (1 - s) - R["fee_eur"] - p["cost"]
        protect_pct = R.get("trailing_from_pct") or R.get("breakeven_stop_at_pct")
        protect_price = round(avg_px * (1 + protect_pct / 100), 2) if protect_pct is not None else None
        protect_dist_pct = round((protect_price / price - 1) * 100, 2) if protect_price is not None else None
        rng = _stop_range(p, price, R)
        positions.append({
            **({"price_as_of": datetime.fromtimestamp(q["time"], BERLIN).isoformat(timespec="minutes") if q else None} if not q or _is_old(q) else {}),
            "protect_price": protect_price, "protect_pct": protect_pct,
            "protect_dist_pct": protect_dist_pct,
            "take_profit_price": tp_price, "take_profit_pct": R["take_profit_review_pct"],
            "take_profit_dist_pct": round((tp_price / price - 1) * 100, 2),
            "stop_result_eur": round(stop_result, 2), "stop_result_pct": round(stop_result / p["cost"] * 100, 2),
            "stop_pct_from_entry": round((p["stop"] / avg_px - 1) * 100, 2),
            "trail_pct": p.get("trail_pct") if R.get("trailing_from_pct") is not None else None,
            "trailing_from_pct": R.get("trailing_from_pct"),
            "stop_range_min_eur": rng[0] if rng else None, "stop_range_max_eur": rng[1] if rng else None,
            "stop_can_raise": rng is not None, "recheck_step_pct": rulebook.engine("review_step_pct"),
            "profit_locked": p["stop"] >= _breakeven(p, R) - 0.005,
            "target_short_pct": plan.get("target_short_pct"), "prob_short_pct": plan.get("prob_short_pct"),
            "target_short_price": round(avg_px * (1 + plan["target_short_pct"] / 100), 2) if plan.get("target_short_pct") is not None else None,
            "target_mid_pct": plan.get("target_mid_pct"), "prob_mid_pct": plan.get("prob_mid_pct"),
            "target_mid_price": round(avg_px * (1 + plan["target_mid_pct"] / 100), 2) if plan.get("target_mid_pct") is not None else None,
            "symbol": sym, "name": p["name"], "sector": p["sector"], "shares": p["shares"],
            "avg_price": round(p["cost"] / p["shares"], 2), "price": round(price, 2), "day_pct": round(q.get("day_pct") or 0.0, 2),
            "value": round(value, 2), "cost": round(p["cost"], 2), "gain": round(gain, 2), "gain_pct": round(gain_pct, 2),
            "stop": p["stop"], "stop_dist_pct": round((p["stop"] / price - 1) * 100, 2),
            "breakeven_stop": _breakeven(p, R), "opened_date": p["opened_date"], "days": (today - opened).days,
            "trading_days": tdays, "flags": flags, "sellable": sell_block is None, "sell_block": sell_block,
            "reason": p.get("reason"), "plan": p.get("plan"), "dividends": p.get("dividends", 0.0),
        })
    total = st["cash"] + invested
    for p in positions:
        p["weight_pct"] = round(p["value"] / total * 100, 1) if total else 0.0
    sectors = {}
    for p in positions:
        sectors[p["sector"]] = sectors.get(p["sector"], 0.0) + p["value"]
    cap = st["start_capital"]
    bench = None
    bq = _live(R["benchmark"]["symbol"], R["benchmark"]["ccy"])
    if bq and st.get("benchmark_start"):
        bench = (bq["price"] / st["benchmark_start"] - 1) * 100
    closed = st["closed"]
    wins = [c for c in closed if c["profit"] > 0]
    realized = st["realized"]
    return {
        "positions": sorted(positions, key=lambda x: -x["value"]),
        "sectors": [{"sector": k, "value": round(v, 2), "pct": round(v / total * 100, 1)} for k, v in sorted(sectors.items(), key=lambda kv: -kv[1])],
        "summary": {
            "total_value": round(total, 2), "cash": st["cash"], "cash_pct": round(st["cash"] / total * 100, 1) if total else 0.0,
            "invested_value": round(invested, 2), "start_capital": cap,
            "return_eur": round(total - cap, 2), "return_pct": round((total / cap - 1) * 100, 2) if cap else 0.0,
            "realized": round(realized, 2), "unrealized": round(sum(p["gain"] for p in positions), 2),
            "dividends": round(st.get("dividends", 0.0), 2),
            "est_tax_realized": round((max(0.0, realized) + st.get("dividends", 0.0)) * TAX_RATE, 2),
            "payoff": _payoff(closed, positions, R),
            "benchmark_name": R["benchmark"]["name"], "benchmark_return_pct": round(bench, 2) if bench is not None else None,
            "vs_benchmark_pct": round((total / cap - 1) * 100 - bench, 2) if bench is not None and cap else None,
            "closed_trades": len(closed), "win_rate": round(len(wins) / len(closed) * 100, 1) if closed else None,
            "avg_win_pct": round(float(np.mean([c["profit_pct"] for c in wins])), 2) if wins else None,
            "avg_loss_pct": round(float(np.mean([c["profit_pct"] for c in closed if c["profit"] <= 0])), 2) if len(wins) < len(closed) else None,
            "avg_days": round(float(np.mean([c["days"] for c in closed])), 1) if closed else None,
            "stop_outs": sum(1 for c in closed if c["trigger"] == "stop"), "buys": st["buys"], "sells": st["sells"],
            "best_trade_pct": max((c["profit_pct"] for c in closed), default=None),
            "worst_trade_pct": min((c["profit_pct"] for c in closed), default=None),
            "profit_factor": round(sum(c["profit"] for c in wins) / abs(sum(c["profit"] for c in closed if c["profit"] <= 0)), 2)
            if wins and len(wins) < len(closed) and sum(c["profit"] for c in closed if c["profit"] <= 0) < 0 else None,
        },
    }


def _profile_info():
    """For the app: whether the user's profile is complete, the rules a new run would get and what the views say about them."""
    problem = rulebook.problem()
    return {"profile": {"ok": problem is None, "message": problem}, "view": rulebook.view(),
            "default_rules": [] if problem else rules_text(default_rules())}


def status(run_id=None, with_tick=True):
    if with_tick:
        tick()
    conn = _conn()
    try:
        rows = _load(conn)
    finally:
        conn.close()
    runs = _runs(rows)
    run_list = []
    for rid, rr in sorted(runs.items()):
        st = _replay(rr)
        run_list.append({"run_id": rid, "started_at": st.get("started_at"), "ended_at": st["ended_at"],
                         "start_capital": st.get("start_capital")})
    if not runs:
        return {"available": True, "run": None, "runs": [], **_profile_info(),
                "integrity": verify_chain(rows), "agent": _agent_info() if _BOOK.get() in ("ki", "live") else _bot_info(),
                "book": _BOOK.get(), "book_name": BOOKS[_BOOK.get()]["name"], "broker": broker.for_book(_BOOK.get()).public()}
    rid = int(run_id) if run_id else max(runs)
    if rid not in runs:
        raise SimError(f"Simulation {rid} gibt es nicht.")
    st = _replay(runs[rid])
    view = _valuation(st)
    R = st["rules"]
    book = _BOOK.get()
    return {
        "available": True,
        "book": book, "book_name": BOOKS[book]["name"], "broker": broker.for_book(book).public(),
        "run": {"run_id": rid, "started_at": st["started_at"], "start_date": st["start_date"], "ended_at": st["ended_at"],
                "active": not st["ended_at"], "rules": {k: v for k, v in R.items() if k != "universe"},
                "rules_text": rules_text(R), "universe": R["universe"]},
        "runs": run_list,
        **view,
        "closed": list(reversed(st["closed"])),
        "predictions": _predictions(runs[rid], st, view),
        "instructions": _instructions(book) if book in ("ki", "live") else None,
        "notes": list(reversed(st["notes"]))[:30],
        "integrity": verify_chain(rows),
        "agent": _agent_info() if book in ("ki", "live") else _bot_info(),
        "market": {"US": _exchange_open("TG"), "EU": _exchange_open("DE") or _exchange_open("EURONEXT"), "CH": _exchange_open("CH")},
        "sessions": [mcal.session(x, _today()) for x in ("TG", "DE", "EURONEXT", "CH", "US")],
        **_profile_info(),
    }


def ledger(run_id=None, limit=500):
    conn = _conn()
    try:
        rows = _load(conn)
    finally:
        conn.close()
    runs = _runs(rows)
    if not runs:
        return {"entries": []}
    rid = int(run_id) if run_id else max(runs)
    out = []
    for r in reversed(runs.get(rid, [])[-limit:]):
        d = json.loads(r["data"] or "{}")
        out.append({"id": r["id"], "seq": r["seq"], "ts": r["ts"], "date": r["eff_date"], "kind": r["kind"], "symbol": r["symbol"],
                    "name": r["name"], "sector": r["sector"], "shares": r["shares"], "price": r["price"], "amount": r["amount"],
                    "stop": r["stop"], "reason": d.get("reason") or d.get("text"), "trigger": d.get("trigger"),
                    "plan": d.get("plan"), "hash": r["hash"][:16]})
    return {"run_id": rid, "entries": out}


_AUTO_TRIGGERS = ("stop", "profit_stop", "trailing", "auto_breakeven")  # done by the app itself, not decided in a round


def _round_action(r, d, held, R):
    """One buy/sell/stop entry of the ledger as the history view shows it, with the result of a sale."""
    k, sym = r["kind"], r["symbol"]
    trigger = d.get("trigger")
    a = {"kind": k, "ts": r["ts"], "symbol": sym, "name": r["name"], "reason": d.get("reason"), "trigger": trigger,
         "auto": trigger in _AUTO_TRIGGERS}
    if k == "BUY":
        pos = held.setdefault(sym, {"cost": 0.0, "opened": r["eff_date"], "stop": None})
        pos["cost"] += -r["amount"]
        pos["stop"] = r["stop"]
        a.update(shares=r["shares"], price=r["price"], amount=-r["amount"], stop=r["stop"], plan=d.get("plan"))
    elif k == "SELL":
        pos = held.pop(sym, None)
        a.update(shares=r["shares"], price=r["price"], amount=r["amount"], stop=r["stop"])
        if pos and pos["cost"]:
            profit = r["amount"] - pos["cost"]
            pct = profit / pos["cost"] * 100
            a.update(profit=round(profit, 2), profit_pct=round(pct, 2),
                     days=(date.fromisoformat(r["eff_date"]) - date.fromisoformat(pos["opened"])).days)
            target = (R or {}).get("take_profit_review_pct")
            a["outcome"] = ("stop" if trigger == "stop" else "profit_stop" if trigger == "profit_stop"
                            else "target" if target is not None and pct >= target else "sold")
    elif k == "STOP":
        pos = held.get(sym)
        a.update(stop=r["stop"], prev_stop=pos["stop"] if pos else None)
        if pos:
            pos["stop"] = r["stop"]
    return a


def rounds(run_id=None, with_reports=None):
    """History of the simulation, newest first: every round with what was bought, sold and protected and why, the
    report the agent wrote at the end (from the round logs) and its journal entry; plus what the app did between
    rounds on its own (stop-loss and profit protection) and start/end of the run."""
    conn = _conn()
    try:
        rows = _load(conn)
    finally:
        conn.close()
    runs = _runs(rows)
    if not runs:
        return []
    rid = int(run_id) if run_id else max(runs)
    rr = runs.get(rid) or []
    if not rr:
        return []
    items, pending, held, R = [], [], {}, None

    def flush(note=None, ts=None):
        auto = [a for a in pending if a["auto"]]
        acts = [a for a in pending if not a["auto"]]
        if auto:
            items.append({"type": "auto", "ts": auto[-1]["ts"], "actions": auto})
        if note is not None or acts:
            items.append({"type": "round", "ts": ts or acts[-1]["ts"], "journal": note, "actions": acts})
        pending.clear()

    for r in rr:
        d = json.loads(r["data"] or "{}")
        k = r["kind"]
        if k == "START":
            R = d.get("rules")
            items.append({"type": "start", "ts": r["ts"], "capital": r["amount"]})
        elif k in ("BUY", "SELL", "STOP"):
            pending.append(_round_action(r, d, held, R))
        elif k == "SPLIT":
            pending.append({"kind": "SPLIT", "ts": r["ts"], "symbol": r["symbol"], "name": r["name"], "reason": d.get("reason"),
                            "trigger": "split", "auto": True, "shares": r["shares"], "stop": r["stop"]})
        elif k == "DIV":
            pending.append({"kind": "DIV", "ts": r["ts"], "symbol": r["symbol"], "name": r["name"], "reason": d.get("reason"),
                            "trigger": "dividend", "auto": True, "shares": r["shares"], "price": r["price"], "amount": r["amount"]})
        elif k == "RULES":
            flush()
            items.append({"type": "rules", "ts": r["ts"], "reason": d.get("reason"), "changes": d.get("changes"),
                          "rules_text": d.get("rules_text")})
            R = {**(R or {}), **d.get("changes", {})}
        elif k == "NOTE":
            flush(d.get("text") or "", r["ts"])
        elif k == "END":
            flush()
            items.append({"type": "end", "ts": r["ts"], "final_value": d.get("final_value"), "return_pct": d.get("return_pct"),
                          "reason": d.get("reason")})
    flush()

    if with_reports is None:
        with_reports = _BOOK.get() in ("ki", "live")
    if with_reports:  # attach the AI agent's final report of each round (it only exists in the round logs)
        import sim_agent
        logs = sim_agent.read_logs(_BOOK.get())
        t0 = datetime.fromisoformat(rr[0]["ts"]).replace(second=0, microsecond=0)
        t1 = datetime.fromisoformat(rr[-1]["ts"]) if rr[-1]["kind"] == "END" else None
        free = [it for it in items if it["type"] == "round"]
        for lg in logs:
            start = datetime.fromisoformat(lg["started"])
            if start < t0 or (t1 and start >= t1.replace(second=0, microsecond=0)):
                continue  # belongs to another simulation
            end = start + timedelta(seconds=(lg.get("duration_s") or 0) + 600)
            hit = next((it for it in free if start - timedelta(seconds=60) <= datetime.fromisoformat(it["ts"]) <= end), None)
            info = {k: lg[k] for k in ("model", "prompt_version", "turns", "duration_s", "trigger", "exit_code", "report", "error")}
            if info["model"]:
                info["model_name"] = ai_models.model_label(info["model"])
            if hit:
                free.remove(hit)
                hit.update(started=lg["started"], **info)
            else:  # round without any entry in the ledger (no journal written, or it failed e.g. at the usage limit)
                # the log only knows the minute: never sort it before the start of the simulation itself
                ts = max(start, datetime.fromisoformat(rr[0]["ts"])) + timedelta(seconds=1)
                items.append({"type": "round", "ts": ts.isoformat(timespec="seconds"), "started": lg["started"], "journal": None,
                              "actions": [], **info})
    items.sort(key=lambda it: it["ts"], reverse=True)
    return items


def equity_curve(run_id=None):
    conn = _conn()
    try:
        rows = _load(conn)
    finally:
        conn.close()
    runs = _runs(rows)
    if not runs:
        return {"points": []}
    rid = int(run_id) if run_id else max(runs)
    run_rows = runs[rid]
    st = _replay(run_rows)
    R = st["rules"]
    start = date.fromisoformat(st["start_date"])
    end_day = date.fromisoformat(run_rows[-1]["eff_date"]) if st["ended_at"] else _today()
    bm = R["benchmark"]
    try:
        cal = _bars_eur(bm["symbol"], bm["ccy"], start)["Close"]
    except Exception:
        cal = pd.Series(dtype=float)
    ccys = {}
    for r in run_rows:
        if r["kind"] == "BUY":
            ccys[r["symbol"]] = json.loads(r["data"]).get("ccy", "USD")
    closes = {}
    for sym, ccy in ccys.items():
        try:
            closes[sym] = _bars_eur(sym, ccy, start)["Close"]
        except Exception:
            closes[sym] = pd.Series(dtype=float)
    days = sorted({d for d in cal.index if start <= d <= end_day} | {start, end_day})
    splits = {sym: _splits(sym) for sym in ccys}
    events = sorted(run_rows, key=lambda r: (r["eff_date"], r["seq"]))
    cash, shares, last_px = 0.0, {}, {}
    i, points = 0, []
    for d in days:
        while i < len(events) and date.fromisoformat(events[i]["eff_date"]) <= d:
            e = events[i]
            if e["kind"] == "START":
                cash += e["amount"]
            elif e["kind"] == "BUY":
                cash += e["amount"]
                shares[e["symbol"]] = shares.get(e["symbol"], 0.0) + e["shares"]
                last_px.setdefault(e["symbol"], e["price"])
            elif e["kind"] == "SELL":
                cash += e["amount"]
                shares.pop(e["symbol"], None)
            elif e["kind"] == "DIV":
                cash += e["amount"]
            elif e["kind"] == "SPLIT" and e["symbol"] in shares:
                shares[e["symbol"]] = e["shares"]
            i += 1
        value = cash
        for sym, n in shares.items():
            c = closes.get(sym)
            if c is not None and len(c.loc[:d]):
                last_px[sym] = float(c.loc[:d].iloc[-1])
            value += n * _split_factor(splits.get(sym), d) * last_px.get(sym, 0.0)
        b = cal.loc[:d]
        bench = st["start_capital"] * float(b.iloc[-1]) / st["benchmark_start"] if len(b) and st.get("benchmark_start") else None
        points.append({"date": d.isoformat(), "value": round(value, 2), "benchmark": round(bench, 2) if bench else None})
    if not st["ended_at"]:
        v = _valuation(st)["summary"]
        points[-1]["value"] = v["total_value"]
        if v["benchmark_return_pct"] is not None:
            points[-1]["benchmark"] = round(st["start_capital"] * (1 + v["benchmark_return_pct"] / 100), 2)
    return {"run_id": rid, "points": points}


def candidates(limit=30):
    """Ranked buy candidates from the allowed list plus concrete swap hints for the open positions."""
    rows_conn = _conn()
    try:
        rows = _load(rows_conn)
    finally:
        rows_conn.close()
    st = _active_state(rows, required=False)
    E = _engine()
    R = st["rules"] if st else default_rules()
    uni = R["universe"]
    syms = [u["symbol"] for u in uni]
    with ThreadPoolExecutor(max_workers=8) as ex:
        mets = dict(zip(syms, ex.map(_metrics, syms)))
    elig = {s: m for s, m in mets.items() if m and m["vol_1y_pct"] <= R["max_volatility_pct"]}
    blocked = sorted([{"symbol": s, "name": u["name"], "vol_1y_pct": mets[s]["vol_1y_pct"] if mets.get(s) else None}
                      for u in uni for s in [u["symbol"]] if s not in elig], key=lambda x: -(x["vol_1y_pct"] or 999))

    def prank(key):
        vals = sorted(m[key] for m in elig.values())
        return {s: sum(1 for v in vals if v <= m[key]) / len(vals) * 100 for s, m in elig.items()}

    p6, p3, p1 = prank("mom_6m_pct"), prank("mom_3m_pct"), prank("mom_1m_pct")
    names = {u["symbol"]: u for u in uni}
    held = st["positions"] if st else {}
    ranked = []
    for s, m in elig.items():
        score = E["score_6m"] * p6[s] + E["score_3m"] * p3[s] + E["score_1m"] * p1[s]
        if not m["uptrend"]:
            setup = "Kein Aufwärtstrend"
        elif m["rsi"] > E["overbought_rsi"]:
            setup = f"Überkauft (RSI über {E['overbought_rsi']:g})"
        elif m["ret_5d_pct"] < E["dip_return_pct"] and m["rsi"] < E["dip_rsi"]:
            setup = "Rücksetzer im Aufwärtstrend"
        elif m["dist_high20_pct"] > E["breakout_dist_pct"]:
            setup = "Am 20-Tage-Hoch (Ausbruch)"
        else:
            setup = "Intakter Aufwärtstrend"
        ranked.append({"symbol": s, "name": names[s]["name"], "sector": names[s]["sector"], "momentum_score": round(score, 1),
                       "setup": setup, "held": s in held, "tradable_now": market_open(s), **m})
    ranked.sort(key=lambda x: -x["momentum_score"])
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    n = len(ranked)

    hints, view = [], None
    if st and held:
        view = _valuation(st)
        best = [r for r in ranked if not r["held"] and r["setup"] in E["good_setups"]][:3]
        for p in view["positions"]:
            r = next((x for x in ranked if x["symbol"] == p["symbol"]), None)
            rank_txt = f"Rang {r['rank']}/{n}" if r else "nicht mehr handelbar (zu volatil)"
            alt = ", ".join(f"{b['name']} (Rang {b['rank']}, {b['setup']})" for b in best) or "–"
            if "ZIEL_ERREICHT" in p["flags"]:
                hints.append({"symbol": p["symbol"], "action": "ZIEL_PRÜFEN",
                              "text": f"{p['name']} {p['gain_pct']:+.1f} % nach {p['trading_days']} Handelstagen ({rank_txt}). "
                                      f"Laufen lassen, mitnehmen oder tauschen? Alternativen: {alt}."})
            elif p["gain"] > 0 and (not r or r["rank"] > n * E["weak_rank_share"] or r["setup"] == "Kein Aufwärtstrend"):
                hints.append({"symbol": p["symbol"], "action": "TAUSCH_PRÜFEN",
                              "text": f"{p['name']} im Plus ({p['gain_pct']:+.1f} %), aber nur {rank_txt}"
                                      f"{' ohne Aufwärtstrend' if r and r['setup'] == 'Kein Aufwärtstrend' else ''}. Stärker: {alt}."})
    room = None
    if st:
        view = view or _valuation(st)
        total = view["summary"]["total_value"]
        by_sector = {x["sector"]: x["value"] for x in view["sectors"]}
        by_symbol = {x["symbol"]: x["value"] for x in view["positions"]}
        for r in ranked:
            r["max_buy_eur"] = round(max(0.0, min(st["cash"], total * R["max_position_pct"] / 100 - by_symbol.get(r["symbol"], 0.0),
                                                  total * R["max_sector_pct"] / 100 - by_sector.get(r["sector"], 0.0))), 0)
        room = {"cash": st["cash"], "total_value": total}
    return {"ranked": ranked[:limit], "eligible_count": n, "blocked_too_volatile": blocked, "swap_hints": hints, "room": room,
            "how_ranked": f"momentum_score = {E['score_6m'] * 100:.0f} % 6-Monats-, {E['score_3m'] * 100:.0f} % 3-Monats-, "
                          f"{E['score_1m'] * 100:.0f} % 1-Monats-Rendite (Perzentile unter den erlaubten Werten)."}


def _predictions(run_rows, st, view):
    """Claude's forecast at each buy vs. what really happened: was the short and the mid-term target reached within its
    window (trading days, from the profile; without one no forecast counts as over)? Hit = the daily high after the buy day touched the target price."""
    today = _today()
    windows = {"short_days": rulebook.engine("forecast_short_days"), "mid_days": rulebook.engine("forecast_mid_days")}
    closed = {}   # symbol -> its sales in order
    for c in st["closed"]:
        closed.setdefault(c["symbol"], []).append(c)
    sales = {}    # symbol -> sales seen so far in the ledger = the index of the holding period a buy belongs to
    held = {p["symbol"]: p for p in view["positions"]}
    buys = {(r["symbol"], json.loads(r["data"] or "{}").get("ccy", "USD"), date.fromisoformat(r["eff_date"])) for r in run_rows if r["kind"] == "BUY"}

    def warm(b):   # fills the caches in parallel, the loop below then reads from them
        with contextlib.suppress(Exception):
            _bars_eur(*b)
            _splits(b[0])
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(warm, buys))
    items = []
    for r in run_rows:
        if r["kind"] == "SELL":
            sales[r["symbol"]] = sales.get(r["symbol"], 0) + 1
        if r["kind"] != "BUY":
            continue
        d = json.loads(r["data"] or "{}")
        plan = d.get("plan") or {}
        buy_day = date.fromisoformat(r["eff_date"])
        px = r["price"] / _split_factor(_splits(r["symbol"]), buy_day)
        try:
            bars = _bars_eur(r["symbol"], d.get("ccy", "USD"), buy_day)
            after = bars[[x > buy_day for x in bars.index]]
        except Exception:
            after = None

        def judge(target_pct, prob, window):
            if target_pct is None or window is None:
                return None
            target = px * (1 + target_pct / 100)
            res = {"target_pct": target_pct, "prob_pct": prob, "target_price": round(target, 2), "status": "offen",
                   "max_gain_pct": None, "hit_date": None, "days_left": window, "window_over": False}
            if after is None or not len(after):
                return res
            w = after.iloc[:window]
            res["max_gain_pct"] = round((float(w["High"].max()) / px - 1) * 100, 2)
            hits = [x for x, hi in zip(w.index, w["High"]) if hi >= target]
            full_days = sum(1 for x in after.index if x < today)
            res["days_left"] = max(0, window - full_days)
            res["window_over"] = full_days >= window
            if hits:
                res.update(status="erreicht", hit_date=hits[0].isoformat())
            elif full_days >= window:
                res["status"] = "verfehlt"
            return res

        done, n = closed.get(r["symbol"], []), sales.get(r["symbol"], 0)
        c = done[n] if n < len(done) else None
        h = held.get(r["symbol"])
        outcome = ({"state": "verkauft", "profit_pct": c["profit_pct"], "trigger": c["trigger"], "date": c["closed_date"]} if c
                   else {"state": "offen", "profit_pct": h["gain_pct"]} if h else None)
        items.append({"symbol": r["symbol"], "name": r["name"], "date": r["eff_date"], "price": round(px, 2),
                      "short": judge(plan.get("target_short_pct"), plan.get("prob_short_pct"), windows["short_days"]),
                      "mid": judge(plan.get("target_mid_pct"), plan.get("prob_mid_pct"), windows["mid_days"]),
                      "outcome": outcome})

    def score(key):
        # only forecasts whose whole window is over: a hit shows early, a miss only at the end, so counting early hits
        # would make the rate look better than it is
        given = [i[key] for i in items if i[key]]
        done = [x for x in given if x["window_over"]]
        hits = [x for x in done if x["status"] == "erreicht"]
        probs = [x["prob_pct"] for x in done if x["prob_pct"] is not None]
        return {"evaluated": len(done), "hits": len(hits), "open": len(given) - len(done),
                "open_hits": sum(1 for x in given if not x["window_over"] and x["status"] == "erreicht"),
                "hit_rate_pct": round(len(hits) / len(done) * 100, 1) if done else None,
                "avg_predicted_pct": round(float(np.mean(probs)), 1) if probs else None}
    return {"items": list(reversed(items)), "short": score("short"), "mid": score("mid"),
            "windows": windows}


def _instructions(book="ki"):
    """Exactly what Claude gets every round: the system prompt plus the task message (live: the same, with the one true
    preamble in front)."""
    import sim_agent
    if not rulebook.current():
        return None
    return {"system": sim_agent.system_prompt(book), "task": rulebook.text("task"), "tools": sim_agent.TOOLS,
            "model": sim_agent.MODEL, "model_name": ai_models.model_label(sim_agent.MODEL),
            "prompt_version": rulebook.text("prompt_version")}


def _bot_info():
    try:
        return json.loads(database.get_setting("sim_bot_last", "") or "null")
    except (ValueError, dbaccess.Error):
        return None


def _agent_info():
    key = "sim_agent_last" if _BOOK.get() == "ki" else f"sim_agent_last_{_BOOK.get()}"
    try:
        info = json.loads(database.get_setting(key, "") or "null")
    except (ValueError, dbaccess.Error):
        return None
    if info and info.get("running"):
        import sim_agent
        if not sim_agent.round_running(_BOOK.get()):   # the process died without a last word (crash, PC switched off)
            info = {**info, "running": False, "ok": False}
    return info
