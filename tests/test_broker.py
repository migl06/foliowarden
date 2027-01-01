"""The real-money path, exercised with a fake adapter (no bank). What must hold: the simulation books are untouched, the live
book says what it is, nothing is sent without activation / within limits, every sent order ends up in the ledger or raises an alarm."""
import contextlib
import io
import sqlite3
import sys
import types
from datetime import datetime, timedelta
from unittest import mock

import broker
import database
import safety
import simulation
from broker import Fill, OrderRejected
from tests.support import TempDb


class FakeAdapter:
    def __init__(self):
        self.orders, self.stops, self.fills, self.account_positions = [], [], [], {}
        self.fill = None             # callable(order) -> Fill, default: fills at the reference price
        self.error = None

    def place_order(self, order):
        self.orders.append(order)
        if self.error:
            raise self.error
        return self.fill(order) if self.fill else Fill(price=order.ref_price, shares=order.shares, broker_ref=f"B{len(self.orders)}")

    def set_stop(self, order):
        self.stops.append(order)

    def poll_fills(self, since):
        return list(self.fills)

    def account(self):
        return {"cash": 0.0, "positions": dict(self.account_positions)}


class LiveTest(TempDb):
    def setUp(self):
        self.addCleanup(simulation.refresh_books)     # registered first = runs last, after the real DB path is back (no config there)
        super().setUp()
        self.adapter = FakeAdapter()
        sys.modules["broker_adapters.fake"] = types.SimpleNamespace(ADAPTER=lambda: self.adapter, TESTED="simulation")
        self.addCleanup(sys.modules.pop, "broker_adapters.fake", None)
        simulation._LIVE_TICK["t"] = 0.0

    def go(self, live=False, **kw):
        cfg = {"adapter": "fake", "dry_run": not live, "max_order_eur": 1000.0, "max_daily_eur": 3000.0, "max_orders_per_day": 5, **kw}
        if live:
            cfg.setdefault("confirmed_at", "2026-12-03T10:00:00")
        broker.save_config(cfg)
        simulation.refresh_books()
        simulation.init_sim_tables()

    def start_live_run(self):
        R = {**simulation.default_rules(), "mode": "live"}
        self.ledger_add([{"run_id": 1, "kind": "START", "eff_date": "2026-12-03", "amount": 10000.0,
                          "data": {"rules": R, "rules_text": [], "benchmark_price": 100.0}}], "live")

    def order(self, kind="BUY", symbol="AAA", shares=5.0, price=100.0, stop=90.0):
        def planner(rows):
            st = simulation._active_state(rows)
            e = {"run_id": st["run_id"], "kind": kind, "eff_date": "2026-12-03", "symbol": symbol, "name": symbol, "sector": "Tech",
                 "shares": shares, "price": price, "amount": -shares * price if kind == "BUY" else shares * price, "stop": stop,
                 "data": {"ccy": "EUR", "reason": "test"}}
            return [e], {"ok": True, "message": "Plan."}
        with simulation.use_book("live"):
            return simulation._transact(planner)

    def live_rows(self):
        return self.rows("live")


class SimulationBooksStayUntouched(LiveTest):
    def test_sim_books_use_the_pass_through_broker(self):
        for book in ("ki", "regel"):
            b = broker.for_book(book)
            self.assertFalse(b.is_live)
            self.assertIsNone(b.execute(None))
        with simulation.use_book("ki"):
            entries = [{"kind": "BUY", "symbol": "AAA"}]
            self.assertEqual(simulation._execute(entries), (entries, None))

    def test_live_book_exists_only_after_setup(self):
        self.assertNotIn("live", simulation.BOOKS)
        with self.assertRaises(simulation.SimError):
            with simulation.use_book("live"):
                pass
        self.go()
        self.assertIn("live", simulation.BOOKS)
        self.assertIn("sim_ledger_live", safety._ledger_tables(__import__("sqlite3").connect(database.DB_PATH)).values())


