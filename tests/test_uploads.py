"""Uploaded statements (uploads.py): none replaces another, limits while reading, the app answers meanwhile. All content is invented."""
import asyncio
import os
import threading
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from fastapi.testclient import TestClient
from starlette.requests import Request

import database
import main
import paths
import pdf_parser
import sealed
import uploads
from tests import support
from tests.test_datakey import Encrypted

ISIN = "DE0001234561"
ADDRESS = "/api/transactions/upload-pdf"


def statement(shares, day, total):
    return f"Wertpapierabrechnung Kauf\nMuster AG\nISIN {ISIN}\nStück {shares}\nKurs 10,00 EUR\nEndbetrag {total} EUR\nHandelstag {day}"


def request(chunks):
    async def receive():
        chunk = next(chunks, None)
        return {"type": "http.request", "body": chunk or b"", "more_body": chunk is not None}
    return Request({"type": "http", "method": "POST", "headers": [(b"content-type", b"multipart/form-data; boundary=x")]}, receive)


def part(name, content=b"", field="files"):
    return b'--x\r\nContent-Disposition: form-data; name="%s"; filename="%s"\r\n\r\n%s' % (field.encode(), name.encode(), content)


from tests.support import listed

class Uploads:
    """The same for a plain and an encrypted data folder."""

    def upload(self, *files, **fields):
        res = TestClient(main.app, base_url="http://localhost").post(ADDRESS, files=[("files", f) for f in files], data=fields)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def text(self):
        """The content of a file is its text."""
        p = mock.patch.object(pdf_parser, "extract_text_from_pdf", lambda data: data.decode())
        p.start()
        self.addCleanup(p.stop)

    def kept(self):
        """What opens under its own name."""
        return {f.name: sealed.read(*f) for f in sealed.documents()}

    def test_two_files_with_one_name(self):
        self.text()
        a, b = statement(1, "02.03.2026", "10,00").encode(), statement(2, "02.04.2026", "20,00").encode()
        for _ in range(2):
            self.assertEqual(self.upload(("Abrechnung.pdf", a), ("Abrechnung.pdf", b))["imported_count"], 2)
            self.assertEqual(self.kept(), {"Abrechnung.pdf": a, "Abrechnung (2).pdf": b})
            self.assertEqual({(r["shares"], r["source_file"], r["broker"]) for r in database.get_transactions()},
                             {(1.0, "Abrechnung.pdf", "Depot"), (2.0, "Abrechnung.pdf", "Depot")})
        os.remove(os.path.join(paths.pdf_dir(), "Abrechnung.pdf"))
        self.upload(("Abrechnung.pdf", b))
        self.assertEqual(self.kept(), {"Abrechnung (2).pdf": b}, "found behind the gap")
        TestClient(main.app, base_url="http://localhost").post("/api/transactions/scan-pdf-folder")
        self.assertEqual(len(database.get_transactions()), 2)

    def test_a_numbered_file_still_corrects_its_old_booking(self):
        self.text()
        self.upload(("Abrechnung.pdf", statement(5, "02.04.2026", "50,00").encode()), broker="Musterbroker")
        database.add_transaction({"broker": "Musterbroker", "isin": ISIN, "name": "x", "type": "BUY", "shares": 1.234, "price": 10, "total_amount": 12.34,
                                  "date": "02.03.2026", "order_no": f"Musterbroker-{ISIN}-02032026-1234", "source_file": "Abrechnung.pdf"})
        self.upload(("Abrechnung.pdf", statement("1.234", "02.03.2026", "12.340,00").encode()), broker="Musterbroker")
        self.assertEqual(sorted(self.kept()), ["Abrechnung (2).pdf", "Abrechnung.pdf"])
        self.assertEqual(sorted(r["shares"] for r in database.get_transactions()), [5.0, 1234.0])

    def test_names(self):
        long = "ä" * 125 + ".pdf"        # 254 bytes, no room for a number
        for content in (b"1", b"2"):
            res = self.upload(*((n, content) for n in ("Käufe ß.PDF", "../../aus.pdf", "..\\weg.pdf", ".pdf", "a [1]+.pdf", long)), ("..", content))
            self.assertEqual([r["message"] for r in res["results"]][-1], main.t("pdf.only"))
        kept = self.kept()
        cut = "ä" * 108
        self.assertEqual(kept, {f"{stem}{n}{end}": c for stem, end in (("Käufe ß", ".PDF"), ("aus", ".pdf"), ("weg", ".pdf"), ("", ".pdf"), ("a [1]+", ".pdf"), (cut, ".pdf"))
                                for n, c in (("", b"1"), (" (2)", b"2"))})
        self.assertEqual(len(listed(paths.pdf_dir())), len(kept), "no temporary files")

    def test_many_at_once(self):
        contents = [b"%d" % (i % 6) for i in range(24)]
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(lambda c: sealed.keep(paths.pdf_dir(), "a.pdf", c, sealed.DOCUMENT), contents))
        self.assertEqual(sorted(self.kept().values()), sorted(set(contents)))
        self.assertEqual(len(listed(paths.pdf_dir())), 6)

    def test_what_cannot_be_read_stays(self):
        res = self.upload(("kaputt.pdf", b"no pdf"), ("leer.pdf", b""))
        self.assertEqual((res["success"], [r["success"] for r in res["results"]]), (False, [False, False]))
        self.assertEqual(self.kept(), {"kaputt.pdf": b"no pdf", "leer.pdf": b""})

    def test_too_big_or_too_many(self):
        read = mock.Mock(return_value={"success": True, "count": 1})
        with mock.patch.object(uploads, "MAX_BYTES", 2 ** 20), mock.patch.object(uploads, "MAX_FILES", 3), mock.patch.object(main, "import_pdf_document", read):
            res = self.upload(("a.pdf", b"a" * (2 ** 20 + 1)), ("b.pdf", b"b" * 2 ** 20), ("c.pdf", b"c"), ("d.pdf", b"d"), ("e.pdf", b"e"))
        self.assertEqual([r["success"] for r in res["results"]], [False, True, True, False, False])
        self.assertEqual((res["imported_count"], res["total_files"], sorted(self.kept())), (2, 5, ["b.pdf", "c.pdf"]))
        for i, name in ((0, "a.pdf"), (3, "d.pdf"), (4, "e.pdf")):
            self.assertIn(name, res["results"][i]["message"])


