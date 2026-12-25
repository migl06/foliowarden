"""The form that creates a new user's first profile: complete or nothing, and never over an existing one."""
import copy
import os
import shutil
from unittest import mock

import analytics
import market_data
import paths
import profile_form
import rulebook
from tests.support import TempDb

# invented numbers, only there to fill every field
VALUES = {
    "run": {"start_capital_eur": "7000", "min_order_eur": "100", "max_position_pct": "50", "max_sector_pct": "100", "stop_min_pct": "4",
            "stop_max_pct": "30", "max_volatility_pct": "70", "spread_pct": "0,2", "fee_eur": "1", "take_profit_review_pct": "9",
            "quick_win_days": "6", "trailing_from_pct": "11", "trailing_atr_mult": "4", "trailing_min_pct": "6",
            "breakeven_stop_at_pct": "", "credit_dividends": False},
    "engine": {"round_time": "11:40", "review_step_pct": "5", "stop_gap_pct": "4", "stop_near_pct": "6", "payoff_win_pct": "14",
               "crash_example_pct": "0", "forecast_short_days": "7", "forecast_mid_days": "40", "score_6m": "1", "score_3m": "0",
               "score_1m": "0", "overbought_rsi": "77", "dip_return_pct": "-3", "dip_rsi": "44", "breakout_dist_pct": "-4",
               "weak_rank_share": "0,7", "good_setups": ["Intakter Aufwärtstrend"]},
    "control_group": {"target_positions": "2", "max_positions": "4", "keep_top": "5", "hold_top": "4", "swap_top": "2", "rsi_max": "77",
                      "stop_pct": "12", "earnings_days": "2"},
}
STOCKS = [{"symbol": "AAA", "name": "Alpha", "sector": "Tech", "ccy": "USD"}, {"symbol": "BBB.DE", "name": "Beta", "sector": "Bau", "ccy": "EUR"}]
BENCH = {"symbol": "IDX.DE", "name": "Beispiel-ETF", "ccy": "EUR"}


class Form(TempDb):
    def setUp(self):
        super().setUp()
        self.folder = os.path.join(self._dir, "profil")
        p = mock.patch.object(paths, "profile_dir", lambda: self.folder)
        p.start()
        self.addCleanup(p.stop)

    def refused(self, word, values=VALUES, stocks=STOCKS, bench=BENCH):
        with self.assertRaises(profile_form.FormError) as e:
            profile_form.create(values, stocks, bench)
        self.assertIn(word, str(e.exception))
        self.assertEqual([n for n in os.listdir(self._dir) if n.startswith(".profil-")], [], "no half-written folder stays")

    def changed(self, section, key, value):
        values = copy.deepcopy(VALUES)
        values[section][key] = value
        return values

    def test_no_field_has_a_preset(self):
        for section in profile_form.SECTIONS:
            for f in section["fields"]:
                self.assertFalse({"default", "value"} & set(f), f["key"])

    def test_every_rule_of_a_profile_has_a_field(self):
        fields = {s["id"]: {f["key"] for f in s["fields"]} for s in profile_form.SECTIONS}
        self.assertEqual(fields["run"], set(rulebook.RUN_RULES) - {"version", "sell_only_in_profit", "partial_sells"})
        self.assertEqual(fields["engine"], set(rulebook.ENGINE))
        self.assertEqual(fields["control_group"], set(rulebook.CONTROL_GROUP))

    def test_creates_a_complete_private_profile(self):
        self.assertTrue(profile_form.form()["allowed"])
        profile_form.create(VALUES, STOCKS, BENCH)
        p = rulebook.require()
        self.assertEqual((p.run["spread_pct"], p.run["breakeven_stop_at_pct"], p.engine["round_time"]), (0.2, None, "11:40"))
        self.assertEqual([s["symbol"] for s in p.stocks], ["AAA", "BBB.DE"])
        self.assertIn("sim_journal", p.prompt)
        self.assertEqual(os.stat(self.folder).st_mode & 0o777, 0o700)
        for name in rulebook.FILES:
            self.assertEqual(os.stat(os.path.join(self.folder, name)).st_mode & 0o777, 0o600, name)

    def test_an_existing_profile_is_never_changed(self):
        profile_form.create(VALUES, STOCKS, BENCH)
        with open(os.path.join(self.folder, "rules.json")) as f:
            before = f.read()
        self.assertFalse(profile_form.form()["allowed"])
        self.refused("Es gibt schon Dateien", self.changed("run", "fee_eur", "2"))
        with open(os.path.join(self.folder, "rules.json")) as f:
            self.assertEqual(f.read(), before)

    def test_a_single_own_file_is_enough_to_refuse(self):
        os.mkdir(self.folder)
        with open(os.path.join(self.folder, "prompt.md"), "w") as f:
            f.write("meine Anweisung")
        self.refused("Es gibt schon Dateien")

    def test_nothing_while_a_simulation_runs(self):
        profile_form.create(VALUES, STOCKS, BENCH)
        self.start_run()
        shutil.rmtree(self.folder)
        self.refused("Es läuft noch eine Simulation")
        self.assertFalse(os.path.exists(self.folder))

    def test_bad_input_is_named_and_nothing_written(self):
        for word, args in (("Spread (%): fehlt", {"values": self.changed("run", "spread_pct", "")}),
                           ("erlaubt ist 1 bis 100", {"values": self.changed("run", "max_position_pct", "150")}),
                           ("keine Zahl", {"values": self.changed("run", "fee_eur", "nan€")}),
                           ("erlaubt ist 0 bis 100", {"values": self.changed("run", "fee_eur", "nan")}),
                           ("ganze Zahl", {"values": self.changed("run", "quick_win_days", "2,5")}),
                           ("eines von beiden", {"values": self.changed("run", "trailing_from_pct", "")}),
                           ("Regel-Depot: Der Stop-Loss", {"values": self.changed("control_group", "stop_pct", "40")}),
                           ("mindestens eine Aktie", {"stocks": []}),
                           ("Branche ausfüllen", {"stocks": [{**STOCKS[0], "sector": " "}]}),
                           ("doppelt", {"stocks": [STOCKS[0], STOCKS[0]]}),
                           ("Vergleichs-ETF: fehlt", {"bench": None})):
            with self.subTest(word):
                self.refused(word, **args)
                self.assertFalse(os.path.exists(self.folder))

    def test_only_tradable_stocks(self):
        quote = {"name": "Alpha AG", "currency": "EUR"}
        with mock.patch.object(market_data, "yahoo_quote", lambda s: quote), \
                mock.patch.object(analytics, "fetch_live_stock_metadata", lambda isin, symbol: {"sector": "Technologie"}):
            self.assertEqual(profile_form.stock("aaa.de"), {"symbol": "AAA.DE", "name": "Alpha AG", "ccy": "EUR", "sector": "Technologie"})
            for symbol in ("AAA.L", "AAA.T", "../x", ""):
                with self.assertRaises(profile_form.FormError):
                    profile_form.stock(symbol)
            quote["currency"] = "GBp"
            with self.assertRaises(profile_form.FormError):
                profile_form.stock("AAA")
