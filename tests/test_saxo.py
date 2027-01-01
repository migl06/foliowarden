"""The adapter for Saxo's simulation against an imitated server (tests/fake_saxo.py); nothing here reaches the internet.
What must hold: no purchase without a stop, no stop without shares, nothing sent twice, and "not executed" only when that is certain."""
import contextlib
import http.client
import io
import os
import unittest
from unittest import mock

import broker
import simulation
from broker import Order, OrderRejected
from broker_adapters import saxo
from tests.fake_saxo import RATE, TOKEN, FakeSaxo, refusal
from tests.support import TempDb
from tools import saxo_check


class SaxoTest(TempDb):
    def setUp(self):
        self.addCleanup(simulation.refresh_books)
        super().setUp()
        self.bank = FakeSaxo()
        self.addCleanup(self.bank.close)
        self.now = 0.0
        for target, name, value in (
                (saxo, "_open", lambda: http.client.HTTPConnection("127.0.0.1", self.bank.port, timeout=5)), (saxo, "ANSWER_WAIT", 5),
                (saxo, "_sleep", self._sleep), (saxo, "_clock", lambda: self.now), (saxo, "_app_rate", lambda ccy: 1.0 if ccy == "EUR" else RATE),
                (saxo.Client, "_last_order", None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"FOLIOWARDEN_SAXO_TOKEN": TOKEN})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FOLIOWARDEN_SAXO_ACCOUNT", None)
        self.adapter = saxo.Saxo()

    def _sleep(self, seconds):
        self.now += seconds

    def order(self, side="BUY", symbol="CCC.DE", shares=5.0, price=100.0, stop=90.0, ccy=None):
        return Order(client_id="c1", side=side, symbol=symbol, shares=shares, ref_price=price, stop=stop, ccy=ccy, run_id=1)

    def unknown(self, call, *args):
        """The outcome must be reported as unknown, never as 'not executed'."""
        with self.assertRaises(Exception) as caught:
            call(*args)
        self.assertNotIsInstance(caught.exception, OrderRejected)
        self.assertNotIn(TOKEN, str(caught.exception))
        return str(caught.exception)

    def entries(self):
        return [b for b in self.bank.sent("POST") if b["BuySell"] == "Buy"]


class Address(SaxoTest):
    def test_only_the_simulation_is_known(self):
        self.assertEqual(saxo.BASE, "https://gateway.saxobank.com/sim/openapi")
        for other in ("https://gateway.saxobank.com/openapi", "http://gateway.saxobank.com/sim/openapi", "https://example.com/sim/openapi", ""):
            with self.assertRaises(ValueError):
                saxo.Client(TOKEN, other)
        for path in ("https://example.com/port/v1/orders", "//example.com/v1/x", "/port/v1/../../../openapi/port/v1/orders", "/port/v1/x?y=1"):
            with self.assertRaises(ValueError):
                saxo.Client(TOKEN).call("GET", path)
        self.assertEqual(self.bank.requests, [])

    def test_the_connection_is_encrypted_and_goes_to_saxo(self):
        mock.patch.stopall()
        connection = saxo._open()          # not connected yet
        self.assertIsInstance(connection, http.client.HTTPSConnection)
        self.assertEqual((connection.host, connection.port), ("gateway.saxobank.com", 443))

    def test_a_redirect_is_not_followed(self):
        target = f"http://127.0.0.1:{self.bank.port}/sim/openapi/elsewhere"
        self.bank.next_answers = [("GET", "/port/v1/accounts/me", (302, "", {"Location": target}))]
        with self.assertRaises(saxo.Unclear):
            self.adapter.account()
        self.assertEqual(len(self.bank.requests), 1)


