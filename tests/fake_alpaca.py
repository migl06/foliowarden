"""An imitated Alpaca (Trading API v2, paper) on 127.0.0.1 with invented shares. Fields, status codes and the order of events follow
the public documentation on docs.alpaca.markets; whether the real paper account behaves like this has not been checked."""
from datetime import datetime, timedelta, timezone

from tests.fake_bank import FakeBank

KEYS = ("invented-key", "invented-secret")
PRICES = {"CCC": 200.0, "BBB.B": 100.0, "DDD": 50.0}       # dollars
RATE = 0.5                                                   # euro for one dollar
OPEN = ("new", "accepted", "held", "partially_filled", "pending_cancel", "pending_replace", "pending_new")


def iso(when):
    return when.isoformat().replace("+00:00", "Z")


class FakeAlpaca(FakeBank):
    def __init__(self):
        self.now = datetime(2027, 1, 4, 15, 0, tzinfo=timezone.utc)
        self.prices, self.orders, self.positions = dict(PRICES), [], {}
        self.cash, self.currency, self.keys, self.blocked = 50000.0, "USD", KEYS, False
        self.is_open, self.opens_in = True, timedelta(hours=17)
        self.fill = None             # how many shares of the next orders are filled at once, None: all
        self.refuse = {}             # "buy", "sell", "stop", "patch", "leg" or "cancel" -> message of a 422
        self.oto_can_be_replaced = False
        self.replacing_renews = True        # the new order gets 90 days of its own
        self.replacing_fails = False        # the answer is a success, then the new order is rejected
        self.slow_cancel = False            # stays at pending_cancel
        self.on_cancel = self.on_stop = None        # called with the order before it is cancelled / when it was taken
        self.most_stops = 0          # the most stops that worked at the same time for one share
        self.oversold = False        # an order of sale without shares would open a short position
        self._ids = 0
        super().__init__()

    def allowed(self, headers):
        return (headers.get("APCA-API-KEY-ID"), headers.get("APCA-API-SECRET-KEY")) == self.keys

    def sent(self, method, path="/v2/orders"):
        return [r[2] for r in self.requests if r[0] == method and r[1].startswith(path)]

    # --- state

    def add(self, symbol, side, kind, qty, status="new", **more):
        self._ids += 1
        self.now += timedelta(seconds=1)
        order = {"id": f"id-{self._ids}", "client_order_id": f"auto-{self._ids}", "created_at": iso(self.now), "submitted_at": iso(self.now),
                 "expires_at": iso(self.now + timedelta(days=90)), "symbol": symbol, "asset_class": "us_equity", "side": side, "type": kind, "order_type": kind,
                 "qty": str(qty), "filled_qty": "0", "filled_avg_price": None, "filled_at": None, "limit_price": None, "stop_price": None, "status": status,
                 "order_class": "", "replaced_by": None, "replaces": None, "legs": None, "time_in_force": "gtc", **more}
        self.orders.append(order)
        self._count(symbol)
        return order

    def _count(self, symbol):
        self.most_stops = max(self.most_stops, sum(o["symbol"] == symbol and o["type"] == "stop" and o["status"] in ("new", "accepted") for o in self.orders))

    def hold(self, symbol, qty, stop=None, **more):
        """Shares bought earlier, with their stop."""
        self.positions[symbol] = self.positions.get(symbol, 0) + qty
        self.add(symbol, "buy", "limit", qty, "filled", filled_qty=str(qty), filled_avg_price=str(self.prices[symbol]), filled_at=iso(self.now))
        return self.add(symbol, "sell", "stop", qty, stop_price=f"{stop:.2f}", **more) if stop else None

    def execute(self, order, qty, price=None):
        price, before = price or self.prices[order["symbol"]], float(order["filled_qty"])
        value = before * float(order["filled_avg_price"] or 0) + qty * price
        filled = before + qty
        self.now += timedelta(seconds=1)
        order.update(filled_qty=f"{filled:g}", filled_avg_price=str(value / filled), filled_at=iso(self.now), status="filled" if filled == float(order["qty"]) else "partially_filled")
        self.positions[order["symbol"]] = self.positions.get(order["symbol"], 0) + (qty if order["side"] == "buy" else -qty)
        self.oversold |= self.positions[order["symbol"]] < 0
        if order["status"] == "filled":
            for leg in self._legs(order):
                if leg["status"] == "held":
                    leg["status"] = "new"
                    self._count(leg["symbol"])

    def _legs(self, order):
        return [o for o in self.orders if o.get("_parent") == order["id"]]

    def stops(self, symbol):
        """What works or waits: (shares, level)."""
        return [(float(o["qty"]), float(o["stop_price"])) for o in self.orders if o["symbol"] == symbol and o["type"] == "stop" and o["status"] in OPEN]

    def open(self, symbol):
        return [o for o in self.orders if o["symbol"] == symbol and o["status"] in OPEN]

    def find(self, order_id):
        return next((o for o in self.orders if o["id"] == order_id), None)

    # --- the interface

    def _shown(self, order, nested=False):
        shown = {k: v for k, v in order.items() if k[0] != "_"}
        return {**shown, "legs": [self._shown(leg) for leg in self._legs(order)] or None} if nested else shown

    def answer(self, method, path, query, body):
        if path.startswith("/v2/orders"):
            return {"GET": self._get, "POST": self._post, "PATCH": self._patch, "DELETE": self._delete}[method](path, query, body)
        if path == "/v2/account":
            return 200, {"cash": str(self.cash), "currency": self.currency, "status": "ACTIVE", "trading_blocked": self.blocked}
        if path == "/v2/positions":
            return 200, [{"symbol": s, "qty": str(n), "side": "long" if n > 0 else "short", "asset_class": "us_equity"} for s, n in self.positions.items() if n]
        if path == "/v2/clock":
            return 200, {"timestamp": iso(self.now), "is_open": self.is_open, "next_open": iso(self.now + self.opens_in), "next_close": iso(self.now)}
        if path.startswith("/v2/assets/"):
            name = path.rsplit("/", 1)[1]
            if name in self.prices:
                return 200, {"symbol": name, "class": "us_equity", "status": "active", "tradable": name != "DDD"}
        if path.startswith("/v2/stocks/"):
            return 200, {"trade": {"p": self.prices[path.split("/")[3]], "t": iso(self.now)}}
        return 404, {"code": 40410000, "message": "not found"}

    def _get(self, path, query, body):
        if path == "/v2/orders":
            rows = [o for o in reversed(self.orders) if (query["status"] == "all" or (o["status"] in OPEN) == (query["status"] == "open"))
                    and query.get("symbols") in (None, o["symbol"]) and query.get("side") in (None, o["side"])
                    and o["submitted_at"] > query.get("after", "")]
            if query.get("before_order_id"):
                rows = rows[[o["id"] for o in rows].index(query["before_order_id"]) + 1:]
            return 200, [self._shown(o) for o in rows[:int(query["limit"])]]
        if path == "/v2/orders:by_client_order_id":
            order = next((o for o in self.orders if o["client_order_id"] == query["client_order_id"]), None)
        else:
            order = self.find(path.rsplit("/", 1)[1])
        return (200, self._shown(order, query.get("nested") == "true")) if order else (404, {"code": 40410000, "message": "order not found"})

    def _post(self, path, query, body):
        symbol, side, kind, qty = body["symbol"], body["side"], body["type"], int(body["qty"])
        if any(o["client_order_id"] == body["client_order_id"] for o in self.orders):
            return 422, {"code": 40010001, "message": "client_order_id must be unique"}
        key = "stop" if kind == "stop" else side
        if key in self.refuse:
            return 422, {"code": 42210000, "message": self.refuse[key]}
        taken = sum(float(o["qty"]) - float(o["filled_qty"]) for o in self.open(symbol) if o["side"] == "sell")
        if side == "sell" and self.positions.get(symbol, 0) > 0 and qty > self.positions[symbol] - taken:
            return 403, {"code": 40310000, "message": "insufficient qty available for order"}
        order = self.add(symbol, side, kind, qty, "new" if self.is_open else "accepted", client_order_id=body["client_order_id"], limit_price=body.get("limit_price"),
                         stop_price=body.get("stop_price"), order_class=body.get("order_class", ""), time_in_force=body["time_in_force"])
        if body.get("stop_loss") and "leg" not in self.refuse:
            self.add(symbol, "sell", "stop", qty, "held", stop_price=body["stop_loss"]["stop_price"], order_class="oto", _parent=order["id"])
        if kind == "stop":
            self.oversold |= self.positions.get(symbol, 0) <= 0
            if self.on_stop:
                self.on_stop(order)
        elif self.is_open and (amount := min(qty, qty if self.fill is None else self.fill)):
            self.execute(order, amount)
        return 200, self._shown(order, nested=True)

    def _patch(self, path, query, body):
        old = self.find(path.rsplit("/", 1)[1])
        if not old or old["status"] != "new":
            return 422, {"code": 42210000, "message": "order is not open"}
        if "patch" in self.refuse or (old["order_class"] == "oto" and not self.oto_can_be_replaced):
            return 422, {"code": 42210000, "message": self.refuse.get("patch", "only simple orders can be replaced at this time")}
        if self.replacing_fails:
            return 200, self._shown(self.add(old["symbol"], "sell", "stop", old["qty"], "rejected", replaces=old["id"], client_order_id=body["client_order_id"]))
        old["status"] = "replaced"
        new = self.add(old["symbol"], "sell", "stop", body.get("qty", old["qty"]), replaces=old["id"], stop_price=body["stop_price"], order_class=old["order_class"],
                       client_order_id=body["client_order_id"], **({} if self.replacing_renews else {"expires_at": old["expires_at"]}))
        old["replaced_by"] = new["id"]
        return 200, self._shown(new)

    def _delete(self, path, query, body):
        order = self.find(path.rsplit("/", 1)[1])
        if self.on_cancel and order:
            hook, self.on_cancel = self.on_cancel, None
            hook(order)
        if not order or order["status"] not in OPEN or "cancel" in self.refuse:
            return 422, {"code": 42210000, "message": "order is not cancelable"}
        order["status"] = "pending_cancel" if self.slow_cancel else "canceled"
        for leg in self._legs(order):
            if leg["status"] in OPEN:
                leg["status"] = "canceled"
        return 204, ""
