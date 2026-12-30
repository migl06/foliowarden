"""PDF statements the user uploads: read with limits while they arrive, kept without replacing another document.

Each file goes into the archive as soon as it is complete, so only one is in memory and nothing lies in a temporary folder."""
import os

from python_multipart import MultipartParser
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

import paths
import sealed
from i18n import t

MAX_BYTES = 20 * 1024 * 1024
MAX_FILES = 100
MAX_FIELD = 1000


class Broken(ValueError):
    """The request is not a complete upload."""


class _Part:
    def __init__(self):
        self.header, self.value, self.disposition = b"", b"", b""
        self.field, self.filename, self.refused, self.content = "", None, None, bytearray()


class _Form:
    """Collects the parts. A file that is refused is read on, but not kept."""

    def __init__(self, boundary):
        self.done, self.files, self.ended, self.part = [], 0, False, None
        names = ("part_begin", "part_data", "part_end", "header_field", "header_value", "header_end", "headers_finished", "end")
        self.parser = MultipartParser(boundary, {f"on_{n}": getattr(self, n) for n in names})

    def part_begin(self):
        self.part = _Part()

    def header_field(self, data, start, end):
        self.part.header += data[start:end]

    def header_value(self, data, start, end):
        self.part.value += data[start:end]

    def header_end(self):
        p = self.part
        if p.header.lower() == b"content-disposition":
            p.disposition = p.value
        p.header = p.value = b""

    def headers_finished(self):
        p, options = self.part, parse_options_header(self.part.disposition)[1]
        p.field = options.get(b"name", b"").decode("utf-8", "replace")
        if p.field != "files" or not options.get(b"filename"):
            return
        p.filename = os.path.basename(options[b"filename"].decode("utf-8", "replace").replace("\\", "/"))      # never outside the folder
        self.files += 1
        if self.files > MAX_FILES:
            p.refused = t("pdf.too_many", name=p.filename, n=MAX_FILES)
        elif not p.filename.lower().endswith(".pdf"):
            p.refused = t("pdf.only")

    def part_data(self, data, start, end):
        p = self.part
        if p.refused:
            return
        if len(p.content) + end - start > (MAX_FIELD if p.filename is None else MAX_BYTES):
            if p.filename is None:
                raise Broken
            p.refused, p.content = t("pdf.too_big", name=p.filename, mb=MAX_BYTES // 1024 ** 2), bytearray()
            return
        p.content += data[start:end]

    def part_end(self):
        self.done.append(self.part)

    def end(self):
        self.ended = True


async def receive(request):
    """(files, broker) of an upload. Each file: name, and either refused (the reason) or path (where it is kept)."""
    kind, options = parse_options_header(request.headers.get("content-type"))
    if kind != b"multipart/form-data" or not options.get(b"boundary"):
        raise Broken
    files, broker = [], None
    try:
        form = _Form(options[b"boundary"])
        async for chunk in request.stream():
            form.parser.write(chunk)
            while form.done:
                p = form.done.pop(0)
                if p.filename is not None:
                    path = None if p.refused else await _archive(p)
                    files.append({"name": p.filename, "path": path, "refused": p.refused})
                elif p.field == "broker":
                    broker = p.content.decode("utf-8", "replace") or None
    except (FormParserError, ClientDisconnect):
        raise Broken
    if not form.ended or not files:
        raise Broken
    return files, broker


async def _archive(part):
    try:
        return await run_in_threadpool(sealed.keep, paths.pdf_dir(), part.filename, bytes(part.content), sealed.DOCUMENT)
    except Exception as e:
        part.refused = t("pdf.failed", error=str(e))


def evaluate(files, broker, read):
    """Imports what was kept. read: import_pdf_document. One that cannot be read stays in the archive.
    The booking gets the name the user's file has, not the numbered one: by it a statement read again finds its old booking."""
    results = []
    for f in files:
        try:
            results.append({"filename": f["name"], "success": False, "message": f["refused"]} if f["refused"] else
                           read(sealed.read(f["path"], sealed.DOCUMENT), filename=f["name"], broker=broker))
        except Exception as e:
            results.append({"filename": f["name"], "success": False, "message": t("pdf.failed", error=str(e))})
    return results
