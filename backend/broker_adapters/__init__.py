"""Adapters to a real bank / broker for the live book. Shipped is `saxo`, for Saxo's simulation only and not tested there yet.
For another broker write your own.

A file `backend/broker_adapters/<name>.py` defines a class and exports it as `ADAPTER`, and says in `TESTED` how it was tested:

    from broker import Fill, OrderRejected

    class MyBroker:
        def place_order(self, order) -> Fill:
            # BUY : buy order.shares whole shares and place the protective stop order.stop AT THE BROKER together with it
            #       (a BUY without a working stop must not be executed: raise OrderRejected).
            # SELL: cancel the stop for that position, sell order.shares (the whole position). Fill completely or raise.
            # Return the REAL fill (price, shares, fees in EUR, broker_ref). Raise OrderRejected only if NOTHING was executed;
            # any other exception is treated as "outcome unknown" and stops the sim jobs until you checked the account.
            ...
        def set_stop(self, order) -> None:
            # move the existing stop order of order.symbol to order.stop (only upwards)
            ...
        def poll_fills(self, since) -> list[Fill]:
            # executions since `since` (ISO time) that were not ordered through place_order: triggered stop orders.
            # Fill(price=..., shares=..., fees=..., broker_ref=<unique id>, symbol=<same symbol name as the ledger>, ts=<ISO time>)
            ...
        def account(self) -> dict:
            # {"cash": float, "positions": {symbol: shares}} as the broker reports it (used to reconcile with the ledger)
            ...

    ADAPTER = MyBroker
    TESTED = "fake"

TESTED is one of
    "fake"        only against imitated answers, as in the project's tests
    "simulation"  all four functions passed against the bank's test system or a paper account
    "real"        it has also carried out real orders
Without it, or with anything else, the adapter counts as not tested. `broker.py go-live` and every real order refuse "fake" and
not tested; the dry run works with all of them. Raise it only after such a test, never to get past the refusal.

Keep credentials out of the repo (environment variable or a 0600 file under data/). Test against the broker's sandbox/paper
account first; `broker.py setup` starts in a dry run in which place_order is never called.
"""
