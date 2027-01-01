"""The adapter for a paper account at Interactive Brokers against an imitated gateway (tests/fake_ibkr.py); nothing here leaves the computer.
What must hold: paper accounts only, no purchase without a stop, no stop without shares, nothing sent twice, no yes to an unknown question."""
import contextlib
import io
import os
import re
import socket
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import broker
import i18n
import safety
import simulation
from broker import Order, OrderRejected
from broker_adapters import common, ibkr
from tests import fake_ibkr
from tests.fake_ibkr import ACCOUNT, RATE, FakeIbkr
from tests.support import TempDb
from tools import ibkr_check

SINCE = "2027-01-01T10:00:00+01:00"
PEM, KEY = fake_ibkr.certificate()
CCC, BBB, AAA = 101, 102, 103


class IbkrTest(TempDb):
    def setUp(self):
        self.addCleanup(simulation.refresh_books)
        super().setUp()
        self.bank = FakeIbkr(PEM, KEY)
        self.addCleanup(self.bank.close)
        self.time = 0.0
        self.bank.clock = lambda: self.time
        for target, name, value in (
                (ibkr, "ANSWER_WAIT", 5), (ibkr, "_sleep", self._sleep), (ibkr, "_clock", lambda: self.time), (ibkr, "_now", lambda: self.bank.now),
                (common, "app_rate", lambda ccy: {"USD": RATE, "EUR": 1.0}[ccy]), (ibkr.Client, "_next", {}), (ibkr.Ibkr, "_login", {}),
                (ibkr.Ibkr, "_listed", set()), (ibkr.Ibkr, "_names", {}), (ibkr.Ibkr, "_ended", {}), (ibkr.Ibkr, "_tried", {})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"FOLIOWARDEN_IBKR_PORT": str(self.bank.port)})
        env.start()
        self.addCleanup(env.stop)
        self.certificate(PEM)
        self.adapter = ibkr.Ibkr()

    def tearDown(self):
        self.assertFalse(self.bank.oversold, "sold more than there was")
        self.assertEqual(self.bank.too_fast, [], "IBKR locks out who asks too often")

    def certificate(self, pem, mode=0o600):
        path = ibkr.paths.ibkr_certificate_path(ibkr.database.DB_PATH)
        with open(path, "w") as f:
            f.write(pem)
        os.chmod(path, mode)
        return path

    def _sleep(self, seconds):
        self.time += seconds

    def order(self, side="BUY", symbol="CCC", shares=5.0, price=100.0, stop=90.0, ccy="USD", client_id="c1"):
        """Prices in euro, as the ledger has them: twice as much in dollars."""
        return Order(client_id=client_id, side=side, symbol=symbol, shares=shares, ref_price=price, stop=stop, ccy=ccy, run_id=1)

    def unknown(self, call, *args):
        """The outcome must be reported as unknown, never as 'not executed'."""
        with self.assertRaises(Exception) as caught:
            call(*args)
        self.assertNotIsInstance(caught.exception, OrderRejected)
        return str(caught.exception)

    def refused(self, pattern, call, *args):
        with self.assertRaisesRegex(OrderRejected, pattern):
            call(*args)

    def orders_sent(self):
        return [r for r in self.bank.requests if r[0] in ("POST", "DELETE") and re.search(r"/orders?(/|$)", r[1])]