class Access(SaxoTest):
    def write(self, text, mode):
        del os.environ["FOLIOWARDEN_SAXO_TOKEN"]
        path = saxo.paths.saxo_token_path(saxo.database.DB_PATH)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, mode)

    def test_token_from_a_private_file(self):
        self.write(TOKEN + "\n", 0o600)
        self.assertEqual(self.adapter.account()["cash"], 5000.0)

    @unittest.skipIf(os.name == "nt", "modes are a matter of POSIX")
    def test_a_file_others_can_read_is_refused(self):
        self.write(TOKEN, 0o644)
        with self.assertRaisesRegex(saxo.NotSent, "0600"):
            self.adapter.account()
        self.assertEqual(self.bank.requests, [])

    def test_missing_or_broken_token_sends_nothing(self):
        for token in ("", "  ", "two words", "line\r\nX-Evil: 1", "ümlaut"):
            os.environ["FOLIOWARDEN_SAXO_TOKEN"] = token
            with self.assertRaises(saxo.NotSent) as caught:
                self.adapter.account()
            self.assertNotIn("Evil", str(caught.exception))
        del os.environ["FOLIOWARDEN_SAXO_TOKEN"]
        with self.assertRaisesRegex(saxo.NotSent, "fehlt"):
            self.adapter.account()
        self.assertEqual(self.bank.requests, [])

    def test_expired_token(self):
        self.bank.token = "another"
        with self.assertRaisesRegex(OrderRejected, "24 Stunden") as caught:
            self.adapter.place_order(self.order())
        self.assertNotIn(TOKEN, str(caught.exception))
        self.assertEqual(self.bank.sent("POST"), [])

    def test_token_expires_after_the_purchase(self):
        real = self.bank._post

        def post(path, query, body):
            answer = real(path, query, body)
            if not path.endswith("precheck"):
                self.bank.token = "another"
            return answer
        self.bank._post = post
        self.unknown(self.adapter.place_order, self.order())

    def test_an_answer_that_repeats_the_token_does_not_leak_it(self):
        self.bank.next_answers = [("POST", "/trade/v2/orders/precheck", (400, refusal("InvalidRequest", f"Bearer {TOKEN}")))]
        with self.assertRaises(OrderRejected) as caught:
            self.adapter.place_order(self.order())
        self.assertNotIn(TOKEN, str(caught.exception))


