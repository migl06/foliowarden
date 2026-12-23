"""One-time step for installations from before the split of code and rules: builds the private profile (see rulebook.py) from the
values the code still held at one commit. Reads git only, writes only files that do not exist yet, so it can be repeated.

    python backend/profile_from_history.py [--rev <commit>] [--to <folder>]       default folder: profil/ in the data folder

It knows where the values stood, not what they are.
"""
import ast
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402
import rulebook  # noqa: E402

REV = "b5d96aa745b072a75785978cf7b80989b09656be"      # last commit with the rules in the code
NUM = r"(-?\d+(?:\.\d+)?)"

# value -> (file, pattern around it); a tuple of names shares one pattern with several groups
ENGINE = {
    "review_step_pct": ("backend/simulation.py", rf"^ZONE_RECHECK_STEP_PCT = {NUM}"),
    "stop_gap_pct": ("backend/simulation.py", rf"muss mindestens {NUM} % unter dem aktuellen Kurs"),
    "stop_near_pct": ("backend/simulation.py", rf'if price <= p\["stop"\] \* {NUM}:'),
    "payoff_win_pct": ("backend/simulation.py", rf"loss / \(loss \+ {NUM}\)"),
    "crash_example_pct": ("backend/simulation.py", rf"in wenigen Tagen {NUM} % fallen"),
    "forecast_short_days": ("backend/simulation.py", rf"^SHORT_WINDOW_DAYS = {NUM}"),
    "forecast_mid_days": ("backend/simulation.py", rf"^MID_WINDOW_DAYS = {NUM}"),
    ("score_6m", "score_3m", "score_1m"): ("backend/simulation.py", rf"score = {NUM} \* p6\[s\] \+ {NUM} \* p3\[s\] \+ {NUM} \* p1\[s\]"),
    "overbought_rsi": ("backend/simulation.py", rf'elif m\["rsi"\] > {NUM}:'),
    ("dip_return_pct", "dip_rsi"): ("backend/simulation.py", rf'm\["ret_5d_pct"\] < {NUM} and m\["rsi"\] < {NUM}'),
    "breakout_dist_pct": ("backend/simulation.py", rf'm\["dist_high20_pct"\] > {NUM}'),
}
CONTROL_GROUP = {
    **{k: ("backend/sim_bot.py", rf"^{k.upper()} = {NUM}") for k in ("hold_top", "keep_top", "rsi_max", "target_positions", "max_positions",
                                                                  "stop_pct", "earnings_days")},
    "swap_top": ("backend/sim_bot.py", rf"for c in ranked\[:{NUM}\]"),
}
OPTIONAL = {
    "advisor": {
        "max_weight_pct": ("backend/advisor.py", rf'"alerts_max_weight": "{NUM}"'),
        ("dip_rsi", "dip_above_sma200_pct", "dip_vol_max_pct"): (
            "backend/advisor.py", rf'f\["rsi"\] < {NUM} and f\["sma200"\] and f\["price"\] > f\["sma200"\] \* {NUM} and \(f\["vol_annual_pct"\] or 0\) < {NUM}'),
        "dip_edge_pct": ("backend/advisor.py", rf'rsi_bt.get\("normal_return_pct", 0\) > {NUM}'),
        "buy_rank_min": ("backend/advisor.py", rf"r >= {NUM} and"),
        "buy_above_sma200_pct": ("backend/advisor.py", rf'\(f\["dist_sma200_pct"\] or 0\) >= {NUM}'),
        ("buy_rsi_min", "buy_rsi_max"): ("backend/advisor.py", rf'{NUM} <= \(f\["rsi"\] or 50\) <= {NUM}'),
        "buy_vol_max_pct": ("backend/advisor.py", rf'\(f\["vol_annual_pct"\] or 0\) <= {NUM}'),
        "buy_atr_max_pct": ("backend/advisor.py", rf'\(f\["atr_pct"\] or 0\) <= {NUM}'),
        "buy_earnings_days": ("backend/advisor.py", rf"days_to_ed > {NUM}"),
        "buy_max": ("backend/advisor.py", rf'if not c\["held"\]\]\[:{NUM}\]'),
    },
    "backtest": {
        "momentum_top_quantile": ("backend/backtest.py", r"m\.quantile\((\d+ / \d+)\), m"),
        "momentum_low_quantile": ("backend/backtest.py", r", m\.quantile\((\d+ / \d+)\)"),
        "trend_break_factor": ("backend/backtest.py", rf"close < sma200 \* {NUM}"),
        "oversold_rsi": ("backend/backtest.py", rf"f\[r < {NUM}\]"),
    },
    "swing_signal": {
        "crv_min": ("backend/market_data.py", rf"^\s+crv >= {NUM} and$"),
        "stop_max_pct": ("backend/market_data.py", rf"^\s+stop_loss_pct <= {NUM} and$"),
        "target_per_stop": ("backend/market_data.py", rf"target_1_pct >= stop_loss_pct \* {NUM}"),
        ("strong_crv_min", "strong_stop_max_pct"): ("backend/market_data.py", rf"if crv >= {NUM} and status in .* and stop_loss_pct <= {NUM}:"),
        ("weak_crv_max", "weak_stop_min_pct"): ("backend/market_data.py", rf"or crv < {NUM} or stop_loss_pct > {NUM}:"),
    },
    "depot_check": {
        "detail_from_pct": ("backend/mcp_server.py", rf"Einzelaktie mit Gewicht > {NUM} %"),
        ("position_pct", "top3_pct", "sector_pct", "country_pct"): (
            "backend/mcp_server.py", rf"Einzeltitel > {NUM} %, Top-3 > {NUM} %, ein Sektor > {NUM} % oder ein Land > {NUM} %"),
    },
    "view": {
        "near_stop_pct": ("frontend/src/Glance.jsx", rf"^const NEAR_STOP_PCT = {NUM}"),
        "near_target_pct": ("frontend/src/Glance.jsx", rf"^const NEAR_TARGET_PCT = {NUM}"),
    },
}
FACTORS = {"stop_near_pct", "dip_above_sma200_pct"}      # stood in the code as a factor (1.05), are a percentage now (5)


