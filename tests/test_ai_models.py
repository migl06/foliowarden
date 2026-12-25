"""The model per task: the default until one is chosen, only known ones, and never for the simulation."""
import unittest
from unittest import mock

import ai_models
import database


class Choice(unittest.TestCase):
    def setUp(self):
        store = {}
        for name, fn in (("get_setting", lambda k, d=None: store.get(k, d)), ("set_setting", store.__setitem__)):
            p = mock.patch.object(database, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.store = store

    def test_default_until_chosen(self):
        self.assertEqual(ai_models.view()["tasks"], {"dashboard": ai_models.DASHBOARD, "chat": ai_models.CHAT})
        self.assertTrue(ai_models.choose("chat", "claude-haiku-5-5"))
        self.assertEqual((ai_models.chosen("chat"), ai_models.chosen("dashboard")), ("claude-haiku-5-5", ai_models.DASHBOARD))

    def test_unknown_values_are_refused(self):
        self.assertFalse(ai_models.choose("sim", "claude-haiku-5-5"))
        self.assertFalse(ai_models.choose("chat", "--tools"))
        self.store["model_chat"] = "gone"
        self.assertEqual(ai_models.chosen("chat"), ai_models.CHAT)


if __name__ == "__main__":
    unittest.main()
