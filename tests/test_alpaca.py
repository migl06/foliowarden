"""The adapter for Alpaca's paper account against an imitated server (tests/fake_alpaca.py); nothing here reaches the internet.
What must hold: no purchase without a stop, no stop without shares, never two stops, nothing sent twice, no stop that just ends."""
import contextlib
import http.client
import io
import os
import time
import unittest
from datetime import timedelta
from unittest import mock

import broker
import i18n
import safety
import simulation
from broker import Order, OrderRejected
from broker_adapters import alpaca, common
from tests.fake_alpaca import KEYS, RATE, FakeAlpaca, iso
from tests.support import TempDb
from tools import alpaca_check

SINCE = "2027-01-01T10:00:00+01:00"


class AlpacaTest(TempDb):
    def setUp(self):
        self.addCleanup(simulation.refresh_books)
        super().setUp()
        self.bank = FakeAlpaca()
        self.addCleanup(self.bank.close)
        self.time = 0.0
        for target, name, value in (
                (alpaca, "_open", lambda base: http.client.HTTPConnection("127.0.0.1", self.bank.port, timeout=5)), (alpaca, "ANSWER_WAIT", 5),
                (alpaca, "_sleep", self._sleep), (alpaca, "_clock", lambda: self.time), (alpaca, "_now", lambda: self.bank.now),
                (common, "app_rate", lambda ccy: {"USD": RATE}[ccy]), (alpaca.Alpaca, "_tried", {})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"FOLIOWARDEN_ALPACA_KEY": KEYS[0], "FOLIOWARDEN_ALPACA_SECRET": KEYS[1]})
        env.start()
        self.addCleanup(env.stop)
        self.adapter = alpaca.Alpaca()

    def tearDown(self):
        self.assertFalse(self.bank.oversold, "sold or offered more than there was")
        self.assertLessEqual(self.bank.most_stops, 1, "two stops for the same shares")

    def _sleep(self, seconds):
        self.time += seconds

    def order(self, side="BUY", symbol="CCC", shares=5.0, price=100.0, stop=90.0, ccy="USD"):
        """Prices in euro, as the ledger has them: twice as much in dollars."""
        return Order(client_id="c1", side=side, symbol=symbol, shares=shares, ref_price=price, stop=stop, ccy=ccy, run_id=1)

    def unknown(self, call, *args):
        """The outcome must be reported as unknown, never as 'not executed'."""
        with self.assertRaises(Exception) as caught:
            call(*args)
        self.assertNotIsInstance(caught.exception, OrderRejected)
        for key in KEYS:
            self.assertNotIn(key, str(caught.exception))
        return str(caught.exception)

    def refused(self, pattern, call, *args):
        with self.assertRaisesRegex(OrderRejected, pattern) as caught:
            call(*args)
        for key in KEYS:
            self.assertNotIn(key, str(caught.exception))


