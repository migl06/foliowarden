import asyncio
import threading
import unittest
from unittest import mock

import scheduler


class PriceWorker(unittest.TestCase):
    def test_refresh_runs_in_a_thread_and_only_when_due(self):
        threads, clock, ticks = [], [0.0], [0]

        async def sleep(s):   # one tick = one minute, 31 ticks
            ticks[0] += 1
            clock[0] += s
            if ticks[0] > 31:
                raise asyncio.CancelledError

        with mock.patch.object(scheduler.asyncio, "sleep", sleep), \
             mock.patch.object(scheduler, "time", mock.Mock(monotonic=lambda: clock[0])), \
             mock.patch.object(scheduler, "get_setting", lambda *a: "15m"), \
             mock.patch.object(scheduler, "update_all_positions_quotes", lambda force: threads.append(threading.current_thread())):
            asyncio.run(scheduler.background_sync_worker())
        self.assertEqual(len(threads), 2)
        self.assertNotIn(threading.main_thread(), threads)
