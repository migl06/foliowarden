"""What the adapters for a bank with a web interface share: one request, reading values, waiting, and the way of an order.

`Bank` holds the rules that must not differ from bank to bank:
  * Nothing is sent twice. A request without a clear answer is looked up under the order's own reference; what is not found there
    stays "outcome unknown".
  * No purchase without a stop. Without one it is cancelled; shares that were already bought get a stop of their own, and if that
    fails they are sold again and the outcome is reported as unknown.
  * A sale cancels the stop first and waits until the bank confirms it. Sold is only what the stop did not sell. If the sale does
    not happen, the stop is put back.
An adapter fills in the methods under "what the bank is asked". It names its address itself and accepts no other.
"""
import contextlib
import http.client
import json
import math
import re
from dataclasses import dataclass, field
from decimal import Decimal

import database
import paths
import system
from broker import Fill, OrderRejected

SLIPPAGE = Decimal("0.01")            # a purchase may cost this much more than planned, otherwise it does not happen
MAX_ANSWER = 20_000_000
# read by the AI of the real-money book and kept in the order log: German like the texts of broker.py
TEXTS = {
    "offline": "{bank} ist nicht erreichbar.",  # i18n-ok
    "broken": "Die Verbindung zu {bank} ist abgebrochen, bevor eine Antwort kam",  # i18n-ok
    "odd": "{bank} antwortet unklar (HTTP {status})",  # i18n-ok
    "busy": "{bank} nimmt gerade keine weiteren Anfragen an.",  # i18n-ok
    "refused": "{bank} lehnt ab: {text}",  # i18n-ok
    "missing": "In der Antwort der Bank fehlt: {what}",  # i18n-ok
    "currency": "{symbol} handelt bei {bank} in {theirs}, das Protokoll erwartet {ours}.",  # i18n-ok
    "not_tradable": "{symbol} ist bei {bank} gerade nicht handelbar.",  # i18n-ok
    "amount": "Die Order nennt keine ganze Stückzahl.",  # i18n-ok
    "no_stop": "Kein Kauf ohne Stop unter dem Kaufkurs.",  # i18n-ok
    "held": "{symbol} liegt schon im Konto bei {bank} oder hat dort eine offene Order. Nachkaufen kann dieser Adapter nicht.",  # i18n-ok
    "rate": "Kein verlässlicher Wechselkurs für {ccy}.",  # i18n-ok
    "not_sent": "Nichts gesendet. {why}",  # i18n-ok
    "buy_refused": "Kauf nicht angenommen, nichts ausgeführt. {why}",  # i18n-ok
    "buy_unfilled": "Der Kauf kam nicht zustande und ist storniert, nichts ausgeführt.",  # i18n-ok
    "buy_no_stop": "Der Stop zum Kauf ist bei {bank} nicht bestätigt. Der Kauf ist storniert, nichts ausgeführt.",  # i18n-ok
    "sold_back": "{n} Stück gekauft, aber {bank} nahm keinen Stop an ({why}). Sie sind wieder verkauft, das Protokoll weiß davon nichts",  # i18n-ok
    "unprotected": "{n} Stück {symbol} liegen OHNE Stop bei {bank} ({why})",  # i18n-ok
    "lost": "{why}. Unter der Kennung der Order ist bei {bank} nichts zu finden",  # i18n-ok
    "stuck": "Der Zustand der Order {id} bei {bank} ist nicht zu klären",  # i18n-ok
    "mismatch": "Bei {bank} liegen {theirs:g} Stück {symbol}, das Protokoll nennt {ours:g}. Nichts gesendet, der Stop bleibt.",  # i18n-ok
    "other_orders": "Für {symbol} gibt es bei {bank} andere offene Orders als den einen Stop. Nichts gesendet.",  # i18n-ok
    "closed": "Die Börse für {symbol} ist geschlossen. Nichts gesendet, der Stop bleibt.",  # i18n-ok
    "stop_fired": "Der Stop für {symbol} wurde schon ausgeführt. Kein weiterer Verkauf, er wird gleich gebucht.",  # i18n-ok
    "sell_failed": "Der Verkauf kam nicht zustande, der Stop steht wieder. {why}",  # i18n-ok
    "sold_part": "Nur {n:g} von {all:g} Stück {symbol} sind verkauft, für den Rest steht wieder ein Stop",  # i18n-ok
    "stop_lower": "Der Stop bei {bank} steht schon höher ({price}). Ein Stop wird nie gesenkt.",  # i18n-ok
    "stop_refused": "{bank} nahm den neuen Stop nicht an, der alte bleibt. {why}",  # i18n-ok
}


