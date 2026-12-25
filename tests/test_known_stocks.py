import json
import os
import unittest

import known_stocks
import paths


class KnownStocks(unittest.TestCase):
    FILE = os.path.join(paths.profile_dir(), "known_stocks.json")

    def write(self, text):
        with open(self.FILE, "w", encoding="utf-8") as f:
            f.write(text)
        self.addCleanup(os.remove, self.FILE)

    def test_without_the_file_nothing_is_known(self):
        self.assertEqual(known_stocks._known_symbols(), {})

    def test_the_table_comes_from_the_profile(self):
        table = {"BLAUWAL": {"symbol": "BLW", "isin": "XXDEMO000003", "name": "Blauwal Software"}}
        self.write(json.dumps(table))
        self.assertEqual(known_stocks._known_symbols(), table)

    def test_a_broken_file_does_not_stop_the_app(self):
        self.write("{")
        self.assertEqual(known_stocks._known_symbols(), {})