class Buying(SaxoTest):
    def test_purchase_and_stop_are_one_order(self):
        fill = self.adapter.place_order(self.order())
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5, 2.5))
        sent, = self.bank.sent("POST")
        self.assertEqual((sent["OrderType"], sent["OrderPrice"], sent["Amount"], sent["ManualOrder"]), ("Limit", 101.0, 5, False))
        stop, = sent["Orders"]
        self.assertEqual((stop["BuySell"], stop["OrderType"], stop["OrderPrice"], stop["Amount"], stop["OrderDuration"]["DurationType"]),
                         ("Sell", "StopIfTraded", 90.0, 5, "GoodTillCancel"))
        self.assertEqual(self.bank.stops(1), [(5, 90.0)])

    def test_dollars_become_euros_and_prices_fit_the_grid(self):
        fill = self.adapter.place_order(self.order(symbol="BBB", price=100.0, stop=90.013, ccy="USD"))
        sent, = self.bank.sent("POST")
        self.assertEqual((sent["OrderPrice"], sent["Orders"][0]["OrderPrice"]), (202.0, 180.05))
        self.assertEqual((fill.price, fill.fees), (100.0, 2.5))

    def test_a_misread_exchange_rate_stops_the_purchase(self):
        self.bank._rate = lambda uic: 1 / RATE
        with self.assertRaisesRegex(OrderRejected, "Wechselkurs"):
            self.adapter.place_order(self.order(symbol="BBB", ccy="USD"))
        self.assertEqual(self.bank.sent("POST"), [])

    def test_partial_fill_keeps_a_stop_for_what_was_bought(self):
        for self.bank.cascade in (True, False):
            with self.subTest(cascade=self.bank.cascade):
                self.bank.orders.clear(), self.bank.positions.clear(), self.bank.log.clear()
                self.bank.fill = 3
                self.assertEqual(self.adapter.place_order(self.order()).shares, 3)
                self.assertEqual((self.bank.held(1), self.bank.stops(1), len(self.bank.orders)), (3, [(3, 90.0)], 1))

    def test_a_stop_for_too_many_shares_is_cut_down(self):
        real = self.bank.execute

        def execute(order, amount, price=None):       # the stop keeps the amount that was ordered
            real(order, amount, price)
            for child in order["_children"]:
                self.bank.orders[child]["Amount"] = order["Amount"]
        self.bank.execute, self.bank.fill, self.bank.cascade = execute, 3, False
        self.assertEqual(self.adapter.place_order(self.order()).shares, 3)
        self.assertEqual(self.bank.stops(1), [(3, 90.0)])

    def test_a_stop_that_shows_up_late_does_not_leave_two(self):
        real, late = self.bank._post, []

        def post(path, query, body):
            answer = real(path, query, body)
            stop = next((o for o in self.bank.orders.values() if o["ExternalReference"] == "fw-c1-stop"), None)
            if stop:
                late.append(self.bank.orders.pop(stop["OrderId"]))
            elif late:
                self.bank.orders[late[0]["OrderId"]] = late[0]
            return answer
        self.bank._post = post
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(self.bank.stops(1), [(5, 90.0)])

    def test_unfilled_purchase_is_cancelled_with_its_stop(self):
        for self.bank.cascade in (True, False):
            with self.subTest(cascade=self.bank.cascade):
                self.bank.fill = 0
                with self.assertRaisesRegex(OrderRejected, "nichts ausgeführt"):
                    self.adapter.place_order(self.order())
                self.assertEqual((self.bank.orders, self.bank.held(1)), ({}, 0))

    def test_refused_purchase(self):
        self.bank.refuse = {"Buy": "InsufficientCash"}
        with self.assertRaisesRegex(OrderRejected, "InsufficientCash"):
            self.adapter.place_order(self.order())
        self.assertEqual(len(self.bank.sent("POST")), 1)

    def test_refused_stop_means_no_purchase(self):
        self.bank.refuse, self.bank.fill = {"Stop": "TooFarFromEntryOrder"}, 0
        with self.assertRaisesRegex(OrderRejected, "Stop"):
            self.adapter.place_order(self.order())
        self.assertEqual((self.bank.orders, self.bank.held(1)), ({}, 0))

    def test_refused_stop_after_the_shares_were_bought_sells_them_again(self):
        self.bank.refuse = {"Stop": "TooFarFromEntryOrder"}
        self.assertIn("wieder verkauft", self.unknown(self.adapter.place_order, self.order()))
        self.assertEqual((self.bank.orders, self.bank.held(1)), ({}, 0))

    def test_trade_not_completed_has_lost_its_stop(self):
        real = self.bank._post

        def post(path, query, body):
            status, data = real(path, query, body)
            if body.get("Orders") and not path.endswith("precheck"):
                self.bank.orders.clear()          # Saxo cancels the related orders
                return 202, {**refusal("TradeNotCompleted"), "OrderId": data["OrderId"]}
            return status, data
        self.bank._post = post
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((len(self.entries()), self.bank.stops(1)), (1, [(5, 90.0)]))

    def test_a_stop_that_sold_at_once_is_not_replaced(self):
        real = self.bank._post

        def post(path, query, body):
            answer = real(path, query, body)
            for stop in [o for o in self.bank.orders.values() if o["OpenOrderType"] == "StopIfTraded"]:
                self.bank.execute(stop, stop["Amount"], 89.0)
            return answer
        self.bank._post = post
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((self.bank.held(1), self.bank.orders, len(self.bank.sent("POST"))), (0, {}, 1))

    def test_orders_that_make_no_sense_are_not_sent(self):
        self.bank.hold(2, 1, 150.0)
        nan = float("nan")
        for wrong in ({"shares": 0}, {"shares": None}, {"shares": 1.5}, {"shares": nan}, {"shares": -1}, {"stop": None}, {"stop": 100.0}, {"stop": nan}, {"price": None},
                      {"price": float("inf")}, {"symbol": "ZZZ.DE"}, {"symbol": "CCC.L"}, {"ccy": "USD"}, {"symbol": "BBB"}):
            with self.subTest(wrong), self.assertRaises(OrderRejected):
                self.adapter.place_order(self.order(**wrong))
        self.assertEqual(self.bank.sent("POST"), [])


