"""Interactive Brokers, Web API through the Client Portal Gateway on this computer, PAPER account only: play money.

TESTED is "fake": written from IBKR's public documentation (interactivebrokers.com/docs/web-api, read on 2027-01-01) and tried against
an imitated server only (tests/test_ibkr.py). Before it may send orders, the user runs tools/ibkr_check.py with an own paper account.

Access: IBKR's gateway runs on this computer and the user signs in to it in the browser, every day. The app knows no password. It
speaks to 127.0.0.1 only and only to the certificate in the file `ibkr_gateway.pem` in the data folder (the gateway signs its own).
FOLIOWARDEN_IBKR_PORT names another port than 5000.

A paper account is recognised by what IBKR documents: `isPaper` is true in /iserver/accounts and `LOGIN_TYPE` is 2 ("1 for Live, 2
for Paper") in /sso/validate. Without both nothing is read and nothing is ordered.

How an order runs is in common.py, the same for every bank. What is special here:
  * The purchase and its stop are one request (a bracket: `cOID` of the purchase is `parentId` of the stop).
  * IBKR may answer an order with a question. Only questions known to be harmless for exactly this order get a yes; with any other the
    order is given up. Questions are never switched off for the session, which is also that of the user.
  * IBKR would sell more than there is and open a short position. So orders are also asked for one by one, and after a sale the
    adapter looks once more for a stop that was left.
  * Lists of orders and trades may be asked for once in five seconds; who asks more often is locked out for ten minutes.
  * A stop ends with the quarter after the one it was placed in. keep_stops() renews it before, while the exchange is closed.
"""
import contextlib
import http.client
import logging
import os
import re
import ssl
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

import database
import paths
from broker import Fill
from broker_adapters import common
from broker_adapters.common import Bank, Busy, NotSent, Resting, State, Unclear, part, same, text

logger = logging.getLogger(__name__)

TESTED = "fake"
HOST, ROOT = "127.0.0.1", "/v1/api"           # the gateway on this computer. There is no way to name another one
CONNECT_WAIT, ANSWER_WAIT = 10, 30            # seconds; IBKR itself gives up after 10
GAP = 0.12                                    # IBKR: ten requests a second
ORDERS, TRADES, ACCOUNTS, LOGIN = "/iserver/account/orders", "/iserver/account/trades", "/portfolio/accounts", "/sso/validate"
SLOW = {ORDERS: 5.2, TRADES: 5.2, ACCOUNTS: 5.2, LOGIN: 61}             # and only one in so many seconds for these
NEW_SESSION_WAIT = 2
COST_WAIT = 16
RENEW, WARN = timedelta(days=30), timedelta(days=7)           # before the end: start to renew, tell the user that it did not work
TRY_AGAIN = 6 * 3600                          # seconds between two attempts to renew the same stop
QUIET = 3600                                  # seconds the exchange must stay closed for a stop to be taken away and placed anew
STOPS = ("stop", "stp")
WORKING, ENDED = ("PreSubmitted", "Submitted"), ("Filled", "Cancelled")
US = ("NYSE", "NASDAQ", "AMEX", "ARCA", "BATS")
# ending of the symbol in the ledger -> exchanges at IBKR. London is missing on purpose: prices there are in pence
EXCHANGES = {"": US, ".DE": ("IBIS", "IBIS2"), ".F": ("FWB", "FWB2"), ".PA": ("SBF",), ".AS": ("AEB",), ".BR": ("ENEXT.BE",), ".SW": ("EBS",),
             ".MI": ("BVME", "BVME.ETF"), ".MC": ("BM",), ".VI": ("VSE",), ".HE": ("HEX",), ".CO": ("CPH",), ".ST": ("SFB",)}