class NotSent(Exception):
    """Certain: the bank carried out nothing of this request."""


class Busy(NotSent):
    def __init__(self, text, wait):
        super().__init__(text)
        self.wait = wait


class Unclear(Exception):
    """The bank may have carried it out or not."""


class Unprotected(Unclear):
    """There are shares without a stop."""


def speaker(bank, own):
    """say(key, **values) with the texts above and the adapter's own ones."""
    texts = {**TEXTS, **own}
    return lambda key, **values: texts[key].format(bank=bank, **values)


# ---------------------------------------------------------------- one request

def private_file(path, missing, open_to_others):
    """The content of a small file with a secret, which only the user may be able to read."""
    try:
        with open(path, "rb") as f:
            if not system.only_mine(f):
                raise NotSent(open_to_others)
            return f.read(20_000).decode("ascii", "replace")
    except OSError:
        raise NotSent(missing) from None


def printable(secret):
    """Checked before it gets into a header: http.client would print it in its own complaint."""
    return re.fullmatch(r"[\x21-\x7e]+", secret) is not None


def exchange(connection, method, target, body, headers, wait, say):
    """(status, headers, content) of one request. Nothing is repeated and no redirect is followed."""
    try:
        try:
            connection.connect()
        except OSError:
            raise NotSent(say("offline")) from None
        try:
            connection.sock.settimeout(wait)
            connection.request(method, target, None if body is None else json.dumps(body).encode(), headers)
            answer = connection.getresponse()
            return answer.status, answer.headers, answer.read(MAX_ANSWER)
        except (OSError, http.client.HTTPException):
            raise Unclear(say("broken")) from None
    finally:
        connection.close()


def _no_constant(name):
    raise ValueError(name)


def decoded(raw):
    """The JSON of an answer, {} for an empty one. ValueError also for NaN and infinity."""
    return json.loads(raw.decode("utf-8-sig"), parse_constant=_no_constant) if raw.strip() else {}


def clean(data, *secrets):
    """An answer that repeats a secret must not carry it into a log."""
    if isinstance(data, dict):
        return {k: clean(v, *secrets) for k, v in data.items()}
    if isinstance(data, list):
        return [clean(v, *secrets) for v in data]
    if isinstance(data, str):
        for secret in secrets:
            data = data.replace(secret, "***")
    return data


def patient(ask, times, pause):
    """Repeats only what the bank says it did not take (429)."""
    for left in reversed(range(times)):
        try:
            return ask()
        except Busy as e:
            if not left:
                raise
            pause(e.wait)


# ---------------------------------------------------------------- reading values

def number(data, name, default=None):
    value = data.get(name) if isinstance(data, dict) else None
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,15}(\.\d{1,15})?", value):
        value = float(value)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    if default is None:
        raise Unclear(TEXTS["missing"].format(what=name))
    return default


def text(data, name):
    value = data.get(name) if isinstance(data, dict) else None
    if isinstance(value, bool) or not isinstance(value, (str, int)) or value == "":
        raise Unclear(TEXTS["missing"].format(what=name))
    return str(value)


def part(data, name):
    value = data.get(name) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def same(a, b):
    return abs(a - b) < 1e-6


def app_rate(ccy):
    """Euro for one unit, as the plan was calculated."""
    if ccy == "EUR":
        return 1.0
    import market_data
    rate = market_data.get_eur_exchange_rate(ccy)
    if not rate or not math.isfinite(rate) or rate <= 0:
        raise NotSent(TEXTS["rate"].format(ccy=ccy))
    return rate


# ---------------------------------------------------------------- an order

@dataclass
class Resting:
    """An open order."""
    id: str
    sell: bool
    stop: bool                  # a stop of the kind the adapter places
    any_stop: bool              # any kind of stop, also one of the user's own
    shares: float
    level: float                # its price, 0.0 for a market order
    working: bool               # False: waits for its purchase or is about to end
    raw: dict

    def guards(self, shares):
        return self.sell and self.any_stop and self.working and same(self.shares, shares)


@dataclass
class State:
    """What the bank says about one order."""
    done: bool = False
    filled: float = 0.0
    price: float | None = None            # average, in the currency of the share
    positions: set = field(default_factory=set)


@dataclass
class Plan:
    share: object
    shares: int
    limit: float                # both in the currency of the share
    level: float
    reference: str
    rate: float                 # euro for one unit
    fee: float | None = None    # expected costs in euro
    body: dict | None = None


