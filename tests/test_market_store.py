"""The depot's pages after a restart (market_store.py), with invented prices and a network that is slow, broken or away."""
import json
import threading
import time
from datetime import date, datetime, timedelta
from unittest import mock

import pandas as pd
import yfinance

import analytics
import database
import dbaccess
import history
import main
import market_data
import market_store
import phone_state
from tests.support import TempDb

SLOW = 0.25
LONG_AGO = 86400.0


class Net:
    """Yahoo as far as the depot's pages use it. Every request takes a moment and is counted."""

    def __init__(self):
        self.delay, self.down, self.empty = 0.0, False, False
        self.price, self.splits, self.rate = {}, {}, 1.25      # symbol -> close of every day
        self.sector = "Technology"
        self.bars, self.bar_splits = {}, {}      # symbol -> intraday close; symbol -> ex date its intraday bars name
        self.asked = []
        self.at_once, self.most = {}, 0
        self.lock = threading.Lock()

    def ask(self, what, symbol):
        with self.lock:
            self.asked.append((what, symbol))
            self.at_once[what, symbol] = self.at_once.get((what, symbol), 0) + 1
            if what == "history":
                self.most = max(self.most, self.at_once[what, symbol])
        time.sleep(self.delay)
        with self.lock:
            self.at_once[what, symbol] -= 1
        if self.down:
            raise OSError("no network")

    def ticker(self, symbol):
        net = self

        class Ticker:
            fast_info = mock.Mock(currency="USD" if symbol.startswith("US") else "EUR", last_price=net.rate)
            calendar = {}

            @property
            def info(self):
                net.ask("info", symbol)
                return {} if net.empty else {"quoteType": "EQUITY", "sector": net.sector, "country": "Germany", "dividendRate": 1.0,
                                             "currency": self.fast_info.currency, "exDividendDate": (date.today() + timedelta(days=9)).isoformat()}

            def history(self, start=None, period=None, interval="1d", auto_adjust=False):
                net.ask("history" if interval == "1d" else "bars", symbol)
                if not net.empty and interval != "1d" and symbol in net.bars:
                    days = pd.bdate_range(end=date.today(), periods=3)
                    ratio = [2.0 if d.strftime("%Y-%m-%d") == net.bar_splits.get(symbol) else 0.0 for d in days]
                    return pd.DataFrame({"Close": [net.bars[symbol]] * 3, "Stock Splits": ratio}, index=days)
                if net.empty or interval != "1d":
                    return pd.DataFrame()
                days = pd.bdate_range(start or date.today() - timedelta(days=400), date.today())
                close = net.rate if symbol.endswith("=X") else net.price.get(symbol, 10.0)
                splits = [net.splits.get(symbol, {}).get(d.strftime("%Y-%m-%d"), 0.0) for d in days]
                return pd.DataFrame({"Close": [close] * len(days), "Stock Splits": splits}, index=days)
        return Ticker()

    def search(self, query, max_results=5):
        self.ask("search", query)
        return mock.Mock(quotes=[] if self.empty else [{"symbol": f"{query[-3:]}.DE"}])

    def quote(self, symbol):
        self.ask("quote", symbol)
        return {"price": self.rate}


def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


