"""Saxo Bank, OpenAPI, SIMULATION only: play money on Saxo's test system. There is no address for real money in here.

TESTED is "fake": written from Saxo's public documentation (developer.saxo, read on 2027-01-01) and tried against an imitated
server only (tests/test_saxo.py). Before it may send orders, the user runs tools/saxo_check.py with an own simulation account.

Access: a token from developer.saxo ("24 hour token"), in FOLIOWARDEN_SAXO_TOKEN or in the file `saxo_token` in the data folder,
readable by the user only. Several accounts in euro: FOLIOWARDEN_SAXO_ACCOUNT names the right one.

How an order runs, and why:
  * Nothing is sent twice. An answer that does not come or is not clear is looked up under the order's own reference
    (ExternalReference); what is not found there stays "outcome unknown".
  * Saxo places a purchase and its stop one after the other. It can accept the first and refuse the second, so the stop is looked
    for after every purchase. Without one the purchase is cancelled; shares that were already bought get a stop of their own, and if
    that fails they are sold again and the outcome is reported as unknown.
  * A sale cancels the stop first and waits until Saxo confirms it. Sold is only what the stop did not sell. If the sale does not
    happen, the stop is put back.
  * The books are in euro. Prices go to Saxo in the currency of the share, rounded to its tick size.
"""
import http.client
import json
import logging
import math
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import database
import paths
import system
from broker import Fill, OrderRejected

logger = logging.getLogger(__name__)

TESTED = "fake"
BASE = "https://gateway.saxobank.com/sim/openapi"      # the simulation. Any other address is refused
CONNECT_WAIT, ANSWER_WAIT = 10, 70    # seconds; Saxo itself waits up to 60 for the exchange
FILL_WAIT, CANCEL_WAIT, FIND_WAIT, STOP_WAIT, COST_WAIT = 20, 15, 15, 6, 3
POLL, ORDER_GAP = 1.0, 1.1            # Saxo: one order a second, 120 requests a minute
SLIPPAGE = Decimal("0.01")            # a purchase may cost this much more than planned, otherwise it does not happen
RATE_TOLERANCE = 0.05                 # Saxo's exchange rate against the app's: further apart means one of them is misread
MAX_ANSWER = 20_000_000
STOP_TYPES = ("StopIfTraded", "Stop")                  # what the adapter places, best first
ANY_STOP = (*STOP_TYPES, "StopLimit", "TrailingStop", "TrailingStopIfTraded")
PENDING = ("TradeNotCompleted", "OrderCommandPending", "OrderCommandTimeout", "InternalTimeout", "CouldNotCompleteRequest")
# exchange code of Saxo -> ending of the symbol in the ledger. London is missing on purpose: prices there are in pence
EXCHANGES = {"xnys": "", "xnas": "", "xase": "", "arcx": "", "bats": "", "xetr": ".DE", "xpar": ".PA", "xams": ".AS", "xbru": ".BR",
             "xswx": ".SW", "xvtx": ".SW", "xmil": ".MI", "xmce": ".MC", "xwbo": ".VI", "xhel": ".HE", "xcse": ".CO", "xome": ".ST", "xosl": ".OL"}