class Connection(SaxoTest):
    def test_no_connection_at_all(self):
        with mock.patch.object(saxo, "_open", lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=1)), self.assertRaisesRegex(OrderRejected, "Nichts gesendet"):
            self.adapter.place_order(self.order())

    def test_cut_before_the_order_arrived(self):
        self.bank.next_answers = [("POST", "/trade/v2/orders", "cut")]           # first the precheck: certainly nothing bought
        with self.assertRaisesRegex(OrderRejected, "Nichts gesendet"):
            self.adapter.place_order(self.order())
        for answer in ("cut", (500, "oops"), (200, "no json"), (200, "[]"), (200, '{"OrderId": NaN}'), (200, ""), (409, "")):
            with self.subTest(answer):
                self.bank.requests.clear()
                self.adapter._plan = lambda order, ref, real=saxo.Saxo._plan: self._then(real(self.adapter, order, ref), answer)
                self.unknown(self.adapter.place_order, self.order())
                self.assertEqual(len(self.bank.sent("POST")), 1, "never sent again")

    def _then(self, plan, answer):
        self.bank.next_answers = [("POST", "/trade/v2/orders", answer)]
        return plan

    def test_cut_after_the_order_arrived(self):
        self.adapter._plan = lambda order, ref: self._then(saxo.Saxo._plan(self.adapter, order, ref), "cut after")
        fill = self.adapter.place_order(self.order())
        self.assertEqual((fill.shares, fill.price), (5, 100.0))
        self.assertEqual((len(self.bank.sent("POST")), self.bank.held(1), self.bank.stops(1)), (1, 5, [(5, 90.0)]))

    def test_rate_limit_waits_and_repeats_under_a_new_id(self):
        busy = (429, "", {"X-RateLimit-SessionOrders-Remaining": "0", "X-RateLimit-SessionOrders-Reset": "7"})
        self.adapter._plan = lambda order, ref: self._then(saxo.Saxo._plan(self.adapter, order, ref), busy)
        before = self.now
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        ids = [r[3]["x-request-id"] for r in self.bank.requests if r[:2] == ("POST", "/trade/v2/orders")]
        self.assertEqual((len(ids), len(set(ids)), self.bank.held(1)), (2, 2, 5))
        self.assertGreaterEqual(self.now - before, 7)

    def test_rate_limit_without_end_is_a_refusal(self):
        self.bank.next_answers = [("POST", "/trade/v2/orders", (429, ""))] * 3
        with self.assertRaises(OrderRejected):
            self.adapter.place_order(self.order())


