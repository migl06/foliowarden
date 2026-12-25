import unittest
from datetime import date

from tests import support  # noqa: F401  (throwaway database, backend on sys.path)

import advisor


class EarningsPushDay(unittest.TestCase):
    def test_last_weekday_before_the_date(self):
        monday, friday = date(2026, 12, 28), date(2026, 12, 25)
        self.assertTrue(advisor._due_before_next_weekday(monday, friday))
        self.assertFalse(advisor._due_before_next_weekday(monday, date(2026, 12, 24)))
        self.assertTrue(advisor._due_before_next_weekday(monday, monday))


if __name__ == "__main__":
    unittest.main()
