"""The phone gets a read-only copy of the depots: the real-money run travels along once a broker is connected."""
import main
from tests.test_broker import LiveTest


class PhoneSnapshot(LiveTest):
    def test_without_a_broker_only_the_sim_books_and_no_live_state(self):
        snap = main._sim_snapshot()
        self.assertEqual(set(snap["books"]), {"ki", "regel"})
        self.assertEqual(snap["live"], {"configured": False})

    def test_connected_broker_adds_the_live_book_and_its_state(self):
        self.go()
        snap = main._sim_snapshot()
        self.assertEqual(set(snap["books"]), {"ki", "regel", "live"})
        self.assertTrue(snap["live"]["configured"])
        self.assertTrue(snap["live"]["dry_run"])

    def test_live_run_is_in_the_snapshot_with_its_own_numbers(self):
        self.go()
        self.start_live_run()
        acc = main._sim_snapshot()["books"]["live"]["account"]
        self.assertNotIn("error", acc)
        self.assertEqual(acc["sim"]["book"], "live")
        self.assertNotEqual(main._sim_snapshot()["books"]["ki"]["account"].get("sim", {}).get("book"), "live")
