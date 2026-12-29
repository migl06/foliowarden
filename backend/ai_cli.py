"""Command line programs other than Claude Code for the questions and the AI dashboard: Codex CLI, Gemini CLI or a command of the
user's own. The simulation's agent never comes here.

One interface for all: the whole request goes in on stdin, the answer is the JSON object on stdout, and the depot data of a question
come through the MCP server kichat_mcp.py. No shell is involved, and the working directory is new and holds at most the settings of this call.

The own command is only ever read from a private file on this PC. There is no way to set it through the web API: whoever reaches
that could otherwise start any program.
"""
import json
import logging
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

import ai_models
import ai_provider
import database
import paths
from ai_provider import AskError
from i18n import t

log = logging.getLogger(__name__)

TASKS = ai_provider.TASKS
SETTING = "ai_program"
OWN = "own"
NAMES = {"codex": "Codex CLI", "gemini": "Gemini CLI", OWN: ""}
EFFORTS = {"codex": ("low", "medium", "high", "xhigh"), "gemini": (), OWN: ai_models.EFFORTS}
MODEL_MARK, EFFORT_MARK, MCP_MARK, SCHEMA_MARK = "{model}", "{effort}", "{mcp_config}", "{schema}"
SERVER = "depot"   # i18n-ok: a name, not a text
SERVER_VARS = ("KICHAT_URL", "KICHAT_TOKEN")

# Off by --disable: Codex refuses to start if it no longer knows the name, better than a shell nobody expects.
CODEX_OFF = ("shell_tool", "unified_exec", "view_image")
# Off by configuration: a name another version does not know is ignored.
CODEX_EXTRAS = ("apps", "plugins", "hooks", "memories", "browser_use", "computer_use", "image_generation", "multi_agent", "code_mode", "js_repl",
                "host_skills_read", "multi_env_copy_file")
# The sandbox mode "read-only" may read the whole disk. This profile may read only what programs need to start, and write nothing.
# Together with --sandbox it would not count.
CODEX_PROFILE = "foliowarden"
CODEX_READS = '{":minimal"="read"}'
GEMINI_TOOLS = ("run_shell_command", "glob", "grep_search", "search_file_content", "list_directory", "read_file", "read_many_files", "replace",
                "write_file", "ask_user", "write_todos", "save_memory", "list_mcp_resources", "read_mcp_resource", "activate_skill",
                "get_internal_docs", "enter_plan_mode", "exit_plan_mode", "google_web_search", "web_fetch", "codebase_investigator",
                "tracker_create_task", "tracker_update_task", "tracker_get_task", "tracker_list_tasks", "tracker_add_dependency", "tracker_visualize")
GEMINI_ALLOW = f'[[rule]]\nmcpName = "{SERVER}"\ntoolName = "*"\ndecision = "allow"\npriority = 999\n\n'
GEMINI_DENY = '[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 998\n'
WORK = "work"


# ---------------------------------------------------------------- settings

def _path():
    return paths.ai_command_path(database.DB_PATH)


def own_command():
    """The command in the user's file as a list. ValueError with a text for the user if there is none that may be used."""
    try:
        with open(_path(), encoding="utf-8") as f:
            info = os.fstat(f.fileno())
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
                raise ValueError(t("cli.file_open", file=_path()))
            text = f.read(20000)
    except FileNotFoundError:
        raise ValueError(t("cli.file_missing", file=_path()))
    except (OSError, UnicodeDecodeError):
        raise ValueError(t("cli.file_bad", file=_path()))
    try:
        command = json.loads(text)["command"]
        ok = isinstance(command, list) and command and all(isinstance(a, str) and "\0" not in a for a in command) and command[0].strip()
    except (ValueError, KeyError, TypeError, RecursionError):
        ok = False
    if not ok:
        raise ValueError(t("cli.file_bad", file=_path()))
    return command


def _load():
    try:
        data = json.loads(database.get_setting(SETTING) or "{}")
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}

    def table(kind, valid):
        stored = data.get(kind) if isinstance(data.get(kind), dict) else {}
        out = {}
        for program in NAMES:
            row = stored.get(program) if isinstance(stored.get(program), dict) else {}
            out[program] = {task: row[task] if valid(program, row.get(task)) else "" for task in TASKS}
        return out

    return {"active": data.get("active") if data.get("active") in NAMES else None,
            "models": table("models", lambda _, m: isinstance(m, str) and ai_models.own_id(m)),
            "efforts": table("efforts", lambda program, e: e in EFFORTS[program])}


def active():
    """The program in use, None if another way answers."""
    return _load()["active"]


def model(program, task):
    return _load()["models"][program][task]


def _find(name):
    local = os.path.expanduser(f"~/.local/bin/{name}")
    return shutil.which(name) or (local if os.access(local, os.X_OK) else None)


