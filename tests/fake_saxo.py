"""An imitated Saxo server on 127.0.0.1 with invented shares. Fields, status codes and the order of events follow the public
documentation on developer.saxo; whether the real simulation behaves like this has not been checked."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

TOKEN = "invented"
ROOT = "/sim/openapi"
PRICES = {"CCC": 100.0, "BBB": 200.0}      # in the currency of the share
RATE = 0.5                                  # euro for one dollar


def refusal(code, text="No"):
    return {"ErrorInfo": {"ErrorCode": code, "Message": text}}


class FakeSaxo:
    def __init__(self):
        self.shares = {1: self._share("CCC:xetr", "EUR"), 2: self._share("BBB:xnys", "USD"), 3: self._share("CCCX:xetr", "EUR")}
        self.orders, self.log, self.positions, self.requests = {}, [], [], []
        self.cash, self.currency, self.token = 5000.0, "EUR", TOKEN
        self.fill = None             # how many shares of the next orders are filled at once, None: all
        self.refuse = {}             # "Buy", "Sell" or "Stop" -> error code for new orders
        self.cascade = True          # cancelling a purchase takes its stop along
        self.market_open = True
        self.next_answers = []       # [(method, start of the path, answer)]: a dict/str/bytes with its status, "cut" or "cut after"
        self.on_cancel = None        # called with the order before it is cancelled
        self.page = None             # entries per page
        self._ids = 1000
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def serve(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = unquote(url.path).removeprefix(ROOT)
                outer.requests.append((self.command, path, json.loads(raw) if raw else query, dict(self.headers)))
                special = next((a for a in outer.next_answers if a[0] == self.command and path.startswith(a[1])), None)
                if special:
                    outer.next_answers.remove(special)
                    if special[2] == "cut":
                        self.close_connection = True
                        return self.connection.close()
                if special and special[2] != "cut after":
                    status, data, *headers = special[2]
                    return self.reply(status, data, dict(*headers))
                if self.headers.get("Authorization") != f"Bearer {outer.token}":
                    return self.reply(401, "")
                status, data = outer.answer(self.command, path, query, json.loads(raw) if raw else {})
                if special:
                    self.close_connection = True
                    return self.connection.close()
                self.reply(status, data)

            def reply(self, status, data, headers=None):
                blob = data.encode() if isinstance(data, str) else json.dumps(data).encode()
                self.send_response(status)
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(blob)))
                self.end_headers()
                self.wfile.write(blob)

            do_GET = do_POST = do_PATCH = do_DELETE = serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def sent(self, method, path="/trade/v2/orders"):
        """Bodies or queries of the requests to exactly this path."""
        return [r[2] for r in self.requests if r[0] == method and (r[1] == path or method == "DELETE" and r[1].startswith(path))]

    # --- state

    @staticmethod
    def _share(symbol, ccy):
        return {"Symbol": symbol, "CurrencyCode": ccy, "AssetType": "Stock", "IsTradable": True, "Format": {"Decimals": 2},
                "SupportedOrderTypes": ["Limit", "Market", "StopIfTraded", "StopLimit"],
                "SupportedOrderTypeSettings": [{"OrderType": t, "DurationTypes": ["DayOrder", "GoodTillCancel"]} for t in ("Limit", "Market", "StopIfTraded")],
                "TickSizeScheme": {"DefaultTickSize": 0.05, "Elements": [{"HighPrice": 50, "TickSize": 0.01}]}}

    def _price(self, uic):
        return PRICES.get(self.shares[uic]["Symbol"].split(":")[0], 10.0)

    def _rate(self, uic):
        return 1.0 if self.shares[uic]["CurrencyCode"] == "EUR" else RATE

    def _form(self, uic):
        return {"Symbol": self.shares[uic]["Symbol"], "Currency": self.shares[uic]["CurrencyCode"]}

    def note(self, order, status, sub="Confirmed", **more):
        self.log.append({"LogId": str(len(self.log) + 1), "ActivityTime": f"2027-01-04T10:00:{len(self.log) % 60:02d}.000000Z", "OrderId": order["OrderId"],
                         "Amount": order["Amount"], "AssetType": "Stock", "BuySell": order["BuySell"], "OrderType": order["OpenOrderType"], "Uic": order["Uic"],
                         "ExternalReference": order["ExternalReference"], "Status": status, "SubStatus": sub, "DisplayAndFormat": self._form(order["Uic"]), **more})

    def execute(self, order, amount, price=None):
        """Fills an order, in full or in part. A filled purchase releases its stop for what was bought."""
        price, before = price or self._price(order["Uic"]), order["FilledAmount"]
        order["FilledAmount"] = now = before + amount
        value = order["_value"] = order.get("_value", 0.0) + amount * price
        position = f"P{len(self.positions) + 1}"
        self.note(order, "FinalFill" if now >= order["Amount"] else "Fill", FillAmount=amount, FilledAmount=now, ExecutionPrice=price,
                  AveragePrice=value / now, PositionId=position)
        sign, rate = 1 if order["BuySell"] == "Buy" else -1, self._rate(order["Uic"])
        self.positions.append({"PositionId": position, "PositionBase": {"Uic": order["Uic"], "AssetType": "Stock", "Amount": sign * amount, "SourceOrderId": order["OrderId"]},
                               "PositionView": {"ConversionRateOpen": rate, "ConversionRateCurrent": rate},
                               "Costs": {"OpenCostInBaseCurrency": {"Commission": 2.0, "ExchangeFee": 0.5}, "CloseCostInBaseCurrency": {"Commission": 3.0}}})
        if now >= order["Amount"]:
            self.orders.pop(order["OrderId"], None)
        for child in order["_children"]:
            if child in self.orders:
                self.orders[child].update(Amount=now, Status="Working")

    def add(self, uic, side, kind, amount, price=None, reference="", status="Working"):
        self._ids += 1
        order = {"OrderId": str(self._ids), "Uic": uic, "AssetType": "Stock", "BuySell": side, "OpenOrderType": kind, "Amount": amount, "Price": price,
                 "FilledAmount": 0, "ExternalReference": reference, "Status": status, "IsMarketOpen": self.market_open, "_children": []}
        self.orders[order["OrderId"]] = order
        self.note(order, "Placed")
        return order

    def hold(self, uic, amount, stop=None):
        """Shares bought earlier, with their stop."""
        self.positions.append({"PositionId": "P0", "PositionBase": {"Uic": uic, "AssetType": "Stock", "Amount": amount, "SourceOrderId": "1"},
                               "PositionView": {"ConversionRateOpen": self._rate(uic), "ConversionRateCurrent": self._rate(uic)},
                               "Costs": {"CloseCostInBaseCurrency": {"Commission": 3.0}}})
        return self.add(uic, "Sell", "StopIfTraded", amount, stop, "fw-earlier-stop") if stop else None

    def held(self, uic):
        return sum(p["PositionBase"]["Amount"] for p in self.positions if p["PositionBase"]["Uic"] == uic)

    def stops(self, uic):
        return [(o["Amount"], o["Price"]) for o in self.orders.values() if o["Uic"] == uic and o["BuySell"] == "Sell" and o["OpenOrderType"].startswith("Stop")]

    # --- the interface

    def _list(self, path, query, rows):
        start, size = int(query.get("$skip", 0)), self.page or len(rows) or 1
        more = {"__next": f"https://elsewhere.example/openapi{path}?$skip={start + size}"} if start + size < len(rows) else {}
        return 200, {"Data": rows[start:start + size], **more}

    def answer(self, method, path, query, body):
        if path.startswith("/trade/v2/orders"):
            return {"POST": self._post, "PATCH": self._patch, "DELETE": self._delete}[method](path, query, body)
        if path == "/port/v1/accounts/me":
            return self._list(path, query, [{"AccountId": "A1", "AccountKey": "ak==", "ClientKey": "ck|1", "Currency": self.currency, "Active": True, "LegalAssetTypes": ["Stock"]}])
        if path == "/port/v1/balances":
            return 200, {"CashAvailableForTrading": self.cash, "CashBalance": self.cash + 1, "Currency": self.currency}
        if path == "/port/v1/orders":
            return self._list(path, query, [{k: v for k, v in o.items() if k[0] != "_"} for o in list(self.orders.values())])
        if path == "/port/v1/positions":
            return self._list(path, query, self.positions)
        if path == "/port/v1/closedpositions":
            return 400, {"ErrorCode": "ClosedPositionNotAccessibleInEndOfDayNettingMode", "Message": "End of day netting"}
        if path == "/port/v1/netpositions":
            uics = sorted({p["PositionBase"]["Uic"] for p in self.positions})
            return self._list(path, query, [{"NetPositionBase": {"Uic": u, "AssetType": "Stock", "Amount": self.held(u)}, "DisplayAndFormat": self._form(u)} for u in uics])
        if path == "/ref/v1/instruments":
            return self._list(path, query, [{"AssetType": "Stock", "Identifier": u, "Symbol": s["Symbol"]} for u, s in self.shares.items()
                                            if query["Keywords"].lower() in s["Symbol"].lower()])
        if path.startswith("/ref/v1/instruments/details/"):
            uic = int(path.split("/")[-2])
            return 200, {**self.shares[uic], "Uic": uic}
        if path == "/cs/v1/audit/orderactivities":
            return self._list(path, query, [r for r in self.log if query.get("OrderId") in (None, r["OrderId"]) and query.get("Status") in (None, r["Status"])])
        if path == "/trade/v1/infoprices":
            uic = int(query["Uic"])
            return 200, {"Uic": uic, "Quote": {"Ask": self._price(uic), "Bid": self._price(uic), "DelayedByMinutes": 15}}
        return 404, ""

    def _post(self, path, query, body):
        uic, side = body["Uic"], body["BuySell"]
        if path.endswith("/precheck"):
            cost, rate = {"Commission": 2.0, "ExchangeFee": 0.5}, self._rate(uic)
            return 200, {"PreCheckResult": "Ok", "Cost": {k: v / rate for k, v in cost.items()}, "CostInAccountCurrency": cost, "InstrumentToAccountConversionRate": rate}
        kind = "Stop" if body["OrderType"].startswith("Stop") else side
        if kind in self.refuse:
            return 400, {**refusal(self.refuse[kind]), **({"Orders": [refusal("OrderNotPlaced")]} if body.get("Orders") else {})}
        order, status, related = self.add(uic, side, body["OrderType"], body["Amount"], body.get("OrderPrice"), body["ExternalReference"]), 200, []
        for child in body.get("Orders", []):
            if "Stop" in self.refuse:
                status, related = 400, [refusal(self.refuse["Stop"], "Order price is too far from the entry order")]
            else:
                stop = self.add(uic, child["BuySell"], child["OrderType"], child["Amount"], child["OrderPrice"], child["ExternalReference"], "NotWorking")
                order["_children"].append(stop["OrderId"])
                related.append({"OrderId": stop["OrderId"]})
        if kind != "Stop" and (amount := min(order["Amount"], order["Amount"] if self.fill is None else self.fill)):
            self.execute(order, amount)
        return status, {"OrderId": order["OrderId"], **({"Orders": related} if related else {})}

    def _patch(self, path, query, body):
        order = self.orders.get(body["OrderId"])
        if not order or "Patch" in self.refuse:
            return 400, refusal(self.refuse.get("Patch", "OrderNotFound"))
        order.update(Amount=body["Amount"], Price=body["OrderPrice"])
        self.note(order, "Changed")
        return 200, {"OrderId": body["OrderId"]}

    def _delete(self, path, query, body):
        order_id = path.rsplit("/", 1)[1]
        if self.on_cancel and order_id in self.orders:
            hook, self.on_cancel = self.on_cancel, None
            hook(self.orders[order_id])
        order = self.orders.pop(order_id, None)
        if not order:
            return 400, {"Orders": [refusal("TooLateToCancelOrder")]}
        self.note(order, "Cancelled")
        for child in order["_children"] if self.cascade else []:
            if child in self.orders:
                self.note(self.orders.pop(child), "Cancelled")
        return 200, {"Orders": [{"OrderId": order_id}]}