class Gateway(IbkrTest):
    def test_only_this_computer_is_known(self):
        self.assertEqual(ibkr.HOST, "127.0.0.1")
        for path in ("//evil.example/x", "/x?y", "/a/../b", "https://api.ibkr.com", "/x@y", "/x#y", ""):
            with self.assertRaises(ValueError):
                self.adapter.client.call("GET", path)
        for port in ("0", "65536", "5000@evil.example", "-1", " 5000", "٥٠٠٠٠٠"):
            with mock.patch.dict(os.environ, {"FOLIOWARDEN_IBKR_PORT": port}), self.assertRaisesRegex(ibkr.NotSent, "Portnummer"):
                self.adapter.account()
        self.assertEqual(self.bank.requests, [])

    def test_another_certificate_gets_no_request(self):
        for other in (fake_ibkr.certificate()[0], PEM.replace("MI", "MJ", 1), "", "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----"):
            self.certificate(other)
            self.refused("Zertifikat", self.adapter.place_order, self.order())
        self.assertEqual(self.bank.requests, [])

    def test_a_certificate_signed_by_the_noted_one_is_another_one(self):
        """Trusting the noted certificate must not mean trusting what it vouches for."""
        connection = ibkr._open()
        connection._expected = b"another"
        with self.assertRaisesRegex(ibkr.NotSent, "anderen Zertifikat"):
            connection.connect()
        connection.close()

    def test_a_missing_or_open_certificate_file(self):
        path = self.certificate(PEM, 0o644)
        if os.name != "nt":
            self.refused("0600", self.adapter.place_order, self.order())
        os.remove(path)
        self.refused("ibkr_gateway.pem", self.adapter.place_order, self.order())
        self.assertEqual(self.bank.requests, [])

    def test_the_date_of_the_noted_certificate_does_not_matter(self):
        pem, key = fake_ibkr.certificate(1, datetime(2020, 1, 1, tzinfo=timezone.utc))
        bank = FakeIbkr(pem, key)
        self.addCleanup(bank.close)
        self.certificate(pem)
        with mock.patch.dict(os.environ, {"FOLIOWARDEN_IBKR_PORT": str(bank.port)}):
            self.assertEqual(self.adapter.account()["positions"], {})

    def test_no_gateway_or_one_without_encryption(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            with mock.patch.dict(os.environ, {"FOLIOWARDEN_IBKR_PORT": str(s.getsockname()[1])}):
                self.refused("läuft nicht", self.adapter.place_order, self.order())


class PaperOnly(IbkrTest):
    def test_any_other_account_is_refused_before_the_first_order(self):
        for paper, login in ((False, {"LOGIN_TYPE": 2}), (None, {"LOGIN_TYPE": 2}), ("true", {"LOGIN_TYPE": 2}), (True, {"LOGIN_TYPE": 1}), (True, {}), (True, {"LOGIN_TYPE": "2"}),
                             (True, {"LOGIN_TYPE": 2, "loginType": 1}), (True, {"LOGIN_TYPE": None})):
            with self.subTest(paper=paper, login=login):
                self.bank.paper, self.bank.login = paper, login
                self.time += 100
                self.refused("Paper-Konto", self.adapter.place_order, self.order())
                with self.assertRaises(ibkr.NotSent):
                    self.adapter.account()
                self.time += 100
        self.assertEqual(self.orders_sent(), [])
        self.assertFalse([r for r in self.bank.requests if r[1].startswith("/portfolio")], "nothing of another account is read")

    def test_a_change_to_a_live_account_is_noticed(self):
        self.adapter.place_order(self.order())
        before = len(self.orders_sent())
        self.time += 100
        self.bank.session, self.bank.login = "s2", {"LOGIN_TYPE": 1}
        self.refused("Paper-Konto", self.adapter.place_order, self.order("SELL"))
        self.time += 100
        self.bank.session, self.bank.paper = "s1", False
        self.refused("Paper-Konto", self.adapter.place_order, self.order("SELL"))
        self.assertEqual(len(self.orders_sent()), before)

    def test_several_or_strange_accounts(self):
        for accounts in ([ACCOUNT, "DU0000002"], ["../x"], [""], [None]):
            with self.subTest(accounts), mock.patch.object(self.bank, "accounts", accounts):
                self.refused("genau ein Konto", self.adapter.place_order, self.order())
        self.assertEqual(self.orders_sent(), [])


class Session(IbkrTest):
    def test_an_ended_login_is_named_and_nothing_is_sent(self):
        for change in ({"sso": False}, {"status": {"authenticated": False, "connected": False, "competing": False}}, {"status": {}}, {"login": {"LOGIN_TYPE": 2, "RESULT": False}},
                       {"wakes": False, "status": {"authenticated": False, "connected": True, "competing": False}}):
            with self.subTest(change), mock.patch.multiple(self.bank, **change):
                self.refused("neu anmelden", self.adapter.place_order, self.order())
                self.time += 100
        self.assertEqual(self.orders_sent(), [])

    def test_an_unused_session_is_opened_again_without_pushing_others_out(self):
        self.bank.status = {"authenticated": False, "connected": True, "competing": False}
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(self.bank.sent("POST", "/iserver/auth/ssodh"), [{"publish": True, "compete": False}])
        self.bank.status = {"authenticated": False, "connected": True, "competing": True}
        self.refused("woanders angemeldet", self.adapter.place_order, self.order("SELL"))
        self.assertEqual(len(self.bank.sent("POST", "/iserver/auth/ssodh")), 1)

    def test_the_login_ends_in_the_middle_of_a_sale(self):
        self.bank.hold(CCC, 5, 180.0)
        self.bank.on_cancel = lambda order: setattr(self.bank, "sso", False)
        self.assertIn("nicht zu klären", self.unknown(self.adapter.place_order, self.order("SELL")))
        self.assertEqual(len([r for r in self.orders_sent() if r[0] == "POST"]), 0)


class Buying(IbkrTest):
    def test_purchase_and_stop_are_one_request(self):
        fill = self.adapter.place_order(self.order())
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5, 0.62))
        sent, = self.bank.sent("POST", f"/iserver/account/{ACCOUNT}/orders")
        same = {"acctId": ACCOUNT, "conid": CCC, "quantity": 5, "outsideRTH": False}
        self.assertEqual(sent, {"orders": [
            {**same, "orderType": "LMT", "side": "BUY", "tif": "DAY", "price": 202.0, "cOID": "fw-c1", "useAdaptive": False},
            {**same, "orderType": "STP", "side": "SELL", "tif": "GTC", "price": 180.0, "parentId": "fw-c1"}]})
        self.assertEqual(self.bank.stops(CCC), [(5, 180.0)])

    def test_names_and_steps_of_the_price(self):
        self.bank.prices[BBB] = 0.5
        self.adapter.place_order(self.order(symbol="BBB-B", price=0.25, stop=0.225026))
        self.assertEqual([t["price"] for t in self.bank.sent()[0]["orders"]], [0.505, 0.4501])
        self.bank.rules[AAA] = {"incrementRules": [{"lowerEdge": 0, "increment": 0.05}]}
        self.adapter.place_order(self.order(symbol="AAA.DE", ccy="EUR", price=50.03, stop=45.03, client_id="c2"))
        self.assertEqual([t["price"] for t in self.bank.sent()[1]["orders"]], [50.5, 45.05])
        self.assertEqual(self.adapter.account()["positions"], {"BBB-B": 5.0, "AAA.DE": 5.0})

    def test_partial_fill_is_cut_off_and_its_stop_fits_whatever_ibkr_does_with_it(self):
        for child, client_id in (("follows", "c1"), ("stays", "c2")):
            with self.subTest(child):
                self.bank.orders.clear(), self.bank.positions.clear()
                self.bank.fill, self.bank.child = 3, child
                self.assertEqual(self.adapter.place_order(self.order(client_id=client_id)).shares, 3)
                self.assertEqual((self.bank.positions[CCC], self.bank.stops(CCC), len(self.bank.active(CCC))), (3, [(3, 180.0)], 1))

    def test_a_purchase_that_came_without_its_stop_is_protected_or_cancelled(self):
        self.bank.child = "never came"
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(self.bank.stops(CCC), [(5, 180.0)])
        self.bank.orders.clear(), self.bank.positions.clear()
        self.bank.fill = 0
        self.refused("nicht bestätigt", self.adapter.place_order, self.order(client_id="c2"))
        self.assertEqual(self.bank.active(CCC), [])

    def test_without_any_stop_the_shares_are_sold_again(self):
        self.bank.child, self.bank.refuse = "never came", {"stop": "no"}
        self.assertIn("wieder verkauft", self.unknown(self.adapter.place_order, self.order()))
        self.assertEqual((self.bank.active(CCC), self.bank.positions[CCC]), ([], 0))

    def test_unfilled_purchase_is_cancelled_with_its_stop(self):
        self.bank.fill = 0
        self.refused("nichts ausgeführt", self.adapter.place_order, self.order())
        self.assertEqual((self.bank.active(CCC), self.bank.positions), ([], {}))

    def test_a_purchase_that_cannot_be_cancelled_is_unknown(self):
        self.bank.fill, self.bank.slow_cancel = 0, True
        self.assertIn("nicht zu klären", self.unknown(self.adapter.place_order, self.order()))

    def test_a_stop_that_sold_at_once_is_not_replaced(self):
        real = self.bank._submit

        def submit(tickets):
            answer = real(tickets)
            self.bank.execute(self.bank.active(CCC)[0], 5, 179.0)
            return answer
        self.bank._submit = submit
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((self.bank.positions[CCC], len(self.bank.sent())), (0, 1))

    def test_orders_that_make_no_sense_are_not_sent(self):
        self.bank.hold(BBB, 1, 50.0)
        nan = float("nan")
        for wrong in ({"shares": 0}, {"shares": None}, {"shares": 1.5}, {"shares": nan}, {"stop": None}, {"stop": 100.0}, {"stop": nan}, {"price": None}, {"price": float("inf")},
                      {"symbol": "ZZZ"}, {"symbol": "TWO"}, {"symbol": "CCC.L"}, {"symbol": "CCC.DE"}, {"symbol": "../x"}, {"symbol": ""}, {"symbol": None}, {"ccy": "EUR"},
                      {"symbol": "BBB-B"}, {"shares": 1000.0}):
            with self.subTest(wrong), self.assertRaises(OrderRejected):
                self.adapter.place_order(self.order(**wrong))
        self.assertEqual(self.orders_sent(), [])

    def test_what_speaks_against_a_purchase(self):
        for pattern, name, value in (("geschlossen", "open_to", timedelta(0)), ("geschlossen", "open_from", timedelta(minutes=1)), ("zu wenig USD", "cash", {"EUR": 9e9, "USD": 1009.0}),
                                     ("zu wenig USD", "cash", {"EUR": 9e9}), ("Nichts gesendet", "cash", {}), ("ganzen USD", "rules", {CCC: {"priceMagnifier": 100}}),
                                     ("nicht handelbar", "rules", {CCC: {"canTradeAcctIds": ["DU9"]}}), ("Orderart .stop", "rules", {CCC: {"orderTypes": ["limit", "market"]}}),
                                     ("increment", "rules", {CCC: {"incrementRules": [], "increment": 0}})):
            with self.subTest(pattern, value=value), mock.patch.object(self.bank, name, value):
                self.refused(pattern, self.adapter.place_order, self.order())
        self.assertEqual(self.orders_sent(), [])