def _describe(program, cfg):
    problem, command = None, []
    if program == OWN:
        try:
            command = own_command()
            if not _find(command[0]):
                problem = t("cli.missing", program=command[0])
        except ValueError as e:
            problem = str(e)
    elif not _find(program):
        problem = t("cli.missing", program=NAMES[program])
    has = {mark: program != OWN or any(mark in a for a in command) for mark in (MODEL_MARK, EFFORT_MARK, MCP_MARK)}
    return {"id": program, "name": NAMES[program], "problem": problem, "takes_model": has[MODEL_MARK], "needs_values": program == OWN,
            "effort_choices": EFFORTS[program] if has[EFFORT_MARK] else (), "reads_depot": has[MCP_MARK],
            "models": cfg["models"][program], "efforts": cfg["efforts"][program]}


def view():
    """For the settings page. Of the own command only the place of its file, not its text."""
    cfg = _load()
    return {"active": cfg["active"], "file": _path(), "choices": [_describe(p, cfg) for p in NAMES]}


def use(program, models=None, efforts=None):
    """Switches to a program and stores model and effort per task; ValueError with a text for the user if that cannot work."""
    if program not in NAMES:
        raise ValueError(t("common.save_failed"))
    cfg = _load()
    info = _describe(program, cfg)
    if info["problem"]:
        raise ValueError(info["problem"])
    models = {task: str((models or {}).get(task) or "").strip() if info["takes_model"] else "" for task in TASKS}
    efforts = {task: str((efforts or {}).get(task) or "") if info["effort_choices"] else "" for task in TASKS}
    if not all(m == "" or ai_models.own_id(m) for m in models.values()):
        raise ValueError(t("models.bad_id"))
    if not all(e == "" or e in info["effort_choices"] for e in efforts.values()):
        raise ValueError(t("common.save_failed"))
    if program == OWN and (info["takes_model"] and not all(models.values()) or info["effort_choices"] and not all(efforts.values())):
        raise ValueError(t("cli.needs_values"))
    cfg["models"][program], cfg["efforts"][program], cfg["active"] = models, efforts, program
    database.set_setting(SETTING, json.dumps(cfg))


def stop():
    """Back to Claude Code or the own provider; model and effort stay stored."""
    cfg = _load()
    if cfg["active"]:
        database.set_setting(SETTING, json.dumps({**cfg, "active": None}))


# ---------------------------------------------------------------- what is started

def _write(folder, name, data):
    path = os.path.join(folder, name)
    paths.write_private(path, json.dumps(data, ensure_ascii=False))
    return path


def _codex(exe, model, effort, schema, server, folder):
    cmd = [exe, "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral", "--skip-git-repo-check",
           "--web-search", "disabled", "--no-subagents", "--color", "never", "--output-schema", _write(folder, "schema.json", schema)]
    for name in CODEX_OFF:
        cmd += ["--disable", name]
    cmd += ["-c", f"permissions.{CODEX_PROFILE}.filesystem={CODEX_READS}"]
    settings = {"default_permissions": CODEX_PROFILE, "approval_policy": "never", "project_doc_max_bytes": 0,
                "skills.include_instructions": False, **{f"features.{name}": False for name in CODEX_EXTRAS}}
    if server:
        at = f"mcp_servers.{SERVER}"
        settings |= {f"{at}.command": server["command"], f"{at}.args": server["args"], f"{at}.env_vars": list(server["env"]),
                     f"{at}.default_tools_approval_mode": "approve"}      # read-only tools, and nobody is there to ask
    for key, value in settings.items():
        cmd += ["-c", f"{key}={json.dumps(value, ensure_ascii=False)}"]      # these JSON values are TOML as well
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    # the token goes through the environment, a command line can be read by every user of the computer
    return [*cmd, "-"], dict(server["env"]) if server else {}


def _gemini(exe, model, effort, schema, server, folder):
    # Settings of the working folder win over those of the user. As "system" settings Gemini skips every file that is not root's.
    settings = {"tools": {"core": [], "exclude": list(GEMINI_TOOLS), "discoveryCommand": "", "callCommand": ""},
                "mcp": {"allowed": [SERVER if server else "none"], "serverCommand": ""},
                "context": {"fileName": "none-for-foliowarden.md"}, "hooksConfig": {"enabled": False}, "skills": {"enabled": False},
                "experimental": {"enableAgents": False}, "mcpServers": {SERVER: {**server, "trust": True}} if server else {}}
    place = os.path.join(folder, WORK, ".gemini")
    os.mkdir(place, 0o700)
    _write(place, "settings.json", settings)
    # The same lock a second time, it also holds if the settings are not read. "core" alone would lock out the app's server as well.
    policy = os.path.join(folder, "policy.toml")
    paths.write_private(policy, (GEMINI_ALLOW if server else "") + GEMINI_DENY)
    cmd = [exe, "--output-format", "text", "--approval-mode", "default", "--policy", policy, "--extensions", "none",
           "--allowed-mcp-server-names", SERVER if server else "none"]
    if model:
        cmd += ["--model", model]
    return cmd, {"GEMINI_CLI_TRUST_WORKSPACE": "true"}


