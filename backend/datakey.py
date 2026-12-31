"""The key of the encrypted databases: 256 random bits per data folder, kept in the system's keyring.

Beside the databases lies datakey.json. It holds no usable key, only the name of the entry in the keyring and, once the user
has asked for a recovery code, a second copy of the key that only this code opens (scrypt, AES-256-GCM).

The key is never in the environment, on a command line, in a log or in an answer: every process asks the keyring itself.
Only the Secret Service of the desktop counts (GNOME Keyring, KWallet, KeePassXC), on Windows the Credential Manager, never a
keyring that keeps plain text.
Without the key nothing falls back to an unencrypted database: Unavailable says what to do.

DEPOTLIVE_PLAINTEXT=1 leaves NEW data folders unencrypted, for tests and the import check of foliowarden.sh. A demo folder
(demo.py) is not encrypted either. Neither has any effect on a folder that has a key.
"""
import contextlib
import json
import logging
import os
import re
import secrets
import threading
import urllib.parse

import paths
import system

log = logging.getLogger(__name__)

SERVICE = "foliowarden"
KEY_BYTES = 32
KDF = {"name": "scrypt", "n": 2 ** 15, "r": 8, "p": 1}
_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"        # Crockford: no I, L, O, U
_CODE_CHARS, _CHECK_CHARS, _CHECK_PRIME = 26, 2, 1021     # 130 random bits; the prime notices every single wrong or swapped character
_lock = threading.RLock()
_keys = {}                                             # id -> key as hex, for the life of the process


class Unavailable(RuntimeError):
    """The key cannot be had. kind: package, no_service, locked, missing, missing_no_code, key_file or wrong."""

    def __init__(self, kind, db=None):
        super().__init__(kind)
        self.kind, self.db = kind, db

    def text(self, lang=None):
        import i18n
        # not the language of the app: that is in the database which cannot be opened
        return i18n.t(f"key.{self.kind}", lang or i18n._fixed or i18n.system(), file=paths.DATA_KEY_NAME,
                      folder=os.path.dirname(os.path.abspath(self.db or paths.db_path())))

    def __str__(self):
        return self.text()


# ---------------------------------------------------------------- the keyring

class SecretService:
    """The keyring of the desktop. prompt=False never opens a window: a job at night must fail instead of waiting for a password."""

    @contextlib.contextmanager
    def _ring(self, prompt):
        try:
            import secretstorage
            from keyring.backends import SecretService as backend
            from keyring.errors import KeyringLocked
        except ImportError:
            raise Unavailable("package")

        class Ring(backend.Keyring):       # chosen here and not by keyring's configuration, which could name a plain-text file
            def get_preferred_collection(self):
                bus = secretstorage.dbus_init()
                try:
                    try:
                        found = secretstorage.Collection(bus)
                    except secretstorage.exceptions.ItemNotFoundException:      # no keyring yet; creating one asks for a password
                        if not prompt:
                            raise KeyringLocked
                        found = secretstorage.get_default_collection(bus)
                    if found.is_locked() and (not prompt or found.unlock()):
                        raise KeyringLocked
                    return found
                except BaseException:
                    bus.close()
                    raise

            def unlock(self, item):
                if item.is_locked() and (not prompt or item.unlock()):
                    raise KeyringLocked

        with _session_bus():
            try:
                yield Ring()
            except KeyringLocked:
                raise Unavailable("locked")
            except Unavailable:
                raise
            except Exception as e:
                log.warning("keyring: %s", type(e).__name__)
                raise Unavailable("no_service")

    def get(self, name, prompt=False):
        with self._ring(prompt) as ring:
            return ring.get_password(SERVICE, name)

    def set(self, name, value, prompt=False):
        with self._ring(prompt) as ring:
            ring.set_password(SERVICE, name, value)

    def delete(self, name):
        with self._ring(False) as ring:
            ring.delete_password(SERVICE, name)


