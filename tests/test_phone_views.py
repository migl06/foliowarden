"""What the phone builds itself from Yahoo's answers, beside what the PC builds from the same prices."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import datetime, timezone
from unittest import mock

import pandas as pd

from tests import support

import comparisons
import history
import market_data
import quant

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def phone(**case):
    env = {**os.environ, "TZ": "UTC"}
    res = subprocess.run(["node", os.path.join("tests", "js", "phone_views_cases.mjs")], cwd=ROOT, input=json.dumps(case),
                         capture_output=True, text=True, timeout=60, env=env)
    if res.returncode:
        raise AssertionError(res.stderr[-3000:])
    return json.loads(res.stdout)


def bar(stamp, close, volume=0):
    """One row as the phone's Yahoo reader returns it."""
    at = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
    return {"t": int(at.timestamp()), "date": stamp[:10], "open": close - 1, "high": close + 2, "low": close - 2,
            "close": close, "rawClose": close, "volume": volume}


def frame(rows):
    index = pd.to_datetime([datetime.fromtimestamp(r["t"], timezone.utc) for r in rows], utc=True)
    return pd.DataFrame({k.title(): [r[k] for r in rows] for k in ("open", "high", "low", "close")}, index=index)


class Fake:
    def __init__(self, **kw):
        self.__dict__.update(kw)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class HotStocks(unittest.TestCase):
    def test_the_phone_lists_the_same(self):
        quotes = [{"symbol": "AAA", "shortName": "Alpha", "currency": "USD", "regularMarketPrice": 10.5,
                   "regularMarketChangePercent": -1.234, "regularMarketVolume": 2_500_000_000},
                  {"symbol": "BBB", "regularMarketPrice": 3, "regularMarketVolume": 1500},
                  {"symbol": "CCC"}]
        dax = "MBG.DE IFX.DE SAP.DE BMW.DE DTE.DE DBK.DE RHM.DE SIE.DE ALV.DE VOW3.DE".split()
        tickers, charts = {}, {}
        for n, sym in enumerate(dax):
            price, prev, volume = 100.0 + n, 98.0, 1000 * (n + 1) ** 3
            tickers[sym] = Fake(fast_info=Fake(last_volume=volume, last_price=price, previous_close=prev))
            last = bar("2027-01-05T08:00", price, volume)
            charts[sym] = {"meta": {"regularMarketPrice": price, "regularMarketVolume": volume, "regularMarketTime": last["t"]},
                           "rows": [bar("2027-01-04T08:00", prev), last]}
        market_data._HOT_STOCKS_CACHE.update(time=0, data=None)
        self.addCleanup(market_data._HOT_STOCKS_CACHE.update, time=0, data=None)
        with mock.patch.object(market_data.yf, "screen", return_value={"quotes": quotes}), \
                mock.patch.object(market_data.yf, "Tickers", return_value=Fake(tickers=tickers)):
            pc = market_data.get_hot_stocks()
        self.assertEqual(phone(run="hot", screener=quotes, charts=charts)["hot"], pc)

    def test_without_answers_the_lists_are_empty(self):
        self.assertEqual(phone(run="hot")["hot"], {"global": [], "dax": []})

    def test_one_missing_share_does_not_take_the_others(self):
        chart = {"meta": {"regularMarketPrice": 5}, "rows": [bar("2027-01-04T08:00", 5)]}
        got = phone(run="hot", charts={"SAP.DE": chart, "BMW.DE": {"meta": {}, "rows": []}})["hot"]
        self.assertEqual([(s["symbol"], s["day_change_percent"], s["volume"]) for s in got["dax"]], [("SAP.DE", 0, 0)])