class History:
    def __init__(self, rev, root=paths.ROOT):
        self.rev, self.root, self._files = rev, root, {}

    def file(self, name):
        if name not in self._files:
            res = subprocess.run(["git", "-C", self.root, "show", f"{self.rev}:{name}"], capture_output=True)
            if res.returncode:
                sys.exit(f"{name} gibt es im Stand {self.rev[:12]} nicht: {res.stderr.decode().strip()}")
            self._files[name] = res.stdout.decode("utf-8")
        return self._files[name]

    def groups(self, name, pattern):
        m = re.search(pattern, self.file(name), re.M | re.S if "(?s)" in pattern else re.M)
        if not m:
            sys.exit(f"{name}: Stelle nicht gefunden: {pattern[:80]}")
        return m.groups()

    def values(self, spec):
        out = {}
        for keys, (name, pattern) in spec.items():
            keys = keys if isinstance(keys, tuple) else (keys,)
            for key, raw in zip(keys, self.groups(name, pattern), strict=True):
                v = _number(raw)
                out[key] = round((v - 1) * 100, 6) if key in FACTORS else v
        return out

    def constants(self, name, *wanted, given=None):
        """Values of plain top-level assignments. Only literals, names in `given` and calls of the file's own small helper."""
        scope = dict(given or {})
        for node in ast.parse(self.file(name)).body:
            if isinstance(node, ast.FunctionDef) and node.name == "_s" or \
                    isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in wanted:
                exec(compile(ast.Module([node], []), name, "exec"), scope)      # noqa: S102 - the user's own commit
        return [scope[w] for w in wanted]


def _number(raw):
    if "/" in raw:
        a, b = raw.split("/")
        return int(a) / int(b)
    return float(raw) if "." in raw else int(raw)


# ---------------------------------------------------------------- texts of the app

def _plain(jsx):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", jsx)).strip()


def _guide(h, rules):
    """The explanations in the tab of the AI agent. {expressions} in them are replaced by the run's values."""
    page = "frontend/src/Simulation.jsx"

    def para(after):
        """The paragraph behind a heading."""
        body = h.groups(page, rf"(?s){after}.*?<p[^>]*>(.*?)</p>")[0]
        body = body.replace("{num(protectPct, 0)}", f"{rules['trailing_from_pct']:g}")
        return _plain(body)

    def items(after):
        body = h.groups(page, rf"(?s){after}.*?<ul[^>]*>(.*?)</ul>")[0]
        body = body.replace("{num(R.min_order_eur, 0)}", f"{rules['min_order_eur']:g}")
        return [_plain(x).lstrip("• ") for x in re.findall(r"(?s)<li>(.*?)</li>", body)]

    def strings(after):
        return re.findall(r"'([^']*)'", h.groups(page, rf"(?s){after}.*?\{{\[(.*?)\]\.map")[0])
    facts = h.groups(page, r"(?s)Vorbild: dein Handelsstil.*?\{\[(\[.*?\])\]\.map")[0]
    return {
        "headline": para(r"\{/\* in one sentence \*/\}"),
        "goal": _plain(h.groups(page, r'<p className="relative mt-2 [^>]*>(.*?)</p>')[0]),
        "usual_stop": h.groups(page, r"unter Kauf, (meist [^)]*)\)")[0],
        "normal_swing": para("Normale Schwankung</div>"),
        "protection": _plain(h.groups(page, r"(?s)(Warum erst ab.*?)</p>")[0].replace("{num(protectPct, 0)}", f"{rules['trailing_from_pct']:g}")),
        "looks_at": items("Worauf der KI-Agent schaut"),
        "good_entries": strings("Meist gute Einstiege"),
        "risky_entries": strings("Höheres Risiko, nur mit klarem Grund"),
        "orientation": items("Orientierung für das Depot"),
        "before_buying": items("Vor jedem Kauf"),
        "order_fields": strings("Pflicht in jedem Kaufauftrag"),
        "realistic": para("Pflicht in jedem Kaufauftrag"),
        "role_model": {
            "sub": h.groups(page, r'title="Vorbild: dein Handelsstil" sub="([^"]*)"')[0],
            "facts": [list(x) for x in re.findall(r"\['([^']*)', '([^']*)'\]", facts)],
            "worked": para("Das hat funktioniert"), "lesson": para("Die Lehre daraus"),
        },
    }