class HonestMode(LiveTest):
    def test_rules_name_the_mode(self):
        self.assertIn("Spielgeld", simulation.rules_text(simulation.default_rules())[0])
        live = {**simulation.default_rules(), "mode": "live"}
        text = " ".join(simulation.rules_text(live))
        self.assertIn("ECHTGELD", text)
        self.assertNotIn("Spielgeld", text)

    def test_live_start_needs_an_explicit_amount_within_the_broker_balance(self):
        self.go(live=True)
        self.adapter.account = lambda: {"cash": 800.0, "positions": {}}
        with simulation.use_book("live"), mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}):
            with self.assertRaisesRegex(simulation.SimError, "Einsatz angeben"):
                simulation.start()
            with self.assertRaisesRegex(simulation.SimError, "höher als das freie Guthaben"):
                simulation.start(1000.0)
            self.assertEqual(simulation.start(500.0)["ok"], True)
            self.assertEqual(simulation.status(with_tick=False)["run"]["rules"]["start_capital_eur"], 500.0)

    def test_sim_start_endpoint_never_touches_the_live_book(self):
        import main
        from fastapi.testclient import TestClient
        self.go()
        with mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}), mock.patch.object(simulation, "tick", lambda: []), \
                mock.patch.object(simulation, "any_market_open", lambda *a, **k: False):
            TestClient(main.app, base_url="http://localhost").post("/api/sim/start")
        self.assertEqual(self.rows("live"), [])

    def test_started_live_run_carries_the_mode(self):
        self.go()
        with simulation.use_book("live"), mock.patch.object(simulation, "_live", lambda *a, **k: {"price": 100.0}):
            simulation.start(500.0)
            st = simulation.status(with_tick=False)
        self.assertEqual(st["run"]["rules"]["mode"], "live")
        self.assertEqual(st["broker"]["mode"], "live")
        self.assertTrue(st["broker"]["dry_run"])
        self.assertNotIn("Spielgeld", " ".join(st["run"]["rules_text"]))


class GuardRails(LiveTest):
    def test_dry_run_records_but_sends_nothing(self):
        self.go()
        self.start_live_run()
        res = self.order()
        self.assertEqual(self.adapter.orders, [])
        self.assertIn("Trockenlauf", res["message"])
        d = __import__("json").loads(self.live_rows()[-1]["data"])
        self.assertTrue(d["broker"]["dry_run"])
        self.assertEqual(broker.recent_orders()[0][5], "dry_run")

    def test_real_fill_replaces_the_plan(self):
        self.go(live=True)
        self.start_live_run()
        self.adapter.fill = lambda o: Fill(price=101.5, shares=o.shares, fees=1.0, broker_ref="X1")
        res = self.order(shares=5.0, price=100.0)
        e = self.live_rows()[-1]
        self.assertEqual((e["price"], e["shares"], e["amount"]), (101.5, 5.0, -508.5))
        self.assertEqual(__import__("json").loads(e["data"])["broker"]["broker_ref"], "X1")
        self.assertIn("Ausgeführt", res["message"])
        self.assertEqual(self.adapter.orders[0].stop, 90.0, "the protective stop travels with the buy order")
        self.assertTrue(simulation.verify_chain(self.live_rows())["ok"])

    def test_nothing_is_sent_without_go_live(self):
        self.go(live=True, confirmed_at=None)
        self.start_live_run()
        with self.assertRaises(simulation.SimError):
            self.order()
        self.assertEqual(self.adapter.orders, [])
        self.assertEqual(len(self.live_rows()), 1)

    def test_limits_per_order_per_day_and_order_count(self):
        self.go(live=True, max_order_eur=400.0)
        self.start_live_run()
        with self.assertRaisesRegex(simulation.SimError, "Limit"):
            self.order(shares=5.0, price=100.0)       # 500 EUR > 400
        self.go(live=True, max_order_eur=1000.0, max_daily_eur=900.0)
        self.order(shares=5.0, price=100.0, symbol="AAA")
        with self.assertRaisesRegex(simulation.SimError, "Tageslimit"):
            self.order(shares=5.0, price=100.0, symbol="BBB")   # 500 + 500 > 900
        self.go(live=True, max_orders_per_day=1, max_daily_eur=9000.0)
        with self.assertRaisesRegex(simulation.SimError, "Tageslimit"):
            self.order(shares=1.0, price=100.0, symbol="CCC")
        self.assertEqual(len(self.adapter.orders), 1)

    def test_kill_switch(self):
        self.go(live=True)
        self.start_live_run()
        open(broker.kill_path(), "w").close()
        with self.assertRaisesRegex(simulation.SimError, "Not-Aus"):
            self.order()
        self.assertEqual(self.adapter.orders, [])

    def test_stop_moves_go_to_the_broker(self):
        self.go(live=True)
        self.start_live_run()
        self.order()
        def planner(rows):
            st = simulation._active_state(rows)
            return [{"run_id": 1, "kind": "STOP", "eff_date": "2026-12-03", "symbol": "AAA", "name": "AAA", "sector": "Tech", "stop": 95.0,
                     "data": {"reason": "test", "trigger": "manual"}}], {"ok": True, "message": "Stop."}
        with simulation.use_book("live"):
            simulation._transact(planner)
        self.assertEqual([o.stop for o in self.adapter.stops], [95.0])

    def test_live_run_cannot_end_with_open_positions(self):
        self.go()
        self.start_live_run()
        self.order()
        with simulation.use_book("live"), mock.patch.object(simulation, "tick", lambda: []), self.assertRaisesRegex(simulation.SimError, "verkaufen"):
            simulation.end("Test")