class Questions(IbkrTest):
    def test_harmless_ones_get_a_yes(self):
        self.bank.ask = {"buy": ["o354", "o10331", "o0", ("o163", fake_ibkr.TEXTS["o163"].format("SELL"))], "sell": ["o10151", "o10153", "o403"]}
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(self.adapter.place_order(self.order("SELL")).shares, 5)
        self.assertEqual(self.bank.answers, [True] * 7)
        self.assertEqual(self.bank.active(CCC), [])
        self.assertFalse([r for r in self.bank.requests if "suppress" in r[1]])

    def test_any_other_gives_the_purchase_up(self):
        for n, question in enumerate(("o163", "o383", "o451", "o403", "o382", "o10336", "p12", "new", "", ("o0", "Something else?"), ("o163", 'The order "SELL 5 CCC"'))):
            if question == "o163":
                question = ("o163", fake_ibkr.TEXTS["o163"].format("BUY"))
            with self.subTest(question):
                self.bank.ask, self.bank.answers = {"buy": ["o354", question]}, []
                self.refused("fragt nach", self.adapter.place_order, self.order(client_id=f"c{n}"))
                self.assertEqual(self.bank.answers, [True, False])
        self.assertEqual(self.bank.orders, [])

    def test_a_question_about_the_sale_puts_the_stop_back(self):
        self.bank.hold(CCC, 5, 180.0)
        self.bank.ask = {"sell": ["o451"]}
        self.refused("Stop steht wieder", self.adapter.place_order, self.order("SELL"))
        self.assertEqual((self.bank.positions[CCC], self.bank.stops(CCC)), (5, [(5, 180.0)]))

    def test_a_lost_yes_is_not_repeated(self):
        for answer, found in (("cut", False), ("cut after", True), ((503, {"error": "x"}), False), ((401, ""), False)):
            with self.subTest(answer):
                self.bank.orders.clear(), self.bank.positions.clear(), self.bank.requests.clear()
                self.bank.ask = {"buy": ["o354"]}
                self.bank.next_answers = [("POST", "/iserver/reply", answer)]
                if found:
                    self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
                else:
                    self.assertIn("nichts zu finden", self.unknown(self.adapter.place_order, self.order()))
                self.assertEqual((len(self.bank.sent("POST", "/iserver/reply")), len(self.bank.sent())), (1, 1))

    def test_endless_or_senseless_questions(self):
        self.bank.ask = {"buy": ["o354"] * 50}
        self.unknown(self.adapter.place_order, self.order())
        self.assertEqual(self.bank.orders, [])
        for question in ({"id": "../x", "message": ["a"], "messageIds": ["o354"]}, {"id": "r1", "message": ["a", "b"], "messageIds": ["o354"]}, {"id": "r1", "message": "a"}):
            self.bank.ask, self.bank.next_answers, self.bank.answers = {}, [("POST", "/iserver/account", (200, [question]))], []
            with self.assertRaises(Exception):
                self.adapter.place_order(self.order())
        self.assertEqual(self.bank.orders, [])
        self.assertFalse([b for b in self.bank.sent("POST", "/iserver/reply/r1") if b["confirmed"]])

    def test_a_rejection_that_offers_a_choice_is_a_no(self):
        self.bank.next_answers = [("POST", "/iserver/account", (200, {"orderId": 1, "text": "<b>Not</b> so", "options": ["Use on this order"], "prompt": True}))]
        self.refused("lehnt ab: Not so", self.adapter.place_order, self.order())