class Plain(Uploads, support.TempDb):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, DEPOTLIVE_HOME=self._dir)
        p.start()
        self.addCleanup(p.stop)

    def test_the_limits(self):
        self.assertEqual((uploads.MAX_BYTES, uploads.MAX_FILES), (20 * 1024 * 1024, 100))

    def test_a_file_that_is_too_big_never_fills_the_memory(self):
        block = b"a" * 65536
        chunks = (c for c in (part("a.pdf"), *[block] * 640, b"\r\n" + part("b.pdf", b"b"), b"\r\n--x--\r\n"))
        tracemalloc.start()
        try:
            with mock.patch.object(uploads, "MAX_BYTES", 2 ** 20):
                files, _ = asyncio.run(uploads.receive(request(chunks)))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertEqual(([bool(f["refused"]) for f in files], self.kept()), ([True, False], {"b.pdf": b"b"}))
        self.assertLess(peak, 8 * 2 ** 20)

    def test_broken_requests(self):
        client = TestClient(main.app, base_url="http://localhost")
        form = {"Content-Type": "multipart/form-data; boundary=x"}
        for body, headers in ((b"", {}), (b"{}", {"Content-Type": "application/json"}), (b"", form), (b"nonsense", form), (b"--x--\r\n", form),
                              (part("a.pdf", b"cut off"), form), (part("a.pdf", b"a", "other") + b"\r\n--x--\r\n", form),
                              (part("", b"") + b"\r\n--x--\r\n", form), (b"x", {"Content-Type": "multipart/form-data"})):
            res = client.post(ADDRESS, content=body, headers=headers)
            self.assertEqual((res.status_code, res.json()["detail"]), (400, main.t("pdf.broken_upload")), body)
        self.assertEqual((self.kept(), database.get_transactions()), ({}, []))

    def test_others_are_answered_meanwhile(self):
        for name in ("import_pdf_document", "keep"):
            started, other = threading.Event(), threading.Event()

            def slow(*_, **__):
                started.set()
                return {"success": other.wait(10), "count": 0} if name != "keep" else other.wait(10) and os.path.join(paths.pdf_dir(), "a.pdf")

            async def go():
                upload = asyncio.create_task(main.upload_pdf_transactions(request(iter([part("a.pdf", b"a") + b"\r\n--x--\r\n"]))))
                while not started.is_set():
                    await asyncio.sleep(0.01)
                other.set()         # only reached while the upload is still at work
                return await upload
            with self.subTest(name), mock.patch.object(main if name != "keep" else sealed, name, slow):
                res = asyncio.run(go())
                self.assertEqual(res["success"], name != "keep")


class Sealed(Uploads, Encrypted):
    def setUp(self):
        super().setUp()
        self.use_home()

    def test_they_are_encrypted(self):
        self.upload(("a.pdf", b"Testfirma"), ("a.pdf", b"Testfirma 2"))
        for name in ("a.pdf", "a (2).pdf"):
            self.assertTrue(sealed.is_sealed(os.path.join(paths.pdf_dir(), name)))

    def test_a_damaged_file_is_not_replaced(self):
        path = os.path.join(paths.ensure_dir(paths.pdf_dir()), "a.pdf")
        sealed.write(path, b"1", sealed.DOCUMENT, "other.pdf")
        with open(path, "rb") as f:
            before = f.read()
        self.assertEqual(os.path.basename(sealed.keep(paths.pdf_dir(), "a.pdf", b"1", sealed.DOCUMENT)), "a (2).pdf")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_without_the_key_nothing_is_kept_plain(self):
        self.ring.fails = "locked"
        self.forget()
        with mock.patch.object(main, "import_pdf_document") as read:
            res = asyncio.run(main.upload_pdf_transactions(request(iter([part("a.pdf", b"Testfirma") + b"\r\n--x--\r\n"]))))
        self.assertEqual((res["results"][0]["success"], listed(paths.pdf_dir()), read.called), (False, [], False))


class Postbox(support.TempDb):
    def test_two_documents_fetched_at_once(self):
        """Both steps see a free name before either has its answer."""
        import plugin_run
        both = []

        class Context:
            class request:
                @staticmethod
                async def get(url, **_):
                    both.append(url)
                    while len(both) < 2:
                        await asyncio.sleep(0)
                    return mock.Mock(status=200, headers={}, body=mock.AsyncMock(return_value=b"%PDF " + url[-1:].encode()))

        async def go():
            session = plugin_run.Session({"name": "Musterbroker", "hosts": ["bank.example"]})
            session.context, session.page = Context, mock.Mock(url="https://bank.example/", is_closed=lambda: False)
            return await asyncio.gather(*(session.document(f"/{n}", "Brief") for n in "12"))
        with mock.patch.dict(os.environ, DEPOTLIVE_HOME=self._dir):
            self.assertEqual(asyncio.run(go()), [{"state": "saved"}] * 2)
            self.assertEqual({f.name for f in sealed.documents()}, {"postbox/Brief.pdf", "postbox/Brief (2).pdf"})
            self.assertEqual({sealed.read(*f) for f in sealed.documents()}, {b"%PDF 1", b"%PDF 2"})
