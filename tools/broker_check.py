"""The check of a broker adapter with an own account of play money, the same for every bank. Started through `saxo_check.py`,
`alpaca_check.py` or `ibkr_check.py`, by the user only, see docs/simulation.md. A bank adds what it does differently in a subclass of `Check`.

Nothing of the app is read or written: no depot, no order log.
"""
import os
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from broker import Order  # noqa: E402
from broker_adapters.common import same  # noqa: E402

FUNCTIONS = ("account", "place_order", "set_stop", "poll_fills")
PLAN = """This check talks to {address} and nothing else: {what}, play money.
It will
  1. read cash and holdings of your {account},
  2. buy the smallest possible number of {symbol} with a stop 10 % below the price, move the stop up and sell again,
  3. buy the same once more with a stop just below the price, wait up to {wait:g} minutes until it sells, and read that sale,
  4. cancel and sell whatever is left of its own orders, also if something fails.
It stops before the first order if you already hold {symbol} or have an open order for it."""


class Failed(Exception):
    pass


class Check:
    bank = None             # the module of the adapter
    name, what, account_name, address, ccy = "", "", "", "", "EUR"

    def __init__(self, adapter, symbol, wait, say=print):
        self.adapter, self.symbol, self.wait, self.say = adapter, symbol, wait, say
        self.results = dict.fromkeys(FUNCTIONS, "not reached")
        self.share, self.ours = None, False

    # --- what differs from bank to bank

    def size(self):
        """(smallest number of shares, price) for self.share. Raises Failed if it cannot be tried now."""
        raise NotImplementedError

    def moved(self, before, after):
        """Something worth telling about how the stop was moved."""
        return ""

    # --- the steps

    def order(self, side, shares=None, price=None, stop=None):
        return Order(client_id=uuid.uuid4().hex, side=side, symbol=self.symbol, shares=shares, ref_price=price, stop=stop, ccy=None, run_id=0)

    def run(self):
        """{function: "ok" or what is missing}"""
        step = "account"
        try:
            self.account()
            step = "place_order"
            self.share = self.adapter.share(self.symbol)
            if self.share.ccy != self.ccy:
                raise Failed(f"{self.symbol} trades in {self.share.ccy}: choose a share in {self.ccy}")
            if not same(self.adapter.held(self.share), 0) or self.adapter.open_orders(self.share):
                raise Failed(f"you already hold {self.symbol} or have an open order for it: choose another share")
            shares, price = self.size()
            self.buy(shares, price, price * 0.9)
            step = "set_stop"
            self.raise_stop(price * 0.92)
            step = "place_order"
            self.sell(shares)
            step = "poll_fills"
            self.triggered(shares, price)
        except (Exception, KeyboardInterrupt) as e:
            self.results[step] = f"FAILED: {str(e) or type(e).__name__}"
        finally:
            self.clean_up()
        return self.results

    def account(self):
        found = self.adapter.account()
        self.say(f"Cash {found['cash']:.2f} {self.ccy}, {len(found['positions'])} holdings.")
        self.results["account"] = "ok"

    def buy(self, shares, price, stop):
        self.ours = True
        self.say(f"Buying {shares} x {self.symbol} at about {price:g} {self.ccy}, stop {stop:.2f}.")
        fill = self.adapter.place_order(self.order("BUY", shares, price, stop))
        orders = self.adapter.open_orders(self.share)
        if len(orders) != 1 or not orders[0].guards(fill.shares):
            raise Failed(f"the purchase has no working stop at {self.name}")
        self.say(f"Bought {fill.shares:g} at {fill.price:g} {self.ccy}, costs {fill.fees:g} {self.ccy}, one stop at {orders[0].level:g}.")
        if not same(fill.shares, shares):
            raise Failed(f"only {fill.shares:g} of {shares} were bought: try again or choose a share that is traded more")

    def raise_stop(self, level):
        before = self.adapter.open_orders(self.share)[0]
        self.adapter.set_stop(self.order("STOP", stop=level))
        after = self.adapter.open_orders(self.share)[0]
        if after.level <= before.level:
            raise Failed(f"the stop is still at {after.level:g}")
        self.say(f"Stop moved from {before.level:g} to {after.level:g}{self.moved(before, after)}.")
        self.results["set_stop"] = "ok"

    def sell(self, shares):
        fill = self.adapter.place_order(self.order("SELL", float(shares)))
        if not self.empty():
            raise Failed(f"after the sale there are still shares or orders at {self.name}")
        self.say(f"Sold {fill.shares:g} at {fill.price:g} {self.ccy}, costs {fill.fees:g} {self.ccy}, no order left.")
        self.results["place_order"] = "ok"

    def triggered(self, shares, price):
        since = self.bank.datetime.now(self.bank.timezone.utc).isoformat()
        self.buy(shares, price, price * 0.998)
        stop_id = self.adapter.open_orders(self.share)[0].id
        end = self.bank._clock() + self.wait * 60
        self.say("Waiting for the stop to sell ...")
        while self.bank._clock() < end:
            fill = next((f for f in self.adapter.poll_fills(since) if f.broker_ref == stop_id), None)
            if fill:
                if fill.symbol != self.symbol or not same(fill.shares, shares):
                    raise Failed(f"{self.name} reports {fill.shares:g} x {fill.symbol} for the stop over {shares} x {self.symbol}")
                self.say(f"The stop sold {fill.shares:g} at {fill.price:g} {self.ccy}.")
                self.results["poll_fills"] = "ok"
                return
            self.bank._sleep(10)
        raise Failed(f"the stop did not sell within {self.wait:g} minutes, so nothing could be read: try again with a longer --wait")

    def empty(self):
        return same(self.adapter.held(self.share), 0) and not self.adapter.open_orders(self.share)

    def clean_up(self):
        """Before the first purchase there was nothing of this share, so all of it is from here."""
        if not self.ours:
            return
        try:
            for order in self.adapter.open_orders(self.share):
                self.adapter._cancel(order.id)
            held = self.adapter.held(self.share)
            if held >= 1:
                order_id = self.adapter._place_market_sale(self.share, int(held), f"fw-{uuid.uuid4().hex}")
                self.adapter._settled(order_id, self.adapter.FILL_WAIT)
            left = not self.empty()
        except (Exception, KeyboardInterrupt) as e:
            self.say(f"Cleaning up failed: {str(e) or type(e).__name__}")
            left = True
        self.say(f"NOT CLEANED UP: look at {self.symbol} on the page of your {self.account_name}, sell it and cancel its orders." if left
                 else "Cleaned up: no shares and no orders left.")


def run(check, make_adapter, symbol, wait, ask, more=""):
    """The whole check on the command line. make_adapter asks for the access, after the user's yes. Exit code 0 only if all passed."""
    print(PLAN.format(address=check.address, what=check.what, account=check.account_name, symbol=symbol, wait=wait) + more)
    if ask("Go on? Type yes: ").strip().lower() != "yes":
        print("Nothing was sent.")
        return 1
    results = check(make_adapter(), symbol, wait).run()
    print()
    for name in FUNCTIONS:
        print(f"{name:12} {results[name]}")
    if any(r != "ok" for r in results.values()):
        print(f"\nNot passed. TESTED in backend/{check.bank.__name__.replace('.', '/')}.py stays \"fake\".")
        return 1
    return 0
