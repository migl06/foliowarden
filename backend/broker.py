"""Order execution seam: the simulation decides and records, a broker executes.

Two modes behind ONE interface, so the rules, the ledger, the AI tools and the app stay exactly the same:
  * SimBroker (default, books "ki" and "regel"): the plan is the fill. Nothing leaves the PC.
  * LiveBroker (book "live"): every order passes the guard rails below, is written to a write-ahead log, and is sent through
    a bank/broker adapter. The ledger entry then records what REALLY happened (fill price, shares, fees).

The live book is never mixed with play money: own ledger table (sim_ledger_live), own hash chain, own runs. It exists only
after `setup`, and it always says what it is (rules text "Echtgeld", mode in the status, banner in the app).

Guard rails (live): activation by hand on the command line (no tool of the AI can do it), dry run by default (orders are logged
and answered with a simulated fill, nothing is sent), limits per order / per day / orders per day, an emergency stop file,
a write-ahead log in its own database file (data/broker_orders.db), and a check that every sent order has a ledger entry.

Setup (a shell, not the AI):
    python backend/broker.py setup --adapter <name> --max-order <EUR> --max-daily <EUR> --max-orders <n>
    python backend/broker.py status | orders | kill | resume | go-live | back-to-dry | remove

Writing an adapter: backend/broker_adapters/<name>.py with a class and `ADAPTER = TheClass`, see broker_adapters/__init__.py.
It names how it was tested (`TESTED`). Only one that passed against the bank's test system can be released or send an order.
"""
import importlib
import json
import logging
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import database  # noqa: E402
import dbaccess  # noqa: E402
import paths  # noqa: E402
import sealed  # noqa: E402

logger = logging.getLogger(__name__)

LIVE_BOOK = "live"
CONFIRM_PHRASE = "ICH HANDLE MIT ECHTEM GELD"
RECONCILE_MAX_AGE_H = 6
TEST_LEVELS = {                 # what an adapter may name as TESTED; anything else counts as not tested
    "fake": "nur mit nachgebauten Antworten, nie bei der Bank",  # i18n-ok: command line
    "simulation": "am Testsystem der Bank",  # i18n-ok: command line
    "real": "mit echten Orders",  # i18n-ok: command line
}
RELEASED = ("simulation", "real")


class OrderRejected(Exception):
    """The order was not executed (guard rail, broker refusal). The German message goes to the AI / the user as is."""


@dataclass
class Order:
    client_id: str            # unique per order; also stored in the ledger entry, so orders and entries can be matched
    side: str                 # BUY | SELL | STOP (move the protective stop of the open position)
    symbol: str
    shares: float | None      # BUY/SELL: whole shares; STOP: None (the whole position)
    ref_price: float | None   # price the plan was made at (limit reference); the fill decides
    stop: float | None        # BUY: initial protective stop (must be placed together with the order); STOP: new level
    ccy: str | None
    run_id: int


@dataclass
class Fill:
    price: float
    shares: float
    fees: float = 0.0
    broker_ref: str = ""
    symbol: str = ""          # only needed for fills reported by poll_fills
    ts: str = ""              # ISO time, only for poll_fills
    simulated: bool = False


# ---------------------------------------------------------------- paths and config (outside the depot DB, outside the AI's reach)

def config_path():
    return paths.broker_config_path(database.DB_PATH)


def kill_path():
    return paths.kill_path(database.DB_PATH)


def orders_path():
    return paths.broker_orders_path(database.DB_PATH)


def load_config():
    try:
        return json.loads(sealed.read(config_path(), sealed.BROKER))
    except (OSError, ValueError):
        return None


def save_config(cfg):
    sealed.write(config_path(), json.dumps(cfg, indent=1), sealed.BROKER)


def configured():
    cfg = load_config()
    return bool(cfg and cfg.get("adapter"))


def tested(name):
    """How the adapter was tested: a key of TEST_LEVELS, or None if it does not say so or cannot be loaded."""
    try:
        level = getattr(importlib.import_module(f"broker_adapters.{name}"), "TESTED", None)
    except Exception:      # whatever is wrong with it, it is not tested
        return None
    return level if isinstance(level, str) and level in TEST_LEVELS else None


def _not_released(name):
    """Why this adapter may not send real orders, or None."""
    level = tested(name)
    if level in RELEASED:
        return None
    state = TEST_LEVELS[level] if level else "ungeprüft, er nennt keine Prüfung (TESTED)"  # i18n-ok: read by the AI and on the command line
    return (f"Der Broker-Adapter '{name}' ist nicht für echte Orders freigegeben: {state}. "  # i18n-ok
            "Erst muss er die Prüfung am Testsystem der Bank bestehen. Der Trockenlauf geht weiter.")  # i18n-ok


