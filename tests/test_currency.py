"""The currency amounts are shown in: the ECB's rates (fx.py), the choice (currency.py) and the phone's side (node). Invented rates."""
import json
import os
import re
import shutil
import subprocess
import time
import unittest
import urllib.error
from datetime import date, datetime
from unittest import mock

from fastapi import HTTPException

from tests import ROOT, support

import currency
import fx
import i18n
import main
import market_store
import phone_state

with open(os.path.join(ROOT, "tests", "fx_cases.json"), encoding="utf-8") as f:
    CASES = json.load(f)


def answer(rows):
    """What the ECB sends for these rates."""
    return json.dumps({"dataSets": [{"series": {"0:0:0:0:0": {"observations": {str(i): [r] for i, (_, r) in enumerate(rows)}}}}],
                       "structure": {"dimensions": {"observation": [{"values": [{"id": d} for d, _ in rows]}]}}})


class Rates(unittest.TestCase):
    def test_cases(self):
        table = fx.Rates("CHF", CASES["rows"])
        for case in CASES["convert"]:
            with self.subTest(case["what"]):
                got = table.convert(case["amount"], case["day"])
                self.assertEqual(None if got is None else round(got, 9), case["want"])
        for case in CASES["answers"]:
            with self.subTest(case["what"]):
                self.assertEqual(fx.parse(json.dumps(case["data"])), case["want"])
        for text in ("", "<html>", "{"):
            self.assertEqual(fx.parse(text), [])

    def test_gain_comes_from_converted_amounts(self):
        g = CASES["gain"]
        table = fx.Rates("CHF", g["rows"])
        cost, value = table.convert(g["bought"], g["day"]), table.now(g["worth"])
        self.assertEqual({"cost": cost, "value": round(value, 9), "gain": round(value - cost, 9), "percent": round((value / cost - 1) * 100, 9)}, g["want"])

    def test_dates_and_no_rates(self):
        table = fx.Rates("CHF", CASES["rows"])
        self.assertEqual(table.on(date(2026, 3, 8)), (0.96, "2026-03-06"))
        self.assertEqual(table.on(datetime(2026, 3, 6, 23, 59)), (0.96, "2026-03-06"))
        self.assertEqual(table.latest(), (0.8, "2026-04-20"))
        empty = fx.Rates("CHF", [])
        self.assertEqual((empty.latest(), empty.now(1), empty.convert(1, "2026-03-06")), (None, None, None))


class Stored(support.TempDb):
    def setUp(self):
        super().setUp()
        market_store.forget()
        self.addCleanup(market_store.forget)
        self.asked, self.reply = [], []
        p = mock.patch.object(fx, "_ask", self._ask)
        p.start()
        self.addCleanup(p.stop)

    def _ask(self, ccy, since):
        self.asked.append((ccy, since))
        if isinstance(self.reply, Exception):
            raise self.reply
        return answer([r for r in self.reply if not since or r[0] >= since])

    def _later(self):
        """After the stored rates have become old, and a restart."""
        market_store.forget()
        with mock.patch.object(fx, "TTL", -1):
            fx.rates("CHF")
            end = time.time() + 10
            while market_store._busy and time.time() < end:
                time.sleep(0.01)
        return fx.rates("CHF")

    def test_only_what_is_missing_is_loaded(self):
        self.reply = [["2026-03-02", 0.95], ["2026-03-03", 0.94]]
        self.assertEqual(fx.rates("CHF").now(100), 94)
        fx.rates("CHF")
        self.assertEqual(self.asked, [("CHF", None)])
        self.reply = [*self.reply[:1], ["2026-03-03", 0.93], ["2026-03-04", 0.9]]      # the last day was corrected
        self.assertEqual(self._later().rows, self.reply)
        self.assertEqual(self.asked, [("CHF", None), ("CHF", "2026-03-03")])

    def test_offline_and_broken_answers_keep_the_stored_rates(self):
        self.reply = rows = [["2026-03-02", 0.95]]
        fx.rates("CHF")
        for reply in (urllib.error.URLError("away"), []):
            self.reply = reply
            with mock.patch.object(market_store, "RETRY", -1):
                self.assertEqual(self._later().latest(), (0.95, "2026-03-02"))
        self.assertGreaterEqual(len(self.asked), 3)
        self.assertEqual(fx.rates("CHF").rows, rows)

    def test_never_loaded_is_no_rate_not_a_guess(self):
        self.reply = urllib.error.URLError("away")
        with mock.patch("market_data._last_known_rate", side_effect=AssertionError("a fixed rate")):
            table = fx.rates("USD")
        self.assertIsNone(table.now(100))
        fx.rates("USD")
        self.assertEqual(len(self.asked), 1)      # not again at once

    def test_euro_asks_nobody(self):
        amount = 0.1 + 0.2
        table = fx.rates("EUR")
        self.assertIs(table.now(amount), amount)
        self.assertIs(table.convert(amount, None), amount)
        self.assertEqual(main.currency_rate(), {"currency": "EUR", "rate": 1.0, "day": None})
        self.assertEqual(self.asked, [])
        with self.assertRaises(ValueError):
            fx.rates("BGN")

    def test_the_card_says_from_when_the_rate_is(self):
        self.reply = [["2026-03-02", 0.95]]
        main.currency_set({"currency": "CHF"})
        self.assertEqual(main.currency_rate(), {"currency": "CHF", "rate": 0.95, "day": "2026-03-02"})


