#!/usr/bin/env python3
"""Tries the Interactive Brokers adapter with an own PAPER account (play money). Started by the user only, see docs/simulation.md.

    .venv/bin/python tools/ibkr_check.py --save-certificate
    .venv/bin/python tools/ibkr_check.py --symbol KO [--price 70] [--wait 10]

IBKR's gateway must run on this computer, signed in with the user name of the paper account. The first line notes the certificate by
which the app recognises the gateway from then on, in `ibkr_gateway.pem` in the data folder. Nothing else of the app is read or
written: no depot, no order log. Exit code 0 only if all four functions passed.
"""
import argparse
import hashlib
import os
import ssl
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import broker_check  # noqa: E402  (first: it makes the backend importable)

import database  # noqa: E402
import paths  # noqa: E402
import system  # noqa: E402
from broker_adapters import ibkr  # noqa: E402

CURRENCIES = {"": "USD", ".SW": "CHF", ".CO": "DKK", ".ST": "SEK"}          # all others: EUR


class Check(broker_check.Check):
    bank = ibkr
    name, what, account_name = "IBKR", "the gateway of Interactive Brokers on this computer, which passes it on to your paper account", "paper account"
    asked_price = None

    def size(self):
        is_open, seconds = self.adapter.market(self.share)
        if not is_open:
            opens = "" if seconds is None else f" It opens on {(datetime.now().astimezone() + timedelta(seconds=seconds)).strftime('%Y-%m-%d %H:%M')} (time of this computer): start the check again then"
            raise broker_check.Failed(f"the exchange of {self.symbol} is CLOSED, so nothing was ordered.{opens}")
        try:
            return 1, self.asked_price or self.adapter.price(self.share)
        except ibkr.NotSent:
            raise broker_check.Failed(f"IBKR names no price for {self.symbol}, which needs a subscription. Look it up and add it: --price 70") from None

    def empty(self):
        """IBKR shows a sale in the holdings a little later."""
        return bool(self.adapter._until(super().empty, 20))


def save_certificate(path, ask):
    """Notes the certificate the gateway shows. Until then nobody can tell it from another program on the same port, so the user compares."""
    try:
        port = ibkr.port()
        pem = ssl.get_server_certificate((ibkr.HOST, port), timeout=ibkr.CONNECT_WAIT)
    except (OSError, ValueError, ibkr.NotSent) as e:
        print(f"No certificate from {ibkr.HOST}: {e or type(e).__name__}. Is the gateway running?")
        return 1
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest().upper()
    print(f"The gateway on {ibkr.HOST}, port {port}, shows the certificate with this SHA-256 fingerprint:\n"
          f"  {':'.join(digest[i:i + 2] for i in range(0, 64, 2))}\n"
          f"Compare it with the one your browser shows for https://localhost:{port} (padlock or warning, then the certificate).")
    if os.path.exists(path):
        with open(path, encoding="ascii", errors="replace") as f:
            if f.read().strip() == pem.strip():
                print("It is the one that is saved already.")
                return 0
        print("ANOTHER one is saved. That is normal only if you installed the gateway again or gave it a new certificate.")
    if ask("Is it the same? Type yes to save it: ").strip().lower() != "yes":
        print("Nothing was saved.")
        return 1
    with open(system.create_private(new := f"{path}.{os.getpid()}"), "w", encoding="ascii") as f:
        f.write(pem)
    system.replace(new, path)
    print(f"Saved in {path}.")
    return 0


def main(argv=None, ask=input):
    parser = argparse.ArgumentParser(description="Tries the Interactive Brokers adapter in a paper account (play money).")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--save-certificate", action="store_true", help="once: note the certificate of the gateway")
    what.add_argument("--symbol", help="a share that is traded a lot, for example KO or SAP.DE")
    parser.add_argument("--price", type=float, help="its price, if IBKR names none")
    parser.add_argument("--wait", type=float, default=10, help="minutes to wait until the second stop sells")
    args = parser.parse_args(argv)
    if args.save_certificate:
        return save_certificate(paths.ibkr_certificate_path(database.DB_PATH), ask)
    if args.price is not None and not 0 < args.price < 1e6:
        parser.error("--price must be above 0")
    try:
        address = f"{ibkr.HOST}, port {ibkr.port()},"
    except ibkr.NotSent as e:
        print(e)
        return 1
    ccy = CURRENCIES.get(args.symbol[args.symbol.index("."):] if "." in args.symbol else "", "EUR")
    check = type("Check", (Check,), {"asked_price": args.price, "ccy": ccy, "address": address})
    code = broker_check.run(check, lambda: ibkr.Ibkr(only=ccy), args.symbol, args.wait, ask,
                            f"\nAll amounts are in {ccy}, and the account needs cash in {ccy}. The exchange must be open. It takes some minutes: IBKR allows few requests.\n")
    if code == 0:
        print("\nAll four passed. Not part of it: converting to euro, a purchase filled in part, and renewing a stop before its quarter ends.\n"
              "What to change now: docs/simulation.md, \"Interactive Brokers' paper account\".")
    return code


if __name__ == "__main__":
    sys.exit(main())
