"""
Daily AI round for the Sim-Depot: runs a headless Claude Code session that manages the paper-trading
simulation through the DepotLive MCP tools (sim_status, sim_candidates, sim_buy, ...).

Started by the systemd user timer foliowarden-sim.timer (Mon-Fri, while US and European exchanges
are open). Manually:  .venv/bin/python backend/sim_agent.py [--force] [--manual] [--trigger "<Anlass>"]

The session may only use the DepotLive tools listed in TOOLS plus web search; it cannot run commands or
edit files. Each run is logged to sim_agent/<date>.log in the data folder (sealed.py), the last result is shown in the app.
"""
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BACKEND = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BACKEND)

import ai_models
import appinfo
import database  # noqa: E402
import datakey  # noqa: E402
import paths  # noqa: E402
import rulebook  # noqa: E402
import safety  # noqa: E402
import sealed  # noqa: E402
import simulation  # noqa: E402
import system  # noqa: E402
from system import OTHER_SHELLS, runnable  # noqa: E402 - _main calls its system prompt `system`

ROOT = os.path.dirname(BACKEND)
LOG_DIR = paths.agent_log_dir()
# "ki" = the simulation's agent (everything below behaves exactly as before). "live" = the real-money depot: its OWN run with the
# same rules, same tools and the same instructions, its own decisions, own state keys and own logs.
BOOK = "ki"
TIMEOUT_S = 25 * 60
# Pinned on purpose: the simulation compares rounds over weeks, so the model must not change silently when a
# newer one comes out. Change it here deliberately (the app shows which model is trading).
MODEL = ai_models.SIM
MCP = "mcp__depotlive__"
TOOLS = [MCP + t for t in ("sim_status", "sim_candidates", "sim_buy", "sim_sell", "sim_raise_stop", "sim_journal",
                           "analyze_stock", "compare_stocks", "get_quotes", "trading_behaviour", "search_stock")] + ["WebSearch", "WebFetch"]


# The round must only know what this file and the profile give it. Started inside the user's project, Claude Code would also load
# the user's private CLAUDE.md files and the notes of other sessions about this project. Both are switched off and not readable;
# the user's own settings (deny rules) stay in force.
ISOLATION_ENV = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"}


