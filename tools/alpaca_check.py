#!/usr/bin/env python3
"""Tries the Alpaca adapter with an own PAPER account (play money). Started by the user only, see docs/simulation.md.

    .venv/bin/python tools/alpaca_check.py --symbol KO [--wait 10]

Asks for both keys without showing them and keeps them in memory only. The US exchange must be open. All amounts are in dollars.
Nothing of the app is read or written: no depot, no order log. Exit code 0 only if all four functions passed.
"""
import argparse
import getpass
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import broker_check  # noqa: E402  (first: it makes the backend importable)

from broker_adapters import alpaca  # noqa: E402


class Check(broker_check.Check):
    bank = alpaca
    name, what, account_name, ccy = "Alpaca", "Alpaca's paper trading", "paper account", "USD"
    address = f"{alpaca.BASE} and {alpaca.PRICES} (prices)"

    def size(self):
        is_open, seconds = self.adapter.market()
        if not is_open:
            opens = (datetime.now().astimezone() + timedelta(seconds=seconds)).strftime("%Y-%m-%d %H:%M")
            raise broker_check.Failed(f"the US exchange is CLOSED, so nothing was ordered. It opens on {opens} (time of this computer): start the check again then")
        return 1, self.adapter.price(self.share)

    def moved(self, before, after):
        return " by replacing the order" if after.raw.get("replaces") == before.id else " by cancelling it and placing it anew: Alpaca refused to replace it"


def main(argv=None, ask=input, secret=getpass.getpass):
    parser = argparse.ArgumentParser(description="Tries the Alpaca adapter in a paper account (play money).")
    parser.add_argument("--symbol", required=True, help="a US share that is traded a lot, for example KO")
    parser.add_argument("--wait", type=float, default=10, help="minutes to wait until the second stop sells")
    args = parser.parse_args(argv)
    code = broker_check.run(Check, lambda: alpaca.Alpaca([secret("Key of the paper account (stays hidden): "), secret("Secret (stays hidden): ")], rate=1.0),
                            args.symbol, args.wait, ask, "\nAll amounts are in dollars. The US exchange must be open.\n")
    if code == 0:
        print("\nAll four passed. Not part of it: converting to euro, and renewing a stop before its 90 days are over.\n"
              "What to change now: docs/simulation.md, \"Alpaca's paper account\".")
    return code


if __name__ == "__main__":
    sys.exit(main())