@unittest.skipUnless(shutil.which("node"), "node not installed")
class StockView(unittest.TestCase):
    FIELDS = ("isin", "price", "price_orig", "original_currency", "eur_rate", "target_price", "target_price_orig",
              "fifty_two_week_high_orig", "fifty_two_week_low_orig", "website", "earnings_date")

    def both(self, period, rows, rate=0.8):
        info = {"fiftyTwoWeekHigh": 130.0, "fiftyTwoWeekLow": 70.0, "targetMeanPrice": 120.0, "website": "https://example.invalid",
                "shortName": "Muster"}
        ticker = Fake(info=info, fast_info=Fake(currency="USD", last_price=101.25, previous_close=100.0),
                      history=lambda **kw: frame(rows), dividends=pd.Series(dtype=float))
        market_data.ANALYSIS_CACHE.clear()
        self.addCleanup(market_data.ANALYSIS_CACHE.clear)
        with mock.patch.object(market_data, "resolve_query_to_symbol", return_value="MUS"), \
                mock.patch.object(market_data.yf, "Ticker", return_value=ticker), \
                mock.patch.object(market_data, "get_eur_exchange_rate", return_value=rate), \
                mock.patch.object(market_data, "extract_analyst_intelligence", return_value={"consensus": {"upside_percent": 1},
                                                                                             "ratings_summary": {"total": 9}}), \
                mock.patch.object(market_data, "calculate_swing_trade_setup", return_value=None), \
                mock.patch.object(market_data, "get_earnings_date", return_value="2027-02-01"), \
                mock.patch.object(quant, "load_history", return_value=None):
            pc = market_data.get_stock_analysis("US0000000001", period=period)
        summary = {"summaryDetail": {"fiftyTwoWeekHigh": 130, "fiftyTwoWeekLow": 70}, "financialData": {"targetMeanPrice": 120},
                   "assetProfile": {"website": "https://example.invalid"}, "price": {"shortName": "Muster"},
                   "recommendationTrend": {"trend": [{"buy": 9}]},
                   "calendarEvents": {"earnings": {"earningsDate": ["2027-02-01"]}}}
        got = phone(run="stock", ask="US0000000001", period=period, symmap={"US0000000001": "MUS"}, rates={"USD": rate},
                    quotes={"MUS": {"price": 101.25, "previousClose": 100, "currency": "USD"}}, summaries={"MUS": summary},
                    charts={"MUS": {"meta": {"gmtoffset": 0}, "rows": rows}})["stock"]
        return pc, got

    def test_chart_and_figures_in_both_currencies(self):
        rows = [bar("2027-01-04T09:05", 99.5), bar("2027-01-05T17:35", 101.25)]
        for period in ("1d", "5d", "1mo", "1y"):
            with self.subTest(period):
                daily = rows if period in ("1d", "5d") else [bar(r["date"] + "T00:00", r["close"]) for r in rows]
                pc, got = self.both(period, daily)
                self.assertEqual(got["chart_points"], pc["chart_points"])
                self.assertEqual({k: got[k] for k in self.FIELDS}, {k: pc[k] for k in self.FIELDS})

    def test_no_chart(self):
        self.assertEqual(self.both("6mo", [])[1]["chart_points"], [])

    def test_a_second_listing_takes_the_date_of_the_home_listing(self):
        got = phone(run="stock", ask="AMZ.DE", period="1mo", quotes={"AMZ.DE": {"price": 10, "currency": "EUR"}, "AMZN": {"price": 11}},
                    symmap={"AMZ.DE": "AMZ.DE"}, summaries={"AMZ.DE": {"price": {"shortName": "Amazon"}},
                                                            "AMZN": {"calendarEvents": {"earnings": {"earningsDate": [{"raw": 1801440000}]}}}},
                    search=[{"symbol": "AMZN", "quoteType": "EQUITY", "exchange": "NMS", "shortname": "Amazon"}])
        self.assertEqual((got["stock"]["earnings_date"], got["stock"]["isin"]), ("2027-02-01", ""))

    def test_an_unknown_kind_reads_like_on_the_pc(self):
        got = phone(run="stock", ask="MUS", period="1mo", symmap={"MUS": "MUS"}, quotes={"MUS": {"price": 1}},
                    search=[{"symbol": "IDX", "quoteType": "SOMETHING"}])
        self.assertEqual(got["search"][0]["type"], "Something")


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ComparisonLine(unittest.TestCase):
    def pc(self, source, range_mode, prices, rates):
        history._BENCHMARK_CACHE.clear()
        self.addCleanup(history._BENCHMARK_CACHE.clear)
        tickers = lambda sym: Fake(history=lambda **kw: frame(rates if sym.endswith("=X") else prices))
        with mock.patch.object(comparisons, "line_source", return_value=("Line", source)), \
                mock.patch.object(history.yf, "Ticker", side_effect=tickers):
            points = history.get_benchmark_history("muster", range_mode=range_mode)["points"]
        return [{"date": p["date"], "close": p["close"]} for p in points]

    def test_the_phone_draws_the_same_line(self):
        daily = [bar("2027-01-04T00:00", 50.126), bar("2027-01-05T00:00", 51), bar("2027-01-06T00:00", 49)]
        rates = [bar("2027-01-04T00:00", 1.1), bar("2027-01-06T00:00", 1.25)]
        for source in ({"symbol": "ETF", "ccy": "usd"}, {"symbol": "ETF"}, {"symbol": "^IDX", "ccy": "usd"}):
            with self.subTest(source):
                got = phone(run="line", lines=[[source, "", 0]], history={"ETF": {"rows": daily}, "^IDX": {"rows": daily},
                                                                         "EURUSD=X": {"rows": rates}})
                self.assertEqual(got["lines"][0]["points"], self.pc(source, None, daily, rates))

    def test_short_periods_are_intraday(self):
        rows = [bar("2027-01-01T10:00", 1), bar("2027-01-05T10:00", 2), bar("2027-01-12T10:00", 3), bar("2027-01-13T10:00", 4)]
        now = rows[-1]["t"] * 1000
        got = phone(run="line", charts={"ETF 5m": {"rows": rows}, "ETF 15m": {"rows": rows}, "ETF 60m": {"rows": []}},
                    lines=[[{"symbol": "ETF"}, r, now] for r in ("1D", "1W", "1M")] + [[{"symbol": "GONE"}, "1D", now]])["lines"]
        self.assertEqual([p["date"] for p in got[0]["points"]], ["2027-01-12T10:00", "2027-01-13T10:00"])
        self.assertEqual([p["close"] for p in got[1]["points"]], [3, 4])
        self.assertEqual((got[2], got[3]), ({"points": []}, {"error": "offline"}))

    def test_without_an_exchange_rate_there_is_no_line_in_the_wrong_currency(self):
        got = phone(run="line", lines=[[{"symbol": "ETF", "ccy": "usd"}, "", 0]],
                    history={"ETF": {"rows": [bar("2027-01-04T00:00", 5)]}, "EURUSD=X": {"rows": []}})
        self.assertEqual(got["lines"][0], {"error": "err.no_prices"})


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Csv(unittest.TestCase):
    def test_the_app_writes_the_file_itself(self):
        got = phone(run="csv")
        self.assertEqual(got["saved"], {"name": "a.csv", "content": '\ufeff"x";"y""z"\n"";"0"', "mime": "text/csv"})
        self.assertEqual(got["said"], "backup.saved")

    def test_a_failed_write_is_said(self):
        got = phone(run="csv", full=True)
        self.assertEqual((got["saved"], got["said"]), (None, "common.failed"))


if __name__ == "__main__":
    unittest.main()