class Bank:
    say = None                  # speaker(...)
    FILL_WAIT, CANCEL_WAIT, FIND_WAIT, STOP_WAIT, POLL = 20, 15, 15, 6, 1.0         # seconds
    PART_WAIT = None            # how long a purchase may stay filled in part. For a bank whose stop only works after the last share

    # --- what the bank is asked. Each raises NotSent or Unclear

    def share(self, symbol, ccy=None):
        """An object with .symbol, .ccy and .rounded(price, limit=False)."""
        raise NotImplementedError

    def held(self, share):
        raise NotImplementedError

    def open_orders(self, share):
        """Every open order for the share as Resting, also a stop that waits for its purchase."""
        raise NotImplementedError

    def _check_share(self, share):
        """Raises NotSent if the share cannot be bought now."""

    def _closed(self, share, orders):
        """Whether the exchange is known to be closed."""
        return False

    def _complete(self, plan):
        """The last questions before a purchase: rate, costs, whether the bank would take it."""

    def _enter(self, plan):
        """Sends the purchase with its stop: (number of the order, whether the stop was accepted)."""
        raise NotImplementedError

    def _place_market_sale(self, share, shares, reference):
        raise NotImplementedError

    def _place_stop(self, share, shares, level, reference, like=None):
        """like: the stop it takes the place of."""
        raise NotImplementedError

    def _change(self, share, stop, shares, level, reference):
        """Changes a stop and returns its number afterwards. NotSent: the old one still stands."""
        raise NotImplementedError

    def _send_cancel(self, order_id):
        raise NotImplementedError

    def _state(self, order_id):
        raise NotImplementedError

    def _stop_sold(self, entry_id, reference):
        """Whether a stop of this purchase has sold already."""
        raise NotImplementedError

    def _before_sale(self, share):
        """(rate, expected costs) while the shares are still there. Raises NotSent if they cannot be sold now."""
        raise NotImplementedError

    def _booked(self, order_id, state, share, rate, estimate):
        """(price, costs) in euro."""
        raise NotImplementedError

    def _rate(self, ccy):
        raise NotImplementedError

    def _now(self):
        raise NotImplementedError

    def _pause(self, seconds):
        raise NotImplementedError

    # --- waiting

    def _until(self, ask, seconds):
        """The first answer that is not empty. None if there is none in time; an answer that fails is asked for again."""
        end = self._now() + seconds
        while True:
            with contextlib.suppress(NotSent, Unclear):
                if found := ask():
                    return found
            if self._now() >= end:
                return None
            self._pause(self.POLL)

    def _settled(self, order_id, seconds, part_wait=None):
        """Waits until the order can no longer change. None if the bank could not be asked."""
        last, since = None, None

        def ask():
            nonlocal last, since
            last = self._state(order_id)
            if last.filled and since is None:
                since = self._now()
            return last.done or (part_wait is not None and since is not None and self._now() - since >= part_wait)
        self._until(ask, seconds)
        return last

    def _cancel(self, order_id):
        """Cancels and returns the final state: what the bank says about the order counts, not its answer to the cancellation."""
        for _ in range(2):        # cancelling twice does no harm
            with contextlib.suppress(NotSent, Unclear):
                self._send_cancel(order_id)
            state = self._settled(order_id, self.CANCEL_WAIT)
            if state and state.done:
                return state
        raise Unclear(self.say("stuck", id=order_id))

    def _unprotected(self, share, shares, why):
        return Unprotected(self.say("unprotected", n=f"{shares:g}", symbol=share.symbol, why=str(why) or "-"))

    # --- the contract of broker_adapters

    def place_order(self, order):
        if not order.shares or not math.isfinite(order.shares) or order.shares <= 0 or order.shares != int(order.shares):
            raise OrderRejected(self.say("not_sent", why=self.say("amount")))
        return self._buy(order) if order.side == "BUY" else self._sell(order)

    def _plan(self, order, reference):
        """Everything that can speak against the purchase is asked before anything is sent."""
        if not order.stop or not order.ref_price or not 0 < order.stop < order.ref_price < math.inf:
            raise NotSent(self.say("no_stop"))
        share = self.share(order.symbol, order.ccy)
        self._check_share(share)
        if not same(self.held(share), 0) or self.open_orders(share):
            raise NotSent(self.say("held", symbol=order.symbol))
        rate = self._rate(share.ccy)
        limit = share.rounded(Decimal(str(order.ref_price)) / Decimal(str(rate)) * (1 + SLIPPAGE), limit=True)
        level = share.rounded(Decimal(str(order.stop)) / Decimal(str(rate)))
        if not 0 < level < limit:
            raise NotSent(self.say("no_stop"))
        plan = Plan(share, int(order.shares), limit, level, reference, rate)
        self._complete(plan)
        return plan

    def _buy(self, order):
        try:
            plan = self._plan(order, f"fw-{order.client_id}")
        except (NotSent, Unclear) as e:
            raise OrderRejected(self.say("not_sent", why=e)) from None
        try:
            order_id, protected = self._enter(plan)
        except NotSent as e:
            raise OrderRejected(self.say("buy_refused", why=e)) from None
        state = self._settled(order_id, self.FILL_WAIT, self.PART_WAIT) if protected else None
        if not (state and state.done):
            state = self._cancel(order_id)
        if not state.filled:
            for left in self.open_orders(plan.share):       # without shares a stop would sell what is not there
                self._cancel(left.id)
            raise OrderRejected(self.say("buy_unfilled" if protected else "buy_no_stop"))
        self._protect(plan, state.filled, order_id)
        price, fees = self._booked(order_id, state, plan.share, plan.rate, plan.fee)
        return Fill(price=price, shares=state.filled, fees=fees, broker_ref=order_id)

    def _protect(self, plan, shares, entry_id):
        """Returns only when exactly one stop guards exactly these shares, or when it has already sold them."""
        share, why, own, refused = plan.share, "", None, False
        gone = self.PART_WAIT is not None and shares < plan.shares        # its stop went with the rest of the purchase: no use in waiting
        for _ in range(4):
            orders = None

            def ask():
                nonlocal orders, why
                try:
                    orders = self.open_orders(share)
                    return (len(orders) == 1 and orders[0].guards(shares)) or (not orders and self._stop_sold(entry_id, plan.reference))
                except (NotSent, Unclear) as e:
                    orders, why = None, str(e)
            if self._until(ask, 0 if refused or gone else self.STOP_WAIT):
                return
            gone = False
            if orders is None:
                raise self._unprotected(share, shares, why)
            try:
                if not orders and not own and not refused:
                    own = self._place_stop(share, shares, plan.level, f"{plan.reference}-stop2")     # not to be mistaken for the first one
                elif len(orders) == 2 and own in [o.id for o in orders]:     # the first one was only late
                    self._cancel(own)
                elif len(orders) == 1 and orders[0].stop and not same(orders[0].shares, shares):
                    self._change(share, orders[0], shares, orders[0].level, f"{plan.reference}-stop3")
                else:
                    break
            except NotSent as e:
                if refused:
                    break
                why, refused = str(e), True       # one more look: a stop that was only late is a reason to refuse a second one
        if orders or own:
            raise self._unprotected(share, shares, why)
        self._sell_back(share, shares, why, f"{plan.reference}-back")

    def _sell_back(self, share, shares, why, reference):
        """Shares without a stop are not kept. Always raises: money moved that the ledger does not know."""
        try:
            order_id = self._place_market_sale(share, int(shares), reference)
            state = self._settled(order_id, self.FILL_WAIT)
            state = state if state and state.done else self._cancel(order_id)
        except NotSent as e:
            raise self._unprotected(share, shares, e) from None
        if not same(state.filled, shares):
            raise self._unprotected(share, shares - state.filled, why)
        raise Unclear(self.say("sold_back", n=f"{shares:g}", why=why))

    def _sell(self, order):
        reference = f"fw-{order.client_id}"
        try:
            share = self.share(order.symbol)
            orders, held = self.open_orders(share), self.held(share)
            if same(held, 0) and not orders:
                raise OrderRejected(self.say("stop_fired", symbol=order.symbol))
            if not same(held, order.shares):
                raise OrderRejected(self.say("mismatch", symbol=order.symbol, theirs=held, ours=order.shares))
            if len(orders) > 1 or any(not o.sell or not o.stop for o in orders):       # one of the user's own could not be put back as it was
                raise OrderRejected(self.say("other_orders", symbol=order.symbol))
            if self._closed(share, orders):
                raise OrderRejected(self.say("closed", symbol=order.symbol))
            stop = orders[0] if orders else None
            rate, fee = self._before_sale(share)
        except (NotSent, Unclear) as e:
            raise OrderRejected(self.say("not_sent", why=e)) from None

        by_stop = self._cancel(stop.id) if stop else State()
        rest = order.shares - by_stop.filled
        if rest < 0.5:
            raise OrderRejected(self.say("stop_fired", symbol=order.symbol))
        try:
            order_id = self._place_market_sale(share, int(rest), reference)
        except NotSent as e:
            self._put_back(share, stop, rest, e, f"{reference}-stop")
            if by_stop.filled:
                raise Unclear(self.say("sold_part", n=by_stop.filled, all=order.shares, symbol=order.symbol)) from None
            raise OrderRejected(self.say("sell_failed", why=e)) from None
        state = self._settled(order_id, self.FILL_WAIT)
        if not (state and state.done):
            state = self._cancel(order_id)
        if not same(state.filled, rest):
            self._put_back(share, stop, rest - state.filled, "", f"{reference}-stop")
            if state.filled or by_stop.filled:
                raise Unclear(self.say("sold_part", n=by_stop.filled + state.filled, all=order.shares, symbol=order.symbol))
            raise OrderRejected(self.say("sell_failed", why=""))
        price, fees = self._booked(order_id, state, share, rate, fee)
        if by_stop.filled:          # the stop sold a part before it was cancelled: one sale in the books
            by_stop_price, extra = self._booked(stop.id, by_stop, share, rate, 0.0)
            price, fees = (price * state.filled + by_stop_price * by_stop.filled) / order.shares, round(fees + extra, 2)
        return Fill(price=price, shares=float(order.shares), fees=fees, broker_ref=order_id)

    def _stand(self, share, shares, level, reference, like=None):
        """Places a stop and returns its number once it guards the shares, or has already sold. NotSent: there is certainly none."""
        order_id = self._place_stop(share, shares, level, reference, like)
        gone = None

        def ask():
            nonlocal gone
            if any(o.id == order_id and o.guards(shares) for o in self.open_orders(share)):
                return True
            state = self._state(order_id)
            gone = state.done and not state.filled
            return state.done
        if not self._until(ask, self.STOP_WAIT):
            raise Unclear(self.say("stuck", id=order_id))
        if gone:
            raise NotSent(self.say("refused", text=order_id))
        return order_id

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
                raise Unclear(self.say("sold_part", n=sold, all=shares, symbol=share.symbol))
            if name == "old":
                raise NotSent(why)
            return order_id
        raise self._unprotected(share, rest, why)

    def _put_back(self, share, stop, shares, why, reference):
        """After a sale that did not happen: the shares get their stop again, at the same level."""
        if not stop:
            raise self._unprotected(share, shares, why)
        try:
            self._stand(share, int(shares), stop.level, reference, stop)
        except (NotSent, Unclear) as e:
            raise self._unprotected(share, shares, f"{why} {e}".strip()) from None

    def set_stop(self, order):
        try:
            if not order.stop or not 0 < order.stop < math.inf:
                raise NotSent(self.say("no_stop"))
            share = self.share(order.symbol)
            level = share.rounded(Decimal(str(order.stop)) / Decimal(str(self._rate(share.ccy))))
            orders = self.open_orders(share)
            held = self.held(share)
        except (NotSent, Unclear) as e:
            raise OrderRejected(self.say("not_sent", why=e)) from None
        if not orders:
            if same(held, 0):
                raise OrderRejected(self.say("stop_fired", symbol=order.symbol))
            raise self._unprotected(share, held, "")
        if len(orders) > 1 or not orders[0].sell or not orders[0].stop:
            raise OrderRejected(self.say("other_orders", symbol=order.symbol))
        stop = orders[0]
        if same(level, stop.level):
            return
        if level < stop.level:
            raise OrderRejected(self.say("stop_lower", price=f"{stop.level:g} {share.ccy}"))
        stop_id = stop.id
        try:
            stop_id = self._change(share, stop, stop.shares, level, f"fw-{order.client_id}-stop")
        except NotSent as e:
            raise OrderRejected(self.say("stop_refused", why=e)) from None
        except Unprotected:
            raise
        except Unclear:
            pass                    # the level at the bank says whether it worked

        def ask():
            now = self.open_orders(share)
            if len(now) == 1 and same(now[0].level, level):
                return "stands"
            if not now and (state := self._state(stop_id)).done and state.filled:
                return "sold"
        found = self._until(ask, self.CANCEL_WAIT)
        if found == "sold":
            raise OrderRejected(self.say("stop_fired", symbol=order.symbol))
        if not found:
            raise Unclear(self.say("stuck", id=stop_id))


# ---------------------------------------------------------------- only one at a time

@contextlib.contextmanager
def turn(wait=True):
    """Keeps the renewal of a stop and an order apart, also between the server and the process of the AI. False: somebody else is busy."""
    with open(paths.ensure_private_file(paths.broker_lock_path(database.DB_PATH)), "rb") as f:
        try:
            system.lock(f, wait=wait)
        except BlockingIOError:
            yield False
        else:
            yield True
