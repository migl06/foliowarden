"""May the AI dashboard read values? Off by default. The consent holds for one recipient only: as soon as another provider, program
or command would answer, it is gone, and coming back does not bring it back.

The questions panel reads values anyway (ki_chat.py); this is only about wishes for a dashboard (ki_dashboard.py)."""
import hashlib
import json
import threading
from urllib.parse import urlsplit

import ai_cli
import ai_provider
from database import get_setting, set_setting
from i18n import t

KEY = "dashboard_values"      # holds the id of the recipient that was allowed, else ""
_lock = threading.Lock()


def _maker(model):
    """'anthropic/claude-x' -> 'anthropic': behind one address such as OpenRouter the maker of the model gets the values as well."""
    return model.partition("/")[0] if "/" in model else ""


def recipient():
    """{id, name, problem} of who answers wishes now. The id changes with everything that sends values somewhere else."""
    program, problem = ai_cli.active(), None
    if program == ai_cli.OWN:
        name, parts = t("values.own_command"), [program, _maker(ai_cli.model(program, "dashboard"))]
        try:
            command = ai_cli.own_command()
            parts.append(json.dumps(command))
            if not any(ai_cli.MCP_MARK in a for a in command):
                problem = t("cli.no_mcp")
        except ValueError as e:
            problem = str(e)
    elif program:
        name, parts = {"codex": "OpenAI (Codex CLI)", "gemini": "Google (Gemini CLI)"}[program], [program]
    else:
        cfg = ai_provider.view()
        if cfg["active"]:
            maker = _maker(cfg["models"]["dashboard"])
            name, parts = urlsplit(cfg["url"]).netloc + (f" ({maker})" if maker else ""), ["api", cfg["url"], maker]
        else:
            name, parts = "Anthropic (Claude Code)", ["claude"]
    return {"id": hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32], "name": name, "problem": problem}


def allowed():
    """The id of the recipient that may read values now, else None. A consent for someone else is deleted here."""
    with _lock:
        stored = get_setting(KEY) or ""
        if not stored:
            return None
        now = recipient()
        if now["problem"] or now["id"] != stored:
            set_setting(KEY, "")
            return None
        return stored


def view():
    now = recipient()
    return {"on": allowed() == now["id"], "recipient": now["id"], "name": now["name"], "problem": now["problem"]}


def choose(on, recipient_id=""):
    """Switches on only for the recipient the user was shown; ValueError with a text for the user otherwise."""
    with _lock:
        if on:
            now = recipient()
            if now["problem"]:
                raise ValueError(now["problem"])
            if recipient_id != now["id"]:
                raise ValueError(t("values.changed"))
        set_setting(KEY, now["id"] if on else "")
