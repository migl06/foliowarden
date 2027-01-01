"""Alpaca, Trading API, PAPER account only: play money. There is no address for real money in here. US shares only.

TESTED is "fake": written from Alpaca's public documentation (docs.alpaca.markets, read on 2027-01-01) and tried against an imitated
server only (tests/test_alpaca.py). Before it may send orders, the user runs tools/alpaca_check.py with an own paper account.

Access: key and secret of the paper account, in FOLIOWARDEN_ALPACA_KEY and FOLIOWARDEN_ALPACA_SECRET or as two lines in the file
`alpaca_keys` in the data folder, readable by the user only.

How an order runs is in common.py, the same for every bank. What is special here:
  * A purchase is an order of the class "oto": Alpaca places the stop with it, but the stop only works after the last share is
    bought. So a purchase filled in part is cancelled after a few seconds (its stop goes with it) and what was bought gets a stop
    of its own. Alpaca takes one order of sale per share, so there can never be two working stops.
  * A stop is moved with PATCH, which makes a new order that takes the place of the old one. The documentation contradicts itself
    on whether that works for the stop of an "oto" order. If Alpaca refuses, the stop is cancelled and placed anew at once, and if
    the new level is not taken, at the old one. Before that the price must be known and above the new level.
  * Alpaca cancels every order after 90 days. keep_stops() renews a stop well before: with PATCH, or while the exchange is closed
    by cancelling and placing it anew, so there is no gap in which the price could fall through it.
  * The account is in dollars, the books are in euro: everything is converted at the rate of the app, as the plan was. What a bank
    would charge for the exchange is not part of it. A paper account has no fees.
"""
import contextlib
import http.client
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

import database
import paths
from broker import Fill
from broker_adapters import common
from broker_adapters.common import Bank, Busy, NotSent, Resting, State, Unclear, number, part, same, text

logger = logging.getLogger(__name__)

TESTED = "fake"
BASE = "https://paper-api.alpaca.markets"     # the paper account. There is no way to name another address
PRICES = "https://data.alpaca.markets"        # prices only, the same for every kind of account
CONNECT_WAIT, ANSWER_WAIT = 10, 30            # seconds
PAGE = 500                                    # orders in one answer
LIFETIME = timedelta(days=90)                 # of an order that is good until cancelled
RENEW, WARN = timedelta(days=30), timedelta(days=7)           # before the end: start to renew, tell the user that it did not work
TRY_AGAIN = 6 * 3600                          # seconds between two attempts to renew the same stop
QUIET = timedelta(hours=1)                    # so long the exchange must stay closed for a stop to be taken away and placed anew
ANY_STOP = ("stop", "stop_limit", "trailing_stop")
WORKING = ("new", "accepted", "partially_filled", "accepted_for_bidding", "stopped")
ENDED = ("filled", "canceled", "expired", "rejected")
# German like the texts of common.py
_say = common.speaker("Alpaca", {
    "no_keys": "Kein Zugang zu Alpaca: FOLIOWARDEN_ALPACA_KEY und FOLIOWARDEN_ALPACA_SECRET oder die Datei alpaca_keys im Datenordner fehlen.",  # i18n-ok
    "open_keys": "Die Datei alpaca_keys ist für andere lesbar. Erst die Rechte auf 0600 setzen.",  # i18n-ok
    "bad_keys": "Die Schlüssel für Alpaca sind unbrauchbar (erwartet: zwei, ohne Leerzeichen).",  # i18n-ok
    "no_access": "Alpaca nimmt die Schlüssel nicht an. Gebraucht werden die des Paper-Kontos.",  # i18n-ok
    "only_us": "{symbol}: Über Alpaca handelt dieser Adapter nur Aktien an US-Börsen, in Dollar.",  # i18n-ok
    "blocked": "Das Paper-Konto bei Alpaca darf gerade nicht handeln.",  # i18n-ok
    "base": "Das Konto bei Alpaca wird nicht in Dollar geführt.",  # i18n-ok
    "us_closed": "Die US-Börse ist geschlossen.",  # i18n-ok
    "cash": "Auf dem Paper-Konto ist zu wenig Geld. Auf Kredit wird nicht gekauft.",  # i18n-ok
    "at_work": "Der Stop verkauft gerade.",  # i18n-ok
    "no_price": "Alpaca nennt keinen Kurs für {symbol}.",  # i18n-ok
    "above": "Der neue Stop liegt nicht unter dem Kurs ({price:g} USD).",  # i18n-ok
    "twice": "Alpaca hat dieselbe Order schon einmal erhalten",  # i18n-ok
})