class Restart(TempDb):
    PAGES = {"portfolio": main.get_portfolio, "history": main.portfolio_history, "stats": main.portfolio_stats,
             "analytics": main.get_portfolio_analytics_endpoint, "analysis": main.get_portfolio_analysis_summary,
             "brokers": main.portfolio_history_brokers}

    def setUp(self):
        super().setUp()
        self.net = Net()
        for target, name, value in ((yfinance, "Ticker", self.net.ticker), (yfinance, "Search", self.net.search),
                                    (market_data, "yahoo_quote", self.net.quote), (market_data, "_has_daily_prices", lambda s: True)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.restart)
        self.restart()
        self.hold("Beispielbank", "XX0000000AAA", "", 10, 60)
        self.hold("Musterbroker", "XX0000000USB", "USB", 5, 40)

    def restart(self):
        """The server ends (nothing under way) and starts again: only the database is left."""
        self.settle()
        market_store.forget()
        for cache in (history._SYMBOL_CACHE, history._BROKER_CACHE, history._FX_HISTORY, history._BARS_CACHE, history._BAR_SPLITS,
                      history._SPLIT_ASKED, analytics.METADATA_CACHE,
                      market_data.FX_CACHE, market_data.FX_FAILED, market_data.EARNINGS_CACHE, market_data._PRIMARY_CACHE):
            cache.clear()
        history._HISTORY_CACHE.clear()
        history._HISTORY_CACHE.update(key=None, time=0, data=None)

    def settle(self):
        end = time.time() + 20
        while market_store._busy:
            self.assertLess(time.time(), end, "a fetch never ends")
            time.sleep(0.01)

    def age(self, seconds=LONG_AGO):
        conn = database.get_connection()
        conn.execute("UPDATE market_store SET time = time - ?", (seconds,))
        conn.commit()
        conn.close()

    def hold(self, broker, isin, symbol, shares, days, price=10.0):
        database.save_position({"broker": broker, "symbol": symbol or isin, "isin": isin, "wkn": "", "name": f"Test {isin[-3:]}", "shares": shares,
                                "buy_price": price, "current_price": 12.0, "day_change_percent": 0.0, "day_change_amount": 0.0, "currency": "EUR"})
        self.book(broker, isin, shares, days, price)

    def book(self, broker, isin, shares, days, price=10.0):
        database.add_transaction({"broker": broker, "isin": isin, "name": f"Test {isin[-3:]}", "type": "BUY", "shares": shares, "price": price,
                                  "total_amount": shares * price, "date": ago(days), "order_no": f"{isin}-{days}-{shares}", "source_file": "test"})

    def fill(self):
        for page in self.PAGES.values():
            page()
        self.settle()

    def value(self, answer=None, back=2):
        return (answer or main.portfolio_history())["points"][-back]["value"]

    def test_pages_answer_at_once_and_newer_values_follow(self):
        self.fill()
        self.assertEqual(self.value(), 10 * 10 + 5 * 8)       # 5 shares at 10 USD, 1.25 USD per euro
        self.age()
        self.restart()
        self.net.delay, self.net.asked, self.net.most = SLOW, [], 0
        self.net.price, self.net.sector = {"AAA.DE": 20.0}, "Energy"
        for name, page in self.PAGES.items():
            began = time.time()
            answer = page()
            self.assertLess(time.time() - began, SLOW, name)
            self.assertTrue(answer["refreshing"], name)
        self.assertEqual(self.value(), 140)                   # the old ones
        self.settle()
        self.assertEqual(self.net.most, 1)                    # nothing asked for twice at the same time
        self.assertEqual(len([a for a in self.net.asked if a == ("history", "AAA.DE")]), 1)
        self.net.asked = []
        answers = {name: page() for name, page in self.PAGES.items()}
        self.assertEqual([n for n, a in answers.items() if "refreshing" in a], [])
        self.assertEqual(self.value(answers["history"]), 240)
        self.assertEqual(answers["analysis"]["sectors"][0]["name"], "Energie & Öl")
        self.assertEqual(self.net.asked, [])

    def test_the_last_point_follows_the_quotes_also_on_old_series(self):
        self.fill()
        self.age()
        self.restart()
        self.net.down = True
        database.update_position_prices([("XX0000000AAA", 30.0, 0.0, 0.0)])
        self.assertEqual(self.value(back=1), 10 * 30 + 5 * 12)

    def test_without_network_good_values_stay_and_the_page_stops_asking(self):
        self.fill()
        self.age()
        for broken in ({"down": True}, {"empty": True}):
            self.restart()
            self.net.down, self.net.empty = broken.get("down", False), broken.get("empty", False)
            for page in self.PAGES.values():
                page()
            self.settle()
            self.net.asked = []
            answers = {name: page() for name, page in self.PAGES.items()}
            self.assertEqual([n for n, a in answers.items() if "refreshing" in a], [], broken)
            self.assertEqual(self.net.asked, [])
            self.assertEqual(self.value(answers["history"]), 140)
            self.assertEqual({s["name"] for s in answers["analysis"]["sectors"]}, {"Technologie"})
        self.net.down = self.net.empty = False                  # a while later it is back
        self.net.price = {"AAA.DE": 20.0}
        with mock.patch.object(market_store, "RETRY", -1):
            self.assertTrue(main.portfolio_history()["refreshing"])
            self.settle()
        self.assertEqual(self.value(), 240)

    def test_a_first_start_without_network_is_not_waited_for_again(self):
        self.net.down = True
        self.fill()
        self.restart()
        self.net.down, self.net.delay = False, SLOW
        for name, page in self.PAGES.items():
            began = time.time()
            page()
            self.assertLess(time.time() - began, SLOW, name)
        self.settle()
        main.portfolio_history()       # the symbol is known now, its prices follow
        self.settle()
        self.assertEqual(self.value(), 140)

    def test_prices_without_exchange_rates_do_not_replace_good_ones(self):
        self.fill()
        self.age()
        self.restart()
        real = self.net.ask

        def no_rates(what, symbol):
            real(what, symbol)
            if symbol.endswith("=X"):
                raise OSError("no network")
        with mock.patch.object(self.net, "ask", no_rates):
            self.net.price = {"USB": 1000.0}
            main.portfolio_history()
            self.settle()
        self.assertEqual(self.value(), 140)

    def test_an_answer_with_holes_does_not_replace_a_whole_series(self):
        start = datetime.now() - timedelta(days=60)
        days = [ago(n) for n in range(60, 0, -1)]
        whole = ({d: 10.0 for d in days}, [], "EUR")
        with market_store.shown(), mock.patch.object(history, "_load_closes", return_value=whole):
            history._fetch_closes(["ZZZ"], start)
        with mock.patch.object(history, "_load_closes", return_value=({days[-1]: 99.0}, [], "EUR")):
            self.assertFalse(history._found_closes("ZZZ", start)[1])
        with mock.patch.object(history, "_load_closes", return_value=({(date.today() + timedelta(days=30)).isoformat(): 99.0}, [], "EUR")):
            self.assertTrue(history._found_closes("ZZZ", start)[1])       # the old one has long ended

    def test_a_new_booking_loads_only_what_is_missing(self):
        self.fill()
        self.net.asked = []
        self.hold("Beispielbank", "XX0000000CCC", "CCC", 1, 30)
        self.assertEqual(self.value(), 150)
        self.assertEqual([s for what, s in self.net.asked if what == "history"], ["CCC"])
        self.net.asked = []
        self.book("Beispielbank", "XX0000000AAA", 2, 90)         # earlier than the stored series
        before = main.portfolio_history()
        self.assertTrue(before["refreshing"])
        self.settle()
        points = main.portfolio_history()["points"]
        self.assertEqual((points[0]["date"], points[0]["value"], points[-2]["value"]), (ago(90), 20, 170))
        self.assertEqual(market_store.peek("closes", "AAA.DE")["start"], ago(97))

    def test_a_changed_booking_counts_at_once(self):
        self.fill()
        tx = next(t for t in database.get_transactions() if t["isin"].endswith("AAA"))
        database.add_transaction({**tx, "shares": 4, "total_amount": 40.0})
        self.assertEqual(self.value(), 4 * 10 + 40)

    def test_prices_and_splits_change_together(self):
        self.net.price = {"AAA.DE": 40.0}
        self.fill()
        self.age()
        self.restart()
        self.net.price, self.net.splits = {"AAA.DE": 10.0}, {"AAA.DE": {pd.bdate_range(end=date.today(), periods=4)[0].strftime("%Y-%m-%d"): 4.0}}
        self.assertEqual(self.value(), 10 * 40 + 40)            # both from before the split
        self.settle()
        self.assertEqual(self.value(), 40 * 10 + 40)            # both from after it

    def split_today(self, listed=True):
        """AAA splits 2:1 after its closes were stored; `listed`: Yahoo's daily rows know it too."""
        today = pd.bdate_range(end=date.today(), periods=1)[0].strftime("%Y-%m-%d")
        self.net.bars, self.net.bar_splits = {"AAA.DE": 5.0, "USB": 10.0}, {"AAA.DE": today}
        if listed:
            self.net.price["AAA.DE"], self.net.splits["AAA.DE"] = 5.0, {today: 2.0}
        history._BARS_CACHE.clear()
        self.net.asked = []

    def dailies(self):
        return [s for what, s in self.net.asked if what == "history" and not s.endswith("=X")]

    def test_a_split_renews_the_closes_of_its_share_at_once(self):
        def shown(r):
            return main.portfolio_history(r)

        for ask in (shown, history.get_portfolio_intraday):
            for rng in ("1D", "1W", "1M"):
                with self.subTest(ask=ask.__name__, rng=rng):
                    self.net.price, self.net.splits, self.net.bar_splits = {}, {}, {}
                    self.net.bars = {"AAA.DE": 10.0, "USB": 10.0}
                    self.restart()
                    market_store._all()                                 # makes the table
                    conn = database.get_connection()
                    conn.execute("DELETE FROM market_store")
                    conn.commit()
                    conn.close()
                    self.restart()
                    self.fill()
                    ask(rng)
                    history._BARS_CACHE.clear()
                    self.net.asked = []
                    ask(rng)
                    self.settle()
                    if ask is shown:
                        self.assertEqual(self.dailies(), [])            # no split, nothing more
                    self.split_today()
                    self.assertEqual({p["value"] for p in ask(rng)["points"][:-1]}, {140})
                    self.settle()
                    # the banner keeps nothing of its own: it loads its course anew, beside the stored series of the pages
                    self.assertEqual(self.dailies().count("AAA.DE"), 1 if ask is shown else 2)
                    if ask is shown:
                        self.assertEqual(self.dailies(), ["AAA.DE"])
                    history._BARS_CACHE.clear()
                    self.net.asked = []
                    ask(rng)
                    self.assertEqual(self.dailies(), [])

    def test_a_split_missing_in_the_daily_rows_is_not_asked_for_on_every_call(self):
        self.net.bars = {"AAA.DE": 10.0, "USB": 10.0}
        self.fill()
        self.split_today(listed=False)
        for _ in range(3):
            history._BARS_CACHE.clear()
            main.portfolio_history("1W")
        self.assertEqual(self.dailies(), ["AAA.DE"])
        with mock.patch.object(history, "SPLIT_AGAIN", -1):             # an hour later
            main.portfolio_history("1W")
        self.assertEqual(self.dailies(), ["AAA.DE", "AAA.DE"])

    def test_without_an_answer_after_a_split_the_old_closes_stay(self):
        self.net.bars = {"AAA.DE": 10.0, "USB": 10.0}
        self.fill()
        self.split_today()
        real = self.net.ask

        def no_dailies(what, symbol):
            real(what, symbol)
            if what == "history":
                raise OSError("no network")
        with mock.patch.object(self.net, "ask", no_dailies):
            self.assertTrue(main.portfolio_history("1W")["points"])
            main.portfolio_history("1W")
        self.assertEqual(self.dailies(), ["AAA.DE"])
        with mock.patch.object(market_store, "RETRY", -1):
            history._SPLIT_ASKED.update({k: 0 for k in history._SPLIT_ASKED})
            self.assertEqual({p["value"] for p in main.portfolio_history("1W")["points"][:-1]}, {140})

    def test_bars_of_today_wait_for_the_closes_of_an_earlier_day(self):
        self.fill()
        self.age()
        self.restart()
        now = datetime.now()
        self.net.price["AAA.DE"] = 5.0      # split today: twice the shares, half the price
        self.net.splits["AAA.DE"] = {pd.bdate_range(end=date.today(), periods=1)[0].strftime("%Y-%m-%d"): 2.0}
        with mock.patch.object(history, "_intraday_bars", lambda symbol, *_: [(now, 5.0 if symbol == "AAA.DE" else 8.0)]):
            answer = main.portfolio_history("1D")
            self.assertEqual([p["value"] for p in answer["points"][:2]], [140, 140])
            self.net.asked = []
            main.portfolio_history("1D")
            self.assertEqual(self.net.asked, [])
            self.age()
            self.restart()
            self.net.down = True
            self.assertEqual(main.portfolio_history("1D")["points"][1]["value"], 140)      # no answer: the last known ones

    def test_the_next_day_has_its_own_point_and_counts_the_days_anew(self):
        self.fill()
        ex = main.get_portfolio()["positions"][0]["days_until_ex"]
        last = main.portfolio_history()["points"][-1]["date"]
        later = datetime.now() + timedelta(days=7)               # a week later, so that a trading day has come whatever today is

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return later
        with mock.patch.object(history, "datetime", Clock), mock.patch.object(analytics, "datetime", Clock):
            points = main.portfolio_history()["points"]
            self.assertGreater(points[-1]["date"], last)
            self.assertEqual(points[-1]["value"], 15 * 12)
            self.assertEqual(points[-2]["value"], 140)            # not the live value of the day before
            self.assertEqual(main.get_portfolio()["positions"][0]["days_until_ex"], ex - 7)

    def test_everyone_else_never_gets_old_values(self):
        self.fill()
        self.age()
        self.restart()
        self.net.price, self.net.rate, self.net.delay = {"AAA.DE": 20.0, "USB": 20.0}, 2.0, 0.05
        self.assertEqual(self.value(), 140)
        self.assertIsNone(history._HISTORY_CACHE["key"])           # what the banner reads is not touched by old values
        self.assertEqual(history.priced_share(ago(1)), 0.0)
        self.assertEqual(self.value(history.get_portfolio_history()), 10 * 20 + 5 * 10)
        self.assertEqual(market_data.get_eur_exchange_rate("USD"), 0.5)
        self.net.sector = "Energy"
        analytics.METADATA_CACHE.clear()
        self.assertEqual(analytics.fetch_live_stock_metadata("XX0000000USB", "USB")["sector"], "Energie & Öl")
        self.settle()
        self.net.down = True
        self.restart()
        self.assertEqual(history._fetch_closes(["AAA.DE"], datetime.now() - timedelta(days=30)), ({}, {}))
        self.assertEqual(analytics.fetch_live_stock_metadata("XX0000000USB", "USB")["sector"], "Sonstige")
        self.assertEqual({s["name"] for s in main.get_portfolio_analysis_summary()["sectors"]}, {"Technologie"})   # its failure is not the page's

    def test_bars_at_an_old_rate_are_not_kept_for_the_banner(self):
        self.fill()
        main.portfolio_history(range="1D")          # stores the rates of the past as well
        with market_store.shown():
            history._fx_history("USD")
        self.age()
        self.restart()
        self.net.rate, self.net.delay = 2.0, 0.05
        bar = pd.DataFrame({"Close": [10.0]}, index=[pd.Timestamp.now(tz="UTC")])
        real = self.net.ticker

        def ticker(symbol):
            t = real(symbol)
            if not symbol.endswith("=X"):
                t.history = lambda **kw: bar
            return t
        with mock.patch.object(yfinance, "Ticker", ticker):
            with market_store.shown():
                self.assertEqual(history._intraday_bars("USB", "1d", "5m")[0][1], 8.0)
            self.assertEqual(history._intraday_bars("USB", "1d", "5m")[0][1], 5.0)

    def test_damaged_rows_and_an_empty_depot(self):
        self.fill()
        conn = database.get_connection()
        conn.execute("UPDATE market_store SET data = ? WHERE key LIKE 'closes:%'", (b"broken",))
        conn.commit()
        conn.close()
        self.restart()
        self.assertEqual(self.value(), 140)                    # fetched again
        database.clear_all_positions(confirm=True)
        conn = database.get_connection()
        conn.execute("DELETE FROM transactions")
        conn.commit()
        conn.close()
        self.assertEqual(main.portfolio_history(), {"points": []})
        self.assertEqual(main.portfolio_history_brokers(), {"brokers": []})
        self.assertEqual(main.get_portfolio()["positions"], [])

    def test_an_unwritable_database_only_costs_the_memory(self):
        with mock.patch.object(market_store.database, "get_connection", side_effect=dbaccess.Error("locked")):
            with market_store.shown():
                self.assertEqual(market_store.get("closes", "Q", 60, lambda: ({"a": 1}, True)), {"a": 1})
                self.assertEqual(market_store.get("closes", "Q", 60, lambda: self.fail("still known")), {"a": 1})

    def test_the_table_stays_on_this_pc(self):
        main.advisor.init_alerts_table()
        before = phone_state.stamp()[0]
        self.fill()
        self.assertEqual(phone_state.stamp()[0], before)
        self.assertNotIn("market_store", json.dumps(main.backup_export()))
        self.assertNotIn("market_store", main.ki_dashboard.TABLES)