@contextlib.contextmanager
def _session_bus():
    """Some AI programs start their MCP servers with an almost empty environment. The bus then is where systemd puts it."""
    name, bus = "DBUS_SESSION_BUS_ADDRESS", system.session_bus()
    if os.environ.get(name) or not bus or not os.path.exists(bus):
        yield
        return
    os.environ[name] = f"unix:path={bus}"
    try:
        yield
    finally:
        os.environ.pop(name, None)


class WindowsVault:
    """The Credential Manager of Windows. It is open while the user is logged on and never asks, so prompt means nothing here."""

    @contextlib.contextmanager
    def _ring(self):
        try:
            from keyring.backends import Windows as backend
        except ImportError:
            raise Unavailable("package")
        if backend.missing_deps:
            raise Unavailable("package")
        try:
            ring = backend.WinVaultKeyring()       # chosen here, like the one above
            ring.persist = "local machine"         # keyring's default would take the key to other computers of a company account
            yield ring
        except Exception as e:
            log.warning("keyring: %s", type(e).__name__)
            raise Unavailable("no_service")

    @staticmethod
    def _entry(name):
        """An entry for each key. With one name for all, keyring moves the older ones about, and of two programs doing that at once
        one could lose its key. The value may have 2560 bytes; a key takes 128."""
        return f"{SERVICE}/{name}"

    def get(self, name, prompt=False):
        with self._ring() as ring:
            return ring.get_password(self._entry(name), name)

    def set(self, name, value, prompt=False):
        with self._ring() as ring:
            ring.set_password(self._entry(name), name, value)

    def delete(self, name):
        with self._ring() as ring:
            ring.delete_password(self._entry(name), name)


store = {"SecretService": SecretService, "WindowsVault": WindowsVault}[system.KEY_STORE]()        # tests put one in memory here


# ---------------------------------------------------------------- datakey.json

def beside(db):
    """The datakey.json that belongs to a database file, None if there is none. A backup uses the one of its data folder, or
    the copy in the folder backups if that is all there is."""
    folder = os.path.dirname(os.path.abspath(db))
    folders = [os.path.dirname(folder), folder] if os.path.basename(folder) == "backups" else [folder]
    return next((p for p in (os.path.join(f, paths.DATA_KEY_NAME) for f in folders) if os.path.exists(p)), None)


def files(db):
    """Every key file that may belong to a database, one per key. A data folder has one. Backups can be older than its key, and one
    from elsewhere, e.g. on a USB stick, may have none beside it: then the key of the data folder in use is tried."""
    folder, own = os.path.dirname(os.path.abspath(db)), paths.data_key_path(paths.db_path())
    found = [beside(db)]
    if folder != os.path.dirname(os.path.abspath(own)) and os.path.isdir(folder):
        found += [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n == paths.DATA_KEY_NAME or re.fullmatch(r"datakey-\w+\.json", n)]
    out = {}
    for file in found if any(found) else [own]:
        if file and os.path.exists(file):
            out.setdefault(id_in(file) or file, file)
    return list(out.values())


def known(db):
    return bool(files(db))


def id_in(file):
    """The name of the key in the keyring, None if the key file is missing or unreadable."""
    try:
        return _read(file, file)["id"]
    except Unavailable:
        return None


def _read(file, db):
    try:
        with open(file, encoding="utf-8") as f:
            data = json.load(f)
        if data["version"] != 1 or not isinstance(data["id"], str) or not data["id"]:
            raise ValueError
        return data
    except (OSError, ValueError, KeyError, TypeError):
        raise Unavailable("key_file", db)


def _valid(value):
    try:
        return len(bytes.fromhex(value or "")) == KEY_BYTES
    except ValueError:
        return False


def load(db, prompt=False, file=None):
    """The key for this database file as hex. Asks the keyring once per process. file: which one of files(db)."""
    file = file or next(iter(files(db)), None)
    if not file:
        raise Unavailable("key_file", db)
    data = _read(file, db)
    with _lock:
        if data["id"] not in _keys:
            value = store.get(data["id"], prompt)
            if not _valid(value):
                raise Unavailable("missing" if data.get("recovery") else "missing_no_code", db)
            _keys[data["id"]] = value
        return _keys[data["id"]]