class Selling(SaxoTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold(1, 5, 90.0)

    def sell(self, **kw):
        return self.adapter.place_order(self.order("SELL", stop=90.0, **kw))

    def test_the_stop_is_gone_before_the_sale(self):
        fill = self.sell()
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5.0, 2.5))
        self.assertEqual([r[0] for r in self.bank.requests if r[1].startswith("/trade/v2/orders")], ["DELETE", "POST"])
        self.assertEqual((self.bank.held(1), self.bank.orders), (0, {}))

    def test_stop_fires_just_before_it_is_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 5, 89.0)
        with self.assertRaisesRegex(OrderRejected, "schon ausgeführt"):
            self.sell()
        self.assertEqual((self.bank.sent("POST"), self.bank.held(1)), ([], 0))
        self.assertEqual([(f.shares, f.price) for f in self.adapter.poll_fills("2027-01-01T10:00:00+01:00")], [(5, 89.0)])

    def test_stop_sold_a_part_before_it_was_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 2, 90.0)
        fill = self.sell()
        self.assertEqual((fill.shares, round(fill.price, 6), fill.fees), (5.0, 96.0, 5.0))
        self.assertEqual((self.bank.held(1), self.bank.orders), (0, {}))
        self.assertEqual(self.adapter.poll_fills("2027-01-01T10:00:00+01:00"), [], "the part is in the sale already")

    def test_refused_sale_puts_the_stop_back(self):
        self.bank.refuse = {"Sell": "MarketClosed"}
        with self.assertRaisesRegex(OrderRejected, "Stop steht wieder"):
            self.sell()
        self.assertEqual((self.bank.held(1), self.bank.stops(1)), (5, [(5, 90.0)]))

    def test_neither_sale_nor_stop_is_an_alarm(self):
        self.bank.refuse = {"Sell": "MarketClosed", "Stop": "MarketClosed"}
        self.assertIn("OHNE Stop", self.unknown(self.sell))

    def test_partial_sale_protects_the_rest_and_is_an_alarm(self):
        self.bank.fill = 2
        self.assertIn("2 von 5", self.unknown(self.sell))
        self.assertEqual((self.bank.held(1), self.bank.stops(1)), (3, [(3, 90.0)]))

    def test_no_sale_while_the_stop_may_still_stand(self):
        self.bank.next_answers = [("DELETE", "/trade", (503, ""))] * 2
        self.unknown(self.sell)
        self.assertEqual((self.bank.sent("POST"), self.bank.stops(1)), ([], [(5, 90.0)]))

    def test_sale_with_unknown_outcome_is_neither_repeated_nor_covered_by_a_new_stop(self):
        self.bank.next_answers = [("POST", "/trade/v2/orders", "cut")]
        self.unknown(self.sell)
        self.assertEqual((len(self.bank.sent("POST")), self.bank.orders), (1, {}))

    def test_nothing_is_touched_when_something_does_not_fit(self):
        def other():
            self.bank.add(1, "Sell", "Limit", 5, 120.0)
        for name, change, shares in (("shares", lambda: None, 4.0), ("closed", lambda: self.stop.update(IsMarketOpen=False), 5.0), ("other order", other, 5.0)):
            with self.subTest(name), self.assertRaises(OrderRejected):
                change()
                self.sell(shares=shares)
        self.assertEqual((self.bank.sent("POST"), self.bank.sent("DELETE"), self.bank.stops(1)), ([], [], [(5, 90.0)]))