# German like the texts of common.py
_say = common.speaker("IBKR", {
    "port": "FOLIOWARDEN_IBKR_PORT ist keine Portnummer.",  # i18n-ok
    "offline": "Das Gateway von IBKR läuft nicht auf diesem Computer (127.0.0.1, Port {port}).",  # i18n-ok
    "no_certificate": "Das Zertifikat des Gateways fehlt: die Datei ibkr_gateway.pem im Datenordner. Siehe docs/simulation.md.",  # i18n-ok
    "open_certificate": "Die Datei ibkr_gateway.pem ist für andere zugänglich. Erst die Rechte auf 0600 setzen.",  # i18n-ok
    "bad_certificate": "Die Datei ibkr_gateway.pem enthält kein brauchbares Zertifikat.",  # i18n-ok
    "other_certificate": "Auf dem Port des Gateways antwortet etwas mit einem anderen Zertifikat als dem in ibkr_gateway.pem. Nichts gesendet.",  # i18n-ok
    "tls": "Mit dem Gateway kommt keine verschlüsselte Verbindung zustande ({why}).",  # i18n-ok
    "login": "Die Sitzung bei IBKR ist abgelaufen. Im Browser am Gateway neu anmelden, mit dem Namen des Paper-Kontos.",  # i18n-ok
    "competing": "Derselbe Benutzer ist bei IBKR gerade woanders angemeldet (TWS, App oder Webseite). Erst dort abmelden.",  # i18n-ok
    "only_paper": "Das angemeldete Konto bei IBKR ist nicht eindeutig ein Paper-Konto. Dieser Adapter handelt nur dort.",  # i18n-ok
    "one_account": "Bei IBKR ist nicht genau ein Konto angemeldet und ausgewählt.",  # i18n-ok
    "no_share": "{symbol} ist bei IBKR nicht eindeutig zu finden ({n} Treffer).",  # i18n-ok
    "pence": "{symbol} wird bei IBKR nicht in ganzen {ccy} notiert. Das kann dieser Adapter nicht.",  # i18n-ok
    "order_type": "{symbol}: IBKR bietet dafür keine passende Orderart ({what}).",  # i18n-ok
    "closed_now": "Die Börse für {symbol} ist geschlossen.",  # i18n-ok
    "cash": "Auf dem Paper-Konto ist zu wenig {ccy}. Auf Kredit wird nicht gekauft.",  # i18n-ok
    "at_work": "Der Stop verkauft gerade.",  # i18n-ok
    "question": "IBKR fragt nach, und die Antwort ist nicht selbstverständlich: {text}",  # i18n-ok
    "questions": "IBKR fragt immer weiter nach",  # i18n-ok
    "stray": "{symbol} ist verkauft, aber bei IBKR steht vielleicht noch ein Stop dafür. Er würde Aktien verkaufen, die es nicht mehr gibt",  # i18n-ok
    "no_price": "IBKR nennt keinen Kurs für {symbol}.",  # i18n-ok
})


class Refused(NotSent):
    """IBKR has read the request and says no."""


# ---------------------------------------------------------------- the connection

def port():
    value = os.environ.get("FOLIOWARDEN_IBKR_PORT") or "5000"
    if not re.fullmatch(r"\d{1,5}", value) or not 0 < int(value) < 65536:
        raise NotSent(_say("port"))
    return int(value)


class Gateway(http.client.HTTPSConnection):
    """A connection to this computer, proved by one certificate. Only its date does not count: it vouches for itself, whatever the date."""

    def __init__(self, port, pem):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)       # of this connection only; it requires a certificate
        context.check_hostname = False                          # the gateway's names no address. The certificate itself is compared
        context.verify_flags |= 0x80000 | 0x200000              # X509_V_FLAG_PARTIAL_CHAIN, X509_V_FLAG_NO_CHECK_TIME
        try:
            self._expected = ssl.PEM_cert_to_DER_cert(pem.strip())
            context.load_verify_locations(cadata=self._expected)
        except (ValueError, ssl.SSLError):
            raise NotSent(_say("bad_certificate")) from None
        super().__init__(HOST, port, timeout=CONNECT_WAIT, context=context)

    def connect(self):
        try:
            super().connect()
        except ssl.SSLCertVerificationError:
            raise NotSent(_say("other_certificate")) from None
        except ssl.SSLError as e:
            raise NotSent(_say("tls", why=e.reason)) from None
        except OSError:
            raise NotSent(_say("offline", port=self.port)) from None
        if self.sock.getpeercert(binary_form=True) != self._expected:
            raise NotSent(_say("other_certificate"))


def _open():
    return Gateway(port(), common.private_file(paths.ibkr_certificate_path(database.DB_PATH), _say("no_certificate"), _say("open_certificate")))


def _sleep(seconds):
    time.sleep(seconds)


def _clock():
    return time.monotonic()


def _now():
    return datetime.now(timezone.utc)


def _reason(data):
    """What IBKR says about a refusal, without markup."""
    found = data.get("error") or data.get("text") or data.get("detail") or data.get("title") if isinstance(data, dict) else None
    return " ".join(re.sub(r"<[^>]*>", " ", str(found or "")).split())[:300]


