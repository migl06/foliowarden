"""The user's own AI provider for the questions and the AI dashboard: one address in the OpenAI format (OpenRouter, OpenAI, Gemini,
Ollama ...), a key and a model per task. Without it both use Claude Code. The simulation's agent never comes here.

The key lies in a file of its own (encrypted like the database, see sealed.py), not in the database (which is copied to backups and
exports). It is never returned, never logged, and only ever sent to the address it was entered for.
"""
import ipaddress
import json
import logging
import re
import threading
import time
from urllib.parse import urlsplit

import jsonschema
import requests

import ai_models
import database
import paths
import sealed
from i18n import t

log = logging.getLogger(__name__)

DEFAULT_URL = "https://openrouter.ai/api/v1"
TASKS = ("dashboard", "chat")
MODEL = ai_models.MODEL_ID
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")   # for reasoning_effort; only the provider knows which a model takes
KEY = re.compile(r"[!-~]{1,500}")      # printable ASCII: nothing that could start another header line
MAX_ROUNDS = 12        # answers with tool calls per question
MAX_TOKENS = 16000     # OpenRouter sets aside credit for the longest answer possible unless told otherwise
_lock = threading.Lock()


class AskError(Exception):
    """Shown to the user as it is."""


# ---------------------------------------------------------------- settings

def _path():
    return paths.ai_provider_path(database.DB_PATH)


def _load():
    try:
        data = json.loads(sealed.read(_path(), sealed.PROVIDER))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    efforts = data.get("efforts") if isinstance(data.get("efforts"), dict) else {}
    return {"active": data.get("active") is True, "url": str(data.get("url") or DEFAULT_URL), "key": str(data.get("key") or ""),
            "models": {task: str(models.get(task) or "") for task in TASKS},
            "efforts": {task: efforts[task] if efforts.get(task) in EFFORTS else "" for task in TASKS}}


def _store(cfg):
    sealed.write(_path(), json.dumps(cfg), sealed.PROVIDER)


def _is_local(url):
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _address(value):
    """The base address in its plain form. Unencrypted only to this computer: the key and depot values go there."""
    url = str(value or "").strip().rstrip("/").removesuffix("/chat/completions")
    try:
        parts = urlsplit(url)
        ok = parts.scheme in ("http", "https") and parts.hostname and not (parts.username or parts.password or parts.query or parts.fragment)
        _ = parts.port
    except ValueError:
        ok = False
    if not ok or len(url) > 300 or not re.fullmatch(r"[!-~]+", url):
        raise ValueError(t("provider.bad_url"))
    if parts.scheme == "http" and not _is_local(url):
        raise ValueError(t("provider.needs_https"))
    return url


def _origin(url):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port or {"http": 80, "https": 443}[parts.scheme]


def view():
    """For the settings page. Whether there is a key, never the key."""
    cfg = _load()
    return {"active": cfg["active"], "url": cfg["url"], "has_key": bool(cfg["key"]), "models": cfg["models"],
            "efforts": cfg["efforts"], "effort_choices": EFFORTS}


def save(url, models, key=None, efforts=None):
    """Stores the provider and switches to it; ValueError with a text for the user if something is missing. A stored key stays
    if none is given, but only for the same server: it must not go to an address it was not entered for.
    Without an effort for a task none is sent and the provider decides."""
    url = _address(url)
    models = {task: str(models.get(task) or "").strip() for task in TASKS}
    if not all(MODEL.fullmatch(m) for m in models.values()):
        raise ValueError(t("provider.bad_model"))
    efforts = {task: str((efforts or {}).get(task) or "") for task in TASKS}
    if not all(e in ("", *EFFORTS) for e in efforts.values()):
        raise ValueError(t("common.save_failed"))
    key = str(key or "").strip()
    if key and not KEY.fullmatch(key):
        raise ValueError(t("provider.bad_key"))
    with _lock:
        old = _load()
        if not key and _origin(old["url"]) == _origin(url):
            key = old["key"]
        if not key and not _is_local(url):
            raise ValueError(t("provider.no_key"))
        _store({"active": True, "url": url, "key": key, "models": models, "efforts": efforts})


