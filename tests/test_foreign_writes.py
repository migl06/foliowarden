import os
import shutil
import tempfile
from unittest import mock

from fastapi.testclient import TestClient

import advisor
import main
import paths
import simulation
from tests.support import TempDb


from tests.support import listed

class ForeignWrites(TempDb):
    def test_other_websites_cannot_end_the_simulation(self):
        self.start_run()
        client = TestClient(main.app, base_url="http://localhost")
        with mock.patch.object(simulation, "end") as end:
            for origin in ("https://evil.example", "null"):
                self.assertEqual(client.post("/api/sim/end", headers={"Origin": origin}).status_code, 403)
            end.assert_not_called()

    def test_the_app_itself_may_write(self):
        advisor.init_alerts_table()
        client = TestClient(main.app, base_url="http://localhost")
        for headers in ({"Origin": main._LOCAL_ORIGINS[0]}, {}):
            self.assertEqual(client.post("/api/alerts/read-all", headers=headers).status_code, 200)

    def test_an_uploaded_pdf_stays_in_its_folder(self):
        folder = os.path.join(paths.ensure_dir(paths.pdf_dir()), "")
        self.addCleanup(shutil.rmtree, folder, True)
        client = TestClient(main.app, base_url="http://localhost")
        before = set(os.listdir(os.path.dirname(os.path.dirname(folder))))
        for name in ("../../out.pdf", "/tmp/depotlive-out.pdf", "..\\out.pdf", "plain.pdf"):
            with mock.patch.object(main, "import_pdf_document", return_value={"success": True, "count": 0}):
                self.assertEqual(client.post("/api/transactions/upload-pdf", files={"files": (name, b"%PDF-1.4")}).status_code, 200)
        self.assertEqual(listed(folder), ["depotlive-out.pdf", "out.pdf", "plain.pdf"])
        self.assertFalse(os.path.exists("/tmp/depotlive-out.pdf"))
        self.assertEqual(set(os.listdir(os.path.dirname(os.path.dirname(folder)))), before)

    def test_only_files_of_the_built_interface_are_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = os.path.join(tmp, "dist")
            os.makedirs(os.path.join(dist, "assets"))
            for path in ("dist/index.html", "dist/assets/a.js", "secret.db", "dist-old.txt"):
                with open(os.path.join(tmp, path), "w") as f:
                    f.write(path)
            os.symlink(os.path.join(tmp, "secret.db"), os.path.join(dist, "link"))
            with mock.patch.object(main, "DIST_DIR", dist):
                self.assertEqual(main._built_file("assets/a.js"), os.path.realpath(os.path.join(dist, "assets/a.js")))
                for path in ("", ".", "assets", "missing", "link", "../secret.db", "../dist-old.txt", "assets/../../secret.db",
                             "/etc/passwd", os.path.join(tmp, "secret.db"), "a\0b"):
                    self.assertIsNone(main._built_file(path), path)
                if any(getattr(r, "name", "") == "serve_spa" for r in main.app.routes):
                    client = TestClient(main.app, base_url="http://localhost")
                    for url in ("/%2e%2e/secret.db", "/..%2fsecret.db", "/%2Fetc/passwd"):
                        self.assertEqual(client.get(url).text, "dist/index.html", url)