class Client:
    _next = {}                    # {path with a limit of its own, or "": earliest time of the next request}, for all clients: the limits count for the login
    _guard = threading.Lock()

    def _wait(self, path):
        with Client._guard:
            now = _clock()
            start = max(now, Client._next.get("", now), Client._next.get(path, now))
            Client._next[""] = start + GAP
            if path in SLOW:
                Client._next[path] = start + SLOW[path]
        if start > now:
            _sleep(start - now)

    def call(self, method, path, query=None, body=None):
        """The answer. Everything but a success raises NotSent or Unclear; nothing is repeated here."""
        if not re.fullmatch(r"/[\w/-]+", path) or "//" in path:
            raise ValueError("address")
        self._wait(path)
        headers = {"Accept": "application/json", "User-Agent": "local-client"}          # IBKR asks for one
        if method == "POST":
            headers["Content-Type"], body = "application/json", body or {}
        status, _, raw = common.exchange(_open(), method, ROOT + path + (f"?{urlencode(query)}" if query else ""), body, headers, ANSWER_WAIT, _say)
        if status == 429:
            raise Busy(_say("busy"), 10.0)
        if status == 401:
            raise NotSent(_say("login"))
        try:
            data = common.decoded(raw)
        except ValueError:
            data = None
        if status == 200 and isinstance(data, (dict, list)):
            return data
        if status in (400, 404):
            raise Refused(_say("refused", text=_reason(data) or f"HTTP {status}"))
        raise Unclear(f"{_say('odd', status=status)} {_reason(data)}".strip())

    def get(self, path, kind=dict, **query):
        data = common.patient(lambda: self.call("GET", path, query), 3, _sleep)
        if isinstance(data, dict) and data.get("error"):
            raise Refused(_say("refused", text=_reason(data)))
        if not isinstance(data, kind) or (kind is list and not all(isinstance(r, dict) for r in data)):
            raise Unclear(_say("missing", what=path.rsplit("/", 1)[1]))
        return data

    def send(self, method, path, body=None):
        """Only a 429 is repeated: with it IBKR says that it did not take the request."""
        return common.patient(lambda: self.call(method, path, body=body), 3, _sleep)


# ---------------------------------------------------------------- reading values

def number(data, name, default=None):
    """Like in common.py, also "1,977.60"."""
    value = data.get(name) if isinstance(data, dict) else None
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", value):
        data = {name: value.replace(",", "")}
    return common.number(data, name, default)


def _conid(row):
    value = text(row, "conid")
    if not value.isdecimal():
        raise Unclear(_say("missing", what="conid"))
    return int(value)


@dataclass
class Share:
    symbol: str                 # as in the ledger: BRK-B, SAP.DE
    conid: int
    ccy: str
    rules: dict

    def rounded(self, price, limit=False):
        """The price on the grid of the exchange, a limit never above what was asked for."""
        price = Decimal(str(price))
        steps = [(number(r, "lowerEdge"), number(r, "increment")) for r in self.rules.get("incrementRules") or []]
        fitting = [(low, step) for low, step in steps if step > 0 and price >= Decimal(str(low))]
        tick = max(fitting)[1] if fitting else number(self.rules, "increment")
        if tick <= 0:
            raise Unclear(_say("missing", what="increment"))
        step = Decimal(str(tick))
        return float((price / step).quantize(Decimal(1), ROUND_DOWN if limit else ROUND_HALF_UP) * step)


def ledger_symbol(ticker, exchange):
    """(SAP, IBIS) -> SAP.DE, (BRK B, NYSE) -> BRK-B. What the table does not know keeps IBKR's names."""
    ending = next((e for e, names in EXCHANGES.items() if exchange in names), None)
    return f"{ticker}@{exchange}" if ending is None else ticker.replace(" ", "-") + ending


def _resting(row):
    """An order of the list. A stop whose level cannot be read must not be moved or put back by guessing."""
    kind = str(row.get("orderType") or row.get("origOrderType") or "").strip().lower()
    stop, level = kind in STOPS, number(row, "price", 0.0) or number(row, "auxPrice", 0.0)
    if stop and not level:
        found = re.search(r"\bsto?p\b\D{0,3}([\d,]*\d(?:\.\d+)?)", str(row.get("orderDesc") or ""), re.I)
        level = number({"stop price": found[1] if found else None}, "stop price")
    return Resting(id=text(row, "orderId"), sell=str(row.get("side")).upper().startswith("S"), stop=stop, any_stop=stop or "stop" in kind or "stp" in kind or "trail" in kind,
                   shares=number(row, "totalSize", 0.0) or number(row, "remainingQuantity") + number(row, "filledQuantity", 0.0), level=level,
                   working=row.get("status") in WORKING, raw=row)