class Choice(support.TempDb):
    def test_euro_until_the_views_convert(self):
        self.assertEqual(currency.view()["currency"], "EUR")
        currency.save("CHF")
        for ready, want in ((False, "EUR"), (True, "CHF")):
            with mock.patch.object(currency, "READY", ready):
                self.assertEqual(currency.current(), want)

    def test_unknown_values(self):
        for code in ("XXX", "chf", "", None, 5, ["CHF"]):
            with self.subTest(code), self.assertRaises(HTTPException):
                main.currency_set({"currency": code})
        for stored in ("{", "[]", "null", '{"currency": ["CHF"]}', '{"currency": "XXX", "updated_at": 5}'):
            main.set_setting(currency.KEY, stored)
            self.assertEqual({**currency.view(), "ready": None}, {"currency": "EUR", "updated_at": "", "ready": None})

    def test_goes_along_with_the_sync(self):
        main.advisor.init_alerts_table()
        main._phone_sync({})      # settles what a first sync writes down
        currency.save("CHF")
        before = phone_state.stamp()[0]
        for theirs in (None, {}, "CHF", {"currency": "USD"}, {"currency": "USD", "updated_at": 5}, {"currency": 5, "updated_at": "2999-01-01T00:00:00.000Z"},
                       {"currency": "USD", "updated_at": "2000-01-01T00:00:00.000Z"}):      # nothing, from an older app; broken; an older choice
            sent = main._phone_sync({} if theirs is None else {"currency_config": theirs})
            self.assertEqual(json.loads(sent["data"]["settings"][currency.KEY])["currency"], "CHF")
        self.assertEqual(phone_state.stamp()[0], before)
        for code, shown in (("JPY", "JPY"), ("XXX", "EUR")):      # a currency only the newer app on the phone knows is not lost
            newer = {"currency": code, "updated_at": f"2999-01-0{1 + (code == 'XXX')}T00:00:00.000Z"}
            sent = main._phone_sync({"currency_config": newer})
            self.assertEqual(json.loads(sent["data"]["settings"][currency.KEY]), newer)
            self.assertEqual(currency.view()["currency"], shown)
        self.assertNotEqual(phone_state.stamp()[0], before)

    def test_a_kept_message_keeps_its_currency(self):
        kept = json.loads(json.dumps(i18n.as_data(i18n.msg("alert.move_title", name="A", change={"n": 12.5, "c": "CHF"}))))
        currency.save("USD")
        self.assertIn(i18n.money(12.5, "CHF"), i18n.tx(kept))