# read by the AI of the real-money book and kept in the order log: German like the texts of broker.py
TEXTS = {
    "address": "Dieser Adapter spricht nur mit der Simulation von Saxo.",  # i18n-ok
    "no_token": "Kein Zugang zu Saxo: FOLIOWARDEN_SAXO_TOKEN oder die Datei saxo_token im Datenordner fehlt.",  # i18n-ok
    "open_token": "Die Datei saxo_token ist für andere lesbar. Erst die Rechte auf 0600 setzen.",  # i18n-ok
    "bad_token": "Das Zugangstoken für Saxo ist unbrauchbar (leer oder mit Leerzeichen).",  # i18n-ok
    "expired": "Saxo nimmt das Zugangstoken nicht an. Es gilt 24 Stunden, auf developer.saxo ein neues holen.",  # i18n-ok
    "offline": "Saxo ist nicht erreichbar.",  # i18n-ok
    "broken": "Die Verbindung zu Saxo ist abgebrochen, bevor eine Antwort kam",  # i18n-ok
    "odd": "Saxo antwortet unklar (HTTP {status})",  # i18n-ok
    "busy": "Saxo nimmt gerade keine weiteren Anfragen an.",  # i18n-ok
    "twice": "Saxo hat dieselbe Order schon einmal erhalten (HTTP 409)",  # i18n-ok
    "refused": "Saxo lehnt ab: {text}",  # i18n-ok
    "missing": "In der Antwort von Saxo fehlt: {what}",  # i18n-ok
    "no_account": "Bei Saxo gibt es kein aktives Konto in Euro, das Aktien handeln darf.",  # i18n-ok
    "accounts": "Bei Saxo gibt es mehrere Konten in Euro. FOLIOWARDEN_SAXO_ACCOUNT muss eines nennen.",  # i18n-ok
    "no_share": "{symbol} ist bei Saxo nicht eindeutig zu finden ({n} Treffer).",  # i18n-ok
    "currency": "{symbol} handelt bei Saxo in {theirs}, das Protokoll erwartet {ours}.",  # i18n-ok
    "not_tradable": "{symbol} ist bei Saxo gerade nicht handelbar.",  # i18n-ok
    "order_type": "{symbol}: Saxo bietet dafür keine passende Orderart ({what}).",  # i18n-ok
    "amount": "Die Order nennt keine ganze Stückzahl.",  # i18n-ok
    "no_stop": "Kein Kauf ohne Stop unter dem Kaufkurs.",  # i18n-ok
    "held": "{symbol} liegt schon im Konto bei Saxo oder hat dort eine offene Order. Nachkaufen kann dieser Adapter nicht.",  # i18n-ok
    "rate": "Kein verlässlicher Wechselkurs für {ccy}.",  # i18n-ok
    "disclaimer": "Saxo verlangt vorher die Zustimmung zu einem Hinweis. Das geht nur auf der Seite von Saxo.",  # i18n-ok
    "not_sent": "Nichts gesendet. {why}",  # i18n-ok
    "buy_refused": "Kauf nicht angenommen, nichts ausgeführt. {why}",  # i18n-ok
    "buy_unfilled": "Der Kauf kam nicht zustande und ist storniert, nichts ausgeführt.",  # i18n-ok
    "buy_no_stop": "Der Stop zum Kauf ist bei Saxo nicht bestätigt. Der Kauf ist storniert, nichts ausgeführt.",  # i18n-ok
    "sold_back": "{n} Stück gekauft, aber Saxo nahm keinen Stop an ({why}). Sie sind wieder verkauft, das Protokoll weiß davon nichts",  # i18n-ok
    "unprotected": "{n} Stück {symbol} liegen OHNE Stop bei Saxo ({why})",  # i18n-ok
    "lost": "{why}. Unter der Kennung der Order ist bei Saxo nichts zu finden",  # i18n-ok
    "stuck": "Der Zustand der Order {id} bei Saxo ist nicht zu klären",  # i18n-ok
    "mismatch": "Bei Saxo liegen {theirs:g} Stück {symbol}, das Protokoll nennt {ours:g}. Nichts gesendet, der Stop bleibt.",  # i18n-ok
    "other_orders": "Für {symbol} gibt es bei Saxo andere offene Orders als den einen Stop. Nichts gesendet.",  # i18n-ok
    "closed": "Die Börse für {symbol} ist geschlossen. Nichts gesendet, der Stop bleibt.",  # i18n-ok
    "stop_fired": "Der Stop für {symbol} wurde schon ausgeführt. Kein weiterer Verkauf, er wird gleich gebucht.",  # i18n-ok
    "sell_failed": "Der Verkauf kam nicht zustande, der Stop steht wieder. {why}",  # i18n-ok
    "sold_part": "Nur {n:g} von {all:g} Stück {symbol} sind verkauft, für den Rest steht wieder ein Stop",  # i18n-ok
    "stop_lower": "Der Stop bei Saxo steht schon höher ({price}). Ein Stop wird nie gesenkt.",  # i18n-ok
    "stop_refused": "Saxo nahm den neuen Stop nicht an, der alte bleibt. {why}",  # i18n-ok
    "base": "Das Konto bei Saxo wird nicht in Euro geführt.",  # i18n-ok
}


class NotSent(Exception):
    """Certain: Saxo carried out nothing of this request."""


class Busy(NotSent):
    def __init__(self, wait):
        super().__init__(TEXTS["busy"])
        self.wait = wait


class Unclear(Exception):
    """Saxo may have carried it out or not."""


def _say(key, **values):
    return TEXTS[key].format(**values)


# ---------------------------------------------------------------- the connection

def _token():
    token = os.environ.get("FOLIOWARDEN_SAXO_TOKEN")
    if token is None:
        try:
            with open(paths.saxo_token_path(database.DB_PATH), "rb") as f:
                if not system.only_mine(f):
                    raise NotSent(_say("open_token"))
                token = f.read(20_000).decode("ascii", "replace")
        except OSError:
            raise NotSent(_say("no_token")) from None
    return token


def _open():
    """A connection to Saxo's host, proved by its certificate. No proxy and no redirect gets to see the token."""
    return http.client.HTTPSConnection(urlsplit(BASE).hostname, timeout=CONNECT_WAIT)


def _sleep(seconds):
    time.sleep(seconds)


def _clock():
    return time.monotonic()


def _no_constant(name):
    raise ValueError(name)


