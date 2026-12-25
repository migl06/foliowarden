"""The day's banner: which occasion the last completed trading day gives, once a day, and the library of sayings."""
import json
import os
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from unittest import mock

from tests import ROOT, support

import history
import surprise
from trading_calendar import is_trading_day

TODAY = date(2026, 6, 17)   # a Wednesday


def first(pts, today):
    found = surprise.occasions(pts, today)
    return found[0] if found else None


def points(changes, today=TODAY, deposits=0.0):
    """History points of the trading days before `today` with these profit changes, the last one first in line."""
    days, day = [], today
    while len(days) < len(changes):
        day -= timedelta(days=1)
        if is_trading_day(day):
            days.insert(0, day)
    profit, out = 0.0, []
    for d, c in zip(days, changes):
        profit += c
        out.append({"date": d.isoformat(), "profit": profit, "value": 10000 + profit + deposits, "net_invested": 10000 + deposits})
    return out


# one case per further occasion: (changes, today, tone, kind)
MORE = [([10] * 25 + [-50, -50, -50, -50, -50], TODAY, "loss", "run"),
        ([10] * 25 + [-20, -30, 60], TODAY, "win", "rebound"),
        ([100] * 5 + [-100] + [1] * 22 + [200], TODAY, "win", "recovered"),
        ([500, -100] + [1, -1] * 10 + [-500], TODAY, "loss", "drawdown"),
        ([9, -9] * 12 + [1] * 5, TODAY, "win", "streak"),
        ([-9, 9] * 12 + [-1] * 7, TODAY, "loss", "streak"),
        ([1] * 66 + [200], date(2026, 7, 1), "win", "best_month")]


def intraday(changes, path, today=TODAY, usual=5):
    """Intraday points of the twelve trading days before `today` (swing `usual`) and of today along `path`."""
    daily, out = points(changes, today), []
    for p in daily[-13:]:
        out += [{"date": f'{p["date"]}T10:00', "profit": p["profit"] + usual}, {"date": f'{p["date"]}T17:00', "profit": p["profit"]}]
    base = daily[-1]["profit"]
    return out + [{"date": f"{today.isoformat()}T{10 + n}:00", "profit": base + v} for n, v in enumerate(path)]


# (changes before today, today's way against yesterday's close, tone, kind)
LIVE = [([10] * 25, [20, 80], "win", "record"), ([-10] * 25, [-20, -80], "loss", "record"), ([10] * 25, [2, 4], "win", "high"),
        ([10] * 25 + [-20, -30], [10, 60], "win", "rebound"), ([10, -10] * 13, [-30, 25], "win", "turnaround"),
        ([10, -10] * 13, [30, -25], "loss", "turnaround"), ([10, -10] * 13, [-40, 40, -1], "loss", "swing")]


class Today(unittest.TestCase):
    def found(self, changes, path):
        return surprise.today_occasions(points(changes), *surprise.day_ranges(intraday(changes, path), TODAY), TODAY)

    def test_each_is_found_while_it_happens(self):
        for changes, path, tone, kind in LIVE:
            found = self.found(changes, path)
            self.assertIn((tone, kind), [(o["tone"], o["kind"]) for o in found], kind)
            self.assertTrue(all(o["live"] and o["date"] == TODAY.isoformat() for o in found))

    def test_an_ordinary_day_says_nothing(self):
        self.assertEqual(self.found([10, -10] * 13, [1, 2]), [])

    def test_no_weekend(self):
        saturday = date(2026, 6, 20)
        self.assertEqual(surprise.today_occasions(points([10] * 25, saturday), [300, 900], [], saturday), [])


class Further(unittest.TestCase):
    def test_each_is_found(self):
        for changes, today, tone, kind in MORE:
            found = surprise.occasions(points(changes, today), today)
            self.assertIn((tone, kind), [(o["tone"], o["kind"]) for o in found], kind)

    def test_a_drawdown_is_told_once(self):
        found = surprise.occasions(points([500, -100] + [1, -1] * 10 + [-500, -5]), TODAY)
        self.assertNotIn("drawdown", [o["kind"] for o in found])

    def test_single_events_can_be_switched_off(self):
        found = surprise.occasions(points([10] * 25 + [50]), TODAY)
        cfg = surprise._clean({"off": ["win.record", "nonsense"]})
        self.assertEqual(cfg["off"], ["win.record"])
        self.assertNotEqual(surprise.pick(found, cfg)["kind"], "record")
        self.assertIsNone(surprise.pick(found, surprise._clean({"off": list(surprise.EVENTS)})))
        self.assertLessEqual(len(surprise.pick(found, surprise._clean({}))["more"]), surprise.MAX_MORE)


