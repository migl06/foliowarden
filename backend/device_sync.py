"""Phone sync over iroh: end-to-end encrypted QUIC, addressed by public key - no open LAN port, no firewall rule.

A phone is paired once: it scans a QR code carrying this PC's public key and a one-time secret, and the user confirms
it on the PC. From then on only that phone's key is accepted. State (our secret key, paired phones) lives next to the
database, encrypted like it (sealed.py) and only readable by the user.

Protocol (one bidirectional stream): the phone sends one JSON request and finishes, the PC answers with one JSON object:
{"ok": true, "data": ..., "stamp": ..., "changed_at": ...}. A request with "have": <stamp> gets "unchanged": true instead
of "data" while nothing changed. A request with "ki_values" may get the values of the AI cards in both cases (ki_phone.py).
Counterpart: android/app/src/main/java/io/github/migl06/foliowarden/IrohSync.kt and frontend/src/local/backup.js.
"""
import asyncio
import ipaddress
import json
import logging
import re
import secrets
import time

import iroh

import database
import paths
import quiet
import sealed
from i18n import t

log = logging.getLogger("device_sync")

ALPN = b"depotlive/sync/1"
PAIR_TTL_S = 600
CONFIRM_TIMEOUT_S = 90
MAX_REQUEST = 2 << 20      # watchlists + alert rules of the phone
MAX_PARALLEL = 4
LOG_EVERY_S = 3600         # the same failure is written once in this time, then with its count
MAX_FAILURES = 50          # kinds of failures kept apart; the text can come from anyone who reaches this PC

_handler = None            # request dict -> fields of the reply; set by start()
_endpoint = None
_accept_task = None
_pairing = None            # {"key", "expires", "pending": {"id", "name", "answer"} | None}
_paired_at = 0.0           # when the last phone was added, for the PC view
_tasks: set = set()
_failures: dict = {}       # what is written -> [since, how often after that]
_lock = asyncio.Lock()


def _state_path():
    return paths.device_sync_path(database.DB_PATH)


def _load():
    try:
        return json.loads(sealed.read(_state_path(), sealed.SYNC))
    except FileNotFoundError:
        return {"secret_key": None, "devices": {}}


def _save(state):
    sealed.write(_state_path(), json.dumps(state, indent=1), sealed.SYNC)


def _device_info(request):
    """What the device says about itself; only known values are kept."""
    info = {}
    if name := str(request.get("name") or "").strip()[:60]:
        info["name"] = name
    if request.get("os") in ("android", "ios", "ipados"):
        info["os"] = request["os"]
    if request.get("form") in ("phone", "tablet"):
        info["form"] = request["form"]
    return info


def _pairing_active():
    return _pairing is not None and _pairing["expires"] > time.time()


async def _ensure_endpoint():
    global _endpoint, _accept_task
    async with _lock:
        if _endpoint:
            return _endpoint
        state = _load()
        if not state["secret_key"]:
            state["secret_key"] = bytes(iroh.SecretKey.generate().to_bytes()).hex()
            _save(state)
        _endpoint = await iroh.Endpoint.bind(iroh.EndpointOptions(
            preset=iroh.preset_n0(), secret_key=bytes.fromhex(state["secret_key"]), alpns=[ALPN]))
        _accept_task = asyncio.create_task(_accept_loop(_endpoint))
        return _endpoint


async def _close_if_unused():
    """Without a paired phone or a running pairing there is no reason to be reachable at all."""
    if not _load()["devices"] and not _pairing_active():
        await stop()


async def start(handler):
    global _handler
    _handler = handler
    if _load()["devices"]:
        await _ensure_endpoint()


async def stop():
    global _endpoint, _accept_task
    async with _lock:
        endpoint, task = _endpoint, _accept_task
        _endpoint = _accept_task = None
        if task:
            task.cancel()
        if endpoint:
            await endpoint.close()