class Access(AlpacaTest):
    def test_only_the_paper_account_is_known(self):
        self.assertEqual((alpaca.BASE, alpaca.PRICES), ("https://paper-api.alpaca.markets", "https://data.alpaca.markets"))
        client = alpaca.Client(KEYS)
        for call in (lambda: client.call("GET", "/v2/account", base="https://api.alpaca.markets"), lambda: client.call("POST", "/v2/orders", body={}, base=alpaca.PRICES),
                     lambda: client.call("GET", "//api.alpaca.markets/v2/account"), lambda: client.call("GET", "/v2/../v1/x"), lambda: client.call("GET", "/v2/a?b=c")):
            with self.assertRaises(ValueError):
                call()
        self.assertEqual(self.bank.requests, [])

    def test_the_connection_is_encrypted_and_goes_to_alpaca(self):
        mock.patch.stopall()
        for base, host in ((alpaca.BASE, "paper-api.alpaca.markets"), (alpaca.PRICES, "data.alpaca.markets")):
            connection = alpaca._open(base)          # not connected yet
            self.assertIsInstance(connection, http.client.HTTPSConnection)
            self.assertEqual((connection.host, connection.port), (host, 443))

    def test_a_redirect_is_not_followed(self):
        self.bank.next_answers = [("GET", "/v2/account", (302, "", {"Location": f"http://127.0.0.1:{self.bank.port}/v2/elsewhere"}))]
        with self.assertRaises(alpaca.Unclear):
            self.adapter.account()
        self.assertEqual(len(self.bank.requests), 1)

    def write(self, text, mode):
        del os.environ["FOLIOWARDEN_ALPACA_KEY"], os.environ["FOLIOWARDEN_ALPACA_SECRET"]
        path = alpaca.paths.alpaca_keys_path(alpaca.database.DB_PATH)
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, mode)

    def test_keys_from_a_private_file(self):
        self.write("\n".join(KEYS) + "\n", 0o600)
        self.assertEqual(self.adapter.account()["cash"], 25000.0)

    @unittest.skipIf(os.name == "nt", "modes are a matter of POSIX")
    def test_a_file_others_can_read_is_refused(self):
        self.write("\n".join(KEYS), 0o644)
        with self.assertRaisesRegex(alpaca.NotSent, "0600"):
            self.adapter.account()
        self.assertEqual(self.bank.requests, [])

    def test_missing_or_broken_keys_send_nothing(self):
        for key, secret in (("", "x"), ("x", "two words"), ("x\r\nX-Evil: 1", "x"), ("ümlaut", "x")):
            with mock.patch.dict(os.environ, {"FOLIOWARDEN_ALPACA_KEY": key, "FOLIOWARDEN_ALPACA_SECRET": secret}), self.assertRaises(alpaca.NotSent) as caught:
                self.adapter.account()
            self.assertNotIn("Evil", str(caught.exception))
        del os.environ["FOLIOWARDEN_ALPACA_SECRET"]
        with self.assertRaisesRegex(alpaca.NotSent, "fehlen"):
            self.adapter.account()
        del os.environ["FOLIOWARDEN_ALPACA_KEY"]
        with self.assertRaisesRegex(alpaca.NotSent, "fehlen"):
            self.adapter.account()
        self.assertEqual(self.bank.requests, [])

    def test_wrong_keys(self):
        for answer in ((401, ""), (403, {"message": "forbidden."})):
            self.bank.next_answers = [("GET", "/v2/assets", answer)]
            self.refused("Paper-Konto", self.adapter.place_order, self.order())
        self.assertEqual(self.bank.sent("POST"), [])

    def test_an_answer_that_repeats_the_keys_does_not_leak_them(self):
        self.bank.refuse = {"buy": f"bad request with {KEYS[0]} and {KEYS[1]}"}
        self.refused("bad request", self.adapter.place_order, self.order())