# Where the app may write euro whatever the user chose, and why. How often per file; everything else is written with money() and the
# currency its answer names.
SIMULATION, AI, STORED = "the simulation is in euro", "what an AI gets and answers is in euro", "entered and stored in euro"
FIXED_EURO = {
    "Glance.jsx": (8, SIMULATION), "SimOverview.jsx": (2, SIMULATION), "Simulation.jsx": (58, SIMULATION), "frozen.js": (16, SIMULATION),
    "widgets.jsx": (6, "the comparison of the depots with the simulation is in euro"),
    "KiCards.jsx": (3, AI), "KiChat.jsx": (7, AI),
    "TaxSettings.jsx": (4, "amounts of the law"), "TaxTracker.jsx": (43, "tax is calculated in euro"),
    "local/alertRules.js": (2, "the unit of the limit, " + STORED), "local/market.js": (4, "German texts, converted in market_texts.js"), "market_texts.js": (17, "finds these texts"),
    "local/pdf.js": (2, "reads statements"), "local/portfolio.js": (5, "a function named eur: prices to euro"), "StockProChart.jsx": (3, "how the euro is written"),
    "i18n.js": (5, "how the euro is written"), "utils.js": (4, "how the euro is written"), "scenes.js": (1, "a coin in the picture"),
}
EURO_TEXTS = {
    "names": ["cmp.stoxx50", "cmp.stoxx50_hint", "cmp.bund1y_hint", "cmp.bund10y_hint", "cmp.bonds_hint", "compare.euro_area"],
    "only shown in euro, *_hint_in otherwise": ["cmp.gold_hint", "cmp.silver_hint", "cmp.btc_hint"],
    "a placeholder named eur": ["div.amount", "div.about", "strategy.summary_size", "depots.each"],
    AI: ["ai.amounts_yes", "ai.amounts_no", "kid.mixed_units"],
    STORED: ["widget.goal_target", "watchlist.target_placeholder", "alarm.hint_price", "tax.allowance_year"],
    "about the euro": ["currency.rate", "currency.no_rate", "currency.stays", "currency.here_euro", "currency.missing", "pdf.no_euro", "holding.note"],
    SIMULATION: ["sim.ask_capital", "sim.rule_fee", "profile_field.start_capital_eur", "profile_field.min_order_eur", "profile_field.fee_eur"],
}


class FixedEuro(unittest.TestCase):
    SRC = os.path.join(ROOT, "frontend", "src")

    def test_no_new_amount_is_always_in_euro(self):
        found = {}
        for folder, _, files in os.walk(self.SRC):
            for name in files:
                if name.endswith((".js", ".jsx")):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8") as f:
                        text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
                    text = re.sub(r"(?m)(^|\s)//(?!.*i18n-ok).*$", "", text)
                    n = len(re.findall(r"€|\b(?:eur|signedEur|compactEur|euro)\(", text))
                    if n:
                        found[os.path.relpath(path, self.SRC).replace(os.sep, "/")] = n
        self.assertEqual(found, {name: n for name, (n, _) in FIXED_EURO.items()},
                         "an amount of the depot is written with money(amount, currency of its answer), see docs/translating.md; what is really always in euro is noted here with its reason")

    def test_no_new_text_with_a_fixed_euro(self):
        allowed = {k for keys in EURO_TEXTS.values() for k in keys}
        found = set()
        for name in sorted(os.listdir(os.path.join(self.SRC, "locales"))):
            if name.endswith(".json"):
                with open(os.path.join(self.SRC, "locales", name), encoding="utf-8") as f:
                    found |= {k for k, v in json.load(f).items() if k != "_meta" and re.search(r"€|\b(euros?|EUR)\b", json.dumps(v, ensure_ascii=False), re.I)}
        self.assertEqual(found, allowed, "the sign of the currency is a placeholder: {sign}, {ccy} or a whole {amount}")


class Phone(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_phone_side(self):
        res = subprocess.run(["node", "--test", "tests/js/fx.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