class Occasion(unittest.TestCase):
    def kind(self, changes, today=TODAY):
        found = first(points(changes, today), today)
        return found and (found["tone"], found["kind"])

    def test_record_gain_and_loss(self):
        self.assertEqual(self.kind([10] * 25 + [50]), ("win", "record"))
        self.assertEqual(self.kind([-10] * 25 + [-50]), ("loss", "record"))

    def test_a_tie_is_no_record(self):
        # the same amount once before, in the same month: neither the best ever nor of the month
        self.assertIsNone(self.kind([1] * 25 + [50, -100, 1, 50]))
        self.assertIsNone(self.kind([-1] * 25 + [-50, 100, -1, -50]))

    def test_short_history_has_no_ever(self):
        self.assertEqual(self.kind([1] * 18 + [5000]), ("win", "month"))
        self.assertEqual(self.kind([1] * 19 + [5000]), ("win", "record"))
        self.assertIsNone(self.kind([5000]))

    def test_round_mark_and_new_high(self):
        self.assertEqual(self.kind([200, -150] + [30] * 25 + [100]), ("win", "high"))
        found = first(points([200, -150] + [30] * 25 + [100]), TODAY)
        self.assertEqual(found["profit"], 900)
        self.assertEqual(self.kind([900] + [1] * 25 + [100]), ("win", "mark"))
        self.assertEqual(first(points([900] + [1] * 25 + [100]), TODAY)["mark"], 1000)
        # passed before: not the first time any more
        self.assertNotEqual(self.kind([1100, -300] + [1] * 25 + [400]), ("win", "mark"))

    def test_month_and_week(self):
        self.assertEqual(self.kind([500, -100] + [-1] * 20 + [40], date(2026, 6, 16)), ("win", "month"))
        self.assertEqual(self.kind([500, -100] + [-1] * 20 + [60, -1, -1, -1, 40], date(2026, 6, 19)), ("win", "week"))
        # on a Monday only the one day of its week exists
        self.assertIsNone(self.kind([500, -100] + [-1] * 20 + [60, 40], date(2026, 6, 16)))

    def test_weekend_and_holiday_name_the_day_before(self):
        for today, day in ((date(2026, 6, 20), "2026-06-19"), (date(2026, 6, 22), "2026-06-19"),
                           (date(2026, 4, 7), "2026-04-02"),      # after Easter Monday: the Thursday before
                           (date(2026, 12, 28), "2026-12-23")):
            self.assertEqual(first(points([1] * 25 + [50], today), today)["date"], day)

    def test_weekend_booking_counts_to_the_next_trading_day_and_today_does_not(self):
        pts = points([10] * 25, date(2026, 6, 15))
        pts.append({"date": "2026-06-13", "profit": 270.0})   # Saturday
        pts.append({"date": "2026-06-15", "profit": 300.0})
        pts.append({"date": "2026-06-16", "profit": 9000.0})  # today
        found = first(pts, date(2026, 6, 16))
        self.assertEqual((found["date"], found["change"]), ("2026-06-15", 50.0))

    def test_deposit_is_no_gain(self):
        pts = points([10] * 25 + [0])
        pts[-1].update(value=pts[-1]["value"] + 50000, net_invested=60000)
        self.assertIsNone(first(pts, TODAY))

    def test_history_that_ends_earlier_says_nothing(self):
        self.assertIsNone(first(points([10] * 25 + [50])[:-1], TODAY))


CASES = [([10] * 25 + [50], TODAY), ([-10] * 25 + [-50], TODAY), ([1] * 25 + [50, -100, 1, 50], TODAY), ([1] * 18 + [5000], TODAY),
         ([200, -150] + [30] * 25 + [100], TODAY), ([900] + [1] * 25 + [100], TODAY), ([500, -100] + [-1] * 20 + [40], date(2026, 6, 16)),
         ([500, -100] + [-1] * 20 + [60, -1, -1, -1, 40], date(2026, 6, 19)), ([1] * 25 + [50], date(2026, 4, 7)), ([5000], TODAY)]