class Buying(AlpacaTest):
    def test_purchase_and_stop_are_one_order_in_dollars(self):
        fill = self.adapter.place_order(self.order())
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5, 0.0))
        sent, = self.bank.sent("POST")
        self.assertEqual(sent, {"symbol": "CCC", "qty": "5", "side": "buy", "type": "limit", "limit_price": "202.00", "time_in_force": "gtc", "order_class": "oto",
                                "stop_loss": {"stop_price": "180.00"}, "client_order_id": "fw-c1"})
        self.assertEqual(self.bank.stops("CCC"), [(5, 180.0)])

    def test_names_and_small_prices(self):
        self.adapter.place_order(self.order(symbol="BBB-B", price=50.0, stop=0.45004))
        self.assertEqual((self.bank.sent("POST")[0]["symbol"], self.bank.sent("POST")[0]["stop_loss"]["stop_price"]), ("BBB.B", "0.9001"))
        self.assertEqual(self.adapter.account()["positions"], {"BBB-B": 5.0})

    def test_partial_fill_is_cut_off_soon_and_gets_its_own_stop(self):
        self.bank.fill = 3
        self.assertEqual(self.adapter.place_order(self.order()).shares, 3)
        self.assertEqual((self.bank.positions["CCC"], self.bank.stops("CCC"), len(self.bank.open("CCC"))), (3, [(3, 180.0)], 1))
        self.assertLess(self.time, 7, "so long the shares had no stop")

    def test_partial_fill_whose_stop_is_refused_is_sold_again(self):
        self.bank.fill, self.bank.refuse = 3, {"stop": "no"}
        real = self.bank._post

        def post(path, query, body):
            self.bank.fill = 3 if body["side"] == "buy" else None
            return real(path, query, body)
        self.bank._post = post
        self.assertIn("wieder verkauft", self.unknown(self.adapter.place_order, self.order()))
        self.assertEqual((self.bank.open("CCC"), self.bank.positions["CCC"]), ([], 0))

    def test_a_purchase_that_came_without_its_stop_is_cancelled_or_protected(self):
        self.bank.refuse, self.bank.fill = {"leg": ""}, 0
        self.refused("nicht bestätigt", self.adapter.place_order, self.order())
        self.assertEqual(self.bank.open("CCC"), [])
        self.bank.orders.clear()
        self.bank.fill = None
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(self.bank.stops("CCC"), [(5, 180.0)])

    def test_unfilled_purchase_is_cancelled_with_its_stop(self):
        self.bank.fill = 0
        self.refused("nichts ausgeführt", self.adapter.place_order, self.order())
        self.assertEqual((self.bank.open("CCC"), self.bank.positions), ([], {}))

    def test_a_purchase_that_cannot_be_cancelled_is_unknown(self):
        self.bank.fill, self.bank.slow_cancel = 0, True
        self.assertIn("nicht zu klären", self.unknown(self.adapter.place_order, self.order()))

    def test_a_stop_that_sold_at_once_is_not_replaced(self):
        real = self.bank._post

        def post(path, query, body):
            answer = real(path, query, body)
            stop = self.bank.open("CCC")[0]
            self.bank.execute(stop, 5, 179.0)
            return answer
        self.bank._post = post
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((self.bank.positions["CCC"], len(self.bank.sent("POST"))), (0, 1))

    def test_orders_that_make_no_sense_are_not_sent(self):
        self.bank.hold("BBB.B", 1, 50.0)
        nan = float("nan")
        for wrong in ({"shares": 0}, {"shares": None}, {"shares": 1.5}, {"shares": nan}, {"stop": None}, {"stop": 100.0}, {"stop": nan}, {"price": None}, {"price": float("inf")},
                      {"symbol": "ZZZ"}, {"symbol": "CCC.DE"}, {"symbol": "../account"}, {"symbol": ""}, {"symbol": None}, {"ccy": "EUR"}, {"symbol": "BBB-B"}, {"symbol": "DDD"},
                      {"shares": 1000.0}):
            with self.subTest(wrong), self.assertRaises(OrderRejected):
                self.adapter.place_order(self.order(**wrong))
        self.assertEqual(self.bank.sent("POST"), [])

    def test_nothing_is_bought_while_closed_blocked_or_without_a_rate(self):
        def no_rate(ccy):
            raise alpaca.NotSent("Wechselkurs")
        for pattern, change in (("geschlossen", mock.patch.object(self.bank, "is_open", False)), ("nicht handeln", mock.patch.object(self.bank, "blocked", True)),
                                ("in Dollar geführt", mock.patch.object(self.bank, "currency", "EUR")), ("Wechselkurs", mock.patch.object(common, "app_rate", no_rate))):
            with self.subTest(pattern), change:
                self.refused(pattern, self.adapter.place_order, self.order())
        self.assertEqual(self.bank.sent("POST"), [])


class Connection(AlpacaTest):
    def test_no_connection_at_all(self):
        with mock.patch.object(alpaca, "_open", lambda base: http.client.HTTPConnection("127.0.0.1", 1, timeout=1)):
            self.refused("Nichts gesendet", self.adapter.place_order, self.order())

    def test_an_unclear_answer_is_never_sent_again(self):
        for answer in ("cut", (500, "oops"), (200, "no json"), (200, "[]"), (200, '{"id": NaN}'), (200, ""), (422, ""), (409, "{}")):
            with self.subTest(answer):
                self.bank.requests.clear()
                self.bank.next_answers = [("POST", "/v2/orders", answer)]
                self.unknown(self.adapter.place_order, self.order())
                self.assertEqual(len(self.bank.sent("POST")), 1)

    def test_cut_after_the_order_arrived(self):
        self.bank.next_answers = [("POST", "/v2/orders", "cut after")]
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((len(self.bank.sent("POST")), self.bank.positions["CCC"], self.bank.stops("CCC")), (1, 5, [(5, 180.0)]))

    def test_an_order_alpaca_already_has_is_looked_up_not_called_refused(self):
        real = self.bank._post

        def post(path, query, body):
            real(path, query, body)
            return 422, {"code": 40010001, "message": "client_order_id must be unique"}
        self.bank._post = post
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((len(self.bank.sent("POST")), self.bank.stops("CCC")), (1, [(5, 180.0)]))

    def test_rate_limit_waits_as_long_as_alpaca_says(self):
        self.bank.next_answers = [("POST", "/v2/orders", (429, "", {"X-RateLimit-Reset": str(int(time.time()) + 20)}))]
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(len(self.bank.sent("POST")), 2)
        self.assertGreater(self.time, 15)
        self.bank.next_answers = [("GET", "/v2/clock", (429, "", {"X-RateLimit-Reset": "nonsense"}))] * 4
        with self.assertRaises(alpaca.Busy):
            self.adapter.market()


