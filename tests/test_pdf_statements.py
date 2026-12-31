"""PDF statements: the PC (backend/pdf_parser.py) and the phone (node) read the invented ones in pdf_statements.json the same."""
import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

from tests import ROOT, support

import database
import i18n
import pdf_parser

with open(os.path.join(ROOT, "tests", "pdf_statements.json"), encoding="utf-8") as f:
    CASES = json.load(f)
ISIN = "XX0000000001"
TEXT = f"Wertpapierabrechnung Kauf\nBeispiel AG\nISIN {ISIN}\nSchlusstag 05.03.2026\nStück 1.234,5\nKurs 10,00\nEndbetrag 12.345,00"


class Reading(unittest.TestCase):
    def test_numbers(self):
        for text, want in CASES["numbers"]:
            self.assertEqual(pdf_parser.parse_german_number(text), want, text)

    def test_statements(self):
        for case in CASES["statements"]:
            with self.subTest(case["what"]):
                if "refused" in case:
                    with self.assertRaises(pdf_parser.StatementError) as e:
                        pdf_parser.parse_broker_document(case["text"], "a.pdf")
                    self.assertEqual(e.exception.key, case["refused"])
                    self.assertIn(case["refused"], i18n.LOCALES["en"])
                else:
                    got, = pdf_parser.parse_broker_document(case["text"], "a.pdf")
                    self.assertEqual({k: got[k] for k in case["want"]}, case["want"])

    def test_which_stored_booking_is_meant(self):
        for case in CASES["stored"]:
            with self.subTest(case["what"]):
                if "refused" in case:
                    with self.assertRaises(pdf_parser.StatementError) as e:
                        pdf_parser.stored_row(case["rows"], case["tx"], case.get("earlier"))
                    self.assertEqual(e.exception.key, case["refused"])
                else:
                    self.assertEqual((pdf_parser.stored_row(case["rows"], case["tx"], case.get("earlier")) or {}).get("id"), case["row"])

    def test_how_earlier_versions_read(self):
        for case in CASES["earlier"]:
            self.assertEqual(pdf_parser.earlier_reading(case["text"]), tuple(case["want"]), case["what"])

    @unittest.skipUnless(shutil.which("node"), "node missing")
    def test_phone(self):
        res = subprocess.run(["node", "--test", "tests/js/pdf_statements.test.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class Storing(support.TempDb):
    def read(self, text, name="a.pdf"):
        with mock.patch.object(pdf_parser, "extract_text_from_pdf", lambda src: text):
            return pdf_parser.import_pdf_document(b"", name, broker="Musterbroker")

    def test_reading_again_corrects_the_old_booking(self):
        database.add_transaction({"broker": "Musterbroker", "isin": ISIN, "name": "x", "type": "DIVIDEND", "shares": 1.234, "price": 10, "total_amount": 12.35,
                                  "date": "05.03.2026", "order_no": f"Musterbroker-{ISIN}-05032026-1234", "source_file": "a.pdf"})
        for _ in range(2):
            self.assertTrue(self.read(TEXT)["success"])
            row, = database.get_transactions()
            self.assertEqual((row["type"], row["shares"], row["total_amount"]), ("BUY", 1234.5, 12345.0))

    def test_bought_and_sold_as_many_on_one_day(self):
        for _ in range(2):
            self.read(TEXT)
            self.read(TEXT.replace("Kauf", "Verkauf"), "b.pdf")
        self.assertEqual(sorted(r["type"] for r in database.get_transactions()), ["BUY", "SELL"])

    def test_different_statements_with_the_same_file_name(self):
        for _ in range(2):
            for text in (TEXT, TEXT.replace("1.234,5", "5").replace("12.345,00", "50,00"), TEXT.replace("Kauf", "Verkauf")):
                self.assertTrue(self.read(text)["success"])
        self.assertEqual(sorted((r["type"], r["shares"]) for r in database.get_transactions()), [("BUY", 5.0), ("BUY", 1234.5), ("SELL", 1234.5)])

    def test_a_booking_of_a_plugin_stays(self):
        database.add_transaction({"broker": "Musterbroker", "isin": ISIN, "name": "x", "type": "BUY", "shares": 1234.5, "price": 9, "total_amount": 9,
                                  "date": "2026-03-05", "order_no": None, "source_file": "Musterbroker Plugin"})
        before = database.get_transactions()
        self.assertFalse(self.read(TEXT)["success"])
        self.assertEqual(database.get_transactions(), before)

    def test_refused_with_the_reason_and_nothing_stored(self):
        res = self.read(TEXT.replace("Schlusstag 05.03.2026", ""))
        self.assertEqual((res["success"], res["message"]), (False, i18n.t("pdf.no_date", name="a.pdf")))
        self.assertEqual(database.get_transactions(), [])