class Refused(NotSent):
    """Alpaca has read the request and says no."""


# ---------------------------------------------------------------- the connection

def _keys():
    """(key, secret) of the paper account."""
    found = [os.environ.get("FOLIOWARDEN_ALPACA_KEY"), os.environ.get("FOLIOWARDEN_ALPACA_SECRET")]
    if found == [None, None]:
        found = common.private_file(paths.alpaca_keys_path(database.DB_PATH), _say("no_keys"), _say("open_keys")).split("\n")
        found = [line for line in found if line.strip()]
    if None in found:
        raise NotSent(_say("no_keys"))
    return found


def _open(base):
    """A connection to one of Alpaca's two hosts, proved by its certificate. No proxy and no redirect gets to see the keys."""
    return http.client.HTTPSConnection({BASE: "paper-api.alpaca.markets", PRICES: "data.alpaca.markets"}[base], timeout=CONNECT_WAIT)


def _sleep(seconds):
    time.sleep(seconds)


def _clock():
    return time.monotonic()


def _now():
    return datetime.now(timezone.utc)


def _when(value):
    """A time as Alpaca writes it, also with nanoseconds."""
    try:
        when = datetime.fromisoformat(re.sub(r"(\.\d{1,6})\d*", r"\1", str(value)).replace("Z", "+00:00"))
    except ValueError:
        raise Unclear(_say("missing", what=f"time, not {str(value)[:40]!r}")) from None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _reset(headers):
    """Seconds until Alpaca takes the next request. The header names a point in time."""
    value = (headers.get("X-RateLimit-Reset") or "").strip()
    return min(max(float(value) - time.time(), 1.0), 60.0) if re.fullmatch(r"\d{1,12}", value) else 5.0


class Client:
    def __init__(self, keys=None):
        self.given = keys

    def _secrets(self):
        keys = [k.strip() for k in (self.given if self.given is not None else _keys())]
        if len(keys) != 2 or not all(common.printable(k) for k in keys):
            raise NotSent(_say("bad_keys"))
        return keys

    def call(self, method, path, query=None, body=None, base=BASE):
        """The answer. Everything but a success raises NotSent or Unclear; nothing is repeated here."""
        if base not in (BASE, PRICES) or (base == PRICES and method != "GET") or not re.fullmatch(r"/v2/[\w./:-]+", path) or ".." in path:
            raise ValueError("address")
        key, secret = self._secrets()
        headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret, "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        status, answer_headers, raw = common.exchange(_open(base), method, path + (f"?{urlencode(query)}" if query else ""), body, headers, ANSWER_WAIT, _say)
        if status == 429:
            raise Busy(_say("busy"), _reset(answer_headers))
        if status == 401:
            raise NotSent(_say("no_access"))
        try:
            data = common.clean(common.decoded(raw), key, secret)
        except ValueError:
            data = None
        if 200 <= status < 300 and isinstance(data, (dict, list)):
            return data
        reason = " ".join(str(data.get("message") or "").split())[:300] if isinstance(data, dict) else ""
        if "client_order_id" in reason and "unique" in reason:
            raise Unclear(_say("twice"))
        if status == 403 and reason.lower().startswith("forbidden"):
            raise NotSent(_say("no_access"))
        if status in (403, 404) or (status in (400, 422) and reason):
            raise Refused(_say("refused", text=reason or f"HTTP {status}"))
        raise Unclear(_say("odd", status=status))

    def get(self, path, kind=dict, base=BASE, **query):
        data = common.patient(lambda: self.call("GET", path, query, base=base), 4, _sleep)
        if not isinstance(data, kind) or (kind is list and not all(isinstance(r, dict) for r in data)):
            raise Unclear(_say("missing", what=path.rsplit("/", 1)[1]))
        return data

    def order(self, method, path, body=None):
        """Only a 429 is repeated: with it Alpaca says that it did not take the request."""
        return common.patient(lambda: self.call(method, path, body=body), 3, _sleep)