class Connection(IbkrTest):
    def test_an_unclear_answer_is_never_sent_again(self):
        for answer in ("cut", (500, {"error": "oops"}), (503, ""), (302, ""), (200, "no json"), (200, "[]"), (200, "[1]"), (200, "{}"), (200, '[{"order_id": NaN}]'), (200, "")):
            with self.subTest(answer):
                self.bank.requests.clear()
                self.bank.next_answers = [("POST", "/iserver/account", answer)]
                self.unknown(self.adapter.place_order, self.order())
                self.assertEqual(len(self.bank.sent()), 1)
        self.assertEqual(self.bank.orders, [])

    def test_cut_after_the_order_arrived(self):
        self.bank.next_answers = [("POST", "/iserver/account", "cut after")]
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((len(self.bank.sent()), self.bank.positions[CCC], self.bank.stops(CCC)), (1, 5, [(5, 180.0)]))

    def test_an_error_for_an_order_that_exists_is_not_believed(self):
        real = self.bank._submit

        def submit(tickets):
            real(tickets)
            return {"error": "cOID was used already"}
        self.bank._submit = submit
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual((len(self.bank.sent()), self.bank.stops(CCC)), (1, [(5, 180.0)]))

    def test_rate_limit(self):
        self.bank.next_answers = [("POST", "/iserver/account", (429, ""))]
        self.assertEqual(self.adapter.place_order(self.order()).shares, 5)
        self.assertEqual(len(self.bank.sent()), 2)
        self.bank.next_answers = [("GET", "/iserver/accounts", (429, ""))] * 3
        self.refused("keine weiteren Anfragen", self.adapter.place_order, self.order("SELL"))

    def test_an_incomplete_list_of_orders_is_not_an_empty_one(self):
        self.bank.hold(CCC, 5, 180.0)
        self.bank.hidden = 2
        self.assertEqual(self.adapter.place_order(self.order("SELL")).shares, 5)
        self.assertEqual(self.bank.active(CCC), [])
        self.bank.hold(CCC, 5, 180.0)
        self.bank.hidden = 99
        self.refused("orders", self.adapter.place_order, self.order("SELL", client_id="c2"))


