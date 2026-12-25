from datetime import datetime
from unittest import mock

import database
import sim_agent
import simulation
from tests.support import TempDb

NOW = datetime(2026, 12, 2, 16, 10, tzinfo=simulation.BERLIN)


class FailedRound(TempDb):
    def setUp(self):
        super().setUp()
        for target, name, value in ((simulation, "any_market_open", lambda *a: True), (sim_agent, "BOOK", "ki")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(sim_agent, "_alert_failure")
        self.alert = p.start()
        self.addCleanup(p.stop)

    def fail(self, retry=False, manual=False):
        return sim_agent._handle_failure("boom", None, "2026-12-02", NOW, retry, manual)

    def test_one_retry_then_the_user_is_told(self):
        self.assertIn("16:25", self.fail()["limit_note"])
        self.assertTrue(database.get_setting("sim_agent_retry", ""))
        self.alert.assert_not_called()
        self.fail(retry=True)
        self.assertEqual(database.get_setting("sim_agent_retry", ""), "")
        self.alert.assert_called_once()

    def test_a_round_started_by_hand_is_left_alone(self):
        self.assertEqual(self.fail(manual=True), {})
        self.assertFalse(database.get_setting("sim_agent_retry", ""))
        self.alert.assert_not_called()
