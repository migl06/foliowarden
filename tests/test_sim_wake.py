"""The wake-up for the daily round restores the state from before: asleep again only if it slept and nobody uses the laptop."""
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import database
import sim_wake
import simulation
from tests.support import TempDb

AT = datetime(2026, 12, 22, 17, 20, tzinfo=simulation.BERLIN)


class Wake(TempDb):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.run_ = mock.patch.object(sim_wake.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="")).start()
        mock.patch.object(sim_wake.subprocess, "Popen").start()
        self.patch(last_resume=lambda: time.time() - 5, lid_open=lambda: False, battery_low=lambda: False, online=lambda: True,
                   seconds_without_input=lambda: 9999.0, log=lambda text: None)
        self.plan = mock.patch.object(sim_wake, "plan").start()
        self.waited = mock.patch.object(sim_wake, "wait_for_round").start()
        self.market = mock.patch.object(simulation, "any_market_open", return_value=True).start()

    def patch(self, **kw):
        for k, v in kw.items():
            mock.patch.object(sim_wake, k, v).start()

    def suspended(self):
        return mock.call(["systemctl", "suspend"]) in self.run_.call_args_list

    def test_sleeps_again_after_the_round(self):
        sim_wake.main(AT)
        self.waited.assert_called_once()
        self.assertTrue(self.suspended())
        self.plan.assert_called_once_with(AT)

    def test_does_nothing_if_it_was_awake(self):
        for resumed in (None, time.time() - 3600):
            self.patch(last_resume=lambda r=resumed: r)
            sim_wake.main(AT)
        self.waited.assert_not_called()
        self.assertEqual(self.plan.call_count, 2)
        self.assertFalse(self.suspended())

    def test_stays_on_if_somebody_uses_it_or_it_is_unknown(self):
        for idle in (0.0, None):
            self.patch(seconds_without_input=lambda i=idle: i)
            self.waited.side_effect = lambda *a: time.sleep(0.01)
            sim_wake.main(AT)
        self.assertFalse(self.suspended())

    def test_stays_on_if_the_lid_was_opened_meanwhile(self):
        states = iter([False, True])
        self.patch(lid_open=lambda: next(states))
        sim_wake.main(AT)
        self.assertFalse(self.suspended())

    def test_no_round_without_market_battery_or_internet(self):
        self.market.return_value = False
        sim_wake.main(AT)
        self.market.return_value = True
        self.patch(battery_low=lambda: True)
        sim_wake.main(AT)
        self.patch(battery_low=lambda: False, online=lambda: False)
        sim_wake.main(AT)
        self.waited.assert_not_called()
        self.assertEqual(self.run_.call_args_list.count(mock.call(["systemctl", "suspend"])), 3)


class Repetition(TempDb):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.now = AT + timedelta(minutes=2)
        mock.patch.object(simulation, "_now", lambda: self.now).start()
        mock.patch.object(simulation, "_today", lambda: self.now.date()).start()
        mock.patch.object(simulation, "any_market_open", return_value=True).start()
        mock.patch.object(sim_wake, "round_running", lambda: False).start()
        mock.patch.object(sim_wake, "log").start()
        self.running = mock.patch.object(sim_wake, "simulation_running", return_value=True).start()

    def retry(self, at):
        database.set_setting("sim_agent_retry", json.dumps({"not_before": at.isoformat(), "trigger": None, "date": AT.date().isoformat()}) if at else "")

    def test_quarter_hour_of_the_watcher(self):
        for at, want in (((17, 37, 5), "17:45"), ((19, 30, 0), "19:45"), ((17, 59, 59), "18:00")):
            self.assertEqual(f"{sim_wake.next_watch(AT.replace(hour=at[0], minute=at[1], second=at[2])):%H:%M}", want)

    def test_done_without_repetition(self):
        self.retry(None)
        sim_wake.wait_for_round(AT, time.monotonic())
        self.assertEqual(sim_wake.next_needed(AT), AT + timedelta(days=1))

    def test_late_repetition_sets_another_wake_up(self):
        self.retry(AT.replace(hour=19, minute=30))
        sim_wake.wait_for_round(AT, time.monotonic())
        self.assertEqual(sim_wake.next_needed(AT), AT.replace(hour=19, minute=45))

    def test_soon_repetition_is_waited_for(self):
        self.retry(AT.replace(hour=17, minute=37))

        def sleep(_):   # time passes, the watcher has repeated the round
            self.now += timedelta(minutes=10)
            if self.now > AT.replace(hour=17, minute=46):
                self.retry(None)
        with mock.patch.object(sim_wake.time, "sleep", sleep):
            sim_wake.wait_for_round(AT, time.monotonic())
        self.assertEqual(sim_wake.next_needed(AT), AT + timedelta(days=1))


class Plan(TempDb):
    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.set = []
        mock.patch.object(simulation, "_now", lambda: datetime(2026, 12, 23, 18, 0, tzinfo=simulation.BERLIN)).start()
        mock.patch.object(sim_wake, "log").start()
        self.running = mock.patch.object(sim_wake, "simulation_running", return_value=True).start()
        self.timers = mock.patch.object(sim_wake, "_out", return_value="").start()
        mock.patch.object(sim_wake.subprocess, "run", lambda cmd, **kw: self.set.append(cmd)).start()

    def test_skips_days_without_a_round(self):
        sim_wake.plan()
        self.assertEqual(len(self.set), 1)
        self.assertIn("--on-calendar=2026-12-28 17:18:00", self.set[0])

    def test_keeps_the_right_one_and_removes_others(self):
        self.timers.return_value = "foliowarden-wake-20261228-1718.timer loaded\nfoliowarden-wake-20261224-1718.timer loaded\n"
        sim_wake.plan()
        self.assertEqual(self.set, [["systemctl", "--user", "stop", "foliowarden-wake-20261224-1718.timer"]])

    def test_no_wake_up_without_a_simulation(self):
        self.running.return_value = False
        self.timers.return_value = "foliowarden-wake-20261228-1718.timer loaded\n"
        sim_wake.plan()
        self.assertEqual(self.set, [["systemctl", "--user", "stop", "foliowarden-wake-20261228-1718.timer"]])

    def test_wake_ups_under_the_old_name_go(self):
        """Also the right time: it is set anew under the new name, never both."""
        self.timers.return_value = "depotlive-wake-20261228-1718.timer loaded\nfoliowarden-wake-20261224-1718.timer loaded\n"
        sim_wake.plan()
        self.assertEqual(self.set[:2], [["systemctl", "--user", "stop", f"{n}.timer"] for n in
                                        ("depotlive-wake-20261228-1718", "foliowarden-wake-20261224-1718")])
        self.assertIn("--unit=foliowarden-wake-20261228-1718", self.set[2])