async def _accept_loop(endpoint):
    slots = asyncio.Semaphore(MAX_PARALLEL)
    while True:
        incoming = await endpoint.accept_next()
        if incoming is None:
            return
        if slots.locked():
            await incoming.refuse()
            continue
        await slots.acquire()
        task = asyncio.create_task(_serve(incoming))
        _tasks.add(task)
        task.add_done_callback(lambda t: (_tasks.discard(t), slots.release()))


async def _serve(incoming):
    at = {"step": "Annehmen", "peer": "Gerät unbekannt"}   # i18n-ok: log
    try:
        await asyncio.wait_for(_exchange(incoming, at), CONFIRM_TIMEOUT_S + 90)
    except Exception as e:
        _log_failure(f'beim {at["step"]} ({at["peer"]})', e)


def _reason(e):
    """What went wrong, without ids and addresses of devices. str() of an IrohError is empty, its text is in message()."""
    kind, text = "", str(e)
    if isinstance(e, iroh.IrohError):
        try:
            kind, text = f" {e.kind().name}", e.message()
        except Exception:   # the text of a failure must not become one itself
            pass
    text = re.sub(r"\b[0-9a-fA-F]{8,}\b|\b[0-9a-zA-Z]{32,}\b", "<ID>", " ".join(text.split()))
    text = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}(:\d+)?|\[?\b[0-9a-fA-F]{0,4}(:[0-9a-fA-F]{0,4}){2,}(%\w+)?\]?(:\d+)?", "<Adresse>", text)
    return type(e).__name__ + kind, text[:200]


def _log_failure(where, e):
    now = time.time()
    name, text = _reason(e)
    for line, (since, more) in list(_failures.items()):   # also what has stopped since gets its count
        if not 0 <= now - since < LOG_EVERY_S:
            del _failures[line]
            if more:
                log.warning("Handy-Sync abgebrochen %s - noch %d-mal seit %s", line, more, time.strftime("%H:%M", time.localtime(since)))
    line = f"{where}: {name} {text}".rstrip()
    if line not in _failures and len(_failures) >= MAX_FAILURES:
        line = "aus weiteren Gründen"   # i18n-ok: log
    if line in _failures:
        _failures[line][1] += 1
        return
    _failures[line] = [now, 0]
    log.warning("Handy-Sync abgebrochen %s", line)


async def _exchange(incoming, at):
    conn = await (await incoming.accept()).connect()
    peer = str(conn.remote_id())
    at.update(step="Lesen", peer="gekoppelt" if peer in _load()["devices"] else "nicht gekoppelt")   # i18n-ok: log
    if peer not in _load()["devices"] and not _pairing_active():
        conn.close(1, b"unknown device")
        return
    stream = await asyncio.wait_for(conn.accept_bi(), 30)
    request = json.loads(await asyncio.wait_for(stream.recv().read_to_end(MAX_REQUEST), 30))
    at["step"] = "Antworten"
    refusal = await _authorise(peer, request)
    if refusal:
        reply = {"ok": False, "error": refusal}
    else:
        try:
            reply = {"ok": True, **await asyncio.to_thread(_handler, request)}
            if "stamp" in reply:
                reply["changed_at"] = _changed_at(reply["stamp"])
            _touch(peer)
        except quiet.Closed as e:      # the phone tries again later
            reply = {"ok": False, "error": str(e)}
        except Exception:
            log.exception("Handy-Sync fehlgeschlagen")
            reply = {"ok": False, "error": t("device.export_failed")}
    send = stream.send()
    await send.write_all(json.dumps(reply).encode())
    await send.finish()
    try:   # the phone closes once it has read everything
        await asyncio.wait_for(conn.closed(), 30)
    except asyncio.TimeoutError:
        pass


