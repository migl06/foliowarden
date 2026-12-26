"""Model and effort per task: the default until one is chosen, only safe values, and never for the simulation."""
import subprocess
import unittest
from unittest import mock

from fastapi.testclient import TestClient

import ai_models
import ai_provider
import database
import ki_chat
import ki_dashboard
import main
import sim_agent
from .support import TempDb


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

    def test_own_model_id(self):
        self.assertTrue(ai_models.choose("chat", "claude-erfunden-9"))
        self.assertEqual(ai_models.claude_args("chat"), ["--model", "claude-erfunden-9", "--effort", "low"])
        self.assertEqual(ai_models.chosen("dashboard"), ai_models.DASHBOARD)
        for bad in ("", "-p", "--model", "a b", "a\n", "a;b", "ä", "$(x)", "x" * 161):
            with self.subTest(bad):
                self.assertFalse(ai_models.choose("chat", bad))
                self.assertEqual(ai_models.chosen("chat"), "claude-erfunden-9")
        self.store["model_chat"] = "own:--tools"
        self.assertEqual(ai_models.chosen("chat"), ai_models.CHAT)

    def test_effort(self):
        self.assertEqual(ai_models.view()["efforts"], {"dashboard": "low", "chat": "low"})
        self.assertTrue(ai_models.choose("dashboard", effort="high"))
        self.assertEqual(ai_models.claude_args("dashboard"), ["--model", ai_models.DASHBOARD, "--effort", "high"])
        self.assertEqual(ai_models.effort("chat"), "low")
        self.assertFalse(ai_models.choose("chat", "claude-haiku-5-5", "sehr"))
        self.assertFalse(ai_models.choose("chat"))
        self.assertEqual(ai_models.chosen("chat"), ai_models.CHAT, "all or nothing")
        self.store["effort_chat"] = "--tools"
        self.assertEqual(ai_models.effort("chat"), "low")


class Command(TempDb):
    """What would be started, without starting it."""

    def test_both_tasks_use_the_settings(self):
        client = TestClient(main.app, base_url="http://localhost")
        for task, model, effort in (("chat", "claude-erfunden-9", "max"), ("dashboard", "claude-opus-5-6", "medium")):
            res = client.post("/api/ai-models", json={"task": task, "model": model, "effort": effort}).json()
            self.assertEqual((res["tasks"][task], res["efforts"][task]), (model, effort))
        res = client.post("/api/ai-models", json={"task": "chat", "model": "--tools"})
        self.assertEqual((res.status_code, res.json()["detail"]), (400, ai_provider.t("models.bad_id")))

        failed = subprocess.CompletedProcess([], 1, "", "x")
        with mock.patch.object(ki_chat.subprocess, "run", return_value=failed) as run, self.assertRaises(ki_dashboard.AskError) as e:
            ki_chat._run_model("Frage", "token", 1)
        self.assertEqual(run.call_args.args[0][1:6], ["-p", "--model", "claude-erfunden-9", "--effort", "max"])
        self.assertEqual(run.call_args.kwargs["timeout"], 3 * ki_chat.TIMEOUT_S)
        self.assertIn("claude-erfunden-9", str(e.exception))

        with mock.patch.object(ki_dashboard.subprocess, "Popen") as popen, self.assertRaises(ki_dashboard.AskError) as e:
            popen.return_value.communicate.return_value = ("", "x")
            popen.return_value.returncode = 1
            ki_dashboard._run_model("Wunsch")
        self.assertEqual(popen.call_args.args[0][1:6], ["-p", "--model", "claude-opus-5-6", "--effort", "medium"])
        self.assertEqual(popen.return_value.communicate.call_args.kwargs["timeout"], ki_dashboard.TIMEOUT_S)
        self.assertEqual(str(e.exception), ai_provider.t("ai.offline"))

    def test_the_simulation_stays_fixed(self):
        for task in ai_models.TASKS:
            self.assertTrue(ai_models.choose(task, "claude-erfunden-9", "max"))
        self.assertEqual((ai_models.SIM, sim_agent.MODEL), ("claude-opus-5-6", "claude-opus-5-6"))
        with open(sim_agent.__file__, encoding="utf-8") as f:
            self.assertNotRegex(f.read(), r"ai_models\.(chosen|effort|claude_args)")


if __name__ == "__main__":
    unittest.main()
