"""The files beside the database: login data, documents and the logs of the AI rounds, encrypted with AES-256-GCM.

In a data folder with a key (datakey.py) every file written here is encrypted, in one without it stays plain. What a file is, its
first bytes say, so a folder may hold both kinds; only the user converts existing files (encrypt_data.py).

Each purpose has a key of its own, derived from the key of the data folder. The name of the file is bound to its content: a file
that was renamed or put in the place of another one does not open. The name itself and the size stay visible.
"""
import fcntl
import hashlib
import io
import os
import re
import secrets
from typing import NamedTuple

import database
import datakey
import dbaccess
import paths

MAGIC = b"FOLIOWARDEN SEALED 1\n"
_MARK, _NONCE = 16, 12          # after the start: which key, then the nonce
_TAG = 16                       # AES-GCM adds it to the content
_LONGEST = 220                  # bytes of a name, the file system allows 255: room for a number and the temporary file
PROVIDER, SYNC, BROKER, DOCUMENT = "provider", "sync", "broker", "document"


class Damaged(ValueError):
    """The content is not what was written under this name."""

    def __init__(self, path):
        super().__init__(path)
        self.path = path

    def __str__(self):
        from i18n import t
        return t("crypt.file_bad", file=self.path)


class File(NamedTuple):
    path: str
    purpose: str
    name: str          # what is bound to the content


def log_purpose(book):
    return f"log {book}"


# ---------------------------------------------------------------- what belongs to a data folder

def documents():
    """All PDFs in the folder of the documents, whether encrypted or not. The name is the path below that folder."""
    root, out = paths.pdf_dir(), []
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if name.lower().endswith(".pdf") and os.path.isfile(path):
                out.append(File(path, DOCUMENT, os.path.relpath(path, root)))
    return sorted(out)


def _logs():
    for book, folder in (("ki", paths.agent_log_dir()), ("live", paths.agent_log_dir() + "_live")):
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if name.endswith(".log"):
                yield File(os.path.join(folder, name), log_purpose(book), name)


def files(db):
    """Every file with content that is encrypted in an encrypted data folder: login data first, then documents, then logs."""
    single = [File(p, purpose, os.path.basename(p)) for p, purpose in (
        (paths.ai_provider_path(db), PROVIDER), (paths.device_sync_path(db), SYNC), (paths.broker_config_path(db), BROKER))]
    return [f for f in (*single, *documents(), *_logs()) if os.path.isfile(f.path) and os.path.getsize(f.path)]


def is_sealed(path):
    with open(path, "rb") as f:
        return f.read(len(MAGIC)) == MAGIC


# ---------------------------------------------------------------- the encryption

def _mark(key_id):
    return hashlib.sha256(key_id.encode()).digest()[:_MARK]


def _cipher(key, purpose):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    info = b"foliowarden file 1 " + purpose.encode()
    return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(bytes.fromhex(key)))


def _bound(head, purpose, name):
    return head + purpose.encode() + b"\0" + os.fsencode(name)


def _key_files(db):
    """The key of the folder, then those of its backups: a folder that was decrypted has its key only there."""
    folder = paths.backup_dir(db)
    old = sorted(n for n in os.listdir(folder) if n.startswith("datakey") and n.endswith(".json")) if os.path.isdir(folder) else []
    return [p for p in (paths.data_key_path(db), *(os.path.join(folder, n) for n in old)) if os.path.exists(p)]


def seal(data, purpose, name, db):
    key = datakey.load(db)
    head, nonce = MAGIC + _mark(datakey.id_in(datakey.beside(db))), secrets.token_bytes(_NONCE)
    return head + nonce + _cipher(key, purpose).encrypt(nonce, data, _bound(head, purpose, name))


def unseal(blob, file, db):
    from cryptography.exceptions import InvalidTag
    head, start = blob[:len(MAGIC) + _MARK], len(MAGIC) + _MARK + _NONCE
    if len(blob) < start:
        raise Damaged(file.path)
    key_file = next((p for p in _key_files(db) if _mark(datakey.id_in(p) or "") == head[len(MAGIC):]), None)
    if not key_file:
        raise datakey.Unavailable("key_file", db)
    try:
        return _cipher(datakey.load(db, file=key_file), file.purpose).decrypt(blob[len(head):start], blob[start:], _bound(head, file.purpose, file.name))
    except InvalidTag:
        raise Damaged(file.path)


# ---------------------------------------------------------------- reading and writing

def read(path, purpose, name=None):
    """The content, whatever kind the file is. OSError as with open(), Damaged, or datakey.Unavailable without the key."""
    with open(path, "rb") as f:
        blob = f.read()
    return unseal(blob, File(path, purpose, name or os.path.basename(path)), database.DB_PATH) if blob.startswith(MAGIC) else blob


def read_text(path, purpose, name=None):
    """Like reading a text file: UTF-8, every line end becomes a newline."""
    return io.TextIOWrapper(io.BytesIO(read(path, purpose, name)), encoding="utf-8").read()


def write(path, data, purpose, name=None):
    """Replaces the file in one step, encrypted if the data folder has a key. Never plain because the key cannot be had."""
    db, data = database.DB_PATH, data.encode() if isinstance(data, str) else data
    if not datakey.beside(db):
        datakey.prepare(db, dbaccess.is_plain)        # a new folder gets its key; without the key file of an encrypted one this fails
    if datakey.beside(db):
        data = seal(data, purpose, name or os.path.basename(path), db)
    paths.write_private(path, data, sync=True)


def _holds(path, data, purpose, name):
    """Whether the file has this content. The size decides first, so only likely ones are opened."""
    try:
        return os.path.getsize(path) - len(data) in (0, len(MAGIC) + _MARK + _NONCE + _TAG) and read(path, purpose, name) == data
    except (OSError, Damaged, datakey.Unavailable):
        return False


def keep(folder, name, data, purpose, below=""):
    """Stores a document and never replaces another one: the same content under this name is kept once, any other gets a name
    like "Name (2).pdf". below: what stands before the name that is bound to the content. Returns the path."""
    stem, end = name[:-4], name[-4:]        # .pdf
    while len(os.fsencode(stem + end)) > _LONGEST:
        stem = stem[:-1]
    lock = os.open(paths.ensure_dir(folder), os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)        # also against another process; ends with the file
        family = re.compile(re.escape(stem) + r"( \([0-9]+\))?" + re.escape(end))
        for other in os.listdir(folder):
            if family.fullmatch(other) and _holds(os.path.join(folder, other), data, purpose, below + other):
                return os.path.join(folder, other)
        n, free = 1, stem + end
        while os.path.lexists(os.path.join(folder, free)):
            n += 1
            free = f"{stem} ({n}){end}"
        write(os.path.join(folder, free), data, purpose, below + free)
        return os.path.join(folder, free)
    finally:
        os.close(lock)


def convert(file, encrypt, db):
    """Turns one file into the other kind. The new one is read back from the disk before it takes the old one's place."""
    target = os.path.realpath(file.path)
    with open(target, "rb") as f:
        old = f.read()
    data = unseal(old, file, db) if old.startswith(MAGIC) else old
    new, was = seal(data, file.purpose, file.name, db) if encrypt else data, os.stat(target)

    def check(tmp):
        with open(tmp, "rb") as f:
            written = f.read()
        with open(target, "rb") as f:
            same = f.read() == old
        if not same or (unseal(written, file, db) if encrypt else written) != data:
            raise Damaged(file.path)
        os.utime(tmp, ns=(was.st_atime_ns, was.st_mtime_ns))
    paths.write_private(target, new, sync=True, check=check)
