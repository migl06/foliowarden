"""Own tax rules in the user's words (backend/tax_own.py), with an invented model answer."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date
from unittest import mock

import ai_cli
import ai_provider
import database
import main
import tax
import tax_own
import tax_profiles
import tax_settings
from tests.support import TempDb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ANSWER = {"name": "Erfundenland", "currency": "EUR", "tax_year_starts_in_january": True, "rate_percent": 20, "scale": [], "allowance_single": 500, "allowance_joint": None, "loss_years": 3,
          "losses_only_same_pot": ["stock"], "sale_order": "fifo",
          "kinds": [{"kind": "stock", "pot": "stock", "gains_free": 0, "dividends_free": 0}], "not_covered": ["Quellensteuer"]}


class Own(TempDb):
    def setUp(self):
        super().setUp()
        for target, name, value in ((ai_cli, "active", None), (ai_provider, "active", True), (ai_provider, "complete", dict(ANSWER))):
            p = mock.patch.object(target, name, return_value=value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)

    def test_a_draft_counts_only_once_saved(self):
        entry = tax_own.draft("20 Prozent auf alles, 500 Euro frei.")
        self.assertEqual((entry["code"], tax_own.stored()), ("xa", []))
        self.assertTrue(tax_own.save("xa"))
        self.assertEqual([e["name"] for e in tax_own.stored()], ["Erfundenland"])
        self.assertFalse(tax_own.save("xa"))
        self.assertEqual(tax.rate_percent(entry["profile"], {}), 20)
        tax_own.delete("xa")
        self.assertEqual(tax_own.stored(), [])

    def test_no_rate_in_the_text_is_not_made_up(self):
        self.complete.return_value = {**ANSWER, "rate_percent": None}
        with self.assertRaisesRegex(tax_own.NotUsable, "unclear"):
            tax_own.draft("Irgendwas über Steuern.")

    def test_values_out_of_range_are_refused(self):
        self.complete.return_value = {**ANSWER, "rate_percent": 250}
        with self.assertRaises(tax_profiles.Refused):
            tax_own.draft("250 Prozent")

    def test_empty_and_too_long(self):
        for text in ("  ", "x" * (tax_own.MAX_TEXT + 1)):
            with self.assertRaises(tax_own.NotUsable):
                tax_own.draft(text)
        self.complete.assert_not_called()

    def test_saved_rules_are_a_country_until_deleted(self):
        tax_own.draft("20 Prozent")
        tax_own.save("xa")
        self.assertIn("xa", tax.countries())
        self.assertEqual(tax_profiles.own_names(), {"xa": "Erfundenland"})
        tax_own.delete("xa")
        self.assertNotIn("xa", tax.countries())


    def test_the_endpoints(self):
        draft = main.draft_tax_rules(main.TaxRulesText(text="20 Prozent"))
        self.assertIn(("rate.income", 20), [(c["path"], c["new"]) for c in draft["values"]])
        self.assertEqual(main.get_tax_summary()["off"], True)
        self.assertEqual(main.save_tax_rules({"code": "xa"})["country"], "xa")
        self.assertEqual(main.delete_tax_rules({"code": "xa"})["country"], None)
        with self.assertRaises(main.HTTPException):
            main.save_tax_rules({"code": "xa"})
        for pdf in ("not base64!", base64.b64encode(b"no pdf").decode()):
            with self.assertRaises(main.HTTPException):
                main.draft_tax_rules(main.TaxRulesText(pdf=pdf))

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_the_phone_calculates_the_same(self):
        tax_own.draft("20 Prozent")
        main.save_tax_rules({"code": "xa"})
        year = date.today().year
        bookings = [{"broker": "Musterbroker", "isin": "XXA", "name": "A", "type": kind, "shares": 10.0, "price": price, "total_amount": 10 * price,
                     "date": f"{year}-01-0{day}", "fees": 0.0, "taxes": 0.0, "order_no": kind, "source_file": "test"}
                    for kind, price, day in (("BUY", 100.0, 1), ("SELL", 300.0, 2))]
        for x in bookings:
            database.add_transaction(x)
        want = main.get_tax_summary()
        self.assertEqual(want["estimated_tax_paid"], 300.0)     # 20 % of 2000 less 500 free
        data = {"settings": {k: database.get_setting(k) for k in ("tax_own", "tax_config", "sparerpauschbetrag")},
                "transactions": database.get_transactions(limit=None),
                "want": {k: want[k] for k in ("estimated_tax_paid", "allowance_used", "net_realized_ytd", "rate_percent", "country")}}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "own.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)
            res = subprocess.run(["node", "--test", "tests/js/tax_own.test.mjs"], cwd=ROOT, env={**os.environ, "OWN_CASE": path},
                                 capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_research_gets_the_country_and_web_tools_only(self):
        self.active.return_value = False
        done = mock.Mock(stdout=json.dumps({"result": " 20 Prozent "}))
        with mock.patch.object(tax_own.subprocess, "run", return_value=done) as run:
            self.assertEqual(main.research_tax_rules(main.TaxCountry(country="Erfundenland"))["text"], "20 Prozent")
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--tools") + 1], "WebSearch,WebFetch")
        self.assertEqual(run.call_args.kwargs["input"], tax_own.prompt("Erfundenland"))

    def test_research_without_claude_or_with_a_strange_country(self):
        with mock.patch.object(tax_own.subprocess, "run") as run:
            for country in ("Erfundenland", "x", "a\n; do: 1", "y" * 61):
                with self.subTest(country), self.assertRaises(main.HTTPException):
                    main.research_tax_rules(main.TaxCountry(country=country))
        run.assert_not_called()      # another AI is chosen in this class
        self.assertIn("Erfundenland", main.tax_rules_prompt(main.TaxCountry(country="Erfundenland"))["prompt"])


class NoChoice(TempDb):
    def test_no_country_until_one_is_chosen(self):
        self.assertIsNone(tax_settings.load()["country"])
        self.assertEqual((tax_settings.view()["country"], tax_settings.view()["chosen"]), (None, False))

    def test_answers_from_before_the_choice_keep_germany(self):
        database.set_setting("sparerpauschbetrag", "801")
        self.assertEqual(tax_settings.load()["country"], "de")

    def test_switching_off_keeps_what_was_said_about_papers(self):
        tax_settings.save({"country": "de", "kinds": {"XX0000000001": "equity_fund"}})
        tax_settings.save({"country": None})
        self.assertEqual((tax_settings.load()["country"], tax_settings.view()["chosen"]), (None, True))
        self.assertEqual(tax_settings.load()["kinds"], {"XX0000000001": "equity_fund"})