def main_files(db):
    """The databases of a data folder, whether they exist or not."""
    return [os.path.abspath(db), paths.copy_path(db), paths.mcp_access_path(db), paths.broker_orders_path(db)]


def _databases(db):
    """The files that make a data folder an existing one. Its backups only count if nothing else is left: they can be of another kind."""
    own = os.path.basename(paths.db_path())
    names = {os.path.basename(p) for n in (own, paths.DB_NAME) for p in main_files(os.path.join("x", n))}
    folder = os.path.dirname(os.path.abspath(db))
    backups = paths.backup_dir(db)
    filled = lambda found: [p for p in found if os.path.exists(p) and os.path.getsize(p)]      # noqa: E731
    return filled(os.path.join(folder, n) for n in sorted(names)) or (
        filled(os.path.join(backups, n) for n in sorted(os.listdir(backups)) if n.endswith(".db")) if os.path.isdir(backups) else [])


def prepare(db, is_plain, prompt=False):
    """Before an empty database file is filled: a NEW data folder gets its key. A folder that already has unencrypted databases
    stays as it is; only the user converts it. is_plain(path) tells the kind of an existing file."""
    if beside(db):
        return
    existing = _databases(db)
    if any(not is_plain(p) for p in existing):
        raise Unavailable("key_file", db)           # encrypted, but datakey.json is gone
    folder = os.path.dirname(os.path.abspath(db))
    if existing or os.environ.get("DEPOTLIVE_PLAINTEXT") == "1" or os.path.exists(os.path.join(folder, paths.DEMO_NAME)):
        return
    create(db, prompt)


def create(db, prompt=False):
    """Makes the key of the data folder of `db`, first in the keyring, then datakey.json. If another process was faster, its key counts."""
    name, key = secrets.token_hex(16), secrets.token_hex(KEY_BYTES)
    file = paths.data_key_path(db)
    with _lock:
        store.set(name, key, prompt)
        if store.get(name, prompt) != key:
            raise Unavailable("no_service", db)
        paths.ensure_dir(os.path.dirname(file))
        tmp = f"{file}.{name}.neu"
        with open(paths.ensure_private_file(tmp), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "id": name}, f)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, file)
            _keys[name] = key
        except FileExistsError:
            store.delete(name)
        finally:
            os.remove(tmp)


def copy_to_backups(db):
    """Without datakey.json the backups could not be opened with the recovery code. The file of another key stays, renamed: older
    backups need it."""
    file, target = paths.data_key_path(db), os.path.join(paths.backup_dir(db), paths.DATA_KEY_NAME)
    with open(file, encoding="utf-8") as f:
        text = f.read()
    try:
        with open(target, encoding="utf-8") as f:
            if f.read() == text:
                return
    except OSError:
        pass
    old = id_in(target)
    if old and old != json.loads(text).get("id"):
        system.replace(target, paths.old_data_key_path(db, old))
    paths.write_private(target, text, sync=True)


# ---------------------------------------------------------------- the recovery code