# ---------------------------------------------------------------- reading values

@dataclass
class Share:
    symbol: str             # as in the ledger: BRK-B
    name: str               # as at Alpaca: BRK.B
    ccy: str = "USD"

    def rounded(self, price, limit=False):
        """Two decimals from a dollar up, four below. A limit never above what was asked for."""
        price = Decimal(str(price))
        return float(price.quantize(Decimal("0.01") if price >= 1 else Decimal("0.0001"), ROUND_DOWN if limit else ROUND_HALF_UP))


def _written(price):
    return f"{price:.2f}" if price >= 1 else f"{price:.4f}"


def _resting(row):
    status, kind = str(row.get("status")), row.get("type") or row.get("order_type")
    return Resting(id=text(row, "id"), sell=row.get("side") == "sell", stop=kind == "stop", any_stop=kind in ANY_STOP, shares=number(row, "qty", 0.0),
                   level=number(row, "stop_price", 0.0), working=status in WORKING, raw=row)


def _problem(key, share, why="", **values):
    """For the user, in the language of the app. The reason goes to the log."""
    logger.warning(f"{key} {share.symbol} {why}")
    return {"k": key, "v": {"symbol": share.symbol, "bank": "Alpaca", **values}}


def _ends(row):
    return _when(row["expires_at"]) if row.get("expires_at") else _when(row.get("created_at")) + LIFETIME


# ---------------------------------------------------------------- the adapter