class Selling(IbkrTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold(CCC, 5, 180.0)

    def sell(self, **kw):
        return self.adapter.place_order(self.order("SELL", **kw))

    def test_the_stop_is_gone_before_the_sale(self):
        fill = self.sell()
        self.assertEqual((fill.price, fill.shares, fill.fees), (100.0, 5.0, 0.62))
        self.assertEqual([r[0] for r in self.orders_sent()], ["DELETE", "POST"])
        self.assertEqual((self.bank.positions[CCC], self.bank.active(CCC)), (0, []))

    def test_a_stop_the_list_had_hidden_is_cancelled_after_the_sale(self):
        other, real = {**self.stop, "id": "77"}, self.bank._submit

        def submit(tickets):
            self.bank.orders.append(other)
            return real(tickets)
        self.bank._submit = submit
        self.assertEqual(self.sell().shares, 5)
        self.assertEqual(self.bank.active(CCC), [])
        self.assertEqual(other["status"], "Cancelled")

    def test_a_stop_that_cannot_be_ruled_out_after_the_sale_is_an_alarm(self):
        real = self.bank._submit

        def submit(tickets):
            self.bank.hidden = 99
            return real(tickets)
        self.bank._submit = submit
        self.assertIn("vielleicht noch ein Stop", self.unknown(self.sell))

    def test_stop_fires_just_before_it_is_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 5, 179.0)
        self.refused("schon ausgeführt", self.sell)
        self.assertEqual(self.bank.sent(), [])
        self.assertEqual([(f.shares, f.price, f.symbol) for f in self.adapter.poll_fills(SINCE)], [(5, 89.5, "CCC")])

    def test_stop_sold_a_part_before_it_was_cancelled(self):
        self.bank.on_cancel = lambda stop: self.bank.execute(stop, 2, 180.0)
        fill = self.sell()
        self.assertEqual((fill.shares, round(fill.price, 6), fill.fees), (5.0, 96.0, 1.24))
        self.assertEqual((self.bank.positions[CCC], self.bank.active(CCC)), (0, []))
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "the part is in the sale already")
        ibkr.Ibkr._ended.clear()
        self.bank.forgets = {self.stop["id"]}
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "also in the next session, when IBKR has forgotten the stop")

    def test_refused_or_unfilled_sale_puts_the_stop_back(self):
        for n, (refuse, fill) in enumerate((({"sell": "halted"}, None), ({}, 0))):
            with self.subTest(refuse):
                self.bank.refuse, self.bank.fill = refuse, fill
                self.refused("Stop steht wieder", self.adapter.place_order, self.order("SELL", client_id=f"c{n}"))
                self.assertEqual((self.bank.positions[CCC], self.bank.stops(CCC), len(self.bank.active(CCC))), (5, [(5, 180.0)], 1))

    def test_partial_sale_protects_the_rest_and_is_an_alarm(self):
        self.bank.fill = 2
        self.assertIn("2 von 5", self.unknown(self.sell))
        self.assertEqual((self.bank.positions[CCC], self.bank.stops(CCC)), (3, [(3, 180.0)]))

    def test_neither_sale_nor_stop_is_an_alarm(self):
        self.bank.refuse = {"sell": "halted", "stop": "halted"}
        self.assertIn("OHNE Stop", self.unknown(self.sell))

    def test_no_sale_while_the_stop_may_still_stand(self):
        self.bank.slow_cancel = True
        self.unknown(self.sell)
        self.assertEqual(self.bank.sent(), [])

    def test_sale_with_unknown_outcome_is_not_repeated(self):
        self.bank.next_answers = [("POST", "/iserver/account", "cut")]
        self.unknown(self.sell)
        self.assertEqual(len(self.bank.sent()), 1)

    def test_nothing_is_touched_when_something_does_not_fit(self):
        self.refused("Protokoll nennt 4", lambda: self.sell(shares=4.0))
        with mock.patch.object(self.bank, "open_to", timedelta(0)):
            self.refused("geschlossen", self.sell)
        with mock.patch.dict(self.stop, {"kind": "TRAIL"}):
            self.refused("andere offene Orders", self.sell)
        self.bank.add(CCC, "BUY", "LMT", 1, price=1.0)
        self.refused("andere offene Orders", self.sell)
        self.assertEqual((self.orders_sent(), self.stop["status"]), ([], "PreSubmitted"))

    def test_costs_that_come_late_or_never(self):
        self.bank.fees_late = True
        self.assertEqual(self.sell().fees, 0.0)


