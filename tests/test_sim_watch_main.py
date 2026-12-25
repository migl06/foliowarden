"""sim_watch.main() is what the 15-minute timer runs: it must get through, whichever branch it takes (a crash here silently
skips the zone checks and retries of that cycle)."""
import json
from unittest import mock

import database
import safety
import sim_watch
import simulation
from tests.support import TempDb


class MainRuns(TempDb):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(safety, "maintain", lambda *a, **k: {"ok": True, "sim_ok": True, "problems": []}).start()
        mock.patch.object(simulation, "tick", lambda: []).start()
        mock.patch.object(simulation, "any_market_open", lambda *a, **k: True).start()
        mock.patch.object(sim_watch, "_zone_check", lambda *a: None).start()
        self.calls = mock.patch.object(sim_watch.subprocess, "call", return_value=0).start()

    def test_plain_cycle(self):
        self.assertEqual(sim_watch.main(), 0)

    def test_stops_when_the_data_check_fails(self):
        mock.patch.object(safety, "maintain", lambda *a, **k: {"ok": False, "sim_ok": False, "problems": ["x"]}).start()
        self.assertEqual(sim_watch.main(), 1)

    def test_old_retry_is_dropped(self):
        database.set_setting("sim_agent_retry", json.dumps({"not_before": "2020-01-01T10:00:00+01:00", "trigger": None, "date": "2020-01-01"}))
        self.assertEqual(sim_watch.main(), 0)
        self.assertEqual(database.get_setting("sim_agent_retry"), "")
        self.calls.assert_not_called()

    def test_retry_that_is_due_is_started(self):
        today = simulation._today().isoformat()
        database.set_setting("sim_agent_retry", json.dumps({"not_before": "2020-01-01T10:00:00+01:00", "trigger": None, "date": today}))
        self.assertEqual(sim_watch.main(), 0)
        self.assertEqual(database.get_setting("sim_agent_retry"), "")
        self.assertIn("--retry", self.calls.call_args.args[0])

    def test_zone_round_of_the_ai_agent_is_started(self):
        mock.patch.object(sim_watch, "_zone_check", lambda book, today: "Zielzone erreicht: AAA" if book == "ki" else None).start()
        self.assertEqual(sim_watch.main(), 0)
        self.assertIn("--trigger", self.calls.call_args.args[0])
