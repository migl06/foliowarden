"""The encrypted files beside the database (sealed.py) and everything that reads and writes them. All content is invented."""
import json
import os
import re
import shutil
import subprocess
from unittest import mock

from fastapi.testclient import TestClient

import ai_provider
import broker
import database
import datakey
import device_sync
import main
import paths
import sealed
import sim_agent
import simulation
from tests import ROOT
from tests.test_datakey import Encrypted

PDF = b"%PDF-1.4 Testfirma"


class Sealed(Encrypted):
    def setUp(self):
        super().setUp()
        self.use_home()

    def raw(self, path):
        with open(path, "rb") as f:
            return f.read()

    def assert_sealed(self, path, *secrets):
        self.assertTrue(sealed.is_sealed(path), path)
        for text in secrets:
            self.assertNotIn(text.encode(), self.raw(path))
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)


class Format(Sealed):
    def test_bound_to_name_purpose_and_key(self):
        path, other = os.path.join(self._dir, "a.pdf"), os.path.join(self._dir, "b.pdf")
        sealed.write(path, PDF, sealed.DOCUMENT)
        self.assertEqual(sealed.read(path, sealed.DOCUMENT), PDF)
        first = self.raw(path)
        sealed.write(path, PDF, sealed.DOCUMENT)
        self.assertNotEqual(self.raw(path), first, "a new nonce every time")
        shutil.copyfile(path, other)
        for file, purpose, name in ((other, sealed.DOCUMENT, None), (path, sealed.PROVIDER, None), (path, sealed.DOCUMENT, "postbox/a.pdf")):
            with self.assertRaises(sealed.Damaged):
                sealed.read(file, purpose, name)
        self.assertEqual(sealed.read(other, sealed.DOCUMENT, "a.pdf"), PDF)

    def test_every_changed_byte_is_noticed(self):
        path = os.path.join(self._dir, "a.pdf")
        sealed.write(path, b"x", sealed.DOCUMENT)
        good = self.raw(path)
        for i in range(len(sealed.MAGIC), len(good)):
            with open(path, "wb") as f:
                f.write(good[:i] + bytes([good[i] ^ 1]) + good[i + 1:])
            with self.assertRaises((sealed.Damaged, datakey.Unavailable)):
                sealed.read(path, sealed.DOCUMENT)
        for cut in (len(sealed.MAGIC), len(sealed.MAGIC) + 20, len(good) - 1):
            with open(path, "wb") as f:
                f.write(good[:cut])
            with self.assertRaises(sealed.Damaged):
                sealed.read(path, sealed.DOCUMENT)

    def test_no_key_no_file(self):
        path = os.path.join(self._dir, "a.pdf")
        sealed.write(path, PDF, sealed.DOCUMENT)
        for kind in ("locked", "no_service"):
            self.ring.fails = kind
            self.forget()
            before = self.raw(path)
            with self.assertRaises(datakey.Unavailable):
                sealed.read(path, sealed.DOCUMENT)
            for target in (path, path + ".neu.pdf"):
                with self.assertRaises(datakey.Unavailable):
                    sealed.write(target, PDF, sealed.DOCUMENT)
            self.assertEqual((self.raw(path), os.path.exists(target)), (before, False))
        self.ring.fails = None
        os.remove(paths.data_key_path(self.db))       # the databases are encrypted, so nothing is written plain
        with self.assertRaises(datakey.Unavailable):
            sealed.write(path, PDF, sealed.DOCUMENT)

    def test_a_plain_file_is_read_and_left_alone(self):
        path = os.path.join(self._dir, "a.pdf")
        with open(path, "wb") as f:
            f.write(PDF)
        self.assertEqual(sealed.read(path, sealed.DOCUMENT), PDF)
        self.assertFalse(sealed.is_sealed(path))


