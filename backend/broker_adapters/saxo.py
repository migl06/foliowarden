"""Saxo Bank, OpenAPI, SIMULATION only: play money on Saxo's test system. There is no address for real money in here.

TESTED is "fake": written from Saxo's public documentation (developer.saxo, read on 2027-01-01) and tried against an imitated
server only (tests/test_saxo.py). Before it may send orders, the user runs tools/saxo_check.py with an own simulation account.

Access: a token from developer.saxo ("24 hour token"), in FOLIOWARDEN_SAXO_TOKEN or in the file `saxo_token` in the data folder,
readable by the user only. Several accounts in euro: FOLIOWARDEN_SAXO_ACCOUNT names the right one.

How an order runs is in common.py, the same for every bank. What is special here:
  * An order is looked up under its own reference (ExternalReference) in the order log.
  * Saxo places a purchase and its stop one after the other. It can accept the first and refuse the second, so the stop is looked
    for after every purchase.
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
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import database
import paths
from broker import Fill
from broker_adapters import common
from broker_adapters.common import Bank, Busy, NotSent, Resting, State, Unclear, number, part, same, text

logger = logging.getLogger(__name__)

TESTED = "fake"
BASE = "https://gateway.saxobank.com/sim/openapi"      # the simulation. Any other address is refused
CONNECT_WAIT, ANSWER_WAIT = 10, 70    # seconds; Saxo itself waits up to 60 for the exchange
COST_WAIT = 3
ORDER_GAP = 1.1                       # Saxo: one order a second, 120 requests a minute
RATE_TOLERANCE = 0.05                 # Saxo's exchange rate against the app's: further apart means one of them is misread
STOP_TYPES = ("StopIfTraded", "Stop")                  # what the adapter places, best first
ANY_STOP = (*STOP_TYPES, "StopLimit", "TrailingStop", "TrailingStopIfTraded")
PENDING = ("TradeNotCompleted", "OrderCommandPending", "OrderCommandTimeout", "InternalTimeout", "CouldNotCompleteRequest")
# exchange code of Saxo -> ending of the symbol in the ledger. London is missing on purpose: prices there are in pence
EXCHANGES = {"xnys": "", "xnas": "", "xase": "", "arcx": "", "bats": "", "xetr": ".DE", "xpar": ".PA", "xams": ".AS", "xbru": ".BR",
             "xswx": ".SW", "xvtx": ".SW", "xmil": ".MI", "xmce": ".MC", "xwbo": ".VI", "xhel": ".HE", "xcse": ".CO", "xome": ".ST", "xosl": ".OL"}
# German like the texts of common.py
_say = common.speaker("Saxo", {
    "address": "Dieser Adapter spricht nur mit der Simulation von Saxo.",  # i18n-ok
    "no_token": "Kein Zugang zu Saxo: FOLIOWARDEN_SAXO_TOKEN oder die Datei saxo_token im Datenordner fehlt.",  # i18n-ok
    "open_token": "Die Datei saxo_token ist für andere lesbar. Erst die Rechte auf 0600 setzen.",  # i18n-ok
    "bad_token": "Das Zugangstoken für Saxo ist unbrauchbar (leer oder mit Leerzeichen).",  # i18n-ok
    "expired": "Saxo nimmt das Zugangstoken nicht an. Es gilt 24 Stunden, auf developer.saxo ein neues holen.",  # i18n-ok
    "twice": "Saxo hat dieselbe Order schon einmal erhalten (HTTP 409)",  # i18n-ok
    "no_account": "Bei Saxo gibt es kein aktives Konto in Euro, das Aktien handeln darf.",  # i18n-ok
    "accounts": "Bei Saxo gibt es mehrere Konten in Euro. FOLIOWARDEN_SAXO_ACCOUNT muss eines nennen.",  # i18n-ok
    "no_share": "{symbol} ist bei Saxo nicht eindeutig zu finden ({n} Treffer).",  # i18n-ok
    "order_type": "{symbol}: Saxo bietet dafür keine passende Orderart ({what}).",  # i18n-ok
    "disclaimer": "Saxo verlangt vorher die Zustimmung zu einem Hinweis. Das geht nur auf der Seite von Saxo.",  # i18n-ok
    "base": "Das Konto bei Saxo wird nicht in Euro geführt.",  # i18n-ok
})


# ---------------------------------------------------------------- the connection

def _token():
    token = os.environ.get("FOLIOWARDEN_SAXO_TOKEN")
    if token is None:
        token = common.private_file(paths.saxo_token_path(database.DB_PATH), _say("no_token"), _say("open_token"))
    return token


def _open():
    """A connection to Saxo's host, proved by its certificate. No proxy and no redirect gets to see the token."""
    return http.client.HTTPSConnection(urlsplit(BASE).hostname, timeout=CONNECT_WAIT)