class Client:
    _last_order = None            # for all clients: the limit counts for the login

    def __init__(self, token=None, base=BASE):
        if base != "https://gateway.saxobank.com/sim/openapi":
            raise ValueError(_say("address"))
        self._given = token

    def _secret(self):
        token = (self._given if self._given is not None else _token()).strip()
        if not re.fullmatch(r"[\x21-\x7e]+", token):      # checked here: http.client would print it in its own complaint
            raise NotSent(_say("bad_token"))
        return token

    def call(self, method, path, query=None, body=None, request_id=None):
        """(status, answer as dict) for 2xx and 400. Everything else raises NotSent or Unclear; nothing is repeated here."""
        if not re.fullmatch(r"/[a-z]+/v\d/[^?#\s]+", path) or ".." in path:
            raise ValueError(_say("address"))
        token = self._secret()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if request_id:
            headers["x-request-id"] = request_id
        target = urlsplit(BASE).path + path + (f"?{urlencode(query)}" if query else "")
        connection = _open()
        try:
            try:
                connection.connect()
            except OSError:
                raise NotSent(_say("offline")) from None
            try:
                connection.sock.settimeout(ANSWER_WAIT)
                connection.request(method, target, None if body is None else json.dumps(body).encode(), headers)
                answer = connection.getresponse()
                raw = answer.read(MAX_ANSWER)
            except (OSError, http.client.HTTPException):
                raise Unclear(_say("broken")) from None
        finally:
            connection.close()
        status = answer.status
        if status == 429:
            raise Busy(_reset(answer.headers))
        if status == 401:
            raise NotSent(_say("expired"))
        if status in (403, 404):        # refused before it reached the order system
            raise NotSent(_say("refused", text=f"HTTP {status}"))
        if status == 409:
            raise Unclear(_say("twice"))
        if status != 400 and not 200 <= status < 300:
            raise Unclear(_say("odd", status=status))
        try:
            data = json.loads(raw.decode("utf-8-sig"), parse_constant=_no_constant) if raw.strip() else {}
        except ValueError:
            raise Unclear(_say("odd", status=status)) from None
        if not isinstance(data, dict) or (status == 400 and not data):
            raise Unclear(_say("odd", status=status))
        return status, _clean(data, token)

    def get(self, path, **query):
        for attempt in range(4):
            try:
                status, data = self.call("GET", path, {k: v for k, v in query.items() if v is not None})
                break
            except Busy as e:
                if attempt == 3:
                    raise
                _sleep(e.wait)
        if status == 400:
            raise NotSent(_say("refused", text=_reason(data)))
        return data

    def rows(self, path, **query):
        """All entries of a list. The link to the next page is not followed, only its query is used: it cannot lead elsewhere."""
        out = []
        for _ in range(200):
            data = self.get(path, **query)
            page = data.get("Data", [])
            if not isinstance(page, list) or not all(isinstance(r, dict) for r in page):
                raise Unclear(_say("missing", what="Data"))
            out += page
            if not data.get("__next"):
                return out
            following = {**query, **dict(parse_qsl(urlsplit(str(data["__next"])).query))}
            if following == query:
                break
            query = following
        raise Unclear(_say("missing", what="__next"))

    def order(self, method, path, query=None, body=None):
        """A request to the order system. Only a 429 is repeated: with it Saxo says that it did not take the request."""
        for attempt in range(3):
            if Client._last_order is not None and (rest := Client._last_order + ORDER_GAP - _clock()) > 0:
                _sleep(rest)
            Client._last_order = _clock()
            try:
                return self.call(method, path, query, body, request_id=uuid.uuid4().hex)
            except Busy as e:
                if attempt == 2:
                    raise
                _sleep(e.wait)


def _reset(headers):
    """Seconds until Saxo takes the next request: the longest wait of the limits that are used up."""
    waits = [1.0]
    for name, value in headers.items():
        found = re.fullmatch(r"x-ratelimit-(\w+)-remaining", name, re.I)
        if found and value.strip() == "0":
            rest = headers.get(f"X-RateLimit-{found[1]}-Reset", "")
            waits.append(float(rest) if re.fullmatch(r"\d{1,6}", rest.strip()) else 1.0)
    return min(max(waits), 60.0)


def _clean(data, token):
    """An answer that repeats the token must not carry it into a log."""
    if isinstance(data, dict):
        return {k: _clean(v, token) for k, v in data.items()}
    if isinstance(data, list):
        return [_clean(v, token) for v in data]
    return data.replace(token, "***") if isinstance(data, str) else data


def _error(data):
    """(code, text) of an answer or of one order in it; (None, "") without an error."""
    info = data.get("ErrorInfo") if isinstance(data.get("ErrorInfo"), dict) else data
    return info.get("ErrorCode"), str(info.get("Message") or "")


def _reason(data):
    found = [_error(data)] + [_error(o) for o in data.get("Orders") or [] if isinstance(o, dict)]
    code, text = next(((c, t) for c, t in found if c and c != "OrderNotPlaced"), found[0])
    details = json.dumps(data["ModelState"], ensure_ascii=False) if isinstance(data.get("ModelState"), dict) else ""
    return " ".join(f"{text} {details} ({code or '?'})".split())[:300]


# ---------------------------------------------------------------- reading values

def _number(data, name, default=None):
    value = data.get(name) if isinstance(data, dict) else None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    if default is None:
        raise Unclear(_say("missing", what=name))
    return default


def _text(data, name):
    value = data.get(name) if isinstance(data, dict) else None
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise Unclear(_say("missing", what=name))
    return str(value)


