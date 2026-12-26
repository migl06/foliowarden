"""What the server does while the database cannot be opened, and the recovery code.

The server starts without its key too, but answers every page with one that says what to do and every other request with 503.
It opens the keyring window only when the user asks for it on that page. As soon as the key is there, the app starts."""
import asyncio
import html
import json
import logging
import secrets

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, SecretStr

import appinfo
import database
import datakey
import encrypt_data
import i18n
from i18n import t

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/encryption")
NO_STORE = {"Cache-Control": "no-store"}
_state = {"problem": None, "start": None}
_busy = asyncio.Lock()


class Code(BaseModel):
    code: SecretStr      # never shown in a log or an error


class Renew(BaseModel):
    renew: bool = False


class Copies(BaseModel):
    files: list[str]


async def begin(start):
    """At server start: runs start() now, or once the key is there."""
    _state["start"] = start
    await _open(database.problem)
    if _state["problem"]:
        log.error("%s", _state["problem"])


async def _open(look):
    async with _busy:
        if not _state["start"]:
            return
        found = await asyncio.to_thread(look)
        if not found:
            await _state["start"]()      # still closed to requests meanwhile
            _state["start"] = None
        _state["problem"] = found


def closed():
    return bool(_state["problem"])


def _lang(request):
    first = request.headers.get("accept-language", "").split(",")[0]
    return i18n.offered(first) if first else i18n.system()


async def gate(request, call_next):
    """Middleware: nothing but this module answers while the data is closed."""
    if not _state["problem"] or request.url.path.startswith(router.prefix):
        return await call_next(request)
    lang = _lang(request)
    if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
        return HTMLResponse(_page(_state["problem"], lang), status_code=503, headers=NO_STORE)
    return JSONResponse({"detail": _state["problem"].text(lang)}, status_code=503, headers=NO_STORE)


@router.get("")
async def state(request: Request):
    if _state["problem"]:
        if not _busy.locked():       # the user may have opened the keyring elsewhere
            await _open(database.problem)
        found = _state["problem"]
        if found:
            return JSONResponse({"locked": found.kind, "detail": found.text(_lang(request))}, headers=NO_STORE)
    try:
        return JSONResponse({"locked": None, **await asyncio.to_thread(datakey.recovery_state, database.DB_PATH)}, headers=NO_STORE)
    except datakey.Unavailable as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.post("/unlock")
async def unlock(request: Request):
    """Opens the window of the keyring."""
    if _state["problem"]:
        await _open(lambda: database.problem(prompt=True))
    return await state(request)


@router.post("/recover")
async def recover(body: Code, request: Request):
    if _state["problem"]:
        try:
            await asyncio.to_thread(datakey.recover, database.DB_PATH, body.code.get_secret_value())
        except datakey.Unavailable as e:
            raise HTTPException(status_code=503, detail=e.text(_lang(request)))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        await _open(database.problem)
    return await state(request)


@router.post("/recovery-code")
def recovery_code(body: Renew = Renew()):
    """The only answer that ever holds the code. Until the user confirms it, a new one replaces it. A confirmed code is only
    replaced on request (renew), and stays valid until the new one is confirmed."""
    now = datakey.recovery_state(database.DB_PATH)
    if not now["encrypted"] or now["recovery"] and not body.renew:
        raise HTTPException(status_code=409, detail=t("key.code_exists"))
    return JSONResponse({"code": datakey.new_recovery_code(database.DB_PATH)}, headers=NO_STORE)


@router.post("/recovery-code/confirm")
def confirm(body: Code):
    try:
        datakey.confirm_recovery_code(database.DB_PATH, body.code.get_secret_value())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True}


@router.get("/state")
def details():
    """For the card in the settings. The change itself is a command: the server must not run meanwhile."""
    return JSONResponse(encrypt_data.state(database.DB_PATH), headers=NO_STORE)


@router.post("/delete-plain")
def delete_plain(body: Copies):
    try:
        return {"deleted": encrypt_data.delete_plain(body.files, database.DB_PATH)}
    except (encrypt_data.Stop, datakey.Unavailable) as e:
        raise HTTPException(status_code=409, detail=str(e))


def _page(problem, lang):
    """A page of its own: the interface asks the server for data at every turn and has nothing to show yet."""
    say = lambda key: html.escape(t(key, lang))      # noqa: E731
    nonce = secrets.token_urlsafe(16)
    recover = problem.kind == "missing"
    form = (f'<form id="f"><label for="c">{say("key.code_label")}</label><input id="c" autocomplete="off" spellcheck="false" '
            f'autocapitalize="characters" required><button>{say("key.code_use")}</button></form>') if recover else ""
    button = f'<button id="u">{say("key.unlock")}</button>' if problem.kind == "locked" else ""
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'self'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'">
<title>{html.escape(appinfo.NAME)}</title><style nonce="{nonce}">
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#020617;color:#e2e8f0;font:16px/1.6 system-ui,sans-serif}}
main{{max-width:32rem;margin:1rem;padding:1.5rem;border:1px solid #334155;border-radius:1rem;background:#0f172a}}
h1{{margin:0 0 .5rem;font-size:1.2rem}}p{{overflow-wrap:anywhere}}label{{display:block;margin-bottom:.3rem}}
input{{box-sizing:border-box;width:100%;padding:.6rem;border:1px solid #475569;border-radius:.6rem;background:#1e293b;color:inherit;font:1rem monospace}}
button{{margin-top:.8rem;padding:.55rem 1rem;border:0;border-radius:.7rem;background:#0ea5e9;color:#020617;font:inherit;cursor:pointer}}
#e{{color:#fda4af}}</style></head><body><main><h1>{say("key.title")}</h1><p>{html.escape(problem.text(lang))}</p>{form}{button}
<p id="e" role="alert"></p></main><script nonce="{nonce}">
const kind = {json.dumps(problem.kind)}, failed = {json.dumps(t("common.failed", lang)).replace("<", chr(92) + "u003c")}
const say = (text) => {{ document.getElementById('e').textContent = text }}
const seen = (d) => {{ if (d.locked !== kind) location.reload() }}
async function send(path, body) {{
  say('')
  try {{
    const r = await fetch('/api/encryption/' + path, {{ method: 'POST', headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify(body || {{}}) }})
    const d = await r.json()
    if (r.ok) seen(d); else say(typeof d.detail === 'string' ? d.detail : failed)
  }} catch {{ say(failed) }}
}}
document.getElementById('u')?.addEventListener('click', () => send('unlock'))
document.getElementById('f')?.addEventListener('submit', (e) => {{ e.preventDefault(); send('recover', {{ code: document.getElementById('c').value }}) }})
setInterval(() => fetch('/api/encryption').then((r) => r.json()).then(seen).catch(() => {{}}), 3000)
</script></body></html>"""