def public_status():
    """What the UI may show (no secrets live here anyway)."""
    cfg = load_config()
    if not cfg:
        return {"configured": False}
    return {"configured": True, "adapter": cfg.get("adapter"), "dry_run": bool(cfg.get("dry_run", True)),
            "tested": tested(cfg.get("adapter")), "killed": os.path.exists(kill_path())}


# ---------------------------------------------------------------- write-ahead log of orders

def _orders():
    conn = dbaccess.connect(paths.ensure_private_file(orders_path()), timeout=10)
    conn.execute("PRAGMA synchronous = FULL")
    conn.execute("""CREATE TABLE IF NOT EXISTS orders (client_id TEXT PRIMARY KEY, ts TEXT NOT NULL, side TEXT, symbol TEXT, shares REAL,
                    ref_price REAL, stop REAL, dry INTEGER, status TEXT, detail TEXT)""")
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def _log_intent(order, dry):
    conn = _orders()
    try:
        conn.execute("INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?)", (order.client_id, datetime.now().isoformat(timespec="seconds"), order.side,
                     order.symbol, order.shares, order.ref_price, order.stop, int(dry), "intent", ""))
        conn.commit()
    finally:
        conn.close()


def _set_status(client_id, status, detail=""):
    conn = _orders()
    try:
        conn.execute("UPDATE orders SET status = ?, detail = ? WHERE client_id = ?", (status, str(detail)[:500], client_id))
        conn.commit()
    finally:
        conn.close()


def _today_usage():
    conn = _orders()
    try:
        row = conn.execute("""SELECT COUNT(*), COALESCE(SUM(ABS(shares * ref_price)), 0) FROM orders
                              WHERE dry = 0 AND side IN ('BUY','SELL') AND status != 'rejected' AND date(ts) = date('now', 'localtime')""").fetchone()
        return {"orders": row[0], "value": row[1]}
    finally:
        conn.close()