class MovingTheStop(IbkrTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold(CCC, 5, 180.0)

    def move(self, level):
        return self.adapter.set_stop(self.order("STOP", "CCC", None, None, level))

    def test_the_order_is_changed_with_all_its_fields(self):
        self.bank.ask = {"change": ["o0"]}
        self.move(95.0)
        sent, = self.bank.sent()
        self.assertEqual(sent, {"acctId": ACCOUNT, "conid": CCC, "orderType": "STP", "side": "SELL", "tif": "GTC", "quantity": 5, "outsideRTH": False, "price": 190.0})
        self.assertEqual((self.bank.stops(CCC), self.bank.sent("DELETE")), ([(5, 190.0)], []))

    def test_refused_or_questioned_the_old_one_stays(self):
        self.bank.refuse = {"change": "too close"}
        self.refused("der alte bleibt. .*too close", self.move, 95.0)
        self.bank.refuse, self.bank.ask = {}, {"change": ["o403"]}
        self.refused("der alte bleibt. .*fragt nach", self.move, 95.0)
        self.assertEqual(self.bank.stops(CCC), [(5, 180.0)])

    def test_never_down_and_not_without_need(self):
        self.move(90.0)
        for level in (85.0, 0, None, float("nan")):
            with self.assertRaises(OrderRejected):
                self.move(level)
        self.assertEqual(self.bank.sent(), [])

    def test_a_level_from_the_description_or_none_at_all(self):
        self.stop["bare"] = True
        self.refused("steht schon höher .180", self.move, 85.0)
        with mock.patch.object(self.bank, "_list", lambda query: {"snapshot": True, "orders": [{"account": ACCOUNT, "conid": CCC, "orderId": 1, "side": "SELL", "orderType": "Stop",
                                                                                            "status": "PreSubmitted", "totalSize": 5, "orderDesc": "Sell 5"}]}):
            self.refused("stop price", self.move, 95.0)
        self.assertEqual(self.bank.sent(), [])

    def test_lost_answer(self):
        self.bank.next_answers = [("POST", "/iserver/account", "cut after")]
        self.move(95.0)
        self.assertEqual((len(self.bank.sent()), self.bank.stops(CCC)), (1, [(5, 190.0)]))
        self.bank.next_answers = [("POST", "/iserver/account", "cut")]
        self.assertIn("nicht zu klären", self.unknown(self.move, 98.0))
        self.assertEqual(len(self.bank.sent()), 2)

    def test_the_stop_is_selling_or_has_sold(self):
        self.bank.execute(self.stop, 2, 179.0)
        self.refused("verkauft gerade", self.move, 95.0)
        self.bank.execute(self.stop, 3, 179.0)
        self.refused("schon ausgeführt", self.move, 95.0)
        self.assertEqual(self.bank.sent(), [])


class KeepingStops(IbkrTest):
    def setUp(self):
        super().setUp()
        self.stop = self.bank.hold(CCC, 5, 180.0)

    def at(self, *day, is_open=False):
        self.bank.now = datetime(*day, 22, 0, tzinfo=timezone.utc)
        self.bank.open_from, self.bank.open_to = (timedelta(hours=-1 if is_open else 11), timedelta(hours=17))

    def problem(self):
        found = self.adapter.keep_stops(["CCC"])
        return i18n.tx(found[0]) if found else None

    def test_the_end_of_the_next_quarter(self):
        for placed, end in (((2027, 1, 1), (2027, 6, 30)), ((2027, 3, 31), (2027, 6, 30)), ((2027, 4, 1), (2027, 9, 30)), ((2027, 9, 30), (2027, 12, 31)),
                            ((2027, 10, 1), (2028, 3, 31)), ((2027, 12, 31), (2028, 3, 31))):
            self.assertEqual(ibkr.ends(datetime(*placed, tzinfo=timezone.utc)), date(*end))

    def test_renewed_in_time_while_closed_and_only_once(self):
        self.at(2027, 5, 30)
        self.assertEqual((self.problem(), self.orders_sent()), (None, []))
        self.at(2027, 6, 1, is_open=True)
        self.assertEqual((self.problem(), self.orders_sent()), (None, []))
        self.at(2027, 6, 1)
        self.assertEqual((self.problem(), self.problem()), (None, None))
        self.assertEqual([r[0] for r in self.orders_sent()], ["DELETE", "POST"])
        self.assertEqual(self.bank.stops(CCC), [(5, 180.0)])

    def test_not_shortly_before_the_exchange_opens(self):
        self.at(2027, 6, 1)
        self.bank.open_from = timedelta(minutes=59)
        self.assertEqual((self.problem(), self.orders_sent()), (None, []))

    def test_what_cannot_be_renewed_is_reported(self):
        self.at(2027, 6, 24, is_open=True)
        self.assertRegex(self.problem(), "CCC verfällt bei IBKR am 30.06.2027")
        self.at(2027, 6, 24)
        self.bank.refuse = {"stop": "halted"}
        self.assertRegex(self.problem(), "5 Stück CCC liegen bei IBKR ohne Stop")

    def test_a_missing_stop_is_reported_and_not_invented(self):
        """IBKR cancels stops after a split: the old level would sell everything at once."""
        self.stop["status"] = "Cancelled"
        self.assertRegex(self.problem(), "5 Stück CCC liegen bei IBKR ohne Stop")
        self.stop.update(status="PreSubmitted", qty=3)
        self.assertRegex(self.problem(), "nicht genau ein wirksamer Stop")
        self.stop.update(qty=5, placed=self.bank.now)
        with mock.patch.object(self.bank, "_one", lambda order_id: {"order_id": int(order_id), "order_time": "soon"}):
            self.assertRegex(self.problem(), "nicht prüfen")
        self.assertEqual(self.orders_sent(), [])

    def test_not_while_an_order_is_on_its_way(self):
        with common.turn():
            self.assertEqual(self.adapter.keep_stops(["CCC"]), [])
        self.assertEqual(self.bank.requests, [])

    def test_a_look_every_half_minute_is_quick(self):
        self.problem()
        before = self.time = self.time + 30
        self.problem()
        self.assertLess(self.time - before, 3, "the app waits for this")


class Reading(IbkrTest):
    def test_triggered_stops_only(self):
        self.adapter.place_order(self.order())
        self.adapter.place_order(self.order("SELL", client_id="c2"))
        self.assertEqual(self.adapter.poll_fills(SINCE), [])
        stop = self.bank.hold(BBB, 4, 90.0)
        self.bank.execute(stop, 1, 89.0)
        self.time += 30
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "not sold completely yet")
        self.bank.execute(stop, 3, 91.0)
        for self.bank.forgets in (set(), {stop["id"]}):           # the second: sold in an earlier session
            self.time += 30
            fill, = self.adapter.poll_fills(SINCE)
            self.assertEqual((fill.symbol, fill.shares, fill.price, fill.fees, fill.broker_ref), ("BBB-B", 4, 45.25, 1.25, stop["id"]))
            self.assertTrue(fill.ts.startswith("2027-01-04T15:00:"))
        self.assertEqual(self.adapter.poll_fills("2027-02-01T10:00:00+01:00"), [])

    def test_a_part_sold_by_a_stop_is_never_taken_for_the_whole(self):
        stop = self.bank.hold(BBB, 4, 90.0)
        self.bank.execute(stop, 1, 89.0)
        stop["status"] = "Cancelled"
        self.bank.forgets = {stop["id"]}
        self.assertEqual(self.adapter.poll_fills(SINCE), [], "three are still there")
        self.bank.forgets = set()
        by_hand = self.bank.add(BBB, "SELL", "MKT", 3)
        self.bank.execute(by_hand, 3)
        self.time += 30
        self.assertEqual([f.broker_ref for f in self.adapter.poll_fills(SINCE)], [by_hand["id"]])

    def test_trades_without_the_number_of_their_order_are_not_passed_over(self):
        self.bank.execute(self.bank.hold(CCC, 5, 180.0), 5)
        del self.bank.trades[0]["order_id"]
        with self.assertRaisesRegex(ibkr.Unclear, "order_id"):
            self.adapter.poll_fills(SINCE)

    def test_cash_and_holdings(self):
        self.bank.cash = {"EUR": 100.0, "USD": -50.0, "JPY": 0.0}
        self.bank.positions = {AAA: 2, CCC: 0, 104: 1, BBB: -3}
        self.assertEqual(self.adapter.account(), {"cash": 75.0, "positions": {"AAA.DE": 2.0, "AAA.F": 1.0, "BBB-B": -3.0}})
        self.bank.cash = {"EUR": "NaN"}
        with self.assertRaises(ibkr.Unclear):
            self.adapter.account()

    def test_numbers_as_ibkr_writes_them(self):
        for written, value in (("1,977.60", 1977.6), ("-1,234,567", -1234567.0), ("5.0", 5.0), (3, 3.0)):
            self.assertEqual(ibkr.number({"x": written}, "x"), value)
        for wrong in ("1,97", "1.5K", "", None, True, "NaN"):
            with self.assertRaises(ibkr.Unclear):
                ibkr.number({"x": wrong}, "x")


