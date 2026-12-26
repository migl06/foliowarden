"""tools/demo_world.py: the fixed day and the invented prices behind the pictures."""
import datetime as dt
import os
import sys
import unittest

from . import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
try:
    import demo_world
finally:
    sys.path.pop(0)


class DemoWorld(unittest.TestCase):
    def test_prices_are_always_the_same_and_end_where_they_should(self):
        for symbol, (price, _, _) in demo_world.PRICES.items():
            closes = demo_world.series(symbol)
            self.assertEqual(closes, demo_world.series(symbol))
            self.assertEqual((max(closes), closes[max(closes)]), (demo_world.LAST, price))

    def test_importing_it_leaves_the_clock_alone_and_it_can_be_set(self):
        self.assertFalse(issubclass(dt.date, demo_world._DemoDate))
        before = demo_world._offset
        try:
            demo_world.set_clock("2026-12-22T16:30:00")
            self.assertEqual(demo_world._DemoDate.today(), dt.date(2026, 12, 22))
            self.assertEqual(demo_world._DemoDateTime.now().hour, 16)
            self.assertIsInstance(dt.date(2000, 1, 1), demo_world._DemoDate)
        finally:
            demo_world._offset = before

    def test_the_app_does_not_know_it(self):
        backend = os.path.join(ROOT, "backend")
        for name in os.listdir(backend):
            if name.endswith(".py"):
                with open(os.path.join(backend, name), encoding="utf-8") as f:
                    self.assertNotIn("demo_world", f.read(), name)


if __name__ == "__main__":
    unittest.main()
