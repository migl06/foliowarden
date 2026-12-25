"""The history view reads every round log, not only the first one."""
import json
import os
from datetime import datetime
from unittest import mock

import ai_models
import sim_agent
import simulation
from tests.support import TempDb


class RoundLogs(TempDb):
    def test_all_logs_are_read(self):
        folder = os.path.join(self._dir, "sim_agent")
        os.makedirs(folder)
        for day, code in (("10", 0), ("11", 1), ("12", 0)):
            with open(os.path.join(folder, f"2026-11-{day}_1720.log"), "w", encoding="utf-8") as f:
                f.write(f'# Sim-Runde {day}.11.2026 17:20  (exit {code})  Modell: claude-x  Prompt v4  {{"turns": 3}}\n\nBericht {day}\n\n--- stderr ---\n\n')
        with mock.patch.object(sim_agent, "LOG_DIR", folder):
            logs = sim_agent.read_logs()
        self.assertEqual([x["started"][:10] for x in logs], ["2026-11-10", "2026-11-11", "2026-11-12"])
        self.assertEqual([x["report"] for x in logs], ["Bericht 10", "Bericht 11", "Bericht 12"])
        self.assertEqual([x["exit_code"] for x in logs], [0, 1, 0])


class RoundInfo(TempDb):
    def test_helper_that_writes_more_is_not_the_lead(self):
        usage = {"claude-haiku-5-5": {"outputTokens": 9000}, sim_agent.MODEL: {"outputTokens": 4000}}
        self.assertEqual(sim_agent._parse(json.dumps({"result": "x", "modelUsage": usage}))[1]["model"], sim_agent.MODEL)
        del usage[sim_agent.MODEL]   # the requested model did not run: say so
        self.assertEqual(sim_agent._parse(json.dumps({"result": "x", "modelUsage": usage}))[1]["model"], "claude-haiku-5-5")

    def test_old_round_is_not_shown_as_the_helper(self):
        folder = os.path.join(self._dir, "sim_agent")
        os.makedirs(folder)
        helper, old = "claude-haiku-4-5-20251001", "claude-opus-5-5"   # pinned at the time, not any more
        cases = (("10", helper, [helper, old], old), ("11", helper, [helper], helper), ("12", old, [helper, old], old),
                 ("13", helper, [helper, old, sim_agent.MODEL], sim_agent.MODEL), ("14", old, [], old))
        for day, written, models, _ in cases:
            with open(os.path.join(folder, f"2026-11-{day}_1720.log"), "w", encoding="utf-8") as f:
                f.write(f"# Sim-Runde {day}.11.2026 17:20  (exit 0)  Modell: {written}  Prompt v4  {json.dumps({'models': models})}\n\nx\n")
        with mock.patch.object(sim_agent, "LOG_DIR", folder):
            self.assertEqual([x["model"] for x in sim_agent.read_logs()], [c[3] for c in cases])

    def test_model_names(self):
        for model, name in (("claude-opus-5-5", "Claude Opus 5.5"), ("claude-haiku-4-5-20251001", "Claude Haiku 4.5"),
                            ("claude-fable-5", "Claude Fable 5"), ("claude-opus-4-20250514", "Claude Opus 4")):
            self.assertEqual(ai_models.model_label(model), name)

    def test_next_round_skips_christmas_eve(self):
        def after(*when):
            return sim_agent.next_round(datetime(*when, tzinfo=simulation.BERLIN))[:16]
        self.assertEqual(after(2026, 12, 23, 18, 0), "2026-12-28T17:20")
        self.assertEqual(after(2026, 12, 22, 9, 0), "2026-12-22T17:20")