def _check_chars(data):
    n = 0
    for c in data:
        n = n * 32 + _ALPHABET.index(c)
    n %= _CHECK_PRIME
    return _ALPHABET[n // 32] + _ALPHABET[n % 32]


def _new_code():
    data = "".join(secrets.choice(_ALPHABET) for _ in range(_CODE_CHARS))
    text = data + _check_chars(data)
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def _clean(code):
    """The code as it was made: case, spaces, dashes and the look-alikes O, I and L do not matter. None if it is mistyped."""
    text = "".join(c for c in str(code).upper() if c not in "-–— \t\r\n").translate(str.maketrans("OIL", "011"))
    if len(text) != _CODE_CHARS + _CHECK_CHARS or any(c not in _ALPHABET for c in text) or _check_chars(text[:_CODE_CHARS]) != text[_CODE_CHARS:]:
        return None
    return text


def _cipher(text, salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return AESGCM(Scrypt(salt=salt, length=32, n=KDF["n"], r=KDF["r"], p=KDF["p"]).derive(text.encode()))


def _bound_to(data):
    return f"{SERVICE} datakey 1 {data['id']}".encode()


def recovery_state(db):
    """For the interface: does the folder have a key, and has the user confirmed a recovery code?"""
    file = beside(db)
    data = _read(file, db) if file else {}
    return {"encrypted": bool(file), "recovery": bool((data.get("recovery") or {}).get("confirmed"))}


def new_recovery_code(db):
    """A new code. It is stored nowhere, so this is the only time it can be shown. A confirmed code stays valid until the new one is
    confirmed too, any other is replaced at once."""
    file, code = paths.data_key_path(db), _new_code()
    with _lock:
        key, data = load(db), _read(file, db)
        salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
        wrapped = _cipher(_clean(code), salt).encrypt(nonce, bytes.fromhex(key), _bound_to(data))
        data["next" if (data.get("recovery") or {}).get("confirmed") else "recovery"] = {
            "kdf": KDF, "salt": salt.hex(), "nonce": nonce.hex(), "key": wrapped.hex(), "confirmed": False}
        paths.write_private(file, json.dumps(data), sync=True)
    return code


def _open_copy(data, code, which="recovery"):
    """The key behind the code, None if it is another code."""
    from cryptography.exceptions import InvalidTag
    r = data.get(which) or {}
    try:
        if r["kdf"] != KDF:
            return None
        return _cipher(code, bytes.fromhex(r["salt"])).decrypt(bytes.fromhex(r["nonce"]), bytes.fromhex(r["key"]), _bound_to(data)).hex()
    except (InvalidTag, KeyError, ValueError, TypeError):
        return None


def _typed(code):
    from i18n import t
    text = _clean(code)
    if not text:
        raise ValueError(t("key.code_typo"))
    return text


def confirm_recovery_code(db, code):
    """The user has written the code down. The code itself is asked for, because a second window may have made a newer one."""
    from i18n import t
    with _lock:
        text, file = _typed(code), beside(db)
        if not file:
            raise Unavailable("key_file", db)
        data = _read(file, db)
        which = next((w for w in ("next", "recovery") if _valid(_open_copy(data, text, w))), None)
        if not which:
            raise ValueError(t("key.code_wrong"))
        data["recovery"] = {**data[which], "confirmed": True}
        data.pop("next", None)
        paths.write_private(file, json.dumps(data), sync=True)
        if os.path.isdir(paths.backup_dir(db)):
            copy_to_backups(db)


def recover(db, code):
    """Puts the key back into the keyring, e.g. on a new computer. ValueError with a text for the user if the code does not fit."""
    from i18n import t
    with _lock:
        text, found = _typed(code), files(db)
        if not found:
            raise Unavailable("key_file", db)
        for file in found:
            try:
                data = _read(file, db)
            except Unavailable:
                if len(found) == 1:
                    raise
                continue
            key = _open_copy(data, text)
            if _valid(key):
                store.set(data["id"], key, prompt=True)
                _keys[data["id"]] = key
                return
        raise ValueError(t("key.code_wrong"))


def is_recovery_code(db, code):
    """Does the code open the key of this data folder? ValueError if it is mistyped."""
    text, file = _typed(code), beside(db)
    return bool(file) and _open_copy(_read(file, db), text) == load(db)


def forget(name):
    """Takes a key out of the keyring that never opened any data."""
    with _lock:
        _keys.pop(name, None)
        try:
            store.delete(name)
        except (Unavailable, KeyError):
            log.warning("keyring: an unused key was left behind")


def file_of_uri(path):
    """The file SQLite opens for the path part of a file: URI."""
    return urllib.parse.unquote(path.split("?")[0].split("#")[0])
