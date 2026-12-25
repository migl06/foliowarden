"""Every percentage on screen has two places. Limits the user entered, rule texts and chart axes keep their own."""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEWER = re.compile(r"\b(?:pct|share|percent|plainPct)\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*?, ?[013]\)"
                   r"|\bpercent\(num\((?:[^()]|\([^()]*\))*?, ?[013]\)\)")
ALLOWED = (
    "yFormat", "format={isTwr", "format={monthMetric",   # chart axes
    "pct(maxWeight, 0)",               # limits the user chose
)


class TwoPlaces(unittest.TestCase):
    def test_no_screen_asks_for_fewer_places(self):
        found = []
        for path in glob.glob(os.path.join(ROOT, "frontend", "src", "**", "*.js*"), recursive=True):
            if path.endswith(".json"):
                continue
            with open(path, encoding="utf-8") as f:
                found += [f"{os.path.relpath(path, ROOT)}:{n}: {line.strip()[:120]}" for n, line in enumerate(f, 1)
                          if FEWER.search(line) and not any(a in line for a in ALLOWED)]
        self.assertEqual(found, [])

    def test_messages_keep_two_places_and_limits_as_chosen(self):
        import advisor
        self.assertEqual(advisor._pct(12.3456, True), {"pct": 12.35, "d": 2, "s": True})
        self.assertEqual(advisor._pct(25.0, digits=0), {"pct": 25.0, "d": 0})


if __name__ == "__main__":
    unittest.main()