class Selling(AlpacaTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold("CCC", 5, 180.0)

    def sell(self, **kw):
        return self.adapter.place_order(self.order("SELL", **kw))

    def test_the_stop_is_gone_before_the_sale(self):
        fill = self.sell()
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5.0, 0.0))
        self.assertEqual([r[0] for r in self.bank.requests if r[0] != "GET"], ["DELETE", "POST"])
        self.assertEqual((self.bank.positions["CCC"], self.bank.open("CCC")), (0, []))

    def test_stop_fires_just_before_it_is_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 5, 179.0)
        self.refused("schon ausgeführt", self.sell)
        self.assertEqual(self.bank.sent("POST"), [])
        self.assertEqual([(f.shares, f.price, f.symbol) for f in self.adapter.poll_fills(SINCE)], [(5, 89.5, "CCC")])

    def test_stop_sold_a_part_before_it_was_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 2, 180.0)
        fill = self.sell()
        self.assertEqual((fill.shares, round(fill.price, 6)), (5.0, 96.0))
        self.assertEqual((self.bank.positions["CCC"], self.bank.open("CCC")), (0, []))
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "the part is in the sale already")

    def test_a_stop_that_was_replaced_meanwhile_is_cancelled_too(self):
        def replaced(stop):
            self.bank.refuse, self.bank.oto_can_be_replaced = {}, True
            self.bank._patch(f"/v2/orders/{stop['id']}", {}, {"stop_price": "180.00", "client_order_id": "other"})
        self.bank.on_cancel = replaced
        self.assertEqual(self.sell().shares, 5)
        self.assertEqual(self.bank.open("CCC"), [])

    def test_refused_or_unfilled_sale_puts_the_stop_back(self):
        for refuse, fill in (({"sell": "halted"}, None), ({}, 0)):
            with self.subTest(refuse):
                self.bank.refuse, self.bank.fill = refuse, fill
                self.refused("Stop steht wieder", self.adapter.place_order, Order(f"c{fill}", "SELL", "CCC", 5.0, 100.0, None, None, 1))
                self.assertEqual((self.bank.positions["CCC"], self.bank.stops("CCC"), len(self.bank.open("CCC"))), (5, [(5, 180.0)], 1))

    def test_partial_sale_protects_the_rest_and_is_an_alarm(self):
        self.bank.fill = 2
        self.assertIn("2 von 5", self.unknown(self.sell))
        self.assertEqual((self.bank.positions["CCC"], self.bank.stops("CCC")), (3, [(3, 180.0)]))

    def test_neither_sale_nor_stop_is_an_alarm(self):
        self.bank.refuse = {"sell": "halted", "stop": "halted"}
        self.assertIn("OHNE Stop", self.unknown(self.sell))

    def test_no_sale_while_the_stop_may_still_stand(self):
        self.bank.slow_cancel = True
        self.unknown(self.sell)
        self.assertEqual(self.bank.sent("POST"), [])

    def test_sale_with_unknown_outcome_is_not_repeated(self):
        self.bank.next_answers = [("POST", "/v2/orders", "cut")]
        self.unknown(self.sell)
        self.assertEqual(len(self.bank.sent("POST")), 1)

    def test_nothing_is_touched_when_something_does_not_fit(self):
        self.refused("Protokoll nennt 4", lambda: self.sell(shares=4.0))
        with mock.patch.object(self.bank, "is_open", False):
            self.refused("geschlossen", self.sell)
        self.bank.add("CCC", "buy", "limit", 1)
        self.refused("andere offene Orders", self.sell)
        self.assertEqual((self.bank.sent("POST"), self.bank.sent("DELETE"), self.bank.stops("CCC")), ([], [], [(5, 180.0)]))