class CheckByTheUser(IbkrTest):
    """tools/ibkr_check.py, here against the imitated gateway only."""

    def run_check(self, *argv, answer="yes"):
        with contextlib.redirect_stdout(io.StringIO()) as out, mock.patch.object(common, "app_rate", side_effect=AssertionError("must not need the app's data")):
            code = ibkr_check.main([*(argv or ("--symbol", "CCC"))], ask=lambda _: answer)
        self.assertFalse(os.path.exists(ibkr.paths.broker_lock_path(ibkr.database.DB_PATH)))
        self.assertNotIn(ACCOUNT, out.getvalue())
        return code, out.getvalue()

    def stop_fires(self):
        """The price falls while the check waits."""
        def sleep(seconds):
            self.time += seconds
            if seconds == 10:
                for stop in [o for o in self.bank.active(CCC) if o["price"] > 190]:
                    self.bank.execute(stop, 1, 199.0)
        p = mock.patch.object(ibkr, "_sleep", sleep)
        p.start()
        self.addCleanup(p.stop)

    def test_all_four_pass_and_nothing_is_left(self):
        self.stop_fires()
        code, text = self.run_check()
        self.assertEqual((code, text.count(" ok\n")), (0, 4), text)
        self.assertEqual((self.bank.positions[CCC], self.bank.active(CCC)), (0, []))
        self.assertEqual({o["qty"] for o in self.bank.orders}, {1}, "the smallest order")

    def test_without_a_yes_nothing_is_sent(self):
        self.assertEqual(self.run_check(answer="")[0], 1)
        self.assertEqual(self.bank.requests, [])

    def test_a_live_account_or_a_closed_exchange_is_named(self):
        with mock.patch.object(self.bank, "paper", False):
            self.assertRegex(self.run_check()[1], "account +FAILED: .*nicht eindeutig ein Paper-Konto")
        self.bank.open_from = timedelta(hours=1)
        self.assertRegex(self.run_check()[1], "account +ok\nplace_order +FAILED: the exchange of CCC is CLOSED.*opens on 20")
        self.assertEqual(self.orders_sent(), [])

    def test_without_a_price_from_ibkr_it_can_be_given(self):
        self.bank.prices[AAA] = 0.0
        self.assertRegex(self.run_check("--symbol", "AAA.DE")[1], "--price 70")
        self.bank.prices[AAA] = 50.0
        self.assertIn("Bought 1 at 50 EUR", self.run_check("--symbol", "AAA.DE", "--price", "50", "--wait", "0.1")[1])
        self.assertEqual((self.bank.positions[AAA], self.bank.active(AAA)), (0, []))

    def test_shares_of_the_user_are_left_alone(self):
        self.bank.hold(CCC, 5, 180.0)
        self.assertRegex(self.run_check()[1], "place_order +FAILED: you already hold")
        self.assertEqual(self.orders_sent(), [])

    def test_saving_the_certificate(self):
        path = ibkr.paths.ibkr_certificate_path(ibkr.database.DB_PATH)
        self.assertIn("saved already", self.run_check("--save-certificate", answer="")[1])
        other = self.certificate(fake_ibkr.certificate()[0]) and open(path).read()
        self.assertIn("ANOTHER", self.run_check("--save-certificate", answer="no")[1])
        self.assertEqual(open(path).read(), other)
        os.remove(path)
        code, text = self.run_check("--save-certificate")
        self.assertEqual(code, 0)
        self.assertRegex(text, r"([0-9A-F]{2}:){31}[0-9A-F]{2}")
        self.assertEqual(self.bank.requests, [], "only the certificate was looked at")
        self.assertEqual(self.adapter.account()["positions"], {})
        self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if n.startswith("ibkr_gateway.pem")], ["ibkr_gateway.pem"])
        self.bank.close()
        os.remove(path)
        self.assertEqual(self.run_check("--save-certificate")[0], 1)
        self.assertFalse(os.path.exists(path))