def claude_project_name(path):
    """The folder under ~/.claude/projects in which Claude Code keeps the notes about the project at `path`."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


ISOLATION_SETTINGS = {"permissions": {"deny": [f"Read(~/.claude/projects/{claude_project_name(ROOT)}/memory/**)",
                                               "Read(~/.claude/CLAUDE.md)", "Read(~/CLAUDE.md)"]}}
LOCK_WAIT_S = 4 * 60      # with TIMEOUT_S still below the 30 minutes systemd allows


def log_dir(book=None):
    book = book or BOOK
    return LOG_DIR if book == "ki" else f"{LOG_DIR}_{book}"


def _key(name, book=None):
    book = book or BOOK
    return name if book == "ki" else f"{name}_{book}"


@contextlib.contextmanager
def round_lock(book, wait_s=0):
    """Only one round per book at a time. Yields False if another one still runs after wait_s. The system releases the lock
    when the process ends, however it ends."""
    paths.ensure_dir(log_dir(book))
    with open(os.path.join(log_dir(book), "round.lock"), "a") as f:      # "w" would touch a file another round has locked
        end = time.monotonic() + wait_s
        while True:
            try:
                system.lock(f, wait=False)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    yield False
                    return
                time.sleep(1)
        yield True


def round_running(book):
    """True while a round of this book is really running (its process holds the lock)."""
    try:
        with open(os.path.join(log_dir(book), "round.lock")) as f:
            system.lock(f, shared=True, wait=False)
            return False
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True


def system_prompt(book="ki"):
    """What the agent gets as its instructions: for the simulation exactly prompt.md of the user's profile, nothing added. A live
    run gets the same text behind a preamble that says what is true: this is real money."""
    p = rulebook.require()
    return p.prompt if book == "ki" else p.texts["live_preamble"] + p.prompt


def task(trigger=None):
    """The message that starts a round; an extra round is also told what caused it."""
    texts = rulebook.require().texts
    return texts["task"] + (texts["task_trigger"].replace("{trigger}", trigger) if trigger else "")


def next_round(now=None):
    """Next regular round (Mon-Fri at the profile's time) at which an exchange is open, e.g. none on Christmas Eve."""
    now, round_at = now or datetime.now(simulation.BERLIN), rulebook.round_time()
    if not round_at:
        return None
    for i in range(15):
        at = (now + timedelta(days=i)).replace(hour=round_at[0], minute=round_at[1], second=0, microsecond=0)
        if at > now and simulation.any_market_open(at):
            return at.isoformat(timespec="minutes")
    return None


def _parse(stdout):
    """JSON result of `claude -p --output-format json`: the answer text plus which models actually ran."""
    try:
        d = json.loads(stdout)
    except (ValueError, TypeError):
        return stdout, {}
    usage = d.get("modelUsage") or {}
    wrote_most = sorted(usage, key=lambda k: (usage[k] or {}).get("outputTokens", 0), reverse=True)
    main = ai_models.lead(wrote_most, MODEL, next(iter(wrote_most), None))
    return d.get("result") or "", {"model": main, "models": sorted(usage), "turns": d.get("num_turns"),
                                   "duration_s": round((d.get("duration_ms") or 0) / 1000)}


_LIMIT_RE = re.compile(r"usage limit|limit reached|hit your (?:\w+ )?limit|rate.?limit|5-hour limit|weekly limit|limit will reset", re.I)


def limit_reset(*texts):
    """If the output says the Claude usage limit is used up: (True, datetime when it is available again or None)."""
    text = "\n".join(t for t in texts if t)
    if not _LIMIT_RE.search(text):
        return False, None
    m = re.search(r"limit reached\s*\|\s*(\d{10})", text)  # older format: "... limit reached|<unix time>"
    if m:
        return True, datetime.fromtimestamp(int(m.group(1)), simulation.BERLIN)
    m = re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([\w/+\-]+)\))?", text, re.I)
    if m:
        h, mi, ap, tz = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
        if ap == "pm" and h < 12:
            h += 12
        elif ap == "am" and h == 12:
            h = 0
        try:
            zone = ZoneInfo(tz) if tz else simulation.BERLIN
        except Exception:
            zone = simulation.BERLIN
        now = datetime.now(zone)
        at = now.replace(hour=h % 24, minute=mi, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
        return True, at.astimezone(simulation.BERLIN)
    return True, None


def _clear_retry():
    database.set_setting(_key("sim_agent_retry"), "")


def _handle_limit(reset, trigger, today, now):
    """Limit hit: retry after the reset if that is still today's trading phase (the watcher picks it up), else give up."""
    # unknown reset time: try again in 30 minutes, the watcher keeps checking until the markets close
    at = reset or now + timedelta(minutes=30)
    check = at + timedelta(minutes=1)
    if at.date().isoformat() == today and simulation.any_market_open(check):
        database.set_setting(_key("sim_agent_retry"), json.dumps({"not_before": at.isoformat(timespec="seconds"), "trigger": trigger, "date": today}))
        return {"limit_until": at.isoformat(timespec="seconds"), "limit_note": f"Limit erreicht, neuer Versuch ab {at:%H:%M} Uhr"}
    _clear_retry()
    return {"limit_note": "Limit erreicht, nach dem Zurücksetzen ist die Handelsphase vorbei – kein neuer Versuch heute"}


def _alert_failure(text):
    """Tells the user that a round is lost, if they asked for it."""
    _tell("ki_failed", f"{appinfo.NAME}: KI-Runde fehlgeschlagen", text, 4)


def _tell(kind, title, text, priority=3):
    try:
        import notifications
        notifications.event(kind, title, text, priority)
    except Exception as e:   # telling must never break the round's own bookkeeping
        print(f"Meldung nicht möglich: {e}")


def _handle_failure(err, trigger, today, now, retry, manual):
    """A round failed for another reason than the usage limit: one more try in 15 minutes (the watcher starts it),
    after that, or if the trading day is over, the user is told. A round started by hand is not repeated."""
    at = now + timedelta(minutes=15)
    if not retry and not manual and at.date().isoformat() == today and simulation.any_market_open(at + timedelta(minutes=1)):
        database.set_setting(_key("sim_agent_retry"), json.dumps({"not_before": at.isoformat(timespec="seconds"), "trigger": trigger, "date": today}))
        return {"limit_note": f"Fehlgeschlagen, neuer Versuch ab {at:%H:%M} Uhr"}
    _clear_retry()
    if not manual:
        book = "Echtgeld-Depot" if BOOK == "live" else "Sim-Depot"
        _alert_failure(f"{book}, {now:%d.%m. %H:%M}: {(err or 'unbekannter Fehler').strip()[-200:]}")
    return {}


def _record(info):
    database.set_setting(_key("sim_agent_last"), json.dumps(info, ensure_ascii=False))


_LOG_HEAD = re.compile(r"^# Sim-Runde (\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})\s+\(exit (-?\d+)\)"
                       r"(?:\s+Modell: (\S+))?(?:\s+Prompt v(\d+))?\s*(\{.*\})?\s*$")


def read_logs(book="ki"):
    """All past rounds from the log files (oldest first): start (minute precision), exit code, model, the report the
    AI agent wrote at the end and, for newer logs, the reason of the round. The history view in the app shows these."""
    out = []
    folder = log_dir(book)
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".log"):
            continue
        try:
            head, _, rest = sealed.read_text(os.path.join(folder, name), sealed.log_purpose(book)).partition("\n")
        except (OSError, ValueError, datakey.Unavailable):      # one unreadable log must not hide the others
            continue
        m = _LOG_HEAD.match(head.strip())
        if not m:
            continue
        d, mo, y, h, mi, code, model, version, raw = m.groups()
        try:
            meta = json.loads(raw) if raw else {}
        except ValueError:
            meta = {}
        body, _, err = rest.partition("--- stderr ---")
        out.append({"started": datetime(int(y), int(mo), int(d), int(h), int(mi), tzinfo=simulation.BERLIN).isoformat(timespec="minutes"),
                    "exit_code": int(code), "model": ai_models.lead(meta.get("models") or [], MODEL, model), "prompt_version": int(version) if version else None,
                    "turns": meta.get("turns"), "duration_s": meta.get("duration_s"), "trigger": meta.get("trigger"),
                    "report": body.strip() or None, "error": None if int(code) == 0 else (err.strip() or body.strip() or None)})
    return out