class Users(Sealed):
    def test_login_data(self):
        ai_provider.save("https://ki.example/v1", {"chat": "a", "dashboard": "b"}, "sk-erfunden")
        self.assert_sealed(paths.ai_provider_path(self.db), "sk-erfunden", "ki.example")
        self.assertEqual((ai_provider._load()["key"], ai_provider.view()["has_key"]), ("sk-erfunden", True))
        device_sync._save({"secret_key": "abcdef", "devices": {"1": {"name": "Testhandy"}}})
        self.assert_sealed(paths.device_sync_path(self.db), "abcdef", "Testhandy")
        self.assertEqual(device_sync._load()["secret_key"], "abcdef")
        broker.save_config({"adapter": "testbank", "dry_run": True})
        self.assert_sealed(paths.broker_config_path(self.db), "testbank")
        self.assertTrue(broker.configured())
        self.ring.fails = "locked"
        self.forget()
        for load in (ai_provider.view, device_sync.status, broker.configured):       # never "nothing set up"
            with self.assertRaises(datakey.Unavailable):
                load()

    def test_the_emergency_stop_works_without_the_key(self):
        broker.save_config({"adapter": "testbank", "dry_run": False})
        env = {"FAKE_KEYRING_FAILS": "locked", "DEPOTLIVE_DB": self.db}
        self.assertNotEqual(self.script("broker.py", "status", **env).returncode, 0)
        res = self.script("broker.py", "kill", **env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.raw(paths.kill_path(self.db)), b"")
        with self.assertRaisesRegex(broker.OrderRejected, "Not-Aus"):
            broker.LiveBroker().assert_ready()

    def test_uploaded_pdfs(self):
        client = TestClient(main.app, base_url="http://localhost")
        read = []
        with mock.patch.object(main, "import_pdf_document", return_value={"success": True, "count": 0}):
            self.assertEqual(client.post("/api/transactions/upload-pdf", files={"files": ("Kauf ä.pdf", PDF)}).status_code, 200)
        self.assert_sealed(os.path.join(paths.pdf_dir(), "Kauf ä.pdf"), "Testfirma")
        sealed.write(os.path.join(paths.postbox_dir(), "Brief.pdf"), PDF + b"2", sealed.DOCUMENT, "postbox/Brief.pdf")
        with mock.patch("pdf_parser.import_pdf_document", lambda source, filename: read.append((filename, source)) or {"success": True}):
            client.post("/api/transactions/scan-pdf-folder")
        self.assertEqual(read, [("Kauf ä.pdf", PDF)])
        self.assertEqual({d["name"] for d in client.get("/api/documents").json()["documents"]}, {"Kauf ä.pdf", "postbox/Brief.pdf"})
        for name, content in (("Kauf ä.pdf", PDF), ("postbox/Brief.pdf", PDF + b"2")):
            res = client.get("/api/documents/open", params={"name": name})
            self.assertEqual((res.status_code, res.content, res.headers["content-type"], res.headers["cache-control"]), (200, content, "application/pdf", "no-store"))
            self.assertTrue(res.headers["content-disposition"].startswith("inline"))
        for name in ("../depot.db", "../datakey.json", "/etc/passwd", os.path.join(paths.pdf_dir(), "Kauf ä.pdf"), "postbox", ""):
            self.assertEqual(client.get("/api/documents/open", params={"name": name}).status_code, 404, name)
        os.rename(os.path.join(paths.postbox_dir(), "Brief.pdf"), os.path.join(paths.postbox_dir(), "Neu.pdf"))
        res = client.get("/api/documents/open", params={"name": "postbox/Neu.pdf"})
        self.assertEqual((res.status_code, "umbenannt" in res.json()["detail"]), (409, True))

    def test_round_logs(self):
        folder = os.path.join(self._dir, "sim_agent")
        self.start_run()
        answer = json.dumps({"result": "Bericht Testfirma\r\nzweite Zeile", "modelUsage": {}})
        real = subprocess.run

        def run(cmd, **kw):
            if cmd[0] != "claude":
                return real(cmd, **kw)
            self.config = self.raw(cmd[cmd.index("--mcp-config") + 1])
            return mock.Mock(stdout=answer, stderr="", returncode=0)
        with mock.patch.object(sim_agent, "LOG_DIR", folder), mock.patch.object(subprocess, "run", run), mock.patch.object(sim_agent, "_tell"), \
                mock.patch.object(simulation, "status", return_value={"run": {"active": True}}), mock.patch.object(sim_agent.safety, "sim_gate", return_value=True):
            self.assertEqual(sim_agent.main(force=True, manual=True), 0)
            log = next(n for n in os.listdir(folder) if n.endswith(".log"))
            self.assert_sealed(os.path.join(folder, log), "Testfirma", "Sim-Runde")
            self.assertIn("mcpServers", json.loads(self.config), "Claude Code reads this file, it stays plain")
            with open(os.path.join(folder, "2020-01-01_1200.log"), "wb") as f:
                f.write(sealed.MAGIC + b"broken")
            logs = sim_agent.read_logs()
        self.assertEqual([x["report"] for x in logs], ["Bericht Testfirma\nzweite Zeile"], "one broken log hides nothing")

    def test_new_kinds_of_files_go_through_here(self):
        """A file that holds secrets is opened by sealed.py only."""
        for name in ("ai_provider", "device_sync", "broker", "sim_agent"):
            with open(os.path.join(ROOT, "backend", name + ".py"), encoding="utf-8") as f:
                opened = re.findall(r"(?<![\w.])open\(.*", f.read())
            allowed = ("round.lock", "mcp_cfg", "kill_path()")
            self.assertEqual([line for line in opened if not any(a in line for a in allowed)], [], name)


class PlainFolder(Encrypted):
    def test_stays_plain(self):
        folder = os.path.join(self._dir, "alt")
        os.mkdir(folder)
        with mock.patch.object(database, "DB_PATH", os.path.join(folder, "depot.db")):
            with mock.patch.dict(os.environ, DEPOTLIVE_PLAINTEXT="1"):
                database.init_db()
            ai_provider.save("https://ki.example/v1", {"chat": "a", "dashboard": "b"}, "sk-erfunden")
            self.assertIn(b"sk-erfunden", open(os.path.join(folder, "ai_provider.json"), "rb").read())
