"""The banner of the Sim-Depots: each from its own ledger, each remembering on its own what it has shown."""
import json
import shutil
import subprocess
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from tests import ROOT, support

import history
import simulation
import surprise
import surprise_sim
from trading_calendar import is_trading_day

TODAY = date(2026, 6, 17)   # a Wednesday


def trading_days_before(today, n):
    days, day = [], today
    while len(days) < n:
        day -= timedelta(days=1)
        if is_trading_day(day):
            days.insert(0, day)
    return days


def at(day, hour, price):
    return datetime(day.year, day.month, day.day, hour), price


def market(today, changes, shares=10.0):
    """(start day, closes) of a stock that moves one share price by `changes` per trading day after being bought at 100."""
    days = trading_days_before(today, len(changes))
    price, closes = 100.0, {}
    for d, c in zip(days, changes):
        price += c / shares
        closes[d.isoformat()] = round(price, 4)
    return days[0], closes


def node(payload):
    res = subprocess.run(["node", "tests/js/surprise_cases.mjs"], cwd=ROOT, input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr[-3000:]
    return json.loads(res.stdout)


class Depots(support.TempDb):
    def setUp(self):
        super().setUp()
        surprise_sim._CACHE.clear()
        surprise._BARS.clear()
        self.closes, self.bars = {}, {}
        for target, name, value in (
                (history, "_fetch_closes", lambda symbols, start: ({s: self.closes[s] for s in symbols if s in self.closes}, {})),
                (history, "_intraday_bars", lambda sym, period, interval: self.bars.get(sym, []))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def depot(self, book, symbol, changes, today=TODAY):
        start, self.closes[symbol] = market(today, changes)
        self.start_run(book=book)
        with simulation.use_book(book):
            conn = simulation._conn()
            try:   # the test ledger's START is moved to the first day of this market
                conn.execute(f"DROP TRIGGER {simulation._table()}_no_update")
                conn.execute(f"UPDATE {simulation._table()} SET eff_date = ?", (start.isoformat(),))
                conn.commit()
            finally:
                conn.close()
        self.buy(symbol=symbol, date=start.isoformat(), book=book)

    def test_each_depot_has_its_own_history_and_memory(self):
        self.depot("ki", "AAA", [10] * 25 + [50])
        self.depot("regel", "BBB", [-10] * 25 + [-50])
        sim, regel = surprise.claim(TODAY, "sim"), surprise.claim(TODAY, "regel")
        self.assertEqual((sim["tone"], sim["kind"], sim["change"]), ("win", "record", 50.0))
        self.assertEqual((regel["tone"], regel["kind"], regel["change"]), ("loss", "record", -50.0))
        self.assertIsNone(surprise.claim(TODAY, "sim"))
        self.assertIsNone(surprise.claim(TODAY, "regel"))
        self.assertTrue(surprise.seen("sim") and surprise.seen("regel"))
        self.assertEqual((surprise.seen(), surprise.banner_day()), ([], ""))   # the real depot is untouched

    def test_today_of_a_sim_depot(self):
        self.depot("ki", "AAA", [10] * 25)
        surprise.set_setting("surprise_banner_day_sim", TODAY.isoformat())
        last = self.closes["AAA"][max(self.closes["AAA"])]
        self.assertIsNone(surprise.claim(TODAY, "sim"))                        # no price today: nothing is live
        before = surprise.last_completed(TODAY)
        surprise._BARS.clear()   # five minutes later
        self.bars["AAA"] = [at(before, 17, last), at(TODAY, 10, last + 2), at(TODAY, 11, last + 8)]
        found = surprise.claim(TODAY, "sim")
        self.assertEqual((found["kind"], found["live"], found["change"]), ("record", True, 80.0))

    def test_nothing_is_live_without_trading(self):
        holiday = date(2026, 12, 24)
        self.depot("ki", "AAA", [10] * 25, today=holiday)
        surprise.set_setting("surprise_banner_day_sim", holiday.isoformat())
        self.bars["AAA"] = [at(date(2026, 12, 23), 17, 125.0), at(holiday, 10, 900.0), at(holiday, 11, 900.0)]
        self.assertIsNone(surprise.claim(holiday, "sim"))

    def test_minimum_of_days_stays(self):
        self.depot("ki", "AAA", [10] * 10 + [500])
        found = surprise.claim(TODAY, "sim")
        self.assertNotEqual(found and found["kind"], "record")

    def test_without_a_run_or_bank_nothing_is_used_up(self):
        for depot in ("sim", "regel", "live", "nonsense"):
            self.assertIsNone(surprise.claim(TODAY, depot))
        self.assertEqual([surprise.banner_day(d) for d in surprise.SIM_DEPOTS], [""] * 3)

    def test_asking_books_nothing_and_leaves_the_ledger(self):
        self.depot("ki", "AAA", [10] * 25 + [50])
        before = self.rows()
        surprise.claim(TODAY, "sim")
        self.assertEqual(self.rows(), before)

    def test_an_event_of_a_sim_depot_goes_to_the_other_device(self):
        self.depot("ki", "AAA", [10] * 25 + [50])
        shown = surprise.claim(TODAY, "sim")
        sent = surprise.events(TODAY)
        self.assertEqual(list(sent), ["sim"])
        for key in ("surprise_seen_sim", "surprise_banner_day_sim", surprise.EVENTS_KEY):
            surprise.set_setting(key, "")
        self.closes.clear()                                          # no prices at all on this one
        surprise.merge(None, {**sent, "live": sent["sim"]}, TODAY)
        self.assertEqual(surprise.claim(TODAY, "sim"), shown)
        self.assertIsNone(surprise.claim(TODAY, "sim"))
        self.assertIsNone(surprise.claim(TODAY, "live"))             # no such depot here

    def test_the_quote_on_screen_counts_between_the_hourly_prices(self):
        today = date.today()
        basis = {"capital": 1000.0, "start": today.isoformat(), "entries": [
            {"date": today.isoformat(), "kind": k, "symbol": s, "shares": n, "price": p, "amount": a}
            for k, s, n, p, a in (("START", None, None, None, 1000.0), ("BUY", "AAA", 10.0, 100.0, -1000.0))]}
        self.closes["AAA"] = {}
        self.bars["AAA"] = [at(today, 0, 100.0)]
        for age, expected in ((0, 50.0), (4000, 0.0)):
            with mock.patch.dict(simulation._QUOTE_CACHE, {"AAA": {"price": 105.0, "time": time.time() - age}}):
                self.assertEqual(surprise_sim.Source("ki", basis, today).intraday()[-1]["profit"], expected)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_phone_counts_the_same(self):
        start, closes = market(TODAY, [10, -20, 30, 5, -5] * 3)
        day = lambda n: (start + timedelta(days=n)).isoformat()
        entry = lambda n, kind, sym, shares, price, amount: {"date": day(n), "kind": kind, "symbol": sym, "shares": shares, "price": price, "amount": amount}
        basis = {"capital": 10000.0, "start": day(0), "entries": [
            entry(0, "START", None, None, None, 10000.0), entry(0, "BUY", "AAA", 10.0, 100.0, -1001.0), entry(1, "BUY", "BBB", 5.0, 50.0, -251.0),
            entry(5, "DIV", "AAA", None, None, 7.5), entry(8, "SPLIT", "AAA", 20.0, None, None), entry(9, "SELL", "BBB", 5.0, 60.0, 299.0)]}
        splits = {"AAA": [[day(8), 2.0]]}
        bars = {"AAA": [[f"{day(15)}T10:00", 111.0], [f"{TODAY}T10:00", 113.0]], "BBB": [[f"{TODAY}T11:00", 70.0]]}
        closes = {"AAA": closes}   # BBB has no prices: the booking price stands in
        got = node({"sim": {"basis": basis, "closes": closes, "splits": splits, "bars": bars, "today": TODAY.isoformat()}})["sim"]
        points, priced = surprise_sim.daily(basis, closes, splits, TODAY)
        self.assertEqual(got["daily"], {"points": points, "priced": priced})
        self.assertEqual(got["intraday"], surprise_sim.intraday(basis, bars, closes, splits, TODAY))
        self.assertEqual([p["date"] for p in got["intraday"]][-1], f"{TODAY}T10:00")   # BBB is sold: it does not trade today
        self.assertLess(priced[day(1)], 1.0)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_phone_keeps_the_depots_apart(self):
        today = date.today()
        books = {}
        closes = {}
        for book, symbol, changes in (("ki", "AAA", [10] * 25 + [50]), ("regel", "BBB", [-10] * 25 + [-50])):
            self.depot(book, symbol, changes, today=today)
            books[book] = {"surprise": surprise_sim.basis(book)}
            closes[symbol] = self.closes[symbol]
        got = node({"claims": {"snapshot": {"books": books}, "closes": closes, "depots": ["sim", "regel", "sim", "live"]}})
        self.assertEqual([c and (c["tone"], c["kind"]) for c in got["claimed"]], [("win", "record"), ("loss", "record"), None, None])
        self.assertEqual(sorted(got["events"]), ["regel", "sim"])
        self.assertEqual(surprise._checked(got["events"], today.isoformat()), got["events"])   # the PC takes them as they are


if __name__ == "__main__":
    unittest.main()