def _sleep(seconds):
    time.sleep(seconds)


def _clock():
    return time.monotonic()


class Client:
    _last_order = None            # for all clients: the limit counts for the login

    def __init__(self, token=None, base=BASE):
        if base != "https://gateway.saxobank.com/sim/openapi":
            raise ValueError(_say("address"))
        self._given = token

    def _secret(self):
        token = (self._given if self._given is not None else _token()).strip()
        if not common.printable(token):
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
        status, answer_headers, raw = common.exchange(_open(), method, target, body, headers, ANSWER_WAIT, _say)
        if status == 429:
            raise Busy(_say("busy"), _reset(answer_headers))
        if status == 401:
            raise NotSent(_say("expired"))
        if status in (403, 404):        # refused before it reached the order system
            raise NotSent(_say("refused", text=f"HTTP {status}"))
        if status == 409:
            raise Unclear(_say("twice"))
        if status != 400 and not 200 <= status < 300:
            raise Unclear(_say("odd", status=status))
        try:
            data = common.decoded(raw)
        except ValueError:
            raise Unclear(_say("odd", status=status)) from None
        if not isinstance(data, dict) or (status == 400 and not data):
            raise Unclear(_say("odd", status=status))
        return status, common.clean(data, token)

    def get(self, path, **query):
        status, data = common.patient(lambda: self.call("GET", path, {k: v for k, v in query.items() if v is not None}), 4, _sleep)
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
        def send():
            if Client._last_order is not None and (rest := Client._last_order + ORDER_GAP - _clock()) > 0:
                _sleep(rest)
            Client._last_order = _clock()
            return self.call(method, path, query, body, request_id=uuid.uuid4().hex)
        return common.patient(send, 3, _sleep)


def _reset(headers):
    """Seconds until Saxo takes the next request: the longest wait of the limits that are used up."""
    waits = [1.0]
    for name, value in headers.items():
        found = re.fullmatch(r"x-ratelimit-(\w+)-remaining", name, re.I)
        if found and value.strip() == "0":
            rest = headers.get(f"X-RateLimit-{found[1]}-Reset", "")
            waits.append(float(rest) if re.fullmatch(r"\d{1,6}", rest.strip()) else 1.0)
    return min(max(waits), 60.0)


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

