"""Records the complete call of the simulation's AI agent: how its process is started, what its MCP server shows it and which
fields sim_status / sim_candidates return. tests/test_sim_call.py compares this with the pinned reference.

The repo only holds checksums (tests/sim_call_hashes.json), because instructions, rules and stock list are private. The readable
version for comparing lies in the data folder (sim_aufruf_referenz.json), outside git.

Only after a change to the agent that is meant to happen:  .venv/bin/python -m tests.sim_call write
"""
import asyncio
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zlib
from datetime import datetime
from unittest import mock

import numpy as np
import pandas as pd

import database
import mcp_server
import paths
import sim_agent
import sim_bot
import simulation
from tests import REAL_DB, REAL_PROFILE, ROOT, USES_REAL_PROFILE, with_real_profile
from tests.test_broker import LiveTest

HASHES = os.path.join(ROOT, "tests", "sim_call_hashes.json")
READABLE = paths.sim_call_path(REAL_DB)
OUT = json.dumps({"result": "fertig", "num_turns": 1, "duration_ms": 1000, "modelUsage": {sim_agent.MODEL: {"outputTokens": 1}}})
DATA = "<ROOT>/data"      # like <ROOT> it stands for a place that differs per machine: the data folder
ROUNDS = {
    "ki regulär": {},
    "ki Zusatzrunde": {"trigger": "Zielzone erreicht: AAA +4,2 %"},
    "ki Handstart": {"manual": True},
    "live regulär": {"book": "live"},
    "live Zusatzrunde": {"book": "live", "trigger": "Zielzone erreicht: AAA +4,2 %"},
    "live Handstart": {"book": "live", "manual": True},
}
NOW = datetime(2026, 12, 2, 16, 10, tzinfo=simulation.BERLIN)      # a Wednesday, every exchange open
NIGHT = NOW.replace(hour=23)                                       # every exchange closed
WEEKEND = NOW.replace(day=5)


def _noted_root():
    """A checkout that moved keeps the old folder name in `reference_root` of the profile."""
    try:
        with open(os.path.join(REAL_PROFILE, "reference_root"), encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


# read here, the rounds run with another environment
REFERENCE_ROOT = os.environ.get("DEPOTLIVE_REFERENCE_ROOT") or _noted_root() or ROOT


def pinned_project(args):
    """The deny rule for Claude's notes names the project folder, which differs per checkout. DEPOTLIVE_REFERENCE_ROOT names the
    folder the reference was recorded in (or `reference_root` in the profile); without both this checkout counts as that one."""
    i = args.index("--settings") + 1
    own, pinned = (f"projects/{sim_agent.claude_project_name(p)}/memory/" for p in (ROOT, REFERENCE_ROOT))
    return args[:i] + [args[i].replace(own, pinned)] + args[i + 1:]


def checksum(value):
    """Order counts: the agent reads fields and tools in the order they are sent."""
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()


def shape(value):
    """Field names and types without the values. A list becomes the different shapes found in it."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        out = []
        for s in map(shape, value):
            if s not in out:
                out.append(s)
        return out
    return type(value).__name__


def default_log_dir():
    """The folder a real round runs in, relative to the data folder, asked in a fresh process without the redirections of the tests."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_")}
    code = "import os, sys; sys.path.insert(0, sys.argv[1]); import paths, sim_agent; print(os.path.relpath(sim_agent.LOG_DIR, paths.data_dir()))"
    res = subprocess.run([sys.executable, "-c", code, sim_agent.BACKEND], env=env, capture_output=True, text=True, check=True, timeout=120)
    return res.stdout.strip().splitlines()[-1]


def history(symbol):
    """Two years of made-up daily prices, different per stock but the same in every run. Every seventh one is too volatile."""
    seed = zlib.crc32(symbol.encode())
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal((seed % 11 - 4) / 10000, 0.04 if seed % 7 == 0 else 0.01, 500)))
    return pd.DataFrame({"Open": close, "High": close * 1.01, "Low": close * 0.99, "Close": close, "Volume": 1e6},
                        index=pd.bdate_range(end="2026-12-01", periods=500))


