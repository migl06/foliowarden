"""Notifications: nothing until switched on, per kind and way. Nothing leaves the machine here, the two ways out are replaced."""
import json
import unittest
from datetime import datetime
from unittest import mock

from tests import support

import advisor
import alert_rules
import database
import notifications
import notifier
import safety
import scheduler
import sim_agent


class Notifications(support.TempDb):
    def setUp(self):
        super().setUp()
        advisor.init_alerts_table()
        self.sent = []
        for name, way in (("send_desktop", "system"), ("send_ntfy", "ntfy")):
            p = mock.patch.object(notifier, name, lambda title, *a, way=way, **k: self.sent.append((way, title)) or True)
            p.start()
            self.addCleanup(p.stop)

    def alarm(self):
        return alert_rules.upsert({"symbol": "DEPOT", "metric": "price", "op": "above", "value": 1})

    def test_off_until_switched_on(self):
        self.assertFalse(any(k["on"] for k in notifications.config().values()))
        self.assertFalse(notifications.in_app())
        self.assertIsNone(scheduler.next_advisor_run(datetime(2026, 12, 23, 10)))
        self.alarm()
        with mock.patch.object(alert_rules, "metrics_for", side_effect=AssertionError("nothing is computed")):
            self.assertEqual(alert_rules.evaluate(), [])
        sim_agent._alert_failure("x")
        sim_agent._tell("ki_done", "t", "x")
        self.assertEqual(self.sent, [])
        self.assertEqual(advisor.list_alerts(active_only=False), [])

    def test_first_start_remembers_and_switches_off_but_keeps_alarms(self):
        rule = self.alarm()
        database.set_setting("alerts_enabled", "true")
        database.set_setting("ntfy_topic", "my-topic")
        self.assertTrue(notifications.migrate())
        kept = alert_rules.load()["rules"][0]
        self.assertEqual((kept["id"], kept["enabled"], kept["updated_at"]), (rule["id"], False, rule["updated_at"]))
        self.assertIn(rule["id"], database.get_setting(notifications.BACKUP_KEY, ""))
        self.assertIn('"alerts_enabled": "true"', database.get_setting(notifications.BACKUP_KEY, ""))
        self.assertFalse(notifications.in_app())
        notifications.save({"alarms": {"on": True}})
        alert_rules.upsert({"id": rule["id"], "enabled": True})
        self.assertFalse(notifications.migrate())   # only once
        self.assertTrue(alert_rules.load()["rules"][0]["enabled"])

    def test_each_kind_has_its_own_ways(self):
        notifications.save({"weight": {"on": True}, "market": {"on": True, "app": False, "ntfy": True}})
        hints = [{"key": k, "type": t, "action": "INFO", "severity": "info", "title": t, "message": "", "evidence": "", "data": {}}
                 for k, t in (("a", "concentration"), ("b", "market"))]
        advisor.deliver(advisor._store(hints))
        self.assertEqual([w for w, _ in self.sent], ["ntfy"])
        self.assertEqual([a["type"] for a in notifications.visible(advisor.list_alerts())], ["concentration"])
        self.assertIsNotNone(scheduler.next_advisor_run(datetime(2026, 12, 23, 10)))
        notifications.save({"weight": {"app": False}})   # no way left: off
        self.assertFalse(notifications.on("weight"))

    def test_events_stay_when_the_advisor_runs(self):
        notifications.save({"ki_failed": {"on": True, "system": True}})
        sim_agent._alert_failure("first")
        sim_agent._alert_failure("second")
        advisor._store([])
        self.assertEqual([a["message"] for a in notifications.visible(advisor.list_alerts())], ["second"])
        self.assertEqual([w for w, _ in self.sent], ["system", "system"])

    def test_safety_warning_leaves_the_app_only_if_asked(self):
        broken = {"ok": False, "sim_ok": False, "problems": ["x"]}
        with mock.patch.object(safety, "check", return_value=broken), mock.patch.object(safety, "backup", return_value=None):
            safety.maintain()
            self.assertEqual(self.sent, [])
            notifications.save({"safety": {"on": True}})
            database.set_setting("safety_alert_sig", "")
            safety.maintain()
        self.assertEqual([w for w, _ in self.sent], ["system"])
        self.assertFalse(notifications.in_app())   # the banner is not a notification

    def test_newer_choice_of_the_phone_wins(self):
        notifications.save({"buy": {"on": True}})
        notifications.merge({"updated_at": "2000-01-01T00:00:00.000Z", "kinds": {}})
        self.assertTrue(notifications.on("buy"))
        notifications.merge({"updated_at": "2999-01-01T00:00:00.000Z", "kinds": {"earnings": {"on": True, "app": True, "value": 3}}})
        self.assertFalse(notifications.on("buy"))
        self.assertEqual(notifications.value("earnings"), 3)

    def test_broker_fetch_due_after_the_chosen_days(self):
        notifications.save({"broker": {"on": True, "value": 7}})
        database.set_setting("broker_last_sync", json.dumps({"Musterbroker": "10.12.2026 09:00"}))
        positions, now = [{"broker": "Musterbroker"}], datetime(2026, 12, 17, 10)
        self.assertEqual([s["type"] for s in advisor.broker_due(positions, now)], ["broker"])
        self.assertEqual(advisor.broker_due(positions, datetime(2026, 12, 16, 10)), [])
        self.assertEqual(advisor.broker_due([{"broker": "Beispielbank"}], now), [])   # never fetched


if __name__ == "__main__":
    unittest.main()