def _placed(value):
    """order_time: YYMMDDHHmmss in UTC."""
    try:
        return datetime.strptime(str(value), "%y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        raise Unclear(_say("missing", what="order_time")) from None


def ends(placed):
    """The day IBKR cancels an order that is good until cancelled: the end of the next quarter, or the last trading day before."""
    quarter = (placed.month - 1) // 3 + 2             # the one after the next, counted from 0
    return date(placed.year + quarter // 4, quarter % 4 * 3 + 1, 1) - timedelta(days=1)


def _hours(data):
    """[(opening, closing)] of the regular trading hours, in seconds."""
    found = []
    for day in part(data, "schedules").values():
        for block in day if isinstance(day, list) else [day]:
            for hours in (block.get("liquid_hours") if isinstance(block, dict) else None) or []:
                found.append((number(hours, "opening"), number(hours, "closing")))
    return sorted(found)


# ---------------------------------------------------------------- questions

ROUTINE = ("o354",                    # no market data at IBKR: the app has its own, and a purchase has a limit
           "o10331", "o10152",        # what a stop is, and its risks
           "o10151", "o10153")        # the risks of a market order, and that IBKR may cap its price
ABOUT_STOP = r"You are about to submit a stop order"


def harmless(question, kind):
    """Whether yes is the right answer. kind: "buy" (with its stop), "sell", "stop" or "change" (of a stop)."""
    ids, words = question.get("messageIds"), question.get("message")
    if not isinstance(ids, list) or not isinstance(words, list) or not ids or len(ids) != len(words):
        return False

    def fine(code, words):
        return (code in ROUTINE
                or (code == "o0" and re.match(ABOUT_STOP, words) is not None)
                or (code == "o163" and kind != "sell" and re.match(r'The following order "SELL ', words) is not None)       # a stop is far from the price on purpose
                or (code == "o403" and kind == "sell")              # "will most likely trigger and fill immediately"
                or (code == "o10336" and kind != "buy")             # hard to sell: a reason not to buy
                or (code == "o10138" and kind == "change"))         # the size changes a lot
    return all(fine(str(n), str(w)) for n, w in zip(ids, words, strict=True))


# ---------------------------------------------------------------- the adapter

class Ibkr(Bank):
    say = staticmethod(_say)
    FILL_WAIT, CANCEL_WAIT, FIND_WAIT, STOP_WAIT = 25, 30, 25, 16         # seconds; the list of orders comes every five
    PART_WAIT = 5
    VERIFIED = 60                       # seconds before it is asked again whether this is a paper account
    # for all objects: the app makes a new one each time
    _login = {}                         # {session: (whether its login is one for a paper account, when that was asked)}
    _listed = set()                     # sessions in which the accounts were listed, which IBKR wants before it shows holdings
    _names = {}                         # {contract: (symbol in the ledger, currency)}
    _ended = {}                         # {order: whether it was carried out completely}
    _tried = {}                         # {order: time of the last attempt to renew it}

    def __init__(self, only=None):
        """only: the one currency of the check by the user, which neither reads the app's data nor converts anything."""
        self.client, self.only = Client(), only
        self._begin()

    def _begin(self):
        """Before every order: the session, the account and the list of orders are asked for anew."""
        self._session, self._verified, self._fresh, self._stops, self._share = None, 0.0, False, {}, None

    def _rate(self, ccy):
        if self.only is None:
            return common.app_rate(ccy)
        if ccy != self.only:
            raise NotSent(_say("rate", ccy=ccy))
        return 1.0

    def _now(self):
        return _clock()

    def _pause(self, seconds):
        _sleep(seconds)

    def _turn(self, wait=True):
        return common.turn(wait) if self.only is None else contextlib.nullcontext(True)

    # --- session and account

    def _account(self):
        """The number of the paper account. Raises NotSent for any other, and when somebody has to sign in."""
        if self._session is None or _clock() - self._verified > self.VERIFIED:
            self._session = None
            self._session = self._checked()
            self._verified = _clock()
        return self._session[0]

    def _status(self):
        status = self.client.send("POST", "/iserver/auth/status")
        return status if isinstance(status, dict) else {}

    def _checked(self):
        """(account, session)"""
        status = self._status()
        if status.get("authenticated") is not True and status.get("connected") is True and status.get("competing") is not True:
            # unused for some minutes: the trading session ended, the login did not. compete=False leaves the user's other programs alone
            self.client.send("POST", "/iserver/auth/ssodh/init", {"publish": True, "compete": False})
            _sleep(NEW_SESSION_WAIT)
            status = self._status()
        if status.get("competing") is True:
            raise NotSent(_say("competing"))
        if status.get("authenticated") is not True or status.get("connected") is not True:
            raise NotSent(_say("login"))
        found = self.client.get("/iserver/accounts")
        if found.get("isPaper") is not True:
            raise NotSent(_say("only_paper"))
        accounts = found.get("accounts")
        if not isinstance(accounts, list) or len(accounts) != 1 or found.get("selectedAccount") != accounts[0] or not re.fullmatch(r"[A-Z]{1,4}\d{3,12}", str(accounts[0])):
            raise NotSent(_say("one_account"))
        session = (accounts[0], str(found.get("sessionId")))
        known, asked = Ibkr._login.get(session, (False, None))
        if not known and (asked is None or _clock() - asked >= SLOW[LOGIN]):
            login = self.client.get(LOGIN)
            if login.get("RESULT") is not True:
                raise NotSent(_say("login"))
            kinds = [login[k] for k in ("LOGIN_TYPE", "loginType") if k in login]
            known = bool(kinds) and all(type(k) is int and k == 2 for k in kinds)
            Ibkr._login[session] = (known, _clock())
        if not known:
            raise NotSent(_say("only_paper"))
        return session

    def _portfolio(self, what, kind):
        account = self._account()
        if self._session not in Ibkr._listed:
            self.client.get(ACCOUNTS, list)
            Ibkr._listed.add(self._session)
        return self.client.get(what.format(account), kind)

    def _holdings(self):
        """{contract: (number, row)}"""
        found = {}
        for row in self._portfolio("/portfolio2/{}/positions", list):
            conid = _conid(row)
            found[conid] = (found.get(conid, (0.0,))[0] + number(row, "position"), row)
        return {c: f for c, f in found.items() if not same(f[0], 0)}

    def held(self, share):
        return self._holdings().get(share.conid, (0.0,))[0]

    def _cash(self):
        """{currency: cash}"""
        ledger = self._portfolio("/portfolio/{}/ledger", dict)
        cash = {ccy: number(row, "cashbalance") for ccy, row in ledger.items() if ccy != "BASE" and isinstance(row, dict)}
        if not cash:
            raise Unclear(_say("missing", what="ledger"))
        return cash

    # --- a share

    def share(self, symbol, ccy=None):
        account = self._account()
        found = re.fullmatch(r"([A-Z0-9]{1,12}(?:-[A-Z]{1,3})?)(\.[A-Z]{1,2})?", symbol or "")
        if not found or (found[2] or "") not in EXCHANGES:
            raise NotSent(_say("no_share", symbol=symbol, n=0))
        name, exchanges = found[1].replace("-", " "), EXCHANGES[found[2] or ""]
        rows = self.client.get("/trsrv/stocks", symbols=name).get(name) or []
        conids = {_conid(c) for r in rows if isinstance(r, dict) and r.get("assetClass") == "STK" for c in r.get("contracts") or [] if c.get("exchange") in exchanges}
        if len(conids) != 1:
            raise NotSent(_say("no_share", symbol=symbol, n=len(conids)))
        conid = conids.pop()
        info = self.client.get(f"/iserver/contract/{conid}/info-and-rules", isBuy="true")
        rules = part(info, "rules")
        if info.get("con_id") != conid or info.get("instrument_type") != "STK" or not rules:
            raise Unclear(_say("missing", what="rules"))
        share = Share(symbol, conid, text(info, "currency"), rules)
        if ccy and share.ccy != ccy:
            raise NotSent(_say("currency", symbol=symbol, theirs=share.ccy, ours=ccy))
        if number(rules, "priceMagnifier", 1.0) != 1:
            raise NotSent(_say("pence", symbol=symbol, ccy=share.ccy))
        if rules.get("error") or (rules.get("canTradeAcctIds") and account not in rules["canTradeAcctIds"]):
            raise NotSent(_say("not_tradable", symbol=symbol))
        missing = {"limit", "market", "stop"} - set(rules.get("orderTypes") or [])
        if missing:
            raise NotSent(_say("order_type", symbol=symbol, what=", ".join(sorted(missing))))
        self._share = share
        return share

    def market(self, share):
        """(whether the exchange is open, seconds until it opens next or None)."""
        now, hours = _now().timestamp(), _hours(self.client.get("/contract/trading-schedule", conid=share.conid))
        if not hours:
            raise Unclear(_say("missing", what="liquid_hours"))
        return any(opening <= now < closing for opening, closing in hours), next((opening - now for opening, _ in hours if opening > now), None)

    def price(self, share):
        """The last price IBKR names, maybe delayed. The first question only starts the supply."""
        self._account()

        def ask():
            row = next((r for r in self.client.get("/iserver/marketdata/snapshot", list, conids=share.conid, fields="31") if r.get("conid") == share.conid), {})
            return number({"31": str(row.get("31") or "").removeprefix("C")}, "31", 0.0)
        found = self._until(ask, 15)
        if not found or found < 0:
            raise NotSent(_say("no_price", symbol=share.symbol))
        return found

    # --- the list of orders

    def _rows(self, fresh=False):
        """All orders of this session and every open one. An empty answer counts only if IBKR calls it complete."""
        account = self._account()
        if fresh or not self._fresh:
            self.client.get(ORDERS, force="true")           # empties the memory of the gateway, the answer is always empty
            self._fresh = True
        for _ in range(4):
            data = self.client.get(ORDERS)
            rows = data.get("orders")
            if data.get("snapshot") is True and isinstance(rows, list) and all(isinstance(r, dict) for r in rows):
                return [r for r in rows if account in (named := {r.get("acct"), r.get("account")} - {None}) or not named]
        raise Unclear(_say("missing", what="orders"))

    def open_orders(self, share):
        rows = [_resting(r) for r in self._rows() if r.get("status") not in ENDED and r.get("secType", "STK") == "STK" and _conid(r) == share.conid]
        for order_id, (conid, shares, level) in self._stops.items():        # the list may come later than the order itself
            if conid == share.conid and order_id not in [o.id for o in rows]:
                row = self._order(order_id)
                if row.get("order_status") not in ENDED:
                    rows.append(Resting(order_id, True, True, True, number(row, "total_size", shares), level, row.get("order_status") in WORKING, row))
        return rows

    def _find(self, reference, seconds):
        """The number of the order with this reference, None if IBKR does not show it."""
        return self._until(lambda: next((text(r, "orderId") for r in self._rows(fresh=True) if r.get("order_ref") == reference), None), seconds)

    # --- one order

    def _order(self, order_id):
        row = self.client.get(f"/iserver/account/order/status/{order_id}")
        if text(row, "order_id") != order_id:
            raise Unclear(_say("missing", what="order_id"))
        return row

    def _state(self, order_id):
        row = self._order(order_id)
        status, filled = text(row, "order_status"), number(row, "cum_fill", 0.0)
        if status == "Filled" and not filled:
            filled = number(row, "total_size")
        return State(done=status in ENDED, filled=filled, price=number(row, "average_price", 0.0) or None)

    def _ticket(self, share, side, shares, kind, duration, price=None, **more):
        ticket = {"acctId": self._account(), "conid": share.conid, "orderType": kind, "side": side, "tif": duration, "quantity": int(shares), "outsideRTH": False}
        return {**ticket, **({} if price is None else {"price": price}), **more}

    def _stop_ticket(self, share, shares, level, **more):
        return self._ticket(share, "SELL", shares, "STP", "GTC", level, **more)

    def _answered(self, data, kind):
        """The numbers of the orders, after the questions. Refused: IBKR said no, or the adapter did. Unclear: something was lost."""
        found, questions = [], []
        for _ in range(12):
            for row in data if isinstance(data, list) else [data]:
                if not isinstance(row, dict):
                    raise Unclear(_say("missing", what="order_id"))
                if row.get("order_id"):
                    found.append(text(row, "order_id"))
                elif row.get("id") and row.get("message"):
                    questions.append(row)
                elif _reason(row):
                    raise Refused(_say("refused", text=_reason(row)))
                else:
                    raise Unclear(_say("missing", what="order_id"))
            if not questions:
                if not found:
                    raise Unclear(_say("missing", what="order_id"))
                return found
            reply = text(questions[0], "id")
            if not re.fullmatch(r"[\w-]{1,80}", reply):
                raise Unclear(_say("missing", what="id"))
            if bad := next((q for q in questions if not harmless(q, kind)), None):
                with contextlib.suppress(NotSent, Unclear):         # without a yes there is no order; the no makes it certain at once
                    self.client.send("POST", f"/iserver/reply/{reply}", {"confirmed": False})
                words = bad["message"] if isinstance(bad["message"], list) else [bad["message"]]
                raise Refused(_say("question", text=_reason({"error": " ".join(str(w) for w in words)})))
            del questions[0]
            try:
                data = self.client.send("POST", f"/iserver/reply/{reply}", {"confirmed": True})
            except NotSent as e:            # of several orders one may have been taken already
                raise Unclear(str(e)) from None
        raise Unclear(_say("questions"))

    def _place(self, tickets, kind, reference):
        """The numbers of the orders. NotSent: there is certainly none. Nothing is sent again, IBKR's list decides what there is."""
        try:
            return self._answered(self.client.send("POST", f"/iserver/account/{self._account()}/orders", {"orders": tickets}), kind)
        except Refused:
            if found := self._find(reference, 0):
                return [found]
            raise
        except Unclear as e:
            if found := self._find(reference, self.FIND_WAIT):
                return [found]
            raise Unclear(_say("lost", why=e)) from None

    def _enter(self, plan):
        share = plan.share
        tickets = [self._ticket(share, "BUY", plan.shares, "LMT", "DAY", plan.limit, cOID=plan.reference, useAdaptive=False),
                   self._stop_ticket(share, plan.shares, plan.level, parentId=plan.reference)]
        entry = None
        for order_id in self._place(tickets, "buy", plan.reference):
            with contextlib.suppress(NotSent, Unclear):
                side = str(self._order(order_id).get("side")).upper()
                if side.startswith("S"):
                    self._stops[order_id] = (share.conid, plan.shares, plan.level)
                elif side.startswith("B"):
                    entry = order_id
        entry = entry or self._find(plan.reference, self.FIND_WAIT)
        if not entry:
            raise Unclear(_say("lost", why=_say("missing", what="order_id")))
        return entry, bool(self._until(lambda: any(o.sell and o.stop and same(o.level, plan.level) for o in self.open_orders(share)), 6))

    def _place_market_sale(self, share, shares, reference):
        return self._place([self._ticket(share, "SELL", shares, "MKT", "DAY", cOID=f"{reference}-sell")], "sell", f"{reference}-sell")[0]

    def _place_stop(self, share, shares, level, reference, like=None):
        order_id = self._place([self._stop_ticket(share, shares, level, cOID=reference)], "stop", reference)[0]
        self._stops[order_id] = (share.conid, shares, level)
        return order_id

    def _change(self, share, stop, shares, level, reference):
        """IBKR wants every field of the order again, not only the new one, and the order keeps its number."""
        if number(stop.raw, "filledQuantity", 0.0) or number(stop.raw, "cum_fill", 0.0):
            raise NotSent(_say("at_work"))
        try:
            self._answered(self.client.send("POST", f"/iserver/account/{self._account()}/order/{stop.id}", self._stop_ticket(share, shares, level)), "change")
        except Unclear as e:
            if not self._until(lambda: any(o.id == stop.id and same(o.level, level) and same(o.shares, shares) for o in self.open_orders(share)), self.CANCEL_WAIT):
                raise Unclear(str(e)) from None
        if stop.id in self._stops:
            self._stops[stop.id] = (share.conid, shares, level)
        return stop.id

    def _send_cancel(self, order_id):
        self.client.send("DELETE", f"/iserver/account/{self._account()}/order/{order_id}")

    def _stop_sold(self, entry_id, reference):
        return any((state := self._state(order_id)).done and state.filled for order_id in self._stops)

    # --- before an order

    def _check_share(self, share):
        if not self.market(share)[0]:            # otherwise it would wait for the next day
            raise NotSent(_say("closed_now", symbol=share.symbol))

    def _closed(self, share, orders):
        return not self.market(share)[0]

    def _complete(self, plan):
        if self._cash().get(plan.share.ccy, 0.0) < plan.shares * plan.limit:
            raise NotSent(_say("cash", ccy=plan.share.ccy))

    def _before_sale(self, share):
        return self._rate(share.ccy), None

    # --- what was carried out

    def _trades(self, days=1):
        """{order: [executions]} of this account."""
        account, found = self._account(), {}
        for row in self.client.get(TRADES, list, days=days):
            if row.get("sec_type") == "STK" and account in (row.get("account"), row.get("accountCode")):
                found.setdefault(text(row, "order_id"), []).append(row)
        return found

    @staticmethod
    def _sum(rows):
        """(shares, average price, commission) in the currency of the share."""
        shares = sum(number(r, "size") for r in rows)
        if shares <= 0:
            raise Unclear(_say("missing", what="size"))
        return shares, sum(number(r, "size") * number(r, "price") for r in rows) / shares, sum(abs(number(r, "commission", 0.0)) for r in rows)

    def _booked(self, order_id, state, share, rate, estimate):
        """(price, costs) in euro. The costs come with the executions, a little later than the order."""
        def ask():
            shares, price, fee = self._sum(self._trades().get(order_id) or [])
            return (price, fee) if same(shares, state.filled) else None
        price, fee = self._until(ask, COST_WAIT) or (None, None)
        price = state.price or price
        if price is None:
            raise Unclear(_say("missing", what="average_price"))
        if fee is None:
            logger.warning(f"IBKR names no costs for order {order_id}, booked without")
            fee = 0.0
        return price * rate, round(fee * rate, 2)

    def _name(self, conid):
        """(symbol in the ledger, currency) of a contract."""
        if conid not in Ibkr._names:
            rows = self.client.get("/trsrv/secdef", conids=conid).get("secdef")
            row = next((r for r in rows if isinstance(r, dict) and r.get("conid") == conid), None) if isinstance(rows, list) else None
            Ibkr._names[conid] = (ledger_symbol(text(row, "ticker"), text(row, "listingExchange")), text(row, "currency"))
        return Ibkr._names[conid]

    def poll_fills(self, since):
        """Stops that sold all their shares. Trades do not name the kind of an order, so: a sale that place_order did not send and after
        which nothing is left. One that sold a part is still at work, or the rest was sold by place_order and its books have both."""
        start = datetime.fromisoformat(since).astimezone(timezone.utc)
        days = min(max((_now() - start).days + 1, 1), 7)         # IBKR keeps no more
        trades = self._trades(days)
        ours = {n for n, rows in trades.items() if any(re.fullmatch(r"fw-.*-sell", str(r.get("order_ref") or "")) for r in rows)}
        last = {n: max(number(r, "trade_time_r") for r in rows) / 1000 for n, rows in trades.items()}
        sold = {n: rows for n, rows in trades.items() if n not in ours and all(r.get("side") == "S" for r in rows) and last[n] > start.timestamp()
                and not any(_conid(trades[o][0]) == _conid(rows[0]) and last[o] > last[n] for o in ours)}
        held, out = self._holdings() if sold else {}, []
        for order_id, rows in sold.items():
            conid = _conid(rows[0])
            if conid in held or not self._complete_sale(order_id):
                continue
            symbol, ccy = self._name(conid)
            (shares, price, fee), rate = self._sum(rows), self._rate(ccy)
            when = datetime.fromtimestamp(last[order_id], timezone.utc)
            out.append(Fill(price=price * rate, shares=shares, fees=round(fee * rate, 2), broker_ref=order_id, symbol=symbol, ts=when.isoformat()))
        return out

    def _complete_sale(self, order_id):
        if order_id not in Ibkr._ended:
            try:
                row = self._order(order_id)
            except Unclear:             # documented: IBKR forgets ended orders with the session. Nothing is held any more, so it sold the rest
                return True
            if row.get("order_status") not in ENDED:
                return False
            Ibkr._ended[order_id] = row["order_status"] == "Filled"
        return Ibkr._ended[order_id]

    # --- the contract of broker_adapters

    def place_order(self, order):
        with self._turn():
            self._begin()
            fill = super().place_order(order)
            if order.side != "BUY":
                self._no_stop_left(self._share)
            return fill

    def _no_stop_left(self, share):
        """The stop was cancelled before the sale. Should the list have hidden one, it would open a short position later."""
        self._fresh = False
        found = self._until(lambda: [[o for o in self.open_orders(share) if o.sell]], self.CANCEL_WAIT)
        if found is None:
            raise Unclear(_say("stray", symbol=share.symbol))
        for order in found[0]:
            if self._cancel(order.id).filled:
                raise Unclear(_say("stray", symbol=share.symbol))

    def set_stop(self, order):
        with self._turn():
            self._begin()
            super().set_stop(order)

    def account(self):
        cash = self._cash()
        if self.only is not None:
            cash = {self.only: cash.get(self.only, 0.0)}
        positions = {}
        for conid, (shares, _) in self._holdings().items():
            symbol = self._name(conid)[0]
            positions[symbol] = positions.get(symbol, 0.0) + shares
        return {"cash": sum(amount * self._rate(ccy) for ccy, amount in cash.items() if not same(amount, 0)), "positions": positions}

    # --- a stop must not end

    def keep_stops(self, symbols):
        """Renews stops before IBKR cancels them. One that is missing is only reported: IBKR cancels stops after a split or a large
        dividend, and then the old level would be wrong."""
        with self._turn(wait=False) as mine:
            if not mine or not symbols:         # an order is on its way, the next call is soon
                return []
            self._begin()
            self._fresh = True                  # a look every half minute does not need to empty the gateway's memory first
            shares, problems = {}, []
            for conid, (n, _) in self._holdings().items():
                symbol, ccy = self._name(conid)
                shares[symbol] = (Share(symbol, conid, ccy, {}), n)
            for symbol in symbols:
                share, n = shares.get(symbol, (None, 0.0))
                if n < 1 or n != int(n):        # the comparison of the accounts reports it
                    continue
                try:
                    problem = self._keep(share, n)
                except common.Unprotected as e:
                    problem = self._problem("safety.stop_none", share, e, n={"n": n})
                except (NotSent, Unclear) as e:
                    problem = self._problem("safety.stop_unchecked", share, e)
                if problem:
                    problems.append(problem)
            return problems

    @staticmethod
    def _problem(key, share, why="", **values):
        """For the user, in the language of the app. The reason goes to the log."""
        logger.warning(f"{key} {share.symbol} {why}")
        return {"k": key, "v": {"symbol": share.symbol, "bank": "IBKR", **values}}

    def _keep(self, share, shares):
        """Returns what is wrong, or None."""
        orders = self.open_orders(share)
        if not orders:
            return self._problem("safety.stop_none", share, n={"n": shares})
        if len(orders) != 1 or not orders[0].guards(shares):
            return self._problem("safety.stop_wrong", share, n={"n": shares})
        stop, today = orders[0], _now().date()
        end = ends(_placed(self._order(stop.id).get("order_time")))
        if end - today <= RENEW and stop.stop:
            last = Ibkr._tried.get(stop.id)
            is_open, opens_in = self.market(share)
            if not is_open and opens_in is not None and opens_in >= QUIET and (last is None or _clock() - last >= TRY_AGAIN):
                Ibkr._tried[stop.id] = _clock()
                with contextlib.suppress(NotSent):          # only the second attempt worked, at the same level
                    self._swap(share, stop, shares, stop.level, f"fw-{uuid.uuid4().hex}-stop")
                return None
        return self._problem("safety.stop_ends", share, day={"date": end.isoformat()}) if end - today <= WARN else None


ADAPTER = Ibkr