class MovingTheStop(SaxoTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold(2, 5, 180.0)

    def move(self, level):
        return self.adapter.set_stop(self.order("STOP", "BBB", None, None, level))

    def test_up_with_all_fields(self):
        self.move(95.0)
        sent, = self.bank.sent("PATCH")
        self.assertEqual((sent["OrderId"], sent["Amount"], sent["OrderType"], sent["OrderPrice"], sent["OrderDuration"]["DurationType"]),
                         (self.stop["OrderId"], 5, "StopIfTraded", 190.0, "GoodTillCancel"))
        self.assertEqual(self.bank.stops(2), [(5, 190.0)])

    def test_never_down_and_not_without_need(self):
        self.move(90.0)
        for level in (85.0, 0, None, float("nan")):
            with self.assertRaises(OrderRejected):
                self.move(level)
        self.assertEqual(self.bank.sent("PATCH"), [])

    def test_refused(self):
        self.bank.refuse = {"Patch": "OnWrongSideOfMarket"}
        with self.assertRaisesRegex(OrderRejected, "der alte bleibt"):
            self.move(95.0)

    def test_lost_answer(self):
        self.bank.next_answers = [("PATCH", "/trade", "cut after")]
        self.move(95.0)
        self.bank.next_answers = [("PATCH", "/trade", "cut")]
        self.unknown(self.move, 96.0)
        self.assertEqual(len(self.bank.sent("PATCH")), 2)

    def test_stop_already_triggered_or_missing(self):
        self.bank.execute(self.stop, 5, 179.0)
        with self.assertRaisesRegex(OrderRejected, "schon ausgeführt"):
            self.move(95.0)
        self.bank.hold(1, 5)
        self.assertIn("OHNE Stop", self.unknown(self.adapter.set_stop, self.order("STOP", "CCC.DE", None, None, 95.0)))


class Reading(SaxoTest):
    def test_triggered_stops_only(self):
        self.adapter.place_order(self.order())
        self.assertEqual(self.adapter.poll_fills("2027-01-01T10:00:00+01:00"), [])
        stop = self.bank.hold(2, 4, 180.0)
        self.bank.execute(stop, 1, 178.0)
        self.assertEqual(self.adapter.poll_fills("2027-01-01T10:00:00+01:00"), [], "not sold completely yet")
        self.bank.execute(stop, 3, 182.0)
        fill, = self.adapter.poll_fills("2027-01-01T10:00:00+01:00")
        self.assertEqual((fill.symbol, fill.shares, fill.price, fill.broker_ref), ("BBB", 4, 90.5, stop["OrderId"]))
        self.assertTrue(fill.ts.startswith("2027-01-04T10:00:"))
        self.assertEqual(self.bank.sent("GET", "/cs/v1/audit/orderactivities")[-1]["FromDateTime"], "2027-01-01T09:00:00Z")

    def test_account_over_several_pages(self):
        self.bank.hold(1, 5), self.bank.hold(2, 3), self.bank.hold(3, 1)
        self.bank.page = 1
        self.assertEqual(self.adapter.account(), {"cash": 5000.0, "positions": {"CCC.DE": 5.0, "BBB": 3.0, "CCCX.DE": 1.0}})

    def test_account_in_another_currency_or_without_figures(self):
        self.bank.next_answers = [("GET", "/port/v1/balances", (200, {"Currency": "EUR"}))]
        self.unknown(self.adapter.account)
        self.bank.currency = "USD"
        self.unknown(saxo.Saxo().account)

    def test_names_of_shares(self):
        for theirs, ours in (("SAP:xetr", "SAP.DE"), ("KO:xnys", "KO"), ("NOVOb:xcse", "NOVO-B.CO"), ("VOD:xlon", "VOD:xlon"), ("", ""), ("EURUSD", "EURUSD")):
            self.assertEqual(saxo.ledger_symbol(theirs), ours)


class CheckByTheUser(SaxoTest):
    """tools/saxo_check.py, here against the imitated server only."""

    def run_check(self, *argv, answer="yes"):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = saxo_check.main(["--symbol", "CCC.DE", *argv], ask=lambda _: answer, secret=lambda _: TOKEN)
        self.assertNotIn(TOKEN, out.getvalue())
        return code, out.getvalue()

    def stop_fires(self):
        """The price falls while the check waits."""
        def sleep(seconds):
            self.now += seconds
            if seconds == 10:
                for stop in [o for o in self.bank.orders.values() if o["Price"] and o["Price"] > 95]:
                    self.bank.execute(stop, stop["Amount"], stop["Price"])
        p = mock.patch.object(saxo, "_sleep", sleep)
        p.start()
        self.addCleanup(p.stop)

    def test_all_four_pass_and_nothing_is_left(self):
        self.stop_fires()
        code, text = self.run_check()
        self.assertEqual((code, text.count(" ok\n")), (0, 4), text)
        self.assertEqual((self.bank.held(1), self.bank.orders), (0, {}))
        self.assertEqual({b["Amount"] for b in self.bank.sent("POST")}, {1}, "the smallest order")

    def test_without_a_yes_nothing_is_sent(self):
        self.assertEqual(self.run_check(answer="")[0], 1)
        self.assertEqual(self.bank.requests, [])

    def test_a_stop_that_never_sells_is_not_a_pass(self):
        code, text = self.run_check("--wait", "1")
        self.assertEqual(code, 1)
        self.assertRegex(text, "poll_fills +FAILED: the stop did not sell")
        self.assertEqual((self.bank.held(1), self.bank.orders), (0, {}))

    def test_a_failure_in_between_is_named_and_cleaned_up(self):
        self.bank.refuse = {"Patch": "OtherError"}
        code, text = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(text, "set_stop +FAILED: .*OtherError")
        self.assertRegex(text, "poll_fills +not reached")
        self.assertEqual((self.bank.held(1), self.bank.orders), (0, {}))

    def test_shares_of_the_user_are_left_alone(self):
        self.bank.hold(1, 5, 90.0)
        self.assertRegex(self.run_check()[1], "place_order +FAILED: you already hold")
        self.assertEqual((self.bank.sent("POST"), self.bank.sent("DELETE"), self.bank.held(1)), ([], [], 5))


class WithTheLedger(SaxoTest):
    """The whole way: plan, guard rails, adapter, ledger."""

    def setUp(self):
        super().setUp()
        simulation._LIVE_TICK["t"] = 0.0
        broker.save_config({"adapter": "saxo", "dry_run": False, "confirmed_at": "2027-01-01T10:00:00", "max_order_eur": 1000.0, "max_daily_eur": 3000.0, "max_orders_per_day": 5})
        simulation.refresh_books()
        simulation.init_sim_tables()
        self.ledger_add([{"run_id": 1, "kind": "START", "eff_date": "2027-01-01", "amount": 5000.0,
                          "data": {"rules": {**simulation.default_rules(), "mode": "live"}, "rules_text": [], "benchmark_price": 100.0}}], "live")

    def buy_plan(self):
        def planner(rows):
            return [{"run_id": 1, "kind": "BUY", "eff_date": "2027-01-04", "symbol": "CCC.DE", "name": "Gamma SE", "sector": "Tech", "shares": 5.0, "price": 100.0,
                     "amount": -500.0, "stop": 90.0, "data": {"ccy": "EUR", "reason": "test"}}], {"ok": True, "message": "Plan."}
        with simulation.use_book("live"):
            return simulation._transact(planner)

    def test_while_only_tested_with_imitated_answers_it_sends_nothing(self):
        p = mock.patch.object(saxo, "TESTED", "fake")
        p.start()
        self.addCleanup(p.stop)
        with self.assertRaisesRegex(simulation.SimError, "nicht für echte Orders freigegeben"):
            self.buy_plan()
        self.assertEqual(self.bank.requests, [])
        with mock.patch("builtins.input", side_effect=AssertionError("must not ask")), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(broker._main(["broker.py", "go-live"]), 1)
        self.assertIn("nachgebauten", out.getvalue())

    def test_buy_then_a_triggered_stop(self):
        with mock.patch.object(saxo, "TESTED", "simulation"):
            self.buy_plan()
            self.assertEqual(self.rows("live")[-1]["amount"], -502.5)
            self.bank.execute(next(iter(self.bank.orders.values())), 5, 89.0)
            with simulation.use_book("live"):
                simulation.tick()
                simulation._LIVE_TICK["t"] = 0.0
                simulation.tick()
        sales = [r for r in self.rows("live") if r["kind"] == "SELL"]
        self.assertEqual([(r["price"], r["amount"]) for r in sales], [(89.0, 442.5)])
        self.assertEqual(broker.local_problems(self.rows("live")), [])


if __name__ == "__main__":
    unittest.main()