def use_claude():
    """Back to Claude Code; the provider stays stored for the next time."""
    with _lock:
        cfg = _load()
        if cfg["active"]:
            _store({**cfg, "active": False})


def forget_key():
    """Deletes the key. A provider that needs one is switched off with it."""
    with _lock:
        cfg = _load()
        if cfg["key"]:
            _store({**cfg, "key": "", "active": cfg["active"] and _is_local(cfg["url"])})


def active():
    return _load()["active"]


# ---------------------------------------------------------------- one request

class Cancel:
    """Lets another thread give up waiting. kill() is named like a process's, so ki_dashboard.cancel treats both alike."""

    def __init__(self):
        self.done = threading.Event()
        self.killed = False

    def kill(self):
        self.killed = True
        self.done.set()


class _Bearer(requests.auth.AuthBase):
    """As auth object, because a matching entry in ~/.netrc would replace a plain header."""

    def __init__(self, key):
        self.key = key

    def __call__(self, req):
        if self.key:
            req.headers["Authorization"] = f"Bearer {self.key}"
        return req


def _detail(res, key):
    """The provider's own words, short, without the key in case it repeats it."""
    try:
        error = res.json().get("error")
        text = error.get("message") if isinstance(error, dict) else error
    except (ValueError, AttributeError):
        text = ""
    text = " ".join(str(text or "").split())
    if key:
        text = text.replace(key, "…")
    return re.sub(r"\b(?:sk|key|AIza)[\w*.-]{6,}", "…", text)[:200]


def _effort_refused(res, body, detail):
    """A message for the user if the effort is, or may be, what the provider does not take, else None."""
    level = body.get("reasoning_effort")
    if not level or res.status_code not in (200, 400, 404, 422):
        return None
    words = res.text.replace(body["model"], "")       # some models have "thinking" in their name
    if re.search(r"effort|reasoning|thinking", words, re.IGNORECASE):
        return AskError(t("provider.effort_refused", effort=level, detail=detail or res.status_code))
    if res.status_code in (400, 422):
        return AskError(t("provider.effort_maybe", effort=level, detail=detail or res.status_code))
    return None


def _refusal(res, key, body):
    status, detail = res.status_code, _detail(res, key)
    log.warning("KI-Anbieter antwortet mit %s: %s", status, detail)
    if status in (401, 403):
        return AskError(t("provider.key_refused"))
    if status == 402:
        return AskError(t("provider.no_credit"))
    if status == 429:
        return AskError(t("provider.limit"))
    about_effort = _effort_refused(res, body, detail)
    if about_effort:
        return about_effort
    if status == 404:
        return AskError(t("provider.not_found", detail=detail or "404"))
    return AskError(t("provider.refused", detail=f"{status} {detail}".strip()))


def _send(cfg, body, deadline, cancel):
    """One answer of the model. The request runs in its own thread: only so can it be given up at once, and a provider that keeps
    the line open with blanks still meets the deadline."""
    box = {}

    def run():
        try:
            # no redirects: neither key nor values go to an address the user did not enter
            box["res"] = requests.post(cfg["url"] + "/chat/completions", json=body, auth=_Bearer(cfg["key"]),
                                       timeout=(10, max(180, deadline - time.monotonic())), allow_redirects=False)
        except Exception as e:
            box["error"] = e
        finally:
            cancel.done.set()

    cancel.done.clear()
    if cancel.killed:
        raise AskError(t("kid.cancelled"))
    threading.Thread(target=run, daemon=True).start()
    finished = cancel.done.wait(max(deadline - time.monotonic(), 0))
    if cancel.killed:
        raise AskError(t("kid.cancelled"))
    if not finished or isinstance(box.get("error"), requests.Timeout):
        raise AskError(t("ai.answer_timeout"))
    if "error" in box:
        log.warning("KI-Anbieter nicht erreichbar: %s", type(box["error"]).__name__)
        raise AskError(t("provider.offline"))
    res = box["res"]
    if res.status_code != 200:
        raise _refusal(res, cfg["key"], body)
    try:
        data = res.json()
        if data.get("error"):       # OpenRouter reports some failures inside a 200
            detail = _detail(res, cfg["key"])
            raise _effort_refused(res, body, detail) or AskError(t("provider.refused", detail=detail))
        message = data["choices"][0]["message"]
        assert isinstance(message, dict)
        return message
    except (ValueError, AttributeError, KeyError, IndexError, TypeError, AssertionError):
        raise AskError(t("provider.not_openai"))


