"""An imitated Client Portal Gateway of Interactive Brokers (Web API v1) on 127.0.0.1, with a certificate of its own and invented shares.
Fields, answers, questions and limits follow the public documentation on interactivebrokers.com/docs/web-api; whether the real gateway
behaves like this has not been checked."""
import datetime as dt
import ipaddress
import os
import ssl
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tests.fake_bank import FakeBank

ACCOUNT = "DU0000001"
START = dt.datetime(2027, 1, 4, 15, 0, tzinfo=dt.timezone.utc)
RATE = 0.5                                     # euro for one dollar
SHARES = {                                     # contract: (ticker, exchange, currency, price)
    101: ("CCC", "NASDAQ", "USD", 200.0), 102: ("BBB B", "NYSE", "USD", 100.0), 103: ("AAA", "IBIS", "EUR", 50.0), 104: ("AAA", "FWB", "EUR", 50.0),
    105: ("TWO", "NYSE", "USD", 10.0), 106: ("TWO", "NASDAQ", "USD", 10.0)}
TEXTS = {"o0": "You are about to submit a stop order. Please be aware of the various stop order types available.\nAre you sure you want to submit this order?",
         "o163": 'The following order "{} 5 CCC NASDAQ.NMS @ 180.0" price exceeds \nthe Percentage constraint of 3%.\nAre you sure you want to submit this order?'}
LIMITS = {"/iserver/account/orders": 5, "/iserver/account/trades": 5, "/portfolio/accounts": 5, "/sso/validate": 60}


def certificate(days=3650, start=None):
    """(certificate, key) as PEM. An own one for each call."""
    key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "invented gateway")])
    start = start or dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(start).not_valid_after(start + dt.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("192.0.2.1"))]), False).sign(key, hashes.SHA256()))
    return (cert.public_bytes(serialization.Encoding.PEM).decode(),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())