class MovingTheStop(AlpacaTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold("CCC", 5, 180.0, order_class="oto")

    def move(self, level):
        return self.adapter.set_stop(self.order("STOP", "CCC", None, None, level))

    def test_replaced_by_one_order_if_alpaca_allows_it(self):
        self.bank.oto_can_be_replaced = True
        self.move(95.0)
        self.assertEqual(self.bank.sent("PATCH"), [{"stop_price": "190.00", "time_in_force": "gtc", "client_order_id": "fw-c1-stop"}])
        self.assertEqual((self.bank.stops("CCC"), self.bank.sent("DELETE")), ([(5, 190.0)], []))

    def test_cancelled_and_placed_anew_if_not(self):
        self.move(95.0)
        self.assertEqual([r[0] for r in self.bank.requests if r[0] != "GET"], ["PATCH", "DELETE", "POST"])
        self.assertEqual(self.bank.stops("CCC"), [(5, 190.0)])

    def test_a_replacement_that_fails_after_all(self):
        self.bank.oto_can_be_replaced = self.bank.replacing_fails = True
        self.move(95.0)
        self.assertEqual(self.bank.stops("CCC"), [(5, 190.0)])

    def test_the_old_stop_is_not_given_up_for_a_level_above_the_price(self):
        self.bank.prices["CCC"] = 189.0
        self.refused("nicht unter dem Kurs.*", self.move, 95.0)
        self.bank.next_answers = [("GET", "/v2/stocks", (500, ""))]
        self.unknown_or_refused(95.0)
        self.assertEqual((self.bank.sent("DELETE"), self.bank.stops("CCC")), ([], [(5, 180.0)]))

    def unknown_or_refused(self, level):
        with self.assertRaises((OrderRejected, alpaca.Unclear)):
            self.move(level)

    def test_new_level_refused_after_the_old_stop_was_cancelled(self):
        real = self.bank._post
        self.bank._post = lambda path, query, body: (422, {"message": "too close"}) if body.get("stop_price") == "190.00" else real(path, query, body)
        self.refused("der alte bleibt. .*too close", self.move, 95.0)
        self.assertEqual(self.bank.stops("CCC"), [(5, 180.0)])

    def test_no_stop_is_taken_any_more(self):
        self.bank.refuse = {"stop": "halted"}
        self.assertIn("OHNE Stop", self.unknown(self.move, 95.0))

    def test_the_stop_sells_while_it_is_moved(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 5, 179.0)
        self.refused("schon ausgeführt", self.move, 95.0)
        self.assertEqual(self.bank.sent("POST"), [])

    def test_the_stop_is_selling_already(self):
        self.bank.execute(self.stop, 2, 179.0)
        self.refused("verkauft gerade", self.move, 95.0)
        self.assertEqual((self.bank.sent("PATCH"), self.bank.sent("DELETE")), ([], []))

    def test_never_down_and_not_without_need(self):
        self.move(90.0)
        for level in (85.0, 0, None, float("nan")):
            with self.assertRaises(OrderRejected):
                self.move(level)
        self.assertEqual(self.bank.sent("PATCH"), [])

    def test_lost_answer(self):
        self.bank.oto_can_be_replaced = True
        self.bank.next_answers = [("PATCH", "/v2/orders", "cut after")]
        self.move(95.0)
        self.assertEqual(self.bank.stops("CCC"), [(5, 190.0)])
        self.bank.next_answers = [("PATCH", "/v2/orders", "cut")]
        self.unknown(self.move, 96.0)
        self.assertEqual((len(self.bank.sent("PATCH")), self.bank.sent("DELETE"), self.bank.stops("CCC")), (2, [], [(5, 190.0)]))


class StopsThatEnd(AlpacaTest):
    """Alpaca cancels every order after 90 days."""

    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold("CCC", 5, 180.0)

    def later(self, days):
        self.bank.now += timedelta(days=days)

    def problem(self):
        """The one thing the user is told, in German."""
        problem, = self.adapter.keep_stops(["CCC"])
        return i18n.tx(problem)

    def ends_in(self):
        stop, = [o for o in self.bank.orders if o["type"] == "stop" and o["status"] in ("new", "accepted")]
        self.assertEqual((stop["qty"], stop["stop_price"]), ("5", "180.00"))
        return (alpaca._when(stop["expires_at"]) - self.bank.now).days

    def test_nothing_happens_early(self):
        self.later(59)
        self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
        self.assertEqual({r[0] for r in self.bank.requests}, {"GET"})

    def test_renewed_by_replacing(self):
        self.later(61)
        self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
        self.assertEqual((self.ends_in(), self.bank.sent("DELETE"), len(self.bank.sent("PATCH"))), (90, [], 1))

    def test_an_end_that_is_not_named_counts_from_the_start(self):
        self.stop["expires_at"] = None
        self.later(61)
        self.adapter.keep_stops(["CCC"])
        self.assertEqual(self.ends_in(), 90)

    def test_otherwise_anew_while_the_exchange_is_closed(self):
        for refuse, renews in (({"patch": "no"}, True), ({}, False)):
            with self.subTest(refuse):
                self.bank.refuse, self.bank.replacing_renews = refuse, renews
                alpaca.Alpaca._tried.clear()
                self.later(61)
                self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
                self.assertEqual((self.ends_in(), self.bank.sent("DELETE")), (29, []), "not while it is open")
                self.bank.is_open, self.bank.opens_in = False, timedelta(minutes=30)
                self.adapter.keep_stops(["CCC"])
                self.assertEqual(self.bank.sent("DELETE"), [], "not shortly before it opens")
                self.bank.opens_in = timedelta(hours=10)
                self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
                self.assertEqual((self.ends_in(), len(self.bank.sent("DELETE"))), (90, 1))
                self.bank.is_open = True
                self.bank.requests.clear()

    def test_asked_again_only_after_hours(self):
        self.bank.refuse = {"patch": "no"}
        self.later(61)
        for self.time, tried in ((0, 1), (30, 1), (7 * 3600, 2)):
            self.adapter.keep_stops(["CCC"])
            self.assertEqual(len(self.bank.sent("PATCH")), tried)

    def test_the_user_hears_of_it_before_the_stop_ends(self):
        self.bank.refuse = {"patch": "no"}
        self.later(84)
        self.assertRegex(self.problem(), r"CCC verfällt bei Alpaca am 04\.04\.2027")
        self.assertEqual(self.ends_in(), 6)

    def test_a_missing_stop_comes_back_at_its_level(self):
        for status in ("canceled", "expired"):
            self.bank.open("CCC")[0]["status"] = status
            self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
            self.assertEqual(self.ends_in(), 90)
        self.bank.open("CCC")[0]["status"] = "canceled"
        self.bank.refuse = {"stop": "halted"}
        self.assertRegex(self.problem(), "5 Stück CCC liegen bei Alpaca ohne Stop")

    def test_a_level_from_an_earlier_holding_is_not_used(self):
        self.stop["status"] = "canceled"
        self.bank.positions.clear()
        self.later(1)
        self.bank.hold("CCC", 5)
        self.assertRegex(self.problem(), "ohne Stop")
        self.assertEqual(self.bank.sent("POST"), [])

    def test_a_stop_that_is_about_to_go_or_too_small_is_reported(self):
        for change in ({"status": "pending_cancel"}, {"status": "new", "qty": "3"}):
            self.stop.update(change)
            self.assertRegex(self.problem(), "5 Stück CCC steht bei Alpaca nicht genau ein wirksamer Stop")
        self.assertEqual({r[0] for r in self.bank.requests}, {"GET"})

    def test_an_answer_without_sense_is_reported(self):
        self.stop["expires_at"] = "soon"
        self.assertRegex(self.problem(), "nicht prüfen")

    def test_not_while_an_order_is_on_its_way(self):
        self.stop["status"] = "canceled"
        with common.turn():
            self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
        self.assertEqual(self.bank.requests, [])

    def test_shares_the_ledger_does_not_know_are_left_alone(self):
        self.later(61)
        self.assertEqual(self.adapter.keep_stops([]) + self.adapter.keep_stops(["BBB-B"]), [])
        self.assertEqual({r[0] for r in self.bank.requests}, {"GET"})


class Reading(AlpacaTest):
    def test_triggered_stops_only(self):
        self.adapter.place_order(self.order())
        self.adapter.place_order(Order("c2", "SELL", "CCC", 5.0, 100.0, None, None, 1))
        self.assertEqual(self.adapter.poll_fills(SINCE), [])
        stop = self.bank.hold("BBB.B", 4, 90.0)
        self.bank.execute(stop, 1, 89.0)
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "not sold completely yet")
        self.bank.execute(stop, 3, 91.0)
        fill, = self.adapter.poll_fills(SINCE)
        self.assertEqual((fill.symbol, fill.shares, fill.price, fill.broker_ref), ("BBB-B", 4, 45.25, stop["id"]))
        self.assertTrue(fill.ts.startswith("2027-01-04T15:00:"))
        self.assertEqual(self.adapter.poll_fills("2027-02-01T10:00:00+01:00"), [])

    def test_more_orders_than_fit_on_a_page(self):
        stops = [self.bank.hold("CCC", 1, 180.0) for _ in range(7)]
        for stop in stops:
            self.bank.execute(stop, 1)
        self.bank.most_stops = 0
        with mock.patch.object(alpaca, "PAGE", 3):
            self.assertEqual({f.broker_ref for f in self.adapter.poll_fills(SINCE)}, {s["id"] for s in stops})
            later = iso(self.bank.now)[:19] + "+00:00"
            self.assertEqual(self.adapter.poll_fills(later), [])

    def test_account_without_figures_or_in_another_currency(self):
        self.bank.next_answers = [("GET", "/v2/account", (200, {"currency": "USD", "cash": "NaN"}))]
        self.unknown(self.adapter.account)
        self.bank.currency = "EUR"
        self.unknown(self.adapter.account)

    def test_times_with_nanoseconds(self):
        self.assertEqual(alpaca._when("2026-08-17T10:09:34.055031265Z").microsecond, 55031)
        for wrong in (None, "", "tomorrow", 5):
            with self.assertRaises(alpaca.Unclear):
                alpaca._when(wrong)