def _part(data, name):
    value = data.get(name) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def _total(costs):
    """All parts of a list of costs, None if there is none."""
    parts = [float(v) for v in costs.values() if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
    return round(sum(abs(p) for p in parts), 2) if parts else None


def _same(a, b):
    return abs(a - b) < 1e-6


def ledger_symbol(name):
    """SAP:xetr -> SAP.DE, KO:xnys -> KO, NOVOb:xcse -> NOVO-B.CO. What the table does not know keeps Saxo's name."""
    base, _, exchange = str(name).partition(":")
    if exchange.lower() not in EXCHANGES or not base:
        return str(name)
    return re.sub(r"(?<=[A-Z0-9])([a-z])$", lambda m: "-" + m[1].upper(), base) + EXCHANGES[exchange.lower()]


@dataclass
class Share:
    symbol: str
    uic: int
    ccy: str
    details: dict

    def rounded(self, price, mode=ROUND_HALF_UP, kind="TickSizeStopOrder"):
        """The price on the grid of the exchange."""
        price, scheme = Decimal(str(price)), _part(self.details, "TickSizeScheme")
        steps = sorted((_number(e, "HighPrice"), _number(e, "TickSize")) for e in scheme.get("Elements") or [])
        tick = next((t for high, t in steps if price <= Decimal(str(high))), None) or _number(scheme, "DefaultTickSize", 0.0)
        tick = tick or _number(self.details, kind, 0.0) or _number(self.details, "TickSize", 0.0)
        if not tick:
            form = _part(self.details, "Format")
            tick = 10.0 ** -max(0, _number(form, "OrderDecimals", 0.0) or _number(form, "Decimals"))
        step = Decimal(str(tick))
        return float((price / step).quantize(Decimal(1), mode) * step)

    def order_type(self, *wanted, duration):
        """The first of the order types that the exchange takes, with this duration."""
        allowed = self.details.get("SupportedOrderTypes") or []
        times = {s.get("OrderType"): s.get("DurationTypes") for s in self.details.get("SupportedOrderTypeSettings") or [] if isinstance(s, dict)}
        for kind in wanted:
            if kind in allowed and (not times.get(kind) or duration in times[kind]):
                return kind
        raise NotSent(_say("order_type", symbol=self.symbol, what=f"{wanted[0]}, {duration}"))


@dataclass
class State:
    """What Saxo's order log says about one order."""
    done: bool = False
    filled: float = 0.0
    price: float | None = None            # average, in the currency of the share
    positions: set = field(default_factory=set)


def _log_order(row):
    log_id = str(row.get("LogId") or "")
    return (int(log_id) if log_id.isdecimal() else 0, str(row.get("ActivityTime") or ""))


def _read_state(rows):
    state, parts = State(), []
    for row in sorted(rows, key=_log_order):
        status, sub = row.get("Status"), row.get("SubStatus")
        if status in ("Fill", "FinalFill") and sub not in ("Rejected", "Requested"):
            parts.append((_number(row, "FillAmount", 0.0), _number(row, "ExecutionPrice", 0.0)))
            filled = _number(row, "FilledAmount", 0.0) or sum(n for n, _ in parts) or (_number(row, "Amount") if status == "FinalFill" else 0.0)
            if filled >= state.filled:
                state.filled = filled
                value = sum(n * p for n, p in parts) / filled if _same(sum(n for n, p in parts if p), filled) else 0.0
                state.price = _number(row, "AveragePrice", 0.0) or value or None
            if row.get("PositionId"):
                state.positions.add(str(row["PositionId"]))
        if (status == "FinalFill" and sub != "Rejected") or (status in ("Cancelled", "Expired") and sub == "Confirmed") or (status == "Placed" and sub == "Rejected"):
            state.done = True
    return state


def _app_rate(ccy):
    """Euro for one unit, as the plan was calculated."""
    if ccy == "EUR":
        return 1.0
    import market_data
    rate = market_data.get_eur_exchange_rate(ccy)
    if not rate or not math.isfinite(rate) or rate <= 0:
        raise NotSent(_say("rate", ccy=ccy))
    return rate


def _checked_rate(rate, expected):
    return rate if rate and abs(rate / expected - 1) <= RATE_TOLERANCE else None


# ---------------------------------------------------------------- the adapter

class Saxo:
    def __init__(self, token=None):
        self.client = Client(token)
        self._keys = None

    # --- account and share

    def _account(self):
        """{ClientKey, AccountKey} of the one account in euro."""
        if self._keys is None:
            wanted = os.environ.get("FOLIOWARDEN_SAXO_ACCOUNT")
            found = [a for a in self.client.rows("/port/v1/accounts/me")
                     if a.get("Active", True) and a.get("Currency") == "EUR" and "Stock" in (a.get("LegalAssetTypes") or ["Stock"])
                     and wanted in (None, "", a.get("AccountId"))]
            if len(found) != 1:
                raise NotSent(_say("accounts" if found else "no_account"))
            self._keys = {"ClientKey": _text(found[0], "ClientKey"), "AccountKey": _text(found[0], "AccountKey")}
        return self._keys

    def share(self, symbol, ccy=None):
        account = self._account()
        words = re.split(r"[.\-]", symbol)[0]
        found = {r.get("Identifier") for r in self.client.rows("/ref/v1/instruments", Keywords=words, AssetTypes="Stock", AccountKey=account["AccountKey"])
                 if r.get("AssetType") == "Stock" and isinstance(r.get("Identifier"), int) and ledger_symbol(r.get("Symbol")) == symbol}
        if len(found) != 1:
            raise NotSent(_say("no_share", symbol=symbol, n=len(found)))
        uic = found.pop()
        details = self.client.get(f"/ref/v1/instruments/details/{uic}/Stock", FieldGroups="OrderSetting,SupportedOrderTypeSettings", **account)
        share = Share(symbol, uic, _text(details, "CurrencyCode"), details)
        if ccy and share.ccy != ccy:
            raise NotSent(_say("currency", symbol=symbol, theirs=share.ccy, ours=ccy))
        return share

    def _net_positions(self):
        return self.client.rows("/port/v1/netpositions", FieldGroups="NetPositionBase,DisplayAndFormat", **self._account())

    def held(self, share):
        bases = [_part(r, "NetPositionBase") for r in self._net_positions()]
        return sum(_number(b, "Amount") for b in bases if b.get("Uic") == share.uic and b.get("AssetType") == "Stock")

    def open_orders(self, share):
        """Every open order for the share, also a stop that waits for its purchase."""
        return [o for o in self.client.rows("/port/v1/orders", Status="All", **self._account()) if o.get("Uic") == share.uic and o.get("AssetType") == "Stock"]

    # --- one order

    def _log(self, **query):
        return self.client.rows("/cs/v1/audit/orderactivities", EntryType="All", **{"$top": 500}, **query, **self._account())

    def _settled(self, order_id, seconds):
        """Waits until the order can no longer change. None if Saxo could not be asked."""
        end, state = _clock() + seconds, None
        while True:
            try:
                state = _read_state(self._log(OrderId=order_id))
            except (NotSent, Unclear):
                pass
            if (state and state.done) or _clock() >= end:
                return state
            _sleep(POLL)

    def _find(self, reference, since):
        """The number of the order with this reference, None if Saxo does not show it."""
        end = _clock() + FIND_WAIT
        while True:
            try:
                rows = self._log(FromDateTime=since) + self.client.rows("/port/v1/orders", Status="All", **self._account())
                found = next((r for r in rows if r.get("ExternalReference") == reference and r.get("OrderId")), None)
                if found:
                    return str(found["OrderId"])
            except (NotSent, Unclear):
                pass
            if _clock() >= end:
                return None
            _sleep(POLL)

    def _place(self, body):
        """(number of the order, whether its stop was accepted). NotSent: certainly nothing was placed."""
        since = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")
        try:
            status, data = self.client.order("POST", "/trade/v2/orders", body=body)
            order_id, code = data.get("OrderId"), _error(data)[0]
            related = [o for o in data.get("Orders") or [] if isinstance(o, dict)]
            if order_id:
                return str(order_id), status == 200 and not code and bool(related) and all(o.get("OrderId") and not _error(o)[0] for o in related)
            if code and code not in PENDING and not any(o.get("OrderId") for o in related):
                raise NotSent(_say("refused", text=_reason(data)))
            raise Unclear(_say("odd", status=status))
        except Unclear as e:
            order_id = self._find(body["ExternalReference"], since)
            if not order_id:
                raise Unclear(_say("lost", why=e)) from None
            return order_id, False

    def _cancel(self, order_id):
        """Cancels and returns the final state: what the log says counts, not the answer to the cancellation."""
        state = None
        for _ in range(2):        # cancelling twice does no harm
            try:
                self.client.order("DELETE", f"/trade/v2/orders/{quote(order_id, safe='')}", {"AccountKey": self._account()["AccountKey"]})
            except (NotSent, Unclear):
                pass
            state = self._settled(order_id, CANCEL_WAIT)
            if state and state.done:
                return state
        raise Unclear(_say("stuck", id=order_id))

    def _body(self, share, side, shares, kind, price, duration, reference):
        body = {"AccountKey": self._account()["AccountKey"], "Uic": share.uic, "AssetType": "Stock", "BuySell": side, "Amount": shares,
                "OrderType": kind, "OrderDuration": {"DurationType": duration}, "ManualOrder": False, "ExternalReference": reference}
        return body if price is None else {**body, "OrderPrice": price}

    # --- the contract of broker_adapters

    def place_order(self, order):
        if not order.shares or not math.isfinite(order.shares) or order.shares <= 0 or order.shares != int(order.shares):
            raise OrderRejected(_say("not_sent", why=_say("amount")))
        return self._buy(order) if order.side == "BUY" else self._sell(order)

    def _buy(self, order):
        reference = f"fw-{order.client_id}"
        try:
            share, body, rate, fee = self._plan(order, reference)
        except (NotSent, Unclear) as e:
            raise OrderRejected(_say("not_sent", why=e)) from None
        stop = body["Orders"][0]
        try:
            order_id, protected = self._place(body)
        except NotSent as e:
            raise OrderRejected(_say("buy_refused", why=e)) from None
        state = self._settled(order_id, FILL_WAIT) if protected else None
        if not (state and state.done):
            state = self._cancel(order_id)
        if not state.filled:
            for left in self.open_orders(share):       # without shares a stop would sell what is not there
                self._cancel(_text(left, "OrderId"))
            raise OrderRejected(_say("buy_unfilled" if protected else "buy_no_stop"))
        self._protect(share, state.filled, stop)
        price, fees = self._booked(order_id, state, share, rate, fee)
        return Fill(price=price, shares=state.filled, fees=fees, broker_ref=order_id)

    def _plan(self, order, reference):
        """Everything that can speak against the purchase is asked before anything is sent."""
        if not order.stop or not order.ref_price or not 0 < order.stop < order.ref_price < math.inf:
            raise NotSent(_say("no_stop"))
        share = self.share(order.symbol, order.ccy)
        if share.details.get("IsTradable") is False:
            raise NotSent(_say("not_tradable", symbol=order.symbol))
        if not _same(self.held(share), 0) or self.open_orders(share):
            raise NotSent(_say("held", symbol=order.symbol))
        expected = _app_rate(share.ccy)
        planned = Decimal(str(order.ref_price)) / Decimal(str(expected))
        limit = share.rounded(planned * (1 + SLIPPAGE), ROUND_DOWN, "TickSizeLimitOrder")
        level = share.rounded(Decimal(str(order.stop)) / Decimal(str(expected)))
        if not 0 < level < limit:
            raise NotSent(_say("no_stop"))
        amount = int(order.shares)
        body = self._body(share, "Buy", amount, share.order_type("Limit", duration="DayOrder"), limit, "DayOrder", reference)
        body["Orders"] = [self._body(share, "Sell", amount, share.order_type(*STOP_TYPES, duration="GoodTillCancel"), level, "GoodTillCancel", f"{reference}-stop")]
        question = {k: v for k, v in body.items() if k != "ManualOrder"}        # the check does not know this field
        status, check = self.client.order("POST", "/trade/v2/orders/precheck", body={**question, "FieldGroups": ["Costs"]})
        if any(_part(c, "PreTradeDisclaimers").get("DisclaimerTokens") for c in [check, *(check.get("Orders") or [])]):
            raise NotSent(_say("disclaimer"))
        if status == 400 or check.get("PreCheckResult") != "Ok" or any(_error(c)[0] for c in [check, *(check.get("Orders") or [])]):
            raise NotSent(_say("refused", text=_reason(check)))
        rate = 1.0 if share.ccy == "EUR" else _checked_rate(_number(check, "InstrumentToAccountConversionRate"), expected)
        if not rate:
            raise NotSent(_say("rate", ccy=share.ccy))
        fee = _total(_part(check, "CostInAccountCurrency"))
        if fee is None:
            fee = _total(_part(check, "Cost"))
            if fee is None:
                raise NotSent(_say("missing", what="Cost"))
            fee = round(fee * rate, 2)
        return share, body, rate, fee

    def _protect(self, share, shares, stop):
        """Returns only when exactly one stop guards exactly these shares, or when it has already sold them."""
        why, own = "", None
        again = {**stop, "Amount": int(shares), "ExternalReference": stop["ExternalReference"] + "2"}     # not to be mistaken for the first one
        for _ in range(4):
            end, orders = _clock() + STOP_WAIT, None
            while True:
                try:
                    orders = self.open_orders(share)
                    if len(orders) == 1 and self._guards(orders[0], shares):
                        return
                    if not orders and self._stop_sold(stop["ExternalReference"]):
                        return
                except (NotSent, Unclear) as e:
                    orders, why = None, str(e)
                if _clock() >= end:
                    break
                _sleep(POLL)
            if orders is None:
                raise Unclear(_say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=why))
            try:
                if not orders and not own:
                    own, _ = self._place(again)
                elif len(orders) == 2 and own in [str(o.get("OrderId")) for o in orders]:     # the first one was only late
                    self._cancel(own)
                elif len(orders) == 1 and orders[0].get("OpenOrderType") in STOP_TYPES and not _same(_number(orders[0], "Amount"), shares):
                    self._change(orders[0], shares, _number(orders[0], "Price"))
                else:
                    break
            except NotSent as e:
                why = str(e)
                break
        if orders or own:
            raise Unclear(_say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=why or "-"))
        self._sell_back(share, shares, why, stop["ExternalReference"])

    def _guards(self, order, shares):
        return (order.get("BuySell") == "Sell" and order.get("OpenOrderType") in ANY_STOP and _same(_number(order, "Amount"), shares)
                and str(order.get("Status", "Working")).startswith("Working"))

    def _stop_sold(self, reference):
        since = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
        return any(r.get("ExternalReference") in (reference, reference + "2") and r.get("Status") in ("Fill", "FinalFill") for r in self._log(FromDateTime=since))

    def _sell_back(self, share, shares, why, reference):
        """Shares without a stop are not kept. Always raises: money moved that the ledger does not know."""
        try:
            order_id, _ = self._place(self._body(share, "Sell", int(shares), share.order_type("Market", duration="DayOrder"), None, "DayOrder",
                                                 reference.removesuffix("-stop") + "-back"))
            state = self._settled(order_id, FILL_WAIT)
            state = state if state and state.done else self._cancel(order_id)
        except NotSent as e:
            raise Unclear(_say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=e)) from None
        if not _same(state.filled, shares):
            raise Unclear(_say("unprotected", n=f"{shares - state.filled:g}", symbol=share.symbol, why=why))
        raise Unclear(_say("sold_back", n=f"{shares:g}", why=why))

    def _sell(self, order):
        reference = f"fw-{order.client_id}"
        try:
            share = self.share(order.symbol)
            kind = share.order_type("Market", duration="DayOrder")
            orders, held = self.open_orders(share), self.held(share)
            if _same(held, 0) and not orders:
                raise OrderRejected(_say("stop_fired", symbol=order.symbol))
            if not _same(held, order.shares):
                raise OrderRejected(_say("mismatch", symbol=order.symbol, theirs=held, ours=order.shares))
            if len(orders) > 1 or any(o.get("BuySell") != "Sell" or o.get("OpenOrderType") not in ANY_STOP for o in orders):
                raise OrderRejected(_say("other_orders", symbol=order.symbol))
            if orders and orders[0].get("IsMarketOpen") is False:
                raise OrderRejected(_say("closed", symbol=order.symbol))
            stop = None
            if orders:
                stop = self._body(share, "Sell", int(order.shares), _text(orders[0], "OpenOrderType"), _number(orders[0], "Price"), "GoodTillCancel", f"{reference}-stop")
                if stop["OrderType"] not in STOP_TYPES:      # one of the user's own: it could not be put back as it was
                    raise OrderRejected(_say("other_orders", symbol=order.symbol))
                stop_id = _text(orders[0], "OrderId")
            rate, fee = self._before_sale(share)
        except (NotSent, Unclear) as e:
            raise OrderRejected(_say("not_sent", why=e)) from None

        by_stop = self._cancel(stop_id) if stop else State()
        rest = order.shares - by_stop.filled
        if rest < 0.5:
            raise OrderRejected(_say("stop_fired", symbol=order.symbol))
        try:
            order_id, _ = self._place(self._body(share, "Sell", int(rest), kind, None, "DayOrder", reference))
        except NotSent as e:
            self._put_back(share, stop, rest, e)
            if by_stop.filled:
                raise Unclear(_say("sold_part", n=by_stop.filled, all=order.shares, symbol=order.symbol)) from None
            raise OrderRejected(_say("sell_failed", why=e)) from None
        state = self._settled(order_id, FILL_WAIT)
        if not (state and state.done):
            state = self._cancel(order_id)
        if not _same(state.filled, rest):
            self._put_back(share, stop, rest - state.filled, "")
            if state.filled or by_stop.filled:
                raise Unclear(_say("sold_part", n=by_stop.filled + state.filled, all=order.shares, symbol=order.symbol))
            raise OrderRejected(_say("sell_failed", why=""))
        price, fees = self._booked(order_id, state, share, rate, fee)
        if by_stop.filled:          # the stop sold a part before it was cancelled: one sale in the books
            part, extra = self._booked(stop_id, by_stop, share, rate, 0.0)
            price, fees = (price * state.filled + part * by_stop.filled) / order.shares, round(fees + extra, 2)
        return Fill(price=price, shares=float(order.shares), fees=fees, broker_ref=order_id)

    def _put_back(self, share, stop, shares, why):
        """After a sale that did not happen: the shares get their stop again, at the same level."""
        if not stop:
            raise Unclear(_say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=why or "-"))
        try:
            order_id, _ = self._place({**stop, "Amount": int(shares)})
            end = _clock() + STOP_WAIT
            while not any(_text(o, "OrderId") == order_id and self._guards(o, shares) for o in self.open_orders(share)):
                if _clock() >= end:
                    raise Unclear(_say("stuck", id=order_id))
                _sleep(POLL)
        except (NotSent, Unclear) as e:
            raise Unclear(_say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=f"{why} {e}".strip())) from None

    def _change(self, order, shares, price):
        """Saxo wants every field of the order again, not only the new one."""
        account = self._account()
        status, data = self.client.order("PATCH", "/trade/v2/orders", body={
            "AccountKey": account["AccountKey"], "OrderId": _text(order, "OrderId"), "Uic": order["Uic"], "AssetType": "Stock", "BuySell": "Sell",
            "Amount": int(shares), "OrderType": _text(order, "OpenOrderType"), "OrderPrice": price, "OrderDuration": {"DurationType": "GoodTillCancel"}})
        code = _error(data)[0]
        if code in PENDING or (status == 400 and not code):
            raise Unclear(_say("odd", status=status))
        if code:
            raise NotSent(_say("refused", text=_reason(data)))

    def set_stop(self, order):
        try:
            if not order.stop or not 0 < order.stop < math.inf:
                raise NotSent(_say("no_stop"))
            share = self.share(order.symbol)
            level = share.rounded(Decimal(str(order.stop)) / Decimal(str(_app_rate(share.ccy))))
            orders = self.open_orders(share)
            held = self.held(share)
        except (NotSent, Unclear) as e:
            raise OrderRejected(_say("not_sent", why=e)) from None
        if not orders:
            if _same(held, 0):
                raise OrderRejected(_say("stop_fired", symbol=order.symbol))
            raise Unclear(_say("unprotected", n=f"{held:g}", symbol=order.symbol, why="-"))
        if len(orders) > 1 or orders[0].get("BuySell") != "Sell" or orders[0].get("OpenOrderType") not in STOP_TYPES:
            raise OrderRejected(_say("other_orders", symbol=order.symbol))
        stop = orders[0]
        now = _number(stop, "Price")
        if _same(level, now):
            return
        if level < now:
            raise OrderRejected(_say("stop_lower", price=f"{now:g} {share.ccy}"))
        try:
            self._change(stop, _number(stop, "Amount"), level)
        except NotSent as e:
            raise OrderRejected(_say("stop_refused", why=e)) from None
        except Unclear:
            pass                    # the level at Saxo says whether it worked
        end, stop_id = _clock() + CANCEL_WAIT, _text(stop, "OrderId")
        while True:
            current = None
            try:
                current = next((o for o in self.open_orders(share) if str(o.get("OrderId")) == stop_id), None)
                if current and _same(_number(current, "Price"), level):
                    return
                if not current and (state := self._settled(stop_id, 0)) and state.done and state.filled:
                    raise OrderRejected(_say("stop_fired", symbol=order.symbol))
            except (NotSent, Unclear):
                pass
            if _clock() >= end:
                raise Unclear(_say("stuck", id=stop_id))
            _sleep(POLL)

    def poll_fills(self, since):
        """Stops that sold all their shares. One that sold a part is still at work: until then the comparison of the accounts reports it."""
        start = datetime.fromisoformat(since).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = {}
        for row in self._log(FromDateTime=start, Status="FinalFill", FieldGroups="DisplayAndFormat"):
            ours = re.fullmatch(r"fw-\w+-stop2?", str(row.get("ExternalReference") or ""))
            if (row.get("Status") == "FinalFill" and row.get("BuySell") == "Sell" and row.get("AssetType") == "Stock"
                    and (ours or row.get("OrderType") in ANY_STOP)):
                found[_text(row, "OrderId")] = row
        costs, out = self._costs() if found else None, []
        for order_id, row in found.items():
            form = _part(row, "DisplayAndFormat")
            share = Share(ledger_symbol(_text(form, "Symbol")), 0, _text(form, "Currency"), {})
            price, fees = self._booked(order_id, _read_state([row]), share, _app_rate(share.ccy), None, costs)
            out.append(Fill(price=price, shares=_read_state([row]).filled, fees=fees, broker_ref=order_id, symbol=share.symbol, ts=_text(row, "ActivityTime")))
        return out

    def account(self):
        balance = self.client.get("/port/v1/balances", **self._account())
        if balance.get("Currency") != "EUR":
            raise NotSent(_say("base"))
        positions = {}
        for row in self._net_positions():
            amount = _number(_part(row, "NetPositionBase"), "Amount")
            if not _same(amount, 0):
                symbol = ledger_symbol(_text(_part(row, "DisplayAndFormat"), "Symbol"))
                positions[symbol] = positions.get(symbol, 0.0) + amount
        return {"cash": _number(balance, "CashAvailableForTrading"), "positions": positions}

    # --- price and costs in euro

    def _before_sale(self, share):
        """(rate, estimated costs of selling) from the position, while it is still there."""
        rows = [r for r in self.client.rows("/port/v1/positions", FieldGroups="PositionBase,PositionView,Costs", **self._account())
                if _part(r, "PositionBase").get("Uic") == share.uic and _part(r, "PositionBase").get("AssetType") == "Stock"]
        fees = [_total(_part(_part(r, "Costs"), "CloseCostInBaseCurrency")) for r in rows]
        expected = _app_rate(share.ccy)
        rate = next((n for r in rows if (n := _number(_part(r, "PositionView"), "ConversionRateCurrent", 0.0))), None)
        return _checked_rate(rate, expected) or expected, round(sum(fees), 2) if fees and None not in fees else None

    def _costs(self):
        """{order: (costs, rate)} of today's positions and {closing position: costs} where Saxo nets them at once."""
        opened, closed = {}, {}
        for row in self.client.rows("/port/v1/positions", FieldGroups="PositionBase,PositionView,Costs", **self._account()):
            order_id, fee = _part(row, "PositionBase").get("SourceOrderId"), _total(_part(_part(row, "Costs"), "OpenCostInBaseCurrency"))
            if order_id and fee is not None:
                before = opened.get(str(order_id), (0.0, None))[0]
                opened[str(order_id)] = (round(before + fee, 2), _number(_part(row, "PositionView"), "ConversionRateOpen", 0.0) or None)
        try:
            for row in self.client.rows("/port/v1/closedpositions", **self._account()):
                one = _part(row, "ClosedPosition")
                if one.get("ClosingPositionId") and (fee := abs(_number(one, "CostClosingInBaseCurrency", -1e-9))) > 1e-9:
                    key = str(one["ClosingPositionId"])
                    closed[key] = round(closed.get(key, 0.0) + fee, 2)
        except NotSent:             # refused for accounts that net at the end of the day: the list above has it all
            pass
        return opened, closed

    def _booked(self, order_id, state, share, rate, estimate, costs=None):
        """(price, costs) in euro. Saxo's own figures if they are there in time, otherwise those asked for before the order."""
        if state.price is None:
            raise Unclear(_say("missing", what="AveragePrice"))
        fee, end = None, _clock() + COST_WAIT
        while True:
            try:
                opened, closed = costs or self._costs()
                fee, actual = opened.get(order_id, (None, None))
                if fee is None and state.positions & closed.keys():
                    fee = round(sum(closed[p] for p in state.positions & closed.keys()), 2)
                if share.ccy != "EUR":
                    rate = _checked_rate(actual, rate) or rate
            except (NotSent, Unclear):        # the order itself is certain
                pass
            if fee is not None or costs or _clock() >= end:
                break
            _sleep(POLL)
        if fee is None:
            fee = estimate
        if fee is None:
            logger.warning(f"Saxo names no costs for order {order_id}, booked without")
            fee = 0.0
        return state.price * rate, fee


ADAPTER = Saxo
