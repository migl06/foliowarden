#!/usr/bin/env python3
"""Tries the Saxo adapter with an own account in Saxo's SIMULATION (play money). Started by the user only, see docs/simulation.md.

    .venv/bin/python tools/saxo_check.py --symbol SAP.DE [--wait 10]

Asks for the 24-hour token without showing it and keeps it in memory only. The share must trade in euro and its exchange must be
open. Nothing of the app is read or written: no depot, no order log. Exit code 0 only if all four functions passed.
"""
import argparse
import getpass
import math
import os
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from broker import Order  # noqa: E402
from broker_adapters import saxo  # noqa: E402

FUNCTIONS = ("account", "place_order", "set_stop", "poll_fills")
PLAN = """This check talks to {base} and nothing else: Saxo's simulation, play money.
It will
  1. read cash and holdings of your simulation account,
  2. buy the smallest possible number of {symbol} with a stop 10 % below the price, move the stop up and sell again,
  3. buy the same once more with a stop just below the price, wait up to {wait:g} minutes until it sells, and read that sale,
  4. cancel and sell whatever is left of its own orders, also if something fails.
It stops before the first order if you already hold {symbol} or have an open order for it."""


class Failed(Exception):
    pass


class Check:
    def __init__(self, adapter, symbol, wait, say=print):
        self.adapter, self.symbol, self.wait, self.say = adapter, symbol, wait, say
        self.results = dict.fromkeys(FUNCTIONS, "not reached")
        self.share, self.ours = None, False

    def order(self, side, shares=None, price=None, stop=None):
        return Order(client_id=uuid.uuid4().hex, side=side, symbol=self.symbol, shares=shares, ref_price=price, stop=stop, ccy=None, run_id=0)

    def run(self):
        """{function: "ok" or what is missing}"""
        step = "account"
        try:
            self.account()
            step = "place_order"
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
        self.say(f"Cash {found['cash']:.2f} EUR, {len(found['positions'])} holdings.")
        self.results["account"] = "ok"

    def size(self):
        self.share = self.adapter.share(self.symbol)
        if self.share.ccy != "EUR":
            raise Failed(f"{self.symbol} trades in {self.share.ccy}: choose a share in euro")
        if not saxo._same(self.adapter.held(self.share), 0) or self.adapter.open_orders(self.share):
            raise Failed(f"you already hold {self.symbol} or have an open order for it: choose another share")
        details = self.share.details
        quote = saxo._part(self.adapter.client.get("/trade/v1/infoprices", Uic=self.share.uic, AssetType="Stock", FieldGroups="Quote"), "Quote")
        price = saxo._number(quote, "Ask", 0.0) or saxo._number(quote, "Mid", 0.0)
        if price <= 0:
            raise Failed("Saxo names no price for it: without a linked live account the simulation has prices for its own instruments only")
        least = max(saxo._number(details, "MinimumOrderValue", 0.0), saxo._number(saxo._part(details, "OrderSetting"), "MinOrderValue", 0.0))
        shares = max(1, math.ceil(saxo._number(details, "MinimumTradeSize", 0.0)), math.ceil(least / price))
        return shares, price

    def buy(self, shares, price, stop):
        self.ours = True
        self.say(f"Buying {shares} x {self.symbol} at about {price:g} EUR, stop {stop:.2f}.")
        fill = self.adapter.place_order(self.order("BUY", shares, price, stop))
        orders = self.adapter.open_orders(self.share)
        if len(orders) != 1 or not self.adapter._guards(orders[0], fill.shares):
            raise Failed("the purchase has no working stop at Saxo")
        self.say(f"Bought {fill.shares:g} at {fill.price:g} EUR, costs {fill.fees:g} EUR, one stop at {orders[0].get('Price')}.")
        if not saxo._same(fill.shares, shares):
            raise Failed(f"only {fill.shares:g} of {shares} were bought: try again or choose a share that is traded more")

    def raise_stop(self, level):
        before = saxo._number(self.adapter.open_orders(self.share)[0], "Price")
        self.adapter.set_stop(self.order("STOP", stop=level))
        after = saxo._number(self.adapter.open_orders(self.share)[0], "Price")
        if after <= before:
            raise Failed(f"the stop is still at {after:g}")
        self.say(f"Stop moved from {before:g} to {after:g}.")
        self.results["set_stop"] = "ok"

    def sell(self, shares):
        fill = self.adapter.place_order(self.order("SELL", float(shares)))
        if not self.empty():
            raise Failed("after the sale there are still shares or orders at Saxo")
        self.say(f"Sold {fill.shares:g} at {fill.price:g} EUR, costs {fill.fees:g} EUR, no order left.")
        self.results["place_order"] = "ok"

    def triggered(self, shares, price):
        since = saxo.datetime.now(saxo.timezone.utc).isoformat()
        self.buy(shares, price, price * 0.998)
        stop_id = str(self.adapter.open_orders(self.share)[0]["OrderId"])
        end = saxo._clock() + self.wait * 60
        self.say("Waiting for the stop to sell ...")
        while saxo._clock() < end:
            fill = next((f for f in self.adapter.poll_fills(since) if f.broker_ref == stop_id), None)
            if fill:
                if fill.symbol != self.symbol or not saxo._same(fill.shares, shares):
                    raise Failed(f"Saxo reports {fill.shares:g} x {fill.symbol} for the stop over {shares} x {self.symbol}")
                self.say(f"The stop sold {fill.shares:g} at {fill.price:g} EUR.")
                self.results["poll_fills"] = "ok"
                return
            saxo._sleep(10)
        raise Failed(f"the stop did not sell within {self.wait:g} minutes, so nothing could be read: try again with a longer --wait")

    def empty(self):
        return saxo._same(self.adapter.held(self.share), 0) and not self.adapter.open_orders(self.share)

    def clean_up(self):
        """Before the first purchase there was nothing of this share, so all of it is from here."""
        if not self.ours:
            return
        try:
            for order in self.adapter.open_orders(self.share):
                self.adapter._cancel(str(order["OrderId"]))
            held = self.adapter.held(self.share)
            if held >= 1:
                order_id, _ = self.adapter._place(self.adapter._body(self.share, "Sell", int(held), "Market", None, "DayOrder", f"fw-{uuid.uuid4().hex}"))
                self.adapter._settled(order_id, saxo.FILL_WAIT)
            left = not self.empty()
        except (Exception, KeyboardInterrupt) as e:
            self.say(f"Cleaning up failed: {str(e) or type(e).__name__}")
            left = True
        self.say(f"NOT CLEANED UP: look at {self.symbol} on Saxo's simulation page, sell it and cancel its orders." if left else "Cleaned up: no shares and no orders left.")


def main(argv=None, ask=input, secret=getpass.getpass):
    parser = argparse.ArgumentParser(description="Tries the Saxo adapter in Saxo's simulation (play money).")
    parser.add_argument("--symbol", required=True, help="a share in euro as the app names it, for example SAP.DE")
    parser.add_argument("--wait", type=float, default=10, help="minutes to wait until the second stop sells")
    args = parser.parse_args(argv)
    print(PLAN.format(base=saxo.BASE, symbol=args.symbol, wait=args.wait))
    if ask("Go on? Type yes: ").strip().lower() != "yes":
        print("Nothing was sent.")
        return 1
    results = Check(saxo.Saxo(secret("24-hour token (stays hidden): ")), args.symbol, args.wait).run()
    print()
    for name in FUNCTIONS:
        print(f"{name:12} {results[name]}")
    if any(r != "ok" for r in results.values()):
        print("\nNot passed. TESTED in backend/broker_adapters/saxo.py stays \"fake\".")
        return 1
    print("\nAll four passed. Prices in other currencies than the euro were not part of it.\n"
          "What to change now: docs/simulation.md, \"Saxo's simulation\".")
    return 0


if __name__ == "__main__":
    sys.exit(main())