async def _authorise(peer, request):
    """None if `peer` may sync, else the reason for the user. A new phone needs the QR secret and a click on the PC."""
    global _pairing, _paired_at
    info = _device_info(request)
    state = _load()
    known = state["devices"].get(peer)
    if known is not None:
        if any(known.get(k) != v for k, v in info.items()):   # renamed, or paired by an older app
            known.update(info)
            _save(state)
        return None
    offered = str(request.get("pair") or "")
    session = _pairing
    if not _pairing_active() or not session["key"] or not secrets.compare_digest(offered.encode(), session["key"].encode()):
        return t("device.not_paired")
    session["key"] = None   # one code, one phone
    answer = asyncio.get_running_loop().create_future()
    session["pending"] = {"name": "", **info, "id": peer, "answer": answer}
    try:
        allowed = await asyncio.wait_for(answer, CONFIRM_TIMEOUT_S)
    except asyncio.TimeoutError:
        allowed = False
    if _pairing is session:
        _pairing = None
    if not allowed:
        return t("device.not_confirmed")
    state = _load()
    state["devices"][peer] = {"name": "", **info, "paired_at": time.time(), "last_sync": None}
    _save(state)
    _paired_at = time.time()
    return None


def _touch(peer):
    state = _load()
    if peer in state["devices"]:
        state["devices"][peer]["last_sync"] = time.time()
        _save(state)


def _changed_at(stamp):
    """Since when the PC has the data of this stamp (noticed when a phone first asked)."""
    state = _load()
    seen = state.get("data")
    if not seen or seen["stamp"] != stamp:
        seen = state["data"] = {"stamp": stamp, "since": time.time()}
        _save(state)
    return seen["since"]


# ---------------------------------------------------------------- used by the PC's own web UI

def keeps_running():
    """True while the server must stay up without an open tab: the user wants that and a phone is paired."""
    state = _load()
    return bool(state.get("keep_running") and state["devices"])


def set_keep_running(on):
    state = _load()
    state["keep_running"] = bool(on)
    _save(state)


def _home_network_only(addresses):
    """The QR code stays easy to scan with just the local IPv4 addresses; everything else iroh finds by itself."""
    out = []
    for a in addresses:
        ip = a.rsplit(":", 1)[0]
        if not ip.startswith("[") and ipaddress.ip_address(ip).is_private:
            out.append(a)
    return out

async def begin_pairing():
    global _pairing
    endpoint = await _ensure_endpoint()
    try:
        await asyncio.wait_for(endpoint.online(), 8)
    except asyncio.TimeoutError:
        log.warning("Kein Relay erreichbar - Koppeln geht nur im selben Netz ohne blockierende Firewall")
    _pairing = {"key": secrets.token_urlsafe(32), "expires": time.time() + PAIR_TTL_S, "pending": None}
    addr = endpoint.addr()
    asyncio.get_running_loop().call_later(PAIR_TTL_S + 5, lambda: asyncio.ensure_future(_close_if_unused()))
    return {"expires_in": PAIR_TTL_S,
            "qr_data": json.dumps({"app": "DepotLive", "v": 2, "id": str(addr.id()), "relay": addr.relay_url(),
                                   "addrs": _home_network_only(addr.direct_addresses()), "pair": _pairing["key"]},
                                  separators=(",", ":"))}


async def cancel_pairing():
    global _pairing
    pending = _pairing and _pairing["pending"]
    if pending and not pending["answer"].done():
        pending["answer"].set_result(False)
    _pairing = None
    await _close_if_unused()


def confirm(device_id, allow):
    """The user's click on the PC. The id makes sure it is the phone that was shown."""
    pending = _pairing and _pairing["pending"]
    if not pending or pending["id"] != device_id or pending["answer"].done():
        return False
    pending["answer"].set_result(bool(allow))
    return True


async def remove(device_id):
    state = _load()
    found = state["devices"].pop(device_id, None) is not None
    if found:
        _save(state)
    await _close_if_unused()
    return found


def status():
    pending = _pairing and _pairing["pending"]
    return {
        "pairing": _pairing_active(),
        "expires_in": max(0, int(_pairing["expires"] - time.time())) if _pairing_active() else 0,
        "pending": {k: v for k, v in pending.items() if k != "answer"} if pending else None,
        "paired_at": _paired_at,
        "keep_running": bool(_load().get("keep_running")),
        "devices": [{"id": i, **d} for i, d in _load()["devices"].items()],
    }
