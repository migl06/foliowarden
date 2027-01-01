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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import broker_check  # noqa: E402  (first: it makes the backend importable)

from broker_adapters import saxo  # noqa: E402
from broker_adapters.common import number, part  # noqa: E402


class Check(broker_check.Check):
    bank = saxo
    name, what, account_name, address = "Saxo", "Saxo's simulation", "simulation account", saxo.BASE

    def size(self):
        details = self.share.details
        quote = part(self.adapter.client.get("/trade/v1/infoprices", Uic=self.share.uic, AssetType="Stock", FieldGroups="Quote"), "Quote")
        price = number(quote, "Ask", 0.0) or number(quote, "Mid", 0.0)
        if price <= 0:
            raise broker_check.Failed("Saxo names no price for it: without a linked live account the simulation has prices for its own instruments only")
        least = max(number(details, "MinimumOrderValue", 0.0), number(part(details, "OrderSetting"), "MinOrderValue", 0.0))
        shares = max(1, math.ceil(number(details, "MinimumTradeSize", 0.0)), math.ceil(least / price))
        return shares, price


def main(argv=None, ask=input, secret=getpass.getpass):
    parser = argparse.ArgumentParser(description="Tries the Saxo adapter in Saxo's simulation (play money).")
    parser.add_argument("--symbol", required=True, help="a share in euro as the app names it, for example SAP.DE")
    parser.add_argument("--wait", type=float, default=10, help="minutes to wait until the second stop sells")
    args = parser.parse_args(argv)
    code = broker_check.run(Check, lambda: saxo.Saxo(secret("24-hour token (stays hidden): ")), args.symbol, args.wait, ask)
    if code == 0:
        print("\nAll four passed. Prices in other currencies than the euro were not part of it.\n"
              "What to change now: docs/simulation.md, \"Saxo's simulation\".")
    return code


if __name__ == "__main__":
    sys.exit(main())