class CheckByTheUser(AlpacaTest):
    """tools/alpaca_check.py, here against the imitated server only."""

    def run_check(self, *argv, answer="yes"):
        keys = iter(KEYS)
        for name in ("FOLIOWARDEN_ALPACA_KEY", "FOLIOWARDEN_ALPACA_SECRET"):
            os.environ.pop(name, None)
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(common, "app_rate", side_effect=AssertionError("must not need the app's data")):
            code = alpaca_check.main(["--symbol", "CCC", *argv], ask=lambda _: answer, secret=lambda _: next(keys))
        for key in KEYS:
            self.assertNotIn(key, out.getvalue())
        self.assertFalse(os.path.exists(alpaca.paths.broker_lock_path(alpaca.database.DB_PATH)))
        return code, out.getvalue()

    def stop_fires(self):
        """The price falls while the check waits."""
        def sleep(seconds):
            self.time += seconds
            if seconds == 10:
                for stop in [o for o in self.bank.open("CCC") if float(o["stop_price"] or 0) > 190]:
                    self.bank.execute(stop, 1, 199.0)
        p = mock.patch.object(alpaca, "_sleep", sleep)
        p.start()
        self.addCleanup(p.stop)

    def test_all_four_pass_and_nothing_is_left(self):
        self.stop_fires()
        code, text = self.run_check()
        self.assertEqual((code, text.count(" ok\n")), (0, 4), text)
        self.assertIn("by cancelling it and placing it anew", text)
        self.assertEqual((self.bank.positions["CCC"], self.bank.open("CCC")), (0, []))
        self.assertEqual({b["qty"] for b in self.bank.sent("POST")}, {"1"}, "the smallest order")

    def test_without_a_yes_nothing_is_sent(self):
        self.assertEqual(self.run_check(answer="")[0], 1)
        self.assertEqual(self.bank.requests, [])

    def test_a_closed_exchange_is_named(self):
        self.bank.is_open = False
        code, text = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(text, "account +ok\nplace_order +FAILED: the US exchange is CLOSED.*opens on 20")
        self.assertEqual(self.bank.sent("POST"), [])

    def test_a_failure_in_between_is_named_and_cleaned_up(self):
        self.bank.prices["CCC"] = 200.0
        real = self.bank._post
        self.bank._post = lambda path, query, body: (422, {"message": "other error"}) if body.get("stop_price") == "184.00" else real(path, query, body)
        code, text = self.run_check()
        self.assertEqual(code, 1)
        self.assertRegex(text, "set_stop +FAILED: .*other error")
        self.assertRegex(text, "poll_fills +not reached")
        self.assertEqual((self.bank.positions["CCC"], self.bank.open("CCC")), (0, []))

    def test_shares_of_the_user_are_left_alone(self):
        self.bank.hold("CCC", 5, 180.0)
        self.assertRegex(self.run_check()[1], "place_order +FAILED: you already hold")
        self.assertEqual((self.bank.sent("POST"), self.bank.sent("DELETE")), ([], []))