class FakeIbkr(FakeBank):
    root = "/v1/api"

    def __init__(self, pem, key):
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "both.pem")
            with open(path, "w") as f:
                f.write(key + pem)
            self.tls.load_cert_chain(path)
        self.clock = lambda: 0.0             # the time of the test, for the limits
        self.too_fast, self._asked = [], {}
        self.status = {"authenticated": True, "competing": False, "connected": True, "message": ""}
        self.sso, self.wakes = True, True    # signed in at all; whether a trading session can be opened again
        self.accounts, self.paper, self.login, self.session = [ACCOUNT], True, {"LOGIN_TYPE": 2}, "s1"
        self.prices = {c: s[3] for c, s in SHARES.items()}
        self.positions, self.cash, self.orders, self.trades = {}, {"EUR": 50000.0, "USD": 50000.0}, [], []
        self.now = START
        self.open_from, self.open_to = dt.timedelta(hours=-1), dt.timedelta(hours=5)         # regular hours, seen from now
        self.rules = {}                      # differing rules of a contract
        self.fill = None                     # how many shares of the next orders are filled at once, None: all
        self.refuse = {}                     # "buy", "sell", "stop", "change" -> text of the refusal
        self.ask = {}                        # the same -> list of questions, one after the other
        self.answers = []                    # what was answered to questions
        self.hidden = 0                      # so many answers the list of orders is not complete yet
        self.forgets = set()                 # orders of an earlier session: 503
        self.slow_cancel = False
        self.child = "follows"               # what the stop does when its purchase is cancelled half way: "follows", "stays" or "never came"
        self.on_cancel = None
        self.fees_late = False
        self.oversold = False
        self._ids, self._waiting, self._listed = 1000, None, False
        super().__init__()

    def allowed(self, headers):
        return self.sso and bool(headers.get("User-Agent"))

    def sent(self, method="POST", path="/iserver/account/"):
        return [r[2] for r in self.requests if r[0] == method and r[1].startswith(path)]

    # --- state

    def add(self, conid, side, kind, qty, status="Submitted", price=None, ref=None, tif="GTC", placed=None, **more):
        self._ids += 1
        order = {"id": str(self._ids), "conid": conid, "side": side, "kind": kind, "qty": qty, "status": status, "price": price, "ref": ref, "tif": tif,
                 "filled": 0, "value": 0.0, "placed": placed or self.now, "parent": None, **more}
        self.orders.append(order)
        return order

    def hold(self, conid, qty, stop=None, **more):
        """Shares bought earlier, with their stop."""
        self.positions[conid] = self.positions.get(conid, 0) + qty
        return self.add(conid, "SELL", "STP", qty, "PreSubmitted", stop, **more) if stop else None

    def execute(self, order, qty, price=None):
        price = price or self.prices[order["conid"]]
        self.now += dt.timedelta(seconds=1)
        order["filled"] += qty
        order["value"] += qty * price
        if order["filled"] == order["qty"]:
            order["status"] = "Filled"
        self.positions[order["conid"]] = self.positions.get(order["conid"], 0) + (qty if order["side"] == "BUY" else -qty)
        self.oversold |= self.positions[order["conid"]] < 0
        ticker, exchange, _, _ = SHARES[order["conid"]]
        self.trades.append({"execution_id": f"e{len(self.trades)}", "symbol": ticker, "side": order["side"][0], "size": float(qty), "price": f"{price:,.2f}",
                            "order_ref": order["ref"], "commission": "1.25", "account": ACCOUNT, "accountCode": ACCOUNT, "sec_type": "STK", "conid": str(order["conid"]),
                            "listing_exchange": exchange, "order_id": int(order["id"]), "trade_time_r": int(self.now.timestamp() * 1000)})
        for child in self.orders:
            if child["parent"] == order["id"] and child["status"] == "Inactive":
                child["status"] = "PreSubmitted"

    def active(self, conid):
        return [o for o in self.orders if o["conid"] == conid and o["status"] not in ("Filled", "Cancelled")]

    def stops(self, conid):
        """What works or waits: (shares, level)."""
        return [(o["qty"], o["price"]) for o in self.active(conid) if o["kind"] == "STP"]

    # --- the interface

    def answer(self, method, path, query, body):
        if path in LIMITS:
            if path in self._asked and self.clock() - self._asked[path] < LIMITS[path]:
                self.too_fast.append(path)
            self._asked[path] = self.clock()
        if self._waiting and not path.startswith("/iserver/reply/"):
            self._waiting = None                 # documented: any other request gives the order up
        found = self._answer(method, path, query, body)
        return (200, found) if isinstance(found, (dict, list)) else found

    def _answer(self, method, path, query, body):
        if path == "/sso/validate":
            return {"USER_NAME": "invented", "RESULT": True, **self.login}
        if path == "/iserver/auth/status":
            return self.status
        if path == "/iserver/auth/ssodh/init":
            if self.wakes:
                self.status = {**self.status, "authenticated": True}
            return self.status
        if path == "/portfolio/accounts":
            self._listed = True
            return [{"id": a, "accountId": a, "currency": "EUR"} for a in self.accounts]
        if path.startswith("/portfolio"):
            return self._portfolio(path) if self._listed else (400, {"error": "Please query /portfolio/accounts first"})
        if path == "/trsrv/stocks":
            return {query["symbols"]: [{"name": "INVENTED", "assetClass": "STK", "contracts": [{"conid": c, "exchange": s[1], "isUS": s[2] == "USD"}
                                                                                               for c, s in SHARES.items() if s[0] == query["symbols"]]}]}
        if path == "/trsrv/secdef":
            ticker, exchange, ccy, _ = SHARES[int(query["conids"])]
            return {"secdef": [{"conid": int(query["conids"]), "currency": ccy, "listingExchange": exchange, "ticker": ticker, "assetClass": "STK"}]}
        if path == "/contract/trading-schedule":
            hours = {"opening": (self.now + self.open_from).timestamp(), "closing": (self.now + self.open_to).timestamp()}
            return {"exchange_time_zone": "US/Eastern", "schedules": {"20270104": {"extended_hours": [], "liquid_hours": [hours]}, "20270105": {"extended_hours": []}}}
        if not self.status["authenticated"]:
            return 401, ""
        if path == "/iserver/accounts":
            return {"accounts": self.accounts, "selectedAccount": self.accounts[0], "sessionId": self.session, "isPaper": self.paper}
        if path.startswith("/iserver/contract/"):
            conid = int(path.split("/")[3])
            return {"con_id": conid, "instrument_type": "STK", "currency": SHARES[conid][2], "symbol": SHARES[conid][0], "rules": {
                "canTradeAcctIds": [ACCOUNT], "error": None, "orderTypes": ["limit", "market", "stop"], "priceMagnifier": None, "increment": 0.01,
                "incrementRules": [{"lowerEdge": 0.0, "increment": 0.0001}, {"lowerEdge": 1.0, "increment": 0.01}], **self.rules.get(conid, {})}}
        if path == "/iserver/marketdata/snapshot":
            conid, first = int(query["conids"]), not any(r[1] == path for r in self.requests[:-1])
            return [{"conid": conid, **({} if first else {"31": f"C{self.prices[conid]:,.2f}", "6509": "DpB"})}]
        if path == "/iserver/account/orders":
            return self._list(query)
        if path == "/iserver/account/trades":
            return [{k: v for k, v in t.items() if not (self.fees_late and k == "commission")} for t in self.trades]
        if path.startswith("/iserver/account/order/status/"):
            return self._one(path.rsplit("/", 1)[1])
        if path.startswith("/iserver/reply/"):
            return self._reply(path.rsplit("/", 1)[1], body)
        _, _, _, account, what, *rest = path.split("/")
        if account not in self.accounts:
            return 500, {"error": "invalid account"}
        if what == "orders":
            return self._submit(body["orders"])
        return self._change(rest[0], body) if method == "POST" else self._cancel(rest[0])

    def _portfolio(self, path):
        if path.endswith("/ledger"):
            return {**{c: {"cashbalance": n, "currency": c} for c, n in self.cash.items()}, "BASE": {"cashbalance": 1.0, "currency": "BASE"}}
        return [{"position": float(n), "conid": str(c), "currency": SHARES[c][2], "description": SHARES[c][0], "secType": "STK"} for c, n in self.positions.items()]

    def _list(self, query):
        if query.get("force") == "true":
            return {"orders": [], "snapshot": False}
        if self.hidden:
            self.hidden -= 1
            return {"orders": [], "snapshot": False}
        kinds = {"STP": "Stop", "LMT": "Limit", "MKT": "Market"}
        return {"snapshot": True, "orders": [
            {"acct": ACCOUNT, "account": ACCOUNT, "conid": o["conid"], "orderId": int(o["id"]), "secType": "STK", "side": o["side"], "status": o["status"], "orderType": kinds.get(o["kind"], o["kind"]),
             "totalSize": float(o["qty"]), "filledQuantity": float(o["filled"]), "remainingQuantity": float(o["qty"] - o["filled"]), "order_ref": o["ref"], "timeInForce": o["tif"],
             **({"price": f"{o['price']:,.2f}"} if o["price"] and not o.get("bare") else {}), "orderDesc": f"Sell {o['qty']} {kinds.get(o['kind'])} {o['price'] or 0:,.2f}, GTC"}
            for o in self.orders if o["id"] not in self.forgets]}

    def _one(self, order_id):
        order = next((o for o in self.orders if o["id"] == order_id), None)
        if not order or order_id in self.forgets:
            return 503, {"error": "Service unavailable", "statusCode": 503}
        return {"order_id": int(order_id), "conid": order["conid"], "side": order["side"][0], "order_status": order["status"], "total_size": f"{order['qty']:.1f}",
                "cum_fill": f"{order['filled']:.1f}", "average_price": f"{order['value'] / order['filled']:,.2f}" if order["filled"] else None,
                "order_time": f"{order['placed']:%y%m%d%H%M%S}"}

    def _kind(self, tickets):
        return "buy" if tickets[0]["side"] == "BUY" else "stop" if tickets[0]["orderType"] == "STP" else "sell"

    def _asked_first(self, kind, go_on):
        """Runs go_on once all questions for this kind of order were answered with yes."""
        questions = list(self.ask.get(kind, []))

        def step():
            if not questions:
                return go_on()
            number, words = questions.pop(0) if isinstance(questions[0], tuple) else (questions[0], TEXTS.get(questions.pop(0), "Invented words."))
            self._waiting = (f"reply-{len(self.requests)}", step)
            return [{"id": self._waiting[0], "message": [words], "isSuppressed": False, "messageIds": [number]}]
        return step()

    def _reply(self, number, body):
        if not self._waiting or self._waiting[0] != number:
            return 503, {"error": "Service unavailable", "statusCode": 503}
        self.answers.append(body["confirmed"])
        step, self._waiting = self._waiting[1], None
        return step() if body["confirmed"] else {"error": "Order was not confirmed"}

    def _submit(self, tickets):
        kind = self._kind(tickets)
        if kind in self.refuse:
            return {"error": self.refuse[kind]}
        if any(t.get("cOID") and t["cOID"] in [o["ref"] for o in self.orders] for t in tickets):
            return {"error": "cOID was used already"}

        def go_on():
            made = []
            for ticket in tickets:
                if ticket.get("parentId") and self.child == "never came":
                    continue
                stop = ticket["orderType"] == "STP"
                made.append(self.add(ticket["conid"], ticket["side"], ticket["orderType"], ticket["quantity"], "PreSubmitted" if stop and len(tickets) == 1 else "Inactive" if stop else "Submitted",
                                     ticket.get("price"), ticket.get("cOID"), ticket["tif"], parent=made[0]["id"] if ticket.get("parentId") else None))
            first = made[0]
            if first["kind"] != "STP" and (amount := min(first["qty"], first["qty"] if self.fill is None else self.fill)):
                self.execute(first, amount)
            return [{"order_id": o["id"], "order_status": o["status"], "encrypt_message": "1"} for o in made]
        return self._asked_first(kind, go_on)

    def _change(self, order_id, body):
        order = next(o for o in self.orders if o["id"] == order_id)
        if "change" in self.refuse or order["status"] in ("Filled", "Cancelled"):
            return {"error": self.refuse.get("change", "Order is not active")}
        if any(body[k] != order[mine] for k, mine in (("conid", "conid"), ("side", "side"), ("orderType", "kind"), ("tif", "tif"))):
            return {"error": "only price and size may differ"}

        def go_on():
            order.update(price=body["price"], qty=body["quantity"])
            return [{"order_id": order_id, "order_status": order["status"], "encrypt_message": "1"}]
        return self._asked_first("change", go_on)

    def _cancel(self, order_id):
        order = next((o for o in self.orders if o["id"] == order_id), None)
        if self.on_cancel and order:
            hook, self.on_cancel = self.on_cancel, None
            hook(order)
        if not order or order["status"] in ("Filled", "Cancelled"):
            return {"error": f"OrderID {order_id} doesn't exist"}
        order["status"] = "PendingCancel" if self.slow_cancel else "Cancelled"
        for child in self.orders:
            if child["parent"] == order_id and child["status"] != "Filled" and (self.child == "follows" or not order["filled"]):
                child["status"] = "Cancelled"
        return {"msg": "Request was submitted", "order_id": int(order_id), "conid": order["conid"], "account": ACCOUNT}