def _own(command, model, effort, schema, server, folder):
    values = {MODEL_MARK: model, EFFORT_MARK: effort}
    if any(MCP_MARK in a for a in command):
        values[MCP_MARK] = _write(folder, "mcp.json", {"mcpServers": {SERVER: server} if server else {}})
    if any(SCHEMA_MARK in a for a in command):
        values[SCHEMA_MARK] = _write(folder, "schema.json", schema)
    out = []
    for arg in command[1:]:
        for mark, value in values.items():
            arg = arg.replace(mark, value)
        out.append(arg)
    return [_find(command[0]) or command[0], *out], {}


# ---------------------------------------------------------------- one request

class Run:
    """One program and everything it starts. kill() is named like a process's, see ki_dashboard.cancel."""

    def __init__(self):
        self.killed = False
        self._proc = None
        self._lock = threading.Lock()

    def start(self, cmd, **more):
        with self._lock:
            if self.killed:
                raise AskError(t("kid.cancelled"))
            self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                          encoding="utf-8", errors="replace", start_new_session=True, **more)
        return self._proc

    def end(self):
        """Also what the program left running: its MCP server, or a child that holds the output open."""
        with self._lock:
            if self._proc:
                try:
                    os.killpg(self._proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass

    def kill(self):
        self.killed = True
        self.end()


def complete(task, system, prompt, schema, timeout, server=None, run=None):
    """Asks the chosen program and returns its answer as an object that fits the schema. `server` is the MCP server of a question:
    {command, args, env}."""
    cfg = _load()
    program = cfg["active"]
    model, effort = cfg["models"][program][task], cfg["efforts"][program][task]
    run = run or Run()
    name = NAMES[program] or t("cli.own")
    if program == OWN:
        try:
            command = own_command()
        except ValueError as e:
            raise AskError(str(e))
        if any(MODEL_MARK in a for a in command) and not model or any(EFFORT_MARK in a for a in command) and not effort:
            raise AskError(t("cli.needs_values"))       # the file was changed after switching on
        if server and not any(MCP_MARK in a for a in command):
            raise AskError(t("cli.no_mcp"))
        build = lambda folder: _own(command, model, effort, schema, server, folder)
    else:
        exe = _find(program)
        if not exe:
            raise AskError(t("cli.missing", program=name))
        build = lambda folder: {"codex": _codex, "gemini": _gemini}[program](exe, model, effort, schema, server, folder)
    text = (f"{system}\n\nAntworte am Ende nur mit einem JSON-Objekt nach diesem Schema, ohne Text davor oder danach:\n"  # i18n-ok: read by the model
            f"{json.dumps(schema, ensure_ascii=False)}\n\n{prompt}")
    if program == "gemini":
        text = text.replace("@", "@ ")      # Gemini itself puts the file into the request for "@path"
    with tempfile.TemporaryDirectory(prefix="foliowarden-ai-", ignore_cleanup_errors=True) as folder:
        work = os.path.join(folder, WORK)
        os.mkdir(work, 0o700)
        cmd, extra = build(folder)
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_") and k not in ("PWD", "OLDPWD")}
        deadline = time.monotonic() + timeout * ai_models.patience(effort)
        try:
            proc = run.start(cmd, cwd=work, env={**env, **extra})
            out, err = proc.communicate(text, timeout=max(deadline - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            run.end()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:      # something left the group and holds the output open
                pass
            raise AskError(t("ai.answer_timeout"))
        except (OSError, ValueError):
            if run.killed:
                raise AskError(t("kid.cancelled"))
            raise AskError(t("cli.missing", program=name))
        finally:
            run.end()
    if run.killed:
        raise AskError(t("kid.cancelled"))
    if proc.returncode:
        lines = [line.strip() for line in err.splitlines() if line.strip()]
        detail = lines[-1][:200] if lines else str(proc.returncode)
        for secret in (server or {}).get("env", {}).values():
            detail = detail.replace(secret, "…")
        log.warning("KI-Programm %s endet mit %s: %s", program, proc.returncode, detail)
        raise AskError(t("cli.failed", program=name, detail=detail))
    answer = ai_provider.parse(out, schema)
    if answer is None:
        raise AskError(t("cli.bad_answer", program=name))
    return answer
