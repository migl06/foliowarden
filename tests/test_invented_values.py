"""The invented profiles in the tests are public: none of their numbers may be one of the user's own."""
import json
import os
import unittest

from tests import REAL_PROFILE, TEST_PROFILE
from tests.test_profile_form import VALUES


def _plain(value):
    """The form sends numbers as text with a German comma."""
    try:
        return float(value.replace(",", ".")) if isinstance(value, str) else value
    except ValueError:
        return value


@unittest.skipUnless(os.path.isfile(os.path.join(REAL_PROFILE, "rules.json")), "no real trading profile on this machine")
class InventedValues(unittest.TestCase):
    def test_no_number_is_the_users_own(self):
        with open(os.path.join(REAL_PROFILE, "rules.json"), encoding="utf-8") as f:
            real = json.load(f)
        with open(os.path.join(TEST_PROFILE, "rules.json"), encoding="utf-8") as f:
            invented = {"tests/profil/rules.json": json.load(f), "tests/test_profile_form.py": VALUES}
        same = [f"{name}: {section}.{key}" for name, rules in invented.items() for section, values in rules.items() for key, v in values.items()
                if key in real.get(section, {}) and _plain(v) == real[section][key] and _plain(v) not in (0, 1)]      # 0/1 also stand for no/yes
        self.assertEqual(same, [], "names only, the values are private")