def main(force=False, trigger=None, manual=False, retry=False, book="ki"):
    global BOOK
    BOOK = book
    if book != "ki":
        simulation._BOOK.set(book)   # every simulation.* call below (and in this process) works on that book
    regular = not trigger and not manual
    with round_lock(book, LOCK_WAIT_S if regular else 3) as free:
        if free:
            return _main(force, trigger, manual, retry)
    print("Es läuft schon eine Runde.")
    if regular:   # the daily round must not get lost: the watcher starts it once the other one is done
        now = datetime.now(simulation.BERLIN)
        database.set_setting(_key("sim_agent_retry"), json.dumps({"not_before": now.isoformat(timespec="seconds"), "trigger": None,
                                                                  "date": now.date().isoformat()}))
    return 0


def _from_app(path):
    """The path as seen from the folder of the app; on another drive (Windows) there is no such way."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def _main(force=False, trigger=None, manual=False, retry=False):
    database.init_db()
    simulation.init_sim_tables()
    if not safety.sim_gate("vor-runde"):
        return 1
    now = datetime.now(simulation.BERLIN)
    today = now.date().isoformat()
    pending = database.get_setting(_key("sim_agent_retry"), "")
    st = simulation.status()  # executes due stop-losses first
    if not st.get("run") or not st["run"]["active"]:
        print("Keine laufende Simulation – nichts zu tun.")
        return 0
    if rulebook.problem():
        print(f"Runde angehalten. {rulebook.problem()}")
        return 1
    if not force:
        if now.weekday() >= 5:
            print("Wochenende – keine Runde.")
            return 0
        if not simulation.any_market_open():
            print("Börsen geschlossen – keine Runde.")
            return 0
        if not trigger and not manual and database.get_setting(_key("sim_agent_regular_date"), "") == today:
            print("Heute schon gelaufen.")
            return 0

    if BOOK == "ki" and not trigger and not retry:  # same moment for the control group without AI (its own zone rounds come from sim_watch)
        try:
            import sim_bot
            print("Regel-Depot:", "; ".join(sim_bot.run_round("Runde zur selben Zeit wie der KI-Agent")) or "keine Änderung")
        except Exception as e:  # the AI round must not depend on it
            print(f"Regel-Depot-Runde fehlgeschlagen: {e}")

    paths.ensure_dir(log_dir())
    mcp_cfg = os.path.join(log_dir(), "mcp.json")
    with open(mcp_cfg, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {"depotlive": {"command": sys.executable, "args": [os.path.join(BACKEND, "mcp_server.py")],
                                                **({} if BOOK == "ki" else {"env": {"DEPOTLIVE_SIM_BOOK": BOOK}})}}}, f)
    system, message, version = system_prompt(BOOK), task(trigger), rulebook.text("prompt_version")
    cmd = ["claude", "-p", "--model", MODEL, "--output-format", "json", "--no-session-persistence",
           "--mcp-config", mcp_cfg, "--strict-mcp-config", "--settings", json.dumps(ISOLATION_SETTINGS),
           "--allowedTools", ",".join(TOOLS),
           "--disallowedTools", "Bash,Edit,Write,NotebookEdit" + OTHER_SHELLS,
           "--append-system-prompt", system]
    log_path = os.path.join(log_dir(), f"{today}_{now:%H%M}.log")
    if manual and not trigger:
        trigger_label = "manuell gestartet"
    else:
        trigger_label = trigger
    _record({"date": today, "started": now.isoformat(timespec="seconds"), "running": True, "ok": False, "trigger": trigger_label,
             "model": MODEL, "model_name": ai_models.model_label(MODEL), "prompt_version": version,
             "log": _from_app(log_path)})
    raw = ""
    try:
        res = subprocess.run(runnable(cmd), input=message, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=log_dir(),
                             env={**os.environ, **ISOLATION_ENV})
        out, err, code = res.stdout, res.stderr, res.returncode
        raw = res.stdout
        out, meta = _parse(out)
    except subprocess.TimeoutExpired as e:
        out, err, code, meta = (e.stdout or "") if isinstance(e.stdout, str) else "", "Zeitlimit überschritten", -1, {}
    except FileNotFoundError:
        out, err, code, meta = "", "Claude Code (Befehl 'claude') nicht gefunden", -2, {}
    model = meta.get("model") or MODEL
    limit = {}
    if code != 0 or not out:
        hit, reset = limit_reset(raw, out, err)
        if hit:
            limit = _handle_limit(reset, trigger, today, now)
            err = f"{limit['limit_note']}\n{err}"
        if not hit and code != 0:
            limit = _handle_failure(err or out, trigger, today, datetime.now(simulation.BERLIN), retry, manual)
    elif code == 0 and database.get_setting(_key("sim_agent_retry"), "") == pending:
        _clear_retry()   # not one that was added meanwhile (the daily round waiting for this one)
    sealed.write(log_path, f"# Sim-Runde {now:%d.%m.%Y %H:%M}  (exit {code})  Modell: {model}  Prompt v{version}  {json.dumps({**meta, 'trigger': trigger_label})}\n\n{out}\n\n--- stderr ---\n{err}\n",
                 sealed.log_purpose(BOOK))
    end = datetime.now(simulation.BERLIN)
    _record({"date": today, "started": now.isoformat(timespec="seconds"), "finished": end.isoformat(timespec="seconds"),
             "running": False, "ok": code == 0, "exit_code": code, "trigger": trigger_label, "summary": (out or "").strip()[:8000] or (err or "").strip()[-1500:],
             "model": model, "model_name": ai_models.model_label(model), "prompt_version": version, "turns": meta.get("turns"), "duration_s": meta.get("duration_s"),
             "log": os.path.relpath(log_path, ROOT), **limit})
    if code == 0 and not trigger and not manual:
        database.set_setting(_key("sim_agent_regular_date"), today)
    if code == 0:
        _tell("ki_done", f"{appinfo.NAME}: KI-Runde fertig", f"{BOOK}, {now:%d.%m. %H:%M}: Die Runde ist abgeschlossen.")
    print(f"Sim-Runde beendet (exit {code}), Log: {log_path}")
    return 0 if code == 0 else 1


if __name__ == "__main__":
    database.require()
    trig = sys.argv[sys.argv.index("--trigger") + 1] if "--trigger" in sys.argv else None
    bk = sys.argv[sys.argv.index("--book") + 1] if "--book" in sys.argv else "ki"
    sys.exit(main(force="--force" in sys.argv, trigger=trig, manual="--manual" in sys.argv, retry="--retry" in sys.argv, book=bk))