class OnlyTestedAdapters(LiveTest):
    def level(self, level):
        module = sys.modules["broker_adapters.fake"]
        if level is None:
            del module.TESTED
        else:
            module.TESTED = level

    def command(self, *argv, typed=None):
        with contextlib.redirect_stdout(io.StringIO()) as out, \
                mock.patch("builtins.input", side_effect=[typed] if typed else AssertionError("must not ask")):
            code = broker._main(["broker.py", *argv])
        return code, out.getvalue()

    def test_go_live_needs_a_test_at_the_bank(self):
        for level in ("fake", None, "", "Simulation", 1, ["real"]):
            with self.subTest(level):
                sys.modules["broker_adapters.fake"].TESTED = "simulation"
                self.level(level)
                self.go()
                code, text = self.command("go-live")
                self.assertEqual(code, 1)
                self.assertIn("nicht für echte Orders freigegeben", text)
                self.assertTrue(broker.load_config()["dry_run"])
        for level in ("simulation", "real"):
            self.level(level)
            self.go()
            self.assertEqual(self.command("go-live", typed=broker.CONFIRM_PHRASE)[0], 0)
            self.assertFalse(broker.load_config()["dry_run"])

    def test_sending_is_refused_even_with_a_released_config(self):
        self.go(live=True)
        self.start_live_run()
        self.order()
        for level in ("fake", None):
            self.level(level)
            for act in (lambda: self.order(symbol="BBB"), lambda: self.order(kind="SELL"), lambda: broker.LiveBroker().assert_ready()):
                with self.assertRaisesRegex((simulation.SimError, OrderRejected), "nicht für echte Orders freigegeben"):
                    act()
        self.assertEqual(len(self.adapter.orders), 1)
        self.adapter.fills = [Fill(price=89.5, shares=5.0, broker_ref="S1", symbol="AAA", ts=datetime.now().astimezone().isoformat())]
        with simulation.use_book("live"):
            self.assertEqual([e["kind"] for e in simulation.tick()], ["SELL"], "a stop that triggered is still booked")

    def test_dry_run_works_with_an_adapter_that_names_no_test(self):
        self.level(None)
        self.assertEqual(self.command("setup", "--adapter", "fake")[0], 0)
        simulation.refresh_books()
        simulation.init_sim_tables()
        self.start_live_run()
        self.assertIn("Trockenlauf", self.order()["message"])
        self.assertIsNone(broker.public_status()["tested"])

    def test_setup_and_status_say_how_it_was_tested(self):
        for level, words in (("fake", "nur mit nachgebauten Antworten"), ("simulation", "am Testsystem"), ("real", "mit echten Orders"), (None, "nein")):
            self.level(level)
            for argv in (("setup", "--adapter", "fake"), ("status",)):
                self.assertIn(f"geprüft: {words}", self.command(*argv)[1])
            self.assertEqual(broker.public_status()["tested"], level)

    def test_status_survives_an_adapter_that_does_not_load(self):
        broker.save_config({"adapter": "gone", "dry_run": True, "max_order_eur": 1.0, "max_daily_eur": 1.0, "max_orders_per_day": 1})
        self.assertEqual(self.command("status")[0], 0)
        self.assertIsNone(broker.public_status()["tested"])


