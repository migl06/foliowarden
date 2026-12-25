import unittest

import sim_watch


class Recheck(unittest.TestCase):
    def path(self, *gains):
        state, calls = {}, []
        for g in gains:
            p = {"symbol": "AAA", "opened_date": "2026-11-10", "gain_pct": g, "flags": ["ZIEL_ERREICHT"] if g >= 7 else []}
            tracked = [p] if p["flags"] or state else []
            c, state = sim_watch._recheck(tracked, state, False)
            calls += [why for _, why in c]
        return calls

    def test_a_fall_out_of_the_target_zone_calls_the_agent(self):
        self.assertEqual(len(self.path(9.2, 8.8, 5.9)), 1)

    def test_a_small_dip_or_a_loss_does_not(self):
        self.assertEqual(self.path(8.0, 6.5), [])
        self.assertEqual(self.path(9.2, -1.0), [])

    def test_never_in_the_zone(self):
        self.assertEqual(self.path(6.5, 0.2), [])