# ---------------------------------------------------------------- the profile

def build(h):
    """{file name in the profile: content}"""
    stocks, benchmark, tradegate, europe = h.constants("backend/sim_universe.py", "SIM_UNIVERSE", "BENCHMARK", "TRADEGATE_ISIN", "EUROPE_ISIN")
    rules = h.constants("backend/simulation.py", "DEFAULT_RULES", given={"BENCHMARK": benchmark, "SIM_UNIVERSE": stocks})[0]
    run = {k: v for k, v in rules.items() if k not in ("benchmark", "universe")}
    engine = h.values(ENGINE)
    hour, minute = h.groups("backend/sim_agent.py", r"replace\(hour=(\d+), minute=(\d+)")
    engine["round_time"] = f"{int(hour):02d}:{int(minute):02d}"
    engine["weak_rank_share"] = 1 / _number(h.groups("backend/simulation.py", rf'r\["rank"\] > n / {NUM}')[0])
    engine["good_setups"] = list(h.constants("backend/sim_bot.py", "GOOD_SETUPS")[0])
    task, preamble, version = h.constants("backend/sim_agent.py", "TASK", "LIVE_PREAMBLE", "PROMPT_VERSION")
    trigger = h.groups("backend/sim_agent.py", r'(?s)input=TASK \+ \((f".*?) if trigger else ""\)')[0]
    findings = h.groups("backend/mcp_server.py", r"(?s)\(tool backtest_evidence\)(.*?) \(b\)")[0]
    docs = json.dumps
    out = {
        "rules.json": docs({"run": run, "engine": engine, "control_group": h.values(CONTROL_GROUP),
                            **{k: h.values(spec) for k, spec in OPTIONAL.items()}}, ensure_ascii=False, indent=1),
        "universe.json": docs({"stocks": stocks, "benchmark": benchmark, "tradegate_isin": tradegate, "europe_isin": europe},
                              ensure_ascii=False, indent=1),
        "texts.json": docs({
            "prompt_version": version, "task": task,
            "task_trigger": eval(compile(ast.parse(f"({trigger})", mode="eval"), "sim_agent.py", "eval"), {"trigger": "{trigger}"}),     # noqa: S307
            "live_preamble": preamble, "list_name": h.groups("backend/simulation.py", r"nicht in der erlaubten (\S+) der Simulation")[0],
            "mcp_findings": findings, "guide": _guide(h, run)}, ensure_ascii=False, indent=1),
        "prompt.md": h.file("backend/sim_agent_prompt.md"),
    }
    listing = subprocess.run(["git", "-C", h.root, "ls-tree", "--name-only", h.rev, "backend/sim_agent_prompts/"], capture_output=True, text=True, check=True)
    for name in listing.stdout.split():
        out[f"prompts/{os.path.basename(name)}"] = h.file(name)
    return out


def write(files, folder):
    for name, content in files.items():
        path = os.path.join(folder, name)
        paths.ensure_dir(os.path.dirname(path))
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            with open(path, encoding="utf-8", newline="") as f:
                print(f"{name}: {'unverändert' if f.read() == content else 'ist schon da und weicht ab, bleibt wie sie ist'}")
            continue
        with open(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        print(f"{name}: angelegt")


def main(argv):
    rev = argv[argv.index("--rev") + 1] if "--rev" in argv else REV
    folder = os.path.abspath(argv[argv.index("--to") + 1]) if "--to" in argv else paths.profile_dir()
    write(build(History(rev)), folder)
    problems = rulebook._read(folder)[1]
    print(f"Profil: {folder}")
    if problems:
        print("Unvollständig: " + "; ".join(problems))
        return 1
    print("Das Profil ist vollständig.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