class Alpaca(Bank):
    say = staticmethod(_say)
    PART_WAIT = 5
    _tried = {}                 # {share: time of the last attempt to renew its stop}, for all objects: the app makes a new one each time

    def __init__(self, keys=None, rate=None):
        """keys, rate: for the check by the user, which neither reads the app's data nor needs euros."""
        self.client, self._fixed_rate = Client(keys), rate

    def _rate(self, ccy):
        return self._fixed_rate or common.app_rate(ccy)

    def _now(self):
        return _clock()

    def _pause(self, seconds):
        _sleep(seconds)

    def _turn(self, wait=True):
        return common.turn(wait) if self.client.given is None else contextlib.nullcontext(True)

    # --- account and share

    def share(self, symbol, ccy=None):
        if ccy not in (None, "", "USD") or not re.fullmatch(r"[A-Z]{1,5}(-[A-Z]{1,3})?", symbol or ""):
            raise NotSent(_say("only_us", symbol=symbol))
        share = Share(symbol, symbol.replace("-", "."))
        asset = self.client.get(f"/v2/assets/{share.name}")
        if asset.get("class") != "us_equity" or asset.get("symbol") != share.name:
            raise NotSent(_say("only_us", symbol=symbol))
        if asset.get("tradable") is not True or asset.get("status") != "active":
            raise NotSent(_say("not_tradable", symbol=symbol))
        return share

    def _account(self):
        account = self.client.get("/v2/account")
        if account.get("currency") != "USD":
            raise NotSent(_say("base"))
        return account

    def _positions(self):
        """{share as at Alpaca: number}, a short position is negative."""
        return {text(r, "symbol"): abs(number(r, "qty")) * (-1 if r.get("side") == "short" else 1) for r in self.client.get("/v2/positions", list)}

    def held(self, share):
        return self._positions().get(share.name, 0.0)

    def market(self):
        """(whether the US exchange is open, seconds until it opens next)."""
        clock = self.client.get("/v2/clock")
        if not isinstance(clock.get("is_open"), bool):
            raise Unclear(_say("missing", what="is_open"))
        return clock["is_open"], (_when(clock.get("next_open")) - _when(clock.get("timestamp"))).total_seconds()

    def price(self, share):
        """The last price at IEX, which a paper account gets for free."""
        found = number(part(self.client.get(f"/v2/stocks/{share.name}/trades/latest", base=PRICES, feed="iex"), "trade"), "p", 0.0)
        if found <= 0:
            raise NotSent(_say("no_price", symbol=share.symbol))
        return found

    def _orders(self, status, since=None, **query):
        """All orders of this state, the newest first."""
        query = {"status": status, "limit": PAGE, "direction": "desc", "nested": "false", **query}
        rows = page = self.client.get("/v2/orders", list, **query, **({"after": since.strftime("%Y-%m-%dT%H:%M:%SZ")} if since else {}))
        for _ in range(50):
            if len(page) < PAGE:
                return rows
            page = self.client.get("/v2/orders", list, **query, before_order_id=text(page[-1], "id"))
            if since:           # the two filters cannot be combined
                fresh = [r for r in page if _when(r.get("submitted_at") or r.get("created_at")) > since]
                rows, page = rows + fresh, page if len(fresh) == len(page) else []
            else:
                rows = rows + page
        raise Unclear(_say("missing", what="orders"))

    def open_orders(self, share):
        return [_resting(r) for r in self._orders("open", symbols=share.name) if r.get("symbol") == share.name]

    # --- one order

    def _order(self, order_id, **query):
        return self.client.get(f"/v2/orders/{order_id}", **query)

    def _chain(self, order_id):
        """The order and those that took its place, one after the other."""
        rows = [self._order(order_id)]
        while rows[-1].get("status") == "replaced" and rows[-1].get("replaced_by") and len(rows) < 50:
            rows.append(self._order(text(rows[-1], "replaced_by")))
        return rows

    def _state(self, order_id):
        rows = self._chain(order_id)
        sold = [r for r in rows if number(r, "filled_qty", 0.0)]
        if len(sold) > 1:       # not documented whether the later one counts the earlier one in
            raise Unclear(_say("stuck", id=order_id))
        last, state = rows[-1], State()
        if sold:
            state.filled, state.price = number(sold[0], "filled_qty"), number(sold[0], "filled_avg_price", 0.0) or None
        state.done = last.get("status") in (*ENDED, "replaced") or bool(state.filled) and same(state.filled, number(last, "qty", 0.0))
        return state

    def _lookup(self, reference, why):
        """After an answer that was not clear. Nothing is sent again."""
        row = self._until(lambda: self.client.get("/v2/orders:by_client_order_id", client_order_id=reference), self.FIND_WAIT)
        if not row or not row.get("id"):
            raise Unclear(_say("lost", why=why))
        return row

    def _place(self, share, shares, side, kind, duration, reference, **more):
        body = {"symbol": share.name, "qty": str(int(shares)), "side": side, "type": kind, "time_in_force": duration, "client_order_id": reference, **more}
        try:
            row = self.client.order("POST", "/v2/orders", body)
            text(row, "id")
            return row
        except Unclear as e:
            return self._lookup(reference, e)

    def _enter(self, plan):
        row = self._place(plan.share, plan.shares, "buy", "limit", "gtc", plan.reference, limit_price=_written(plan.limit),
                          order_class="oto", stop_loss={"stop_price": _written(plan.level)})
        legs = []
        with contextlib.suppress(NotSent, Unclear):
            legs = self._legs(row)
        return text(row, "id"), any(leg.sell and leg.stop and same(leg.level, plan.level) for leg in legs)

    def _legs(self, row):
        found = row.get("legs") or self._order(text(row, "id"), nested="true").get("legs")
        return [_resting(leg) for leg in found or [] if isinstance(leg, dict)]

    def _place_market_sale(self, share, shares, reference):
        return text(self._place(share, shares, "sell", "market", "day", reference), "id")

    def _place_stop(self, share, shares, level, reference, like=None):
        return text(self._place(share, shares, "sell", "stop", "gtc", reference, stop_price=_written(level)), "id")

    def _send_cancel(self, order_id):
        self.client.order("DELETE", f"/v2/orders/{text(self._chain(order_id)[-1], 'id')}")

    def _stop_sold(self, entry_id, reference):
        return any((state := self._state(leg.id)).done and state.filled for leg in self._legs({"id": entry_id}) if leg.sell)

    # --- a purchase

    def _check_share(self, share):
        if not self.market()[0]:            # otherwise it would wait until the next day
            raise NotSent(_say("us_closed"))

    def _complete(self, plan):
        account = self._account()
        if account.get("status") != "ACTIVE" or any(account.get(k) for k in ("trading_blocked", "account_blocked", "trade_suspended_by_user")):
            raise NotSent(_say("blocked"))
        if number(account, "cash") < plan.shares * plan.limit:
            raise NotSent(_say("cash"))
        plan.fee = 0.0

    def _closed(self, share, orders):
        return not self.market()[0]

    def _before_sale(self, share):
        return self._rate(share.ccy), 0.0

    def _booked(self, order_id, state, share, rate, estimate):
        if state.price is None:
            raise Unclear(_say("missing", what="filled_avg_price"))
        return state.price * rate, 0.0

    # --- moving a stop

    def _change(self, share, stop, shares, level, reference):
        try:
            return self._replace(stop, shares, level, reference)
        except Refused:
            if level > stop.level and (price := self.price(share)) <= level:
                raise NotSent(_say("above", price=price)) from None
        return self._swap(share, stop, shares, level, reference)

    def _replace(self, stop, shares, level, reference):
        """One order takes the place of the other at Alpaca, without a gap. Returns the number of the one that counts."""
        if number(stop.raw, "filled_qty", 0.0):
            raise NotSent(_say("at_work"))
        body = {"stop_price": _written(level), "time_in_force": "gtc", "client_order_id": reference}
        if not same(shares, stop.shares):
            body["qty"] = str(int(shares))
        try:
            new_id = text(self.client.order("PATCH", f"/v2/orders/{stop.id}", body), "id")
        except Unclear as e:
            new_id = text(self._lookup(reference, e), "id")

        def ask():              # a success does not promise that the old one was replaced
            new = self._state(new_id)
            if new.filled or (not new.done and _resting(self._order(new_id)).working):
                return new_id
            if new.done:
                return stop.id if self._state(stop.id).filled else "refused"
        found = self._until(ask, self.CANCEL_WAIT)
        if not found:
            raise Unclear(_say("stuck", id=new_id))
        if found == "refused":
            raise Refused(_say("refused", text="PATCH"))
        return found

    def _swap(self, share, stop, shares, level, reference):
        """Takes the stop away and places it anew. NotSent: the shares have a stop at the old level again."""
        sold = self._cancel(stop.id).filled
        rest, why = shares - sold, ""
        if rest < 0.5:
            return stop.id
        for price, name in ((level, "new"), (stop.level, "old")):
            try:
                order_id = self._stand(share, rest, price, f"{reference}-{name}")
            except NotSent as e:
                why = why or str(e)
                continue
            except Unclear as e:
                raise self._unprotected(share, rest, e) from None
            if sold:
                raise Unclear(_say("sold_part", n=sold, all=shares, symbol=share.symbol))
            if name == "old":
                raise NotSent(why)
            return order_id
        raise self._unprotected(share, rest, why)

    # --- the contract of broker_adapters

    def place_order(self, order):
        with self._turn():
            return super().place_order(order)

    def set_stop(self, order):
        with self._turn():
            super().set_stop(order)

    def poll_fills(self, since):
        """Stops that sold all their shares. One that sold a part is still at work: until then the comparison of the accounts reports it."""
        out = []
        for row in self._orders("closed", since=datetime.fromisoformat(since).astimezone(timezone.utc), side="sell"):
            if row.get("status") == "filled" and row.get("side") == "sell" and (_resting(row).any_stop or number(row, "stop_price", 0.0)):
                out.append(Fill(price=number(row, "filled_avg_price") * self._rate("USD"), shares=number(row, "filled_qty"), fees=0.0, broker_ref=text(row, "id"),
                                symbol=text(row, "symbol").replace(".", "-"), ts=_when(row.get("filled_at")).isoformat()))
        return out

    def account(self):
        cash = number(self._account(), "cash") * self._rate("USD")
        return {"cash": cash, "positions": {name.replace(".", "-"): n for name, n in self._positions().items() if not same(n, 0)}}

    # --- a stop must not end

    def keep_stops(self, symbols):
        """Renews stops before Alpaca cancels them and puts back one that is missing. What is left to tell the user."""
        with self._turn(wait=False) as mine:
            if not mine or not symbols:         # an order is on its way, the next call is soon
                return []
            held, rows, problems = self._positions(), self._orders("open"), []
            for symbol in symbols:
                share = Share(symbol, symbol.replace("-", "."))
                shares, orders = held.get(share.name, 0.0), [_resting(r) for r in rows if r.get("symbol") == share.name]
                if shares < 1 or shares != int(shares):         # the comparison of the accounts reports it
                    continue
                try:
                    problem = self._keep(share, shares, orders)
                except (NotSent, Unclear) as e:
                    problem = _problem("safety.stop_unchecked", share, e)
                if problem:
                    problems.append(problem)
            return problems

    def _keep(self, share, shares, orders):
        """Returns what is wrong, or None."""
        reference = f"fw-{uuid.uuid4().hex}-stop"
        if not orders:
            return self._replace_missing(share, shares, reference)
        if len(orders) != 1 or not orders[0].guards(shares):
            return _problem("safety.stop_wrong", share, n={"n": shares})
        stop, why = orders[0], ""
        if _ends(stop.raw) - _now() > RENEW:
            return None
        if stop.stop:
            try:
                stop = self._renewed(share, stop, shares, reference)
            except common.Unprotected:
                raise
            except (NotSent, Unclear) as e:
                why = str(e)
        if _ends(stop.raw) - _now() > WARN:
            return None
        return _problem("safety.stop_ends", share, why, day={"date": _ends(stop.raw).date().isoformat()})

    def _renewed(self, share, stop, shares, reference):
        """The stop that counts afterwards, maybe still the old one."""
        last, before = Alpaca._tried.get(share.symbol), _ends(stop.raw)
        if last is None or _clock() - last >= TRY_AGAIN:
            Alpaca._tried[share.symbol] = _clock()
            with contextlib.suppress(Refused):
                stop = _resting(self._order(self._replace(stop, shares, stop.level, reference)))
        if _ends(stop.raw) <= before + timedelta(days=1):       # refused, or the new order keeps the end of the old one
            is_open, opens_in = self.market()
            if not is_open and opens_in >= QUIET.total_seconds():
                stop = _resting(self._order(self._swap(share, stop, shares, stop.level, f"{reference}2")))
        return stop

    def _replace_missing(self, share, shares, reference):
        """No order at all for shares the ledger knows: the last stop comes back at its level."""
        rows = [r for r in self._orders("closed", symbols=share.name) if r.get("symbol") == share.name]
        bought = max((_when(r.get("created_at")) for r in rows if r.get("side") == "buy" and number(r, "filled_qty", 0.0)), default=None)
        stood = [r for r in rows if r.get("side") == "sell" and _resting(r).stop and r.get("status") in ("canceled", "expired", "replaced")
                 and bought and _when(r.get("created_at")) >= bought - timedelta(seconds=5)]
        if not stood:
            return _problem("safety.stop_none", share, n={"n": shares})
        level = number(max(stood, key=lambda r: _when(r.get("created_at"))), "stop_price")
        try:
            self._stand(share, shares, level, reference)
        except (NotSent, Unclear) as e:
            return _problem("safety.stop_none", share, e, n={"n": shares})
        logger.warning(f"Alpaca had no stop for {share.symbol} any more, placed again at {level:g} USD")
        return None


ADAPTER = Alpaca
