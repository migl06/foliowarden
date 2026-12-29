"""Phone sync over iroh, with a Python stand-in for the phone. Uses local networking (no database needed).

    .venv/bin/python tests/test_device_sync.py
"""
import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ["DEPOTLIVE_DB"] = os.path.join(tempfile.mkdtemp(), "depot.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import iroh  # noqa: E402

import device_sync  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Phone:
    async def open(self):
        self.endpoint = await iroh.Endpoint.bind(iroh.EndpointOptions(preset=iroh.preset_n0()))
        return self

    async def ask(self, code, **request):
        addr = iroh.EndpointAddr(iroh.EndpointId.from_string(code["id"]), code["relay"], code["addrs"])
        conn = await asyncio.wait_for(self.endpoint.connect(addr, device_sync.ALPN), 20)
        stream = await conn.open_bi()
        await stream.send().write_all(json.dumps(request).encode())
        await stream.send().finish()
        reply = json.loads(await asyncio.wait_for(stream.recv().read_to_end(1 << 20), 20))
        conn.close(0, b"done")
        return reply


async def click_on_pc(allow):
    for _ in range(200):
        pending = device_sync.status()["pending"]
        if pending:
            return device_sync.confirm(pending["id"], allow)
        await asyncio.sleep(0.05)
    raise AssertionError("no confirmation requested")


class DeviceSyncTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        device_sync._pairing = None
        if os.path.exists(device_sync._state_path()):
            os.remove(device_sync._state_path())
        await device_sync.start(lambda request: {"data": {"echo": request.get("watchlists")}})
        self.phone, self.stranger = await Phone().open(), await Phone().open()

    async def asyncTearDown(self):
        await self.phone.endpoint.close()
        await self.stranger.endpoint.close()
        await device_sync.stop()

    async def code(self):
        return json.loads((await device_sync.begin_pairing())["qr_data"])

    async def test_nothing_listens_without_a_paired_phone(self):
        self.assertIsNone(device_sync._endpoint)

    async def test_pair_then_sync_then_remove(self):
        code = await self.code()
        reply, clicked = await asyncio.gather(
            self.phone.ask(code, pair=code["pair"], name="Test", watchlists=1), click_on_pc(True))
        self.assertTrue(clicked)
        self.assertEqual(reply, {"ok": True, "data": {"echo": 1}})
        self.assertEqual(stat.S_IMODE(os.stat(device_sync._state_path()).st_mode), 0o600)
        self.assertEqual((await self.phone.ask(code, watchlists=2))["data"], {"echo": 2})   # no code needed any more
        self.assertFalse((await self.stranger.ask(await self.code(), pair="wrong"))["ok"])
        device = device_sync.status()["devices"][0]
        await device_sync.cancel_pairing()
        with self.assertRaises(Exception):
            await self.stranger.ask(code, pair=code["pair"])   # the old code is used up
        self.assertTrue(await device_sync.remove(device["id"]))
        self.assertIsNone(device_sync._endpoint)

    async def test_the_pc_shows_what_the_device_is(self):
        code = await self.code()
        await asyncio.gather(self.phone.ask(code, pair=code["pair"]), click_on_pc(True))
        self.assertEqual(device_sync.status()["devices"][0]["name"], "")   # an older app says nothing
        await self.phone.ask(code, name="Test Tab", os="android", form="tablet")
        await self.phone.ask(code, os="<b>", form=7)   # unknown values change nothing
        device = device_sync.status()["devices"][0]
        self.assertEqual((device["name"], device["os"], device["form"]), ("Test Tab", "android", "tablet"))

    async def test_reply_says_since_when_the_data_is_new(self):
        await device_sync.start(lambda request: {"data": {}, "stamp": request["stamp"]})
        first = device_sync._changed_at("a")
        self.assertEqual(device_sync._changed_at("a"), first)
        self.assertGreater(device_sync._changed_at("b"), first)

    async def test_stays_up_only_with_the_switch_and_a_paired_phone(self):
        self.assertFalse(device_sync.keeps_running())
        device_sync.set_keep_running(True)
        self.assertFalse(device_sync.keeps_running())   # nobody paired
        code = await self.code()
        await asyncio.gather(self.phone.ask(code, pair=code["pair"]), click_on_pc(True))
        self.assertTrue(device_sync.keeps_running())
        self.assertTrue(device_sync.status()["keep_running"])
        device_sync.set_keep_running(False)
        self.assertFalse(device_sync.keeps_running())

    async def test_denied_on_the_pc(self):
        code = await self.code()
        reply, _ = await asyncio.gather(self.phone.ask(code, pair=code["pair"]), click_on_pc(False))
        self.assertFalse(reply["ok"])
        self.assertNotIn("data", reply)
        self.assertEqual(device_sync.status()["devices"], [])


    async def test_a_broken_connection_names_step_and_reason_but_no_device(self):
        code = await self.code()
        await asyncio.gather(self.phone.ask(code, pair=code["pair"]), click_on_pc(True))
        addr = iroh.EndpointAddr(iroh.EndpointId.from_string(code["id"]), code["relay"], code["addrs"])
        device_sync._failures.clear()
        with self.assertLogs("device_sync") as logged:
            for _ in range(3):
                conn = await self.phone.endpoint.connect(addr, device_sync.ALPN)
                conn.close(0, str(self.phone.endpoint.id()).encode())
                while device_sync._tasks:
                    await asyncio.sleep(0.02)
        self.assertEqual(len(logged.output), 1)
        self.assertIn("beim Lesen (gekoppelt): IrohError CONNECTION ApplicationClosed", logged.output[0])
        self.assertNotIn(str(self.phone.endpoint.id())[:10], logged.output[0])


class Failures(unittest.TestCase):
    def setUp(self):
        device_sync._failures.clear()

    def written(self, *failures):
        """The lines for these (seconds, reason)."""
        with self.assertLogs("device_sync") as logged:
            for at, text in failures:
                with mock.patch.object(device_sync.time, "time", lambda: 1e9 + at):
                    device_sync._log_failure("beim Lesen", ValueError(text))
        return logged.output

    def test_the_same_failure_once_an_hour_with_its_count(self):
        lines = self.written(*[(n * 18, "weg") for n in range(200)], (3600, "weg"), (3700, "weg"))
        self.assertEqual(len(lines), 3)
        self.assertIn("noch 199-mal", lines[1])
        self.assertIn("noch 1-mal", self.written((9000, "anderes"))[0])   # it has stopped: its count is not lost

    def test_no_id_no_address_no_flood(self):
        key = "ab12" * 16
        line = self.written((0, f"peer {key} short {key[:10]} at 192.168.1.20:4433 and [2001:db8::17]:443\nnext {'x' * 5000}"))[0]
        for secret in ("ab12", "192.168", "2001", "\n"):
            self.assertNotIn(secret, line)
        self.assertLess(len(line), 400)
        self.assertLessEqual(len(self.written(*[(1, f"reason {n}") for n in range(5000)])), device_sync.MAX_FAILURES + 1)
        self.assertLessEqual(len(device_sync._failures), device_sync.MAX_FAILURES + 1)


class PairingCode(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node") and os.path.isdir(os.path.join(ROOT, "frontend", "node_modules")),
                         "node or the frontend packages are missing")
    def test_scanner_reads_the_code(self):
        res = subprocess.run(["node", "--test", os.path.join("tests", "js", "qr.test.mjs")], cwd=ROOT,
                             capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-6000:] + res.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