class Capture(LiveTest):
    """Provides the recordings, holds no test itself."""

    def setUp(self):
        super().setUp()
        self.addCleanup(mock.patch.stopall)
        self.addCleanup(simulation._BOOK.set, "ki")
        self.addCleanup(setattr, sim_agent, "BOOK", "ki")
        self.now, self.prices, self.old = NOW, {}, set()
        for name, fn in {"_now": lambda: self.now, "_live": self.quote, "load_history": lambda s, **kw: history(s), "_dividends": lambda s: [],
                         "_bars_intraday_eur": lambda *a: None,
                         "_bars_eur": lambda *a: pd.DataFrame(columns=["Open", "High", "Low", "Close"])}.items():
            mock.patch.object(simulation, name, fn).start()

    def quote(self, symbol, ccy, max_age_s=20):
        return {"price": self.prices.get(symbol, 100.0), "prev_close": 99.0, "day_pct": 1.0, "source": "test",
                "time": time.time() - (7200 if symbol in self.old else 0)}

    # --- the process
    def rounds(self):
        real_logs = default_log_dir()
        logs = os.path.join(self._dir, "sim_agent")
        self.go()
        self.start_run()
        self.start_live_run()
        out = {}

        def place(v):
            """Only a value that IS a path of this machine is replaced, never text inside a longer one."""
            if v == sys.executable:
                return "<PYTHON>"
            for path, name in ((logs, os.path.join(DATA, real_logs)), (ROOT, "<ROOT>")):
                if isinstance(v, str) and (v == path or v.startswith((path + "/", path + "_"))):
                    return name + v[len(path):]
            return v

        def deep(v):
            if isinstance(v, dict):
                return {k: deep(x) for k, x in v.items()}
            return [deep(x) for x in v] if isinstance(v, list) else place(v)

        def run(cmd, **kw):
            env = kw.pop("env", None)
            env = dict(os.environ) if env is None else env
            with open(cmd[cmd.index("--mcp-config") + 1], encoding="utf-8") as f:
                cfg = json.load(f)
            calls.append({"Kommandozeile": pinned_project([place(a) for a in cmd]), "Eingabe": kw.pop("input", None), "Arbeitsordner": place(kw.pop("cwd", None)),
                          "Zusatz-Umgebung": {k: place(v) for k, v in env.items() if os.environ.get(k) != v},
                          "Fehlende Umgebung": [k for k in os.environ if k not in env],
                          "MCP-Konfiguration": deep(cfg), "Optionen": kw})
            return types.SimpleNamespace(stdout=OUT, stderr="", returncode=0)

        # a small known environment: what the caller happens to have set must not hide what the round adds or drops
        base = {"PATH": os.environ.get("PATH", ""), "HOME": self._dir, "TESTWERT": "bleibt"}
        home = paths.data_dir()      # holds the profile; the faked HOME must not lead elsewhere
        with mock.patch.dict(os.environ, base, clear=True), mock.patch.object(sim_agent, "LOG_DIR", logs), \
             mock.patch.object(paths, "default_dir", lambda: home), \
             mock.patch.object(simulation, "any_market_open", lambda *a: True), mock.patch.object(sim_bot, "run_round", return_value=[]), \
             mock.patch.object(sim_agent, "_alert_failure"), mock.patch.object(subprocess, "run", run):
            for name, kw in ROUNDS.items():
                calls = []
                simulation._BOOK.set("ki")
                code = sim_agent.main(force=True, **kw)
                if code != 0 or len(calls) != 1:
                    raise AssertionError(f"{name}: exit {code}, {len(calls)} Aufrufe statt einem")
                out[name] = calls[0]
        return out

    # --- the MCP server
    def server(self, book="ki"):
        """Starts the real server like the agent's MCP client does and returns its answers to `initialize` and `tools/list`."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("DEPOTLIVE_")}
        env.update(DEPOTLIVE_HOME=self._dir, DEPOTLIVE_DB=database.DB_PATH)
        shutil.copytree(paths.profile_dir(), os.path.join(self._dir, "profil"), dirs_exist_ok=True)
        if book != "ki":
            env["DEPOTLIVE_SIM_BOOK"] = book
        ask = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                            "clientInfo": {"name": "test", "version": "1"}}},
               {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}}]
        answers = {}
        with tempfile.TemporaryFile("w+") as err, \
             subprocess.Popen([sys.executable, os.path.join(sim_agent.BACKEND, "mcp_server.py")], env=env, cwd=self._dir, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err) as p:
            try:
                for m in ask:
                    p.stdin.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n")
                    p.stdin.flush()
                    while "id" in m and m["id"] not in answers:
                        line = p.stdout.readline()
                        if not line:
                            err.seek(0)
                            raise AssertionError("MCP-Server antwortet nicht:\n" + err.read()[-2000:])
                        msg = json.loads(line)
                        if "id" in msg:
                            answers[msg["id"]] = msg["result"]
            finally:
                p.kill()
        tools = {t["name"]: t for t in answers[2]["tools"]}
        allowed = [t[len(sim_agent.MCP):] for t in sim_agent.TOOLS if t.startswith(sim_agent.MCP)]
        return {"INSTRUCTIONS": answers[1].get("instructions"), "Werkzeuge": {n: tools.get(n) for n in allowed},
                "Alle Werkzeugnamen": list(tools)}

    # --- the answers of sim_status and sim_candidates
    def call(self, tool, **args):
        res = asyncio.run(mcp_server.mcp.call_tool(tool, args))
        return {"Teile": [c.type for c in res.content], "structured_content": shape(res.structured_content),
                "Felder": shape(json.loads(res.content[0].text))}

    def fill_run(self):
        """Fills every field of the run: gains and losses, plans, a dividend, sales, a note, prices old and new."""
        ranked = simulation.candidates(90)["ranked"]
        syms = [r["symbol"] for r in ranked]
        uni = {u["symbol"]: u for u in simulation.default_rules()["universe"]}
        plan = {"target_short_pct": 3.0, "prob_short_pct": 60.0, "target_mid_pct": 8.0, "prob_mid_pct": 55.0}

        def entry(kind, sym, **kw):
            return {"run_id": 1, "kind": kind, "eff_date": kw.pop("day"), "symbol": sym, "name": uni[sym]["name"], "sector": uni[sym]["sector"], **kw}

        def buy(sym, day):
            return entry("BUY", sym, day=day, shares=10.0, price=100.0, amount=-1000.0, stop=90.0,
                         data={"ccy": "EUR", "reason": "test", "plan": plan, "trail_pct": 5.0})

        winner, loser, target, weak, minus, near = syms[0], syms[1], syms[2], syms[-1], syms[4], syms[5]
        self.ledger_add([buy(s, "2026-11-11") for s in (winner, loser)]
                        + [entry("SELL", winner, day="2026-11-20", shares=10.0, price=110.0, amount=1100.0, data={"trigger": "manual", "reason": "test"}),
                           entry("SELL", loser, day="2026-11-20", shares=10.0, price=90.0, amount=900.0, data={"trigger": "stop", "reason": "test"})]
                        + [buy(target, "2026-11-30")] + [buy(s, "2026-11-12") for s in (weak, minus, near)]
                        + [entry("DIV", target, day="2026-12-01", shares=10.0, price=0.5, amount=5.0, data={"ex_date": "2026-12-01"}),
                           {"run_id": 1, "kind": "NOTE", "eff_date": "2026-12-01", "data": {"text": "eine Notiz"}}])
        self.prices = {target: 105.0, weak: 102.0, minus: 97.0, near: 91.0}
        self.old = {minus}

    def answers(self):
        out = {"sim_status ohne Lauf": self.call("sim_status"), "sim_candidates ohne Lauf": self.call("sim_candidates")}
        self.start_run()
        out["sim_status leeres Depot"] = self.call("sim_status")
        self.fill_run()
        for label, now in (("Börsen offen", NOW), ("Börsen zu", NIGHT), ("Wochenende", WEEKEND)):
            self.now = now
            out[f"sim_status {label}"] = self.call("sim_status")
            out[f"sim_candidates {label}"] = self.call("sim_candidates", limit=90)
        return out


def _capture(what, *args):
    case = Capture()
    case.setUp()
    try:
        with contextlib.redirect_stdout(io.StringIO()):      # the rounds report on stdout
            return getattr(case, what)(*args)
    finally:
        case.doCleanups()


def record():
    """{section: recorded value}. Fine-grained sections, so a failing check names the part that changed."""
    out = {f"Aufruf | {name} | {part}": v for name, call in _capture("rounds").items() for part, v in call.items()}
    server = _capture("server")
    out["MCP | INSTRUCTIONS"] = server["INSTRUCTIONS"]
    out.update({f"MCP | Werkzeug {n}": t for n, t in server["Werkzeuge"].items()})
    out["MCP | Alle Werkzeugnamen"] = server["Alle Werkzeugnamen"]
    out["MCP | alles im Buch live"] = _capture("server", "live")
    out.update({f"Antwort | {n}": v for n, v in _capture("answers").items()})
    return json.loads(json.dumps(out))


def write():
    rec = record()
    with open(HASHES, "w", encoding="utf-8") as f:
        json.dump({k: checksum(v) for k, v in rec.items()}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    paths.ensure_dir(os.path.dirname(READABLE))
    with open(os.open(READABLE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    return rec


if __name__ == "__main__":
    if sys.argv[1:] != ["write"]:
        sys.exit(__doc__)
    if not USES_REAL_PROFILE:
        res = with_real_profile("tests.sim_call", "write")
        sys.exit(res.stdout + res.stderr if res.returncode else print(res.stdout, end=""))
    print(f"{len(write())} Abschnitte festgehalten: {HASHES} und {READABLE}")