class WithTheLedger(AlpacaTest):
    """The whole way: plan, guard rails, adapter, ledger, and the renewal of a stop."""

    def setUp(self):
        super().setUp()
        broker.save_config({"adapter": "alpaca", "dry_run": False, "confirmed_at": "2027-01-01T10:00:00", "max_order_eur": 1000.0, "max_daily_eur": 3000.0, "max_orders_per_day": 5})
        simulation.refresh_books()
        simulation.init_sim_tables()
        self.ledger_add([{"run_id": 1, "kind": "START", "eff_date": "2027-01-01", "amount": 5000.0,
                          "data": {"rules": {**simulation.default_rules(), "mode": "live"}, "rules_text": [], "benchmark_price": 100.0}}], "live")

    def buy_plan(self):
        def planner(rows):
            return [{"run_id": 1, "kind": "BUY", "eff_date": "2027-01-04", "symbol": "CCC", "name": "Gamma Inc", "sector": "Tech", "shares": 5.0, "price": 100.0,
                     "amount": -500.0, "stop": 90.0, "data": {"ccy": "USD", "reason": "test"}}], {"ok": True, "message": "Plan."}
        with simulation.use_book("live"):
            return simulation._transact(planner)

    def tick(self):
        simulation._LIVE_TICK["t"] = 0.0
        with simulation.use_book("live"):
            return simulation.tick()

    def test_while_only_tested_with_imitated_answers_it_sends_nothing(self):
        self.assertEqual(alpaca.TESTED, "fake")
        with self.assertRaisesRegex(simulation.SimError, "nicht für echte Orders freigegeben"):
            self.buy_plan()
        self.assertEqual(self.bank.requests, [])
        self.bank.hold("CCC", 5, 180.0)
        self.bank.now += timedelta(days=80)
        broker.LiveBroker().reconcile({"CCC": 5.0})
        self.assertEqual({r[0] for r in self.bank.requests}, {"GET"}, "a renewed stop is an order too")

    def test_buy_renew_and_a_triggered_stop(self):
        with mock.patch.object(alpaca, "TESTED", "simulation"):
            self.buy_plan()
            self.bank.oto_can_be_replaced = True
            self.bank.now += timedelta(days=61)
            self.assertEqual(self.tick(), [])
            self.assertEqual(len(self.bank.sent("PATCH")), 1)
            self.assertEqual(broker.local_problems(self.rows("live")), [])
            self.bank.execute(self.bank.open("CCC")[0], 5, 178.0)
            self.tick(), self.tick()
        sales = [r for r in self.rows("live") if r["kind"] == "SELL"]
        self.assertEqual([(r["price"], r["amount"]) for r in sales], [(89.0, 445.0)])

    def test_a_stop_that_cannot_be_renewed_is_a_problem_the_app_shows(self):
        with mock.patch.object(alpaca, "TESTED", "simulation"):
            self.buy_plan()
            self.bank.refuse = {"patch": "no"}
            self.bank.now += timedelta(days=86)
            self.tick()
            self.assertTrue(any("Der Stop für CCC verfällt bei Alpaca am" in p for p in safety.check()["problems"]))
            with mock.patch.object(alpaca.Alpaca, "keep_stops", side_effect=RuntimeError("boom")):
                self.tick()
            self.assertTrue(any("nicht prüfen (CCC)" in p for p in safety.check()["problems"]))


if __name__ == "__main__":
    unittest.main()