# ---------------------------------------------------------------- a whole task

def _parse(content, schema):
    """The JSON object in the model's text, or None if it is not one of the wanted form."""
    if isinstance(content, list):      # some providers send parts
        content = "".join(p.get("text") or "" for p in content if isinstance(p, dict))
    text = str(content or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        out = json.loads(text[start:end + 1])
        jsonschema.validate(out, schema)
    except (ValueError, RecursionError, jsonschema.ValidationError):
        return None
    return out


def _run_tool(item, call):
    fn = item.get("function") or {}
    try:
        args = json.loads(fn.get("arguments") or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except (TypeError, ValueError):
        return {"fehler": "Die Argumente sind kein JSON-Objekt."}  # i18n-ok: read by the model
    try:
        return call(str(fn.get("name")), args)
    except AskError as e:
        return {"fehler": str(e)}


def complete(task, system, prompt, schema, timeout, tools=None, call=None, cancel=None):
    """Asks the task's model and returns its answer as an object that fits the schema. `tools` are {name, description, parameters},
    call(name, args) runs one."""
    cfg = _load()
    cancel = cancel or Cancel()
    effort = cfg["efforts"][task]
    deadline = time.monotonic() + timeout * ai_models.patience(effort)
    form = {"type": "json_schema", "json_schema": {"name": "antwort", "strict": True, "schema": schema}}
    system += f"\n\nAntworte am Ende nur mit einem JSON-Objekt nach diesem Schema, ohne Text davor oder danach:\n{json.dumps(schema, ensure_ascii=False)}"  # i18n-ok
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    body = {"model": cfg["models"][task], "messages": messages}
    if effort:
        body["reasoning_effort"] = effort
    if urlsplit(cfg["url"]).hostname == "openrouter.ai":
        body["max_tokens"] = MAX_TOKENS
    if tools:      # several providers refuse tools and a fixed format in one request, so the format comes with the second try
        body["tools"] = [{"type": "function", "function": f} for f in tools]
    else:
        body["response_format"] = form
    corrected = False
    for _ in range(MAX_ROUNDS):
        message = _send(cfg, body, deadline, cancel)
        wanted = [c for c in message.get("tool_calls") or [] if isinstance(c, dict)] if tools else []
        if wanted:
            # with the provider's extra fields, which some want back; empty ones are refused by others
            messages.append({**{k: v for k, v in message.items() if v is not None}, "role": "assistant"})
            messages += [{"role": "tool", "tool_call_id": c.get("id"), "content": json.dumps(_run_tool(c, call), ensure_ascii=False, default=str)}
                         for c in wanted]
            continue
        answer = _parse(message.get("content"), schema)
        if answer is not None:
            return answer
        if corrected:
            break
        corrected = True
        messages += [{"role": "assistant", "content": message.get("content") or "-"},
                     {"role": "user", "content": "Das war kein JSON-Objekt nach dem Schema. Gib deine Antwort noch einmal, nur als dieses JSON-Objekt."}]  # i18n-ok
        body["response_format"] = form
    raise AskError(t("provider.bad_answer"))
