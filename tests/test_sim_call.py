"""The simulation's AI agent is frozen: process call, tools and answer fields stay exactly as recorded in tests/sim_call_hashes.json.
If this fails, the code change is wrong, not the reference (see tests/sim_call.py)."""
import difflib
import json
import os
import unittest

from tests import real_profile, sim_call


def _lines(value):
    return json.dumps(value, ensure_ascii=False, indent=1).replace("\\n", "\n").splitlines()


def differences(rec, pinned, readable):
    out = []
    for name in list(pinned) + [n for n in rec if n not in pinned]:
        if name not in rec or name not in pinned:
            out.append(f"{name}: {'fehlt jetzt' if name not in rec else 'ist neu'}")
        elif sim_call.checksum(rec[name]) != pinned[name]:
            text = f"{name}: geändert"
            if name in readable and sim_call.checksum(readable[name]) == pinned[name]:
                diff = list(difflib.unified_diff(_lines(readable[name]), _lines(rec[name]), "Referenz", "jetzt", lineterm="", n=0))
                text += "\n    " + "\n    ".join(x[:300] for x in diff[:20])
            out.append(text)
    return out


class SimCallTests(unittest.TestCase):
    @real_profile
    def test_the_agents_call_tools_and_answers_are_unchanged(self):
        with open(sim_call.HASHES, encoding="utf-8") as f:
            pinned = json.load(f)
        readable = {}
        if os.path.exists(sim_call.READABLE):
            with open(sim_call.READABLE, encoding="utf-8") as f:
                readable = json.load(f)
        diff = differences(sim_call.record(), pinned, readable)
        self.assertEqual(diff, [], "Der Aufruf der Sim-KI hat sich geändert:\n" + "\n".join(diff))