class NoSilentMoneyMovement(LiveTest):
    def _age_orders(self):
        c = sqlite3.connect(broker.orders_path())
        c.execute("UPDATE orders SET ts = ?", ((datetime.now() - timedelta(minutes=10)).isoformat(timespec="seconds"),))
        c.commit()
        c.close()

    def test_refusal_by_the_broker_is_clean(self):
        self.go(live=True)
        self.start_live_run()
        self.adapter.error = OrderRejected("Kein Handel möglich")
        with self.assertRaisesRegex(simulation.SimError, "Kein Handel"):
            self.order()
        self._age_orders()
        self.assertEqual(broker.local_problems(self.live_rows()), [])
        self.assertEqual(broker.recent_orders()[0][5], "rejected")

    def test_unknown_outcome_raises_the_alarm_and_stops_the_sim_jobs(self):
        self.go(live=True)
        self.start_live_run()
        self.adapter.error = RuntimeError("Timeout")
        with self.assertRaisesRegex(simulation.SimError, "unklar"):
            self.order()
        self._age_orders()
        res = safety.check()
        self.assertFalse(res["sim_ok"])
        self.assertTrue(any("Echtgeld-Order" in p for p in res["problems"]))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(safety.sim_gate())

    def test_filled_order_that_never_reached_the_ledger_is_flagged(self):
        self.go(live=True)
        self.start_live_run()
        with mock.patch.object(simulation, "_append", side_effect=sqlite3.OperationalError("disk full")), self.assertRaises(sqlite3.OperationalError):
            self.order()
        self.assertEqual(len(self.adapter.orders), 1, "the order WAS sent")
        self._age_orders()
        self.assertTrue(any("Echtgeld-Order" in p for p in broker.local_problems(self.live_rows())))

    def test_partial_sale_is_loud(self):
        self.go(live=True)
        self.start_live_run()
        self.order()
        self.adapter.fill = lambda o: Fill(price=100.0, shares=2.0, broker_ref="P1")
        with self.assertRaisesRegex(simulation.SimError, "Teilausführung"):
            self.order(kind="SELL")
        self._age_orders()
        self.assertTrue(broker.local_problems(self.live_rows()))

    def test_order_in_flight_is_not_an_alarm_yet(self):
        self.go(live=True)
        self.start_live_run()
        self.order()
        self.assertEqual(broker.local_problems(self.live_rows()), [])


class StopsAtTheBroker(LiveTest):
    def test_triggered_stop_becomes_a_sell_entry_once(self):
        self.go(live=True)
        self.start_live_run()
        self.order(shares=5.0, price=100.0, stop=90.0)
        self.adapter.fills = [Fill(price=89.5, shares=5.0, fees=1.0, broker_ref="S1", symbol="AAA", ts=datetime.now().astimezone().isoformat())]
        with simulation.use_book("live"):
            out = simulation.tick()
            simulation._LIVE_TICK["t"] = 0.0
            again = simulation.tick()
        self.assertEqual([e["kind"] for e in out], ["SELL"])
        self.assertEqual(again, [], "the same fill is never booked twice")
        sell = self.live_rows()[-1]
        self.assertEqual((sell["price"], sell["amount"]), (89.5, 446.5))
        self.assertEqual(simulation._replay(self.live_rows())["positions"], {})

    def test_account_mismatch_is_reported(self):
        self.go(live=True)
        self.start_live_run()
        self.order(shares=5.0)
        self.adapter.account_positions = {"AAA": 3.0}
        with simulation.use_book("live"):
            simulation.tick()
        res = safety.check()
        self.assertTrue(any("Abgleich mit dem Broker" in p for p in res["problems"]), res["problems"])
        self.assertFalse(res["sim_ok"])

    def test_matching_account_is_quiet(self):
        self.go(live=True)
        self.start_live_run()
        self.order(shares=5.0)
        self.adapter.account_positions = {"AAA": 5.0}
        with simulation.use_book("live"):
            simulation.tick()
        self.assertTrue(safety.check()["ok"])