class Phone(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_the_phone_says_the_same(self):
        cases = [[points(c[0], c[1]), c[1].isoformat()] for c in CASES + MORE]
        live = [[points(c, TODAY), intraday(c, path), TODAY.isoformat()] for c, path, _, _ in LIVE]
        res = subprocess.run(["node", os.path.join("tests", "js", "surprise_cases.mjs")], cwd=ROOT, input=json.dumps({"days": cases, "live": live}),
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr[-3000:])
        got = json.loads(res.stdout)
        self.assertEqual(got["live"], [surprise.today_occasions(p, *surprise.day_ranges(i, TODAY), TODAY) for p, i, _ in live])
        self.assertEqual(got["days"], [surprise.occasions(p, date.fromisoformat(t)) for p, t in cases])


class Claim(support.TempDb):
    def setUp(self):
        super().setUp()
        self.priced = 1.0
        self.intraday = []
        for name, value in (("get_portfolio_history", lambda: {"points": points([10] * 25 + [50])}),
                            ("priced_share", lambda day: self.priced),
                            ("get_portfolio_intraday", lambda rng: {"points": self.intraday})):
            p = mock.patch.object(history, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_one_a_day_over_all_devices(self):
        self.assertEqual(surprise.claim(TODAY)["kind"], "record")
        self.assertIsNone(surprise.claim(TODAY))

    def test_today_is_told_once_and_not_again_tomorrow(self):
        surprise.merge(None, TODAY.isoformat())   # the look back is used up
        self.intraday = intraday([10] * 25 + [50], [50, 200])
        found = surprise.claim(TODAY)
        self.assertEqual((found["kind"], found["live"], found["spark"][-1]), ("record", True, found["profit"]))
        self.assertIsNone(surprise.claim(TODAY))
        self.assertIn(f"{TODAY.isoformat()}:win.record", surprise.seen())

    def test_seen_on_the_phone(self):
        surprise.merge(None, "", [f"{(TODAY - timedelta(days=1)).isoformat()}:win.record"])
        found = surprise.claim(TODAY)
        self.assertNotEqual(found and found["kind"], "record")

    def test_shown_on_the_phone(self):
        surprise.merge(None, TODAY.isoformat())
        self.assertIsNone(surprise.claim(TODAY))

    def test_without_prices_the_day_stays_open(self):
        self.priced = 0.0
        self.assertIsNone(surprise.claim(TODAY))
        self.priced = 1.0
        self.assertIsNotNone(surprise.claim(TODAY))

    def test_switched_off(self):
        surprise.save({"win": False})
        self.assertIsNone(surprise.claim(TODAY))
        self.assertEqual(surprise.banner_day(), TODAY.isoformat())

    def test_settings_default_on_and_newer_wins(self):
        self.assertEqual([surprise.config()[k] for k in surprise.SWITCHES], [True] * 3)
        surprise.save({"quotes": False, "own": [{"text": " Eigener ", "sprache": "de"}]})
        surprise.merge({"updated_at": "2000-01-01", "quotes": True}, "")
        self.assertFalse(surprise.config()["quotes"])
        surprise.merge({"updated_at": "2999-01-01", "loss": False}, "")
        self.assertEqual((surprise.config()["quotes"], surprise.config()["loss"]), (True, False))


class Sayings(unittest.TestCase):
    def test_library(self):
        with open(os.path.join(ROOT, "frontend", "src", "sprueche.json"), encoding="utf-8") as f:
            all_ = json.load(f)
        self.assertEqual(len({(q["sprache"], q["text"]) for q in all_}), len(all_))
        originals = {q["text"]: q for q in all_ if "original" not in q}
        for q in all_:
            self.assertEqual(set(q) - {"original"}, {"text", "quelle", "sprache"})
            self.assertTrue(q["text"] and len(q["text"]) <= 160, q["text"])
            if "original" in q:
                self.assertIn(q["sprache"], ("de", "es", "fr"))
                self.assertEqual(originals[q["original"]]["quelle"], q["quelle"], q["text"])
                self.assertEqual(originals[q["original"]]["sprache"], "en", q["text"])
            else:
                self.assertIn(q["sprache"], ("de", "en"))
            # only sayings of a person, each with a source that can be looked up
            who, _, url = q["quelle"].partition(", https://")
            self.assertTrue(who and url, q["text"])
        for lang in ("de", "en", "es", "fr"):
            with open(os.path.join(ROOT, "frontend", "src", "locales", f"{lang}.json"), encoding="utf-8") as f:
                words = json.load(f)
            for key in ("surprise.by_own", "surprise.translated", "surprise.wikiquote"):
                self.assertTrue(words.get(key), (lang, key))
        # every English saying is there in the other three languages of the app
        english = {q["text"] for q in originals.values() if q["sprache"] == "en"}
        self.assertGreaterEqual(len(english), 80)
        for lang in ("de", "es", "fr"):
            self.assertEqual({q["original"] for q in all_ if q["sprache"] == lang and "original" in q}, english, lang)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_selection_by_language(self):
        library = [{"text": "One", "sprache": "en"}, {"text": "Two", "sprache": "en"},
                   {"text": "Eins", "sprache": "de", "original": "One"}, {"text": "Drei", "sprache": "de"}]
        res = subprocess.run(["node", os.path.join("tests", "js", "sayings_cases.mjs")], cwd=ROOT,
                             input=json.dumps(library), capture_output=True, text=True, check=True)
        out = json.loads(res.stdout)
        self.assertEqual(out["de"], ["Eins", "Two", "Drei"])
        self.assertEqual(out["en"], ["One", "Two"])
        self.assertEqual(out["fr"], ["One", "Two"])
        self.assertEqual(out["hidden"], ["Two", "Drei"])
