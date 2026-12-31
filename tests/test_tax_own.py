"""Own tax rules in the user's words (backend/tax_own.py), with an invented model answer."""
import unittest
from unittest import mock

import ai_cli
import ai_provider
import tax
import tax_own
import tax_profiles

ANSWER = {"name": "Erfundenland", "rate_percent": 20, "scale": [], "allowance_single": 500, "allowance_joint": None, "loss_years": 3,
          "losses_only_same_pot": ["stock"], "sale_order": "fifo",
          "kinds": [{"kind": "stock", "pot": "stock", "gains_free": 0, "dividends_free": 0}], "not_covered": ["Quellensteuer"]}


class Own(unittest.TestCase):
    def setUp(self):
        self.addCleanup(tax_own._write, [])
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