def recent_orders(limit=20):
    conn = _orders()
    try:
        return conn.execute("SELECT ts, side, symbol, shares, ref_price, status, dry, detail FROM orders ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()


def ledger_client_ids(rows):
    out = set()
    for r in rows:
        try:
            cid = (json.loads(r["data"] or "{}").get("broker") or {}).get("client_id")
        except ValueError:
            cid = None
        if cid:
            out.add(cid)
    return out


def local_problems(ledger_rows=None):
    """For safety.check(): sent orders without a ledger entry (the money moved but the books do not know), unresolved orders,
    and the result of the last comparison with the broker's own account. Empty if nothing was ever sent."""
    if not os.path.exists(orders_path()):
        return []
    known = ledger_client_ids(ledger_rows or [])
    cutoff = (datetime.now() - timedelta(seconds=120)).isoformat(timespec="seconds")   # an order in flight is not a problem yet
    conn = _orders()
    try:
        bad = conn.execute("SELECT client_id, ts, side, symbol, status FROM orders WHERE dry = 0 AND ts < ? AND status IN ('intent','sent','filled','error')",
                           (cutoff,)).fetchall()
        meta = conn.execute("SELECT value FROM meta WHERE key = 'reconcile'").fetchone()
    finally:
        conn.close()
    from i18n import msg   # only here: what the AI agent reads of this module stays German
    problems = []
    for cid, ts, side, symbol, status in bad:
        if cid not in known or status in ("intent", "error"):
            problems.append(msg("safety.order", side=side, symbol=symbol, time={"date": ts[:16], "f": "full"}, status=status))
    if meta:
        rec = json.loads(meta[0])
        age = datetime.now() - datetime.fromisoformat(rec["ts"])
        if rec["problems"] and age < timedelta(hours=RECONCILE_MAX_AGE_H):
            problems += [msg("safety.reconcile", text=p) for p in rec["problems"]]
    return problems


# ---------------------------------------------------------------- brokers

class Broker:
    """Simulation: the plan is the fill."""
    mode = "sim"
    label = "Simulation (Spielgeld)"
    is_live = False
    dry_run = False

    def execute(self, order):
        return None

    def poll_fills(self, since):
        return []

    def public(self):
        return {"mode": self.mode, "label": self.label}


SimBroker = Broker


class LiveBroker(Broker):
    mode = "live"
    is_live = True

    def __init__(self, cfg=None, adapter=None):
        self.cfg = cfg if cfg is not None else (load_config() or {})
        self._adapter = adapter

    @property
    def dry_run(self):
        return bool(self.cfg.get("dry_run", True))

    @property
    def label(self):
        return "ECHTGELD – Trockenlauf (Orders werden nicht gesendet)" if self.dry_run else "ECHTGELD"

    def public(self):
        return {"mode": self.mode, "label": self.label, "dry_run": self.dry_run, "killed": os.path.exists(kill_path())}

    def adapter(self):
        if self._adapter is None:
            name = self.cfg.get("adapter")
            try:
                self._adapter = importlib.import_module(f"broker_adapters.{name}").ADAPTER()
            except (ImportError, AttributeError) as e:
                raise OrderRejected(f"Broker-Adapter '{name}' lässt sich nicht laden: {e}")
        return self._adapter

    def assert_ready(self, sending=True):
        if not self.cfg.get("adapter"):
            raise OrderRejected("Die Echtgeld-Anbindung ist nicht eingerichtet (python backend/broker.py setup).")
        if os.path.exists(kill_path()):
            raise OrderRejected("Not-Aus aktiv (data/KILL_LIVE): Echtgeld-Orders sind gesperrt.")
        if not self.dry_run and not self.cfg.get("confirmed_at"):
            raise OrderRejected("Echtgeld-Orders sind nicht freigegeben (python backend/broker.py go-live).")
        if sending and not self.dry_run and (why := _not_released(self.cfg["adapter"])):
            raise OrderRejected(why)

    def execute(self, order):
        """Returns the Fill (BUY/SELL) or None (STOP). Raises OrderRejected if nothing was executed."""
        self.assert_ready()
        c = self.cfg
        if order.side in ("BUY", "SELL"):
            value = abs((order.shares or 0) * (order.ref_price or 0))
            use = _today_usage()
            if value > float(c.get("max_order_eur", 0)):
                raise OrderRejected(f"Order über {value:.0f} € überschreitet das Limit von {c.get('max_order_eur', 0):.0f} € pro Order (Echtgeld-Schutz).")
            if use["orders"] + 1 > int(c.get("max_orders_per_day", 0)):
                raise OrderRejected(f"Tageslimit von {c.get('max_orders_per_day', 0)} Echtgeld-Orders erreicht.")
            if use["value"] + value > float(c.get("max_daily_eur", 0)):
                raise OrderRejected(f"Tageslimit von {c.get('max_daily_eur', 0):.0f} € Ordervolumen würde überschritten (heute {use['value']:.0f} € + {value:.0f} €).")
        _log_intent(order, self.dry_run)   # on disk BEFORE anything is sent
        if self.dry_run:
            _set_status(order.client_id, "dry_run")
            if order.side == "STOP":
                return None
            return Fill(price=order.ref_price, shares=order.shares, broker_ref=f"dry-{order.client_id[:8]}", simulated=True)
        try:
            if order.side == "STOP":
                self.adapter().set_stop(order)
                _set_status(order.client_id, "filled")
                return None
            fill = self.adapter().place_order(order)
            if fill is None or fill.shares <= 0:
                raise OrderRejected("Der Broker hat die Order nicht ausgeführt.")
            if order.side == "SELL" and fill.shares + 1e-6 < order.shares:
                _set_status(order.client_id, "error", f"Teilausführung {fill.shares} von {order.shares}")
                raise OrderRejected(f"Teilausführung ({fill.shares:g} von {order.shares:g}) – das Protokoll kennt keine Teilverkäufe. Depot beim Broker prüfen!")
        except OrderRejected as e:
            if self._status(order.client_id) == "intent":
                _set_status(order.client_id, "rejected", e)
            raise
        except Exception as e:
            _set_status(order.client_id, "error", e)
            raise OrderRejected(f"Fehler beim Broker: {e}. Ob die Order ausgeführt wurde, ist unklar – Depot beim Broker prüfen!")
        _set_status(order.client_id, "filled", json.dumps({"price": fill.price, "shares": fill.shares, "fees": fill.fees, "ref": fill.broker_ref}))
        return fill

    @staticmethod
    def _status(client_id):
        conn = _orders()
        try:
            row = conn.execute("SELECT status FROM orders WHERE client_id = ?", (client_id,)).fetchone()
            return row[0] if row else None
        finally:
            conn.close()

    def poll_fills(self, since):
        """Executions at the broker that nobody ordered through us: stop orders that triggered. [] in a dry run."""
        if self.dry_run:
            return []
        self.assert_ready(sending=False)     # a stop that already triggered must reach the books, whatever the adapter's state
        return list(self.adapter().poll_fills(since) or [])

    def reconcile(self, positions):
        """Compares the broker's own account with the ledger's open positions ({symbol: shares}); stores the result."""
        if self.dry_run:
            return []
        acct = self.adapter().account()
        theirs = {s: float(n) for s, n in (acct.get("positions") or {}).items() if float(n) > 1e-9}
        problems = []
        for s in sorted(set(theirs) | set(positions)):
            if abs(theirs.get(s, 0.0) - float(positions.get(s, 0.0))) > 1e-6:
                problems.append(f"{s}: Broker {theirs.get(s, 0.0):g} Stück, Protokoll {float(positions.get(s, 0.0)):g} Stück")
        problems += self._keep_stops([s for s in positions if theirs.get(s)])
        conn = _orders()
        try:
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('reconcile', ?)", (json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "problems": problems}),))
            conn.commit()
        finally:
            conn.close()
        return problems

    def _keep_stops(self, symbols):
        """Lets the adapter renew stops that would end at the broker, if it knows how (`keep_stops`). Returns what the user must know."""
        keep = getattr(self.adapter(), "keep_stops", None)
        if not keep or not symbols:
            return []
        try:
            self.assert_ready()         # a renewed stop is an order
            return list(keep(symbols) or [])
        except OrderRejected:
            return []
        except Exception as e:
            logger.warning(f"stops at the broker not checked: {e}")
            return [{"k": "safety.stop_unchecked", "v": {"symbol": ", ".join(symbols)}}]


def for_book(book):
    """The broker of a ledger book. Read fresh every time, so the emergency stop and config changes act immediately."""
    return LiveBroker() if book == LIVE_BOOK else SIM


SIM = SimBroker()


def new_client_id():
    return uuid.uuid4().hex


# ---------------------------------------------------------------- command line (human only)

def _arg(argv, name, default, cast=float):
    return cast(argv[argv.index(name) + 1]) if name in argv else default


def _tested_line(name):
    level = tested(name)
    return f"Adapter '{name}' geprüft: {TEST_LEVELS[level] if level else 'nein'}"  # i18n-ok: command line


def _main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    cfg = load_config() if cmd != "kill" else None      # the emergency stop works without the key
    if cmd == "setup":
        name = _arg(argv, "--adapter", None, str)
        if not name:
            print("Aufruf: broker.py setup --adapter <name> [--max-order 500] [--max-daily 1500] [--max-orders 3]")
            return 2
        try:
            importlib.import_module(f"broker_adapters.{name}")
        except ImportError as e:
            print(f"Adapter '{name}' nicht gefunden: {e}\nErst backend/broker_adapters/{name}.py schreiben (siehe broker_adapters/__init__.py).")
            return 1
        save_config({"adapter": name, "dry_run": True, "max_order_eur": _arg(argv, "--max-order", 500.0), "max_daily_eur": _arg(argv, "--max-daily", 1500.0),
                     "max_orders_per_day": int(_arg(argv, "--max-orders", 3, int)), "created_at": datetime.now().isoformat(timespec="seconds")})
        print("Eingerichtet im TROCKENLAUF (nichts wird gesendet). Server neu starten (./foliowarden.sh restart), dann erscheint das Echtgeld-Depot.")
        print(_tested_line(name))
        print(_not_released(name) or "Erst wenn der Trockenlauf wie gewünscht läuft: python backend/broker.py go-live")
    elif cmd == "go-live":
        if not cfg:
            print("Erst setup.")
            return 1
        if why := _not_released(cfg.get("adapter")):
            print(why)
            return 1
        print(f"Ab jetzt gehen Orders an den Broker und sind verbindlich. Limits: {cfg['max_order_eur']:.0f} € pro Order, {cfg['max_daily_eur']:.0f} € pro Tag, "
              f"{cfg['max_orders_per_day']} Orders pro Tag.\nZur Bestätigung tippe: {CONFIRM_PHRASE}")
        if input("> ").strip() != CONFIRM_PHRASE:
            print("Abgebrochen.")
            return 1
        save_config({**cfg, "dry_run": False, "confirmed_at": datetime.now().isoformat(timespec="seconds")})
        print("ECHTGELD aktiv. Not-Aus jederzeit: python backend/broker.py kill")
    elif cmd == "back-to-dry":
        save_config({**(cfg or {}), "dry_run": True})
        print("Trockenlauf.")
    elif cmd == "kill":
        open(kill_path(), "w").close()
        print("Not-Aus gesetzt: keine Echtgeld-Order mehr, bis `resume`. Bestehende Stops beim Broker bleiben bestehen.")
    elif cmd == "resume":
        if os.path.exists(kill_path()):
            os.remove(kill_path())
        print("Not-Aus aufgehoben.")
    elif cmd == "remove":
        if os.path.exists(config_path()):
            os.remove(config_path())
        print("Anbindung entfernt (Protokoll des Echtgeld-Depots bleibt erhalten).")
    elif cmd == "orders":
        for row in recent_orders():
            print(row)
    else:
        print(json.dumps(public_status(), indent=1, ensure_ascii=False))
        if cfg:
            print(_tested_line(cfg.get("adapter")))
            print(f"Limits: {cfg['max_order_eur']:.0f} €/Order, {cfg['max_daily_eur']:.0f} €/Tag, {cfg['max_orders_per_day']} Orders/Tag; heute: {_today_usage()}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] != ["kill"]:
        database.require()
    sys.exit(_main(sys.argv))