def _total(costs):
    """All parts of a list of costs, None if there is none."""
    parts = [float(v) for v in costs.values() if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
    return round(sum(abs(p) for p in parts), 2) if parts else None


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

    def rounded(self, price, limit=False):
        """The price on the grid of the exchange, a limit never above what was asked for."""
        mode, kind = (ROUND_DOWN, "TickSizeLimitOrder") if limit else (ROUND_HALF_UP, "TickSizeStopOrder")
        price, scheme = Decimal(str(price)), part(self.details, "TickSizeScheme")
        steps = sorted((number(e, "HighPrice"), number(e, "TickSize")) for e in scheme.get("Elements") or [])
        tick = next((t for high, t in steps if price <= Decimal(str(high))), None) or number(scheme, "DefaultTickSize", 0.0)
        tick = tick or number(self.details, kind, 0.0) or number(self.details, "TickSize", 0.0)
        if not tick:
            form = part(self.details, "Format")
            tick = 10.0 ** -max(0, number(form, "OrderDecimals", 0.0) or number(form, "Decimals"))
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


def _log_order(row):
    log_id = str(row.get("LogId") or "")
    return (int(log_id) if log_id.isdecimal() else 0, str(row.get("ActivityTime") or ""))


def _read_state(rows):
    state, parts = State(), []
    for row in sorted(rows, key=_log_order):
        status, sub = row.get("Status"), row.get("SubStatus")
        if status in ("Fill", "FinalFill") and sub not in ("Rejected", "Requested"):
            parts.append((number(row, "FillAmount", 0.0), number(row, "ExecutionPrice", 0.0)))
            filled = number(row, "FilledAmount", 0.0) or sum(n for n, _ in parts) or (number(row, "Amount") if status == "FinalFill" else 0.0)
            if filled >= state.filled:
                state.filled = filled
                value = sum(n * p for n, p in parts) / filled if same(sum(n for n, p in parts if p), filled) else 0.0
                state.price = number(row, "AveragePrice", 0.0) or value or None
            if row.get("PositionId"):
                state.positions.add(str(row["PositionId"]))
        if (status == "FinalFill" and sub != "Rejected") or (status in ("Cancelled", "Expired") and sub == "Confirmed") or (status == "Placed" and sub == "Rejected"):
            state.done = True
    return state


def _app_rate(ccy):
    return common.app_rate(ccy)


def _checked_rate(rate, expected):
    return rate if rate and abs(rate / expected - 1) <= RATE_TOLERANCE else None


# ---------------------------------------------------------------- the adapter

class Saxo(Bank):
    say = staticmethod(_say)

    def __init__(self, token=None):
        self.client = Client(token)
        self._keys = None

    def _rate(self, ccy):
        return _app_rate(ccy)

    def _now(self):
        return _clock()

    def _pause(self, seconds):
        _sleep(seconds)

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
            self._keys = {"ClientKey": text(found[0], "ClientKey"), "AccountKey": text(found[0], "AccountKey")}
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
        share = Share(symbol, uic, text(details, "CurrencyCode"), details)
        if ccy and share.ccy != ccy:
            raise NotSent(_say("currency", symbol=symbol, theirs=share.ccy, ours=ccy))
        return share

    def _net_positions(self):
        return self.client.rows("/port/v1/netpositions", FieldGroups="NetPositionBase,DisplayAndFormat", **self._account())

    def held(self, share):
        bases = [part(r, "NetPositionBase") for r in self._net_positions()]
        return sum(number(b, "Amount") for b in bases if b.get("Uic") == share.uic and b.get("AssetType") == "Stock")

    def open_orders(self, share):
        return [Resting(id=text(o, "OrderId"), sell=o.get("BuySell") == "Sell", stop=o.get("OpenOrderType") in STOP_TYPES, any_stop=o.get("OpenOrderType") in ANY_STOP,
                        shares=number(o, "Amount"), level=number(o, "Price", 0.0), working=str(o.get("Status", "Working")).startswith("Working"), raw=o)
                for o in self.client.rows("/port/v1/orders", Status="All", **self._account()) if o.get("Uic") == share.uic and o.get("AssetType") == "Stock"]

    # --- one order

    def _log(self, **query):
        return self.client.rows("/cs/v1/audit/orderactivities", EntryType="All", **{"$top": 500}, **query, **self._account())

    def _state(self, order_id):
        return _read_state(self._log(OrderId=order_id))

    def _find(self, reference, since):
        """The number of the order with this reference, None if Saxo does not show it."""
        def ask():
            rows = self._log(FromDateTime=since) + self.client.rows("/port/v1/orders", Status="All", **self._account())
            return next((str(r["OrderId"]) for r in rows if r.get("ExternalReference") == reference and r.get("OrderId")), None)
        return self._until(ask, self.FIND_WAIT)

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

    def _send_cancel(self, order_id):
        self.client.order("DELETE", f"/trade/v2/orders/{quote(order_id, safe='')}", {"AccountKey": self._account()["AccountKey"]})

    def _body(self, share, side, shares, kind, price, duration, reference):
        body = {"AccountKey": self._account()["AccountKey"], "Uic": share.uic, "AssetType": "Stock", "BuySell": side, "Amount": shares,
                "OrderType": kind, "OrderDuration": {"DurationType": duration}, "ManualOrder": False, "ExternalReference": reference}
        return body if price is None else {**body, "OrderPrice": price}

    def _place_market_sale(self, share, shares, reference):
        return self._place(self._body(share, "Sell", shares, share.order_type("Market", duration="DayOrder"), None, "DayOrder", reference))[0]

    def _place_stop(self, share, shares, level, reference, like=None):
        kind = like.raw["OpenOrderType"] if like else share.order_type(*STOP_TYPES, duration="GoodTillCancel")
        return self._place(self._body(share, "Sell", int(shares), kind, level, "GoodTillCancel", reference))[0]

    def _check_share(self, share):
        if share.details.get("IsTradable") is False:
            raise NotSent(_say("not_tradable", symbol=share.symbol))

    def _closed(self, share, orders):
        return any(o.raw.get("IsMarketOpen") is False for o in orders)

    def _complete(self, plan):
        share, expected = plan.share, plan.rate
        body = self._body(share, "Buy", plan.shares, share.order_type("Limit", duration="DayOrder"), plan.limit, "DayOrder", plan.reference)
        body["Orders"] = [self._body(share, "Sell", plan.shares, share.order_type(*STOP_TYPES, duration="GoodTillCancel"), plan.level, "GoodTillCancel", f"{plan.reference}-stop")]
        question = {k: v for k, v in body.items() if k != "ManualOrder"}        # the check does not know this field
        status, check = self.client.order("POST", "/trade/v2/orders/precheck", body={**question, "FieldGroups": ["Costs"]})
        if any(part(c, "PreTradeDisclaimers").get("DisclaimerTokens") for c in [check, *(check.get("Orders") or [])]):
            raise NotSent(_say("disclaimer"))
        if status == 400 or check.get("PreCheckResult") != "Ok" or any(_error(c)[0] for c in [check, *(check.get("Orders") or [])]):
            raise NotSent(_say("refused", text=_reason(check)))
        rate = 1.0 if share.ccy == "EUR" else _checked_rate(number(check, "InstrumentToAccountConversionRate"), expected)
        if not rate:
            raise NotSent(_say("rate", ccy=share.ccy))
        fee = _total(part(check, "CostInAccountCurrency"))
        if fee is None:
            fee = _total(part(check, "Cost"))
            if fee is None:
                raise NotSent(_say("missing", what="Cost"))
            fee = round(fee * rate, 2)
        plan.body, plan.rate, plan.fee = body, rate, fee

    def _enter(self, plan):
        return self._place(plan.body)

    def _stop_sold(self, entry_id, reference):
        since = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
        return any(r.get("ExternalReference") in (f"{reference}-stop", f"{reference}-stop2") and r.get("Status") in ("Fill", "FinalFill") for r in self._log(FromDateTime=since))

    def _change(self, share, stop, shares, level, reference):
        """Saxo wants every field of the order again, not only the new one, and the order keeps its number."""
        status, data = self.client.order("PATCH", "/trade/v2/orders", body={
            "AccountKey": self._account()["AccountKey"], "OrderId": stop.id, "Uic": share.uic, "AssetType": "Stock", "BuySell": "Sell",
            "Amount": int(shares), "OrderType": text(stop.raw, "OpenOrderType"), "OrderPrice": level, "OrderDuration": {"DurationType": "GoodTillCancel"}})
        code = _error(data)[0]
        if code in PENDING or (status == 400 and not code):
            raise Unclear(_say("odd", status=status))
        if code:
            raise NotSent(_say("refused", text=_reason(data)))
        return stop.id

    def poll_fills(self, since):
        """Stops that sold all their shares. One that sold a part is still at work: until then the comparison of the accounts reports it."""
        start = datetime.fromisoformat(since).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = {}
        for row in self._log(FromDateTime=start, Status="FinalFill", FieldGroups="DisplayAndFormat"):
            ours = re.fullmatch(r"fw-\w+-stop2?", str(row.get("ExternalReference") or ""))
            if (row.get("Status") == "FinalFill" and row.get("BuySell") == "Sell" and row.get("AssetType") == "Stock"
                    and (ours or row.get("OrderType") in ANY_STOP)):
                found[text(row, "OrderId")] = row
        costs, out = self._costs() if found else None, []
        for order_id, row in found.items():
            form = part(row, "DisplayAndFormat")
            share = Share(ledger_symbol(text(form, "Symbol")), 0, text(form, "Currency"), {})
            price, fees = self._booked(order_id, _read_state([row]), share, _app_rate(share.ccy), None, costs)
            out.append(Fill(price=price, shares=_read_state([row]).filled, fees=fees, broker_ref=order_id, symbol=share.symbol, ts=text(row, "ActivityTime")))
        return out

    def account(self):
        balance = self.client.get("/port/v1/balances", **self._account())
        if balance.get("Currency") != "EUR":
            raise NotSent(_say("base"))
        positions = {}
        for row in self._net_positions():
            amount = number(part(row, "NetPositionBase"), "Amount")
            if not same(amount, 0):
                symbol = ledger_symbol(text(part(row, "DisplayAndFormat"), "Symbol"))
                positions[symbol] = positions.get(symbol, 0.0) + amount
        return {"cash": number(balance, "CashAvailableForTrading"), "positions": positions}

    # --- price and costs in euro

    def _before_sale(self, share):
        """(rate, estimated costs of selling) from the position, while it is still there."""
        share.order_type("Market", duration="DayOrder")
        rows = [r for r in self.client.rows("/port/v1/positions", FieldGroups="PositionBase,PositionView,Costs", **self._account())
                if part(r, "PositionBase").get("Uic") == share.uic and part(r, "PositionBase").get("AssetType") == "Stock"]
        fees = [_total(part(part(r, "Costs"), "CloseCostInBaseCurrency")) for r in rows]
        expected = _app_rate(share.ccy)
        rate = next((n for r in rows if (n := number(part(r, "PositionView"), "ConversionRateCurrent", 0.0))), None)
        return _checked_rate(rate, expected) or expected, round(sum(fees), 2) if fees and None not in fees else None

    def _costs(self):
        """{order: (costs, rate)} of today's positions and {closing position: costs} where Saxo nets them at once."""
        opened, closed = {}, {}
        for row in self.client.rows("/port/v1/positions", FieldGroups="PositionBase,PositionView,Costs", **self._account()):
            order_id, fee = part(row, "PositionBase").get("SourceOrderId"), _total(part(part(row, "Costs"), "OpenCostInBaseCurrency"))
            if order_id and fee is not None:
                before = opened.get(str(order_id), (0.0, None))[0]
                opened[str(order_id)] = (round(before + fee, 2), number(part(row, "PositionView"), "ConversionRateOpen", 0.0) or None)
        try:
            for row in self.client.rows("/port/v1/closedpositions", **self._account()):
                one = part(row, "ClosedPosition")
                if one.get("ClosingPositionId") and (fee := abs(number(one, "CostClosingInBaseCurrency", -1e-9))) > 1e-9:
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
            _sleep(self.POLL)
        if fee is None:
            fee = estimate
        if fee is None:
            logger.warning(f"Saxo names no costs for order {order_id}, booked without")
            fee = 0.0
        return state.price * rate, fee


ADAPTER = Saxo