class WithTheLedger(IbkrTest):
    """The whole way: plan, guard rails, adapter, ledger, and the watch over a stop."""

    def setUp(self):
        super().setUp()
        broker.save_config({"adapter": "ibkr", "dry_run": False, "confirmed_at": "2027-01-01T10:00:00", "max_order_eur": 1000.0, "max_daily_eur": 3000.0, "max_orders_per_day": 5})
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
        self.time += 30
        simulation._LIVE_TICK["t"] = 0.0
        with simulation.use_book("live"):
            return simulation.tick()

    def test_while_only_tested_with_imitated_answers_it_sends_nothing(self):
        self.assertEqual(ibkr.TESTED, "fake")
        with self.assertRaisesRegex(simulation.SimError, "nicht für echte Orders freigegeben"):
            self.buy_plan()
        self.assertEqual(self.bank.requests, [])

    def test_buy_and_a_triggered_stop(self):
        with mock.patch.object(ibkr, "TESTED", "simulation"):
            self.buy_plan()
            self.assertEqual(self.tick(), [])
            self.assertEqual(broker.local_problems(self.rows("live")), [])
            self.bank.execute(self.bank.active(CCC)[0], 5, 178.0)
            self.tick(), self.tick()
        sales = [r for r in self.rows("live") if r["kind"] == "SELL"]
        self.assertEqual([(r["price"], r["amount"]) for r in sales], [(89.0, 444.38)])

    def test_a_missing_stop_is_a_problem_the_app_shows(self):
        with mock.patch.object(ibkr, "TESTED", "simulation"):
            self.buy_plan()
            self.bank.active(CCC)[0]["status"] = "Cancelled"
            self.tick()
        self.assertTrue(any("5 Stück CCC liegen bei IBKR ohne Stop" in p for p in safety.check()["problems"]))


if __name__ == "__main__":
    unittest.main()
