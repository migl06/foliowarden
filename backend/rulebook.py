"""The user's private trading profile. The code knows its structure and how to check it, never its values: rules, stock list,
instructions of the AI agent and the texts about them lie in the folder profil/ inside the data folder, outside git.

    rules.json      run            rules of a simulation run, frozen into its START entry (keys: RUN_RULES)
                    engine         values the simulation works with outside the run's rules (ENGINE)
                    control_group  decision rules of the control group without AI (CONTROL_GROUP)
                    advisor, backtest, swing_signal, depot_check   optional thresholds for hints on the real depot (OPTIONAL)
    universe.json   stocks [{symbol, name, sector, ccy}], benchmark, tradegate_isin, europe_isin {symbol: ISIN}
    prompt.md       the agent's instructions; older versions in prompts/
    texts.json      prompt_version, task, task_trigger, live_preamble, list_name; optional: guide, mcp_findings

Without a complete profile there is no trading: every sim job stops and says what is missing. There are no built-in defaults on
purpose, so nothing ever trades on empty or somebody else's rules.

Command line:  python backend/rulebook.py            checks the profile
               python backend/rulebook.py timer      prints the systemd timer of the daily round
"""
import json
import os
import re
import sys
import types

import appinfo
import paths

RUN_RULES = {
    "version": int, "start_capital_eur": float, "min_order_eur": float, "max_position_pct": float, "max_sector_pct": float,
    "stop_min_pct": float, "stop_max_pct": float, "max_volatility_pct": float, "spread_pct": float, "fee_eur": float,
    "sell_only_in_profit": bool, "partial_sells": bool,
    "breakeven_stop_at_pct": float,    # from this gain the stop moves to break-even
    "trailing_from_pct": float,        # from this gain it trails below the highest price ...
    "trailing_atr_mult": float,        # ... by so many normal daily ranges (ATR) ...
    "trailing_min_pct": float,         # ... but at least this much
    "take_profit_review_pct": float,   # from this gain the agent reviews the position (extra round)
    "quick_win_days": int,             # "fast win" if that gain is reached within so many trading days
    "credit_dividends": bool,
}
ENGINE = {
    "round_time": str,                 # HH:MM, German time
    "review_step_pct": float,          # a reviewed position is looked at again after rising or falling by so many points
    "stop_gap_pct": float,             # a raised stop stays at least this far below the price
    "stop_near_pct": float,            # flag STOP_NAH
    "payoff_win_pct": float,           # second example in the payoff arithmetic
    "crash_example_pct": float,        # only named in the rules' text
    "forecast_short_days": int, "forecast_mid_days": int,
    "score_6m": float, "score_3m": float, "score_1m": float,      # weights of the momentum ranking
    "overbought_rsi": float, "dip_return_pct": float, "dip_rsi": float, "breakout_dist_pct": float,     # setups
    "weak_rank_share": float,          # weak = in the ranking behind this share of all stocks
    "good_setups": list,
}
CONTROL_GROUP = {
    "hold_top": int, "keep_top": int, "swap_top": int, "rsi_max": float, "target_positions": int, "max_positions": int,
    "stop_pct": float, "earnings_days": int,
}
OPTIONAL = {
    "advisor": {"max_weight_pct": float, "dip_rsi": float, "dip_above_sma200_pct": float, "dip_vol_max_pct": float, "dip_edge_pct": float,
                "buy_rank_min": float, "buy_above_sma200_pct": float, "buy_rsi_min": float, "buy_rsi_max": float, "buy_vol_max_pct": float,
                "buy_atr_max_pct": float, "buy_earnings_days": int, "buy_max": int},
    "backtest": {"momentum_top_quantile": float, "momentum_low_quantile": float, "trend_break_factor": float, "oversold_rsi": float},
    "swing_signal": {"crv_min": float, "stop_max_pct": float, "target_per_stop": float, "strong_crv_min": float, "strong_stop_max_pct": float,
                     "weak_crv_max": float, "weak_stop_min_pct": float},
    "depot_check": {"detail_from_pct": float, "position_pct": float, "top3_pct": float, "sector_pct": float, "country_pct": float},
}
VIEW = {"near_stop_pct": float, "near_target_pct": float}      # optional: when the overview calls a stop or target "near"
MAY_BE_NULL = {"breakeven_stop_at_pct", "trailing_from_pct"}
TEXTS = ("task", "task_trigger", "live_preamble", "list_name")
FILES = ("rules.json", "universe.json", "texts.json", "prompt.md")


class ProfileError(Exception):
    """The profile is missing or incomplete. The (German) message says what to do."""


# ---------------------------------------------------------------- checking

def _check_values(where, values, spec, problems):
    if not isinstance(values, dict):
        problems.append(f"rules.json: Abschnitt „{where}“ fehlt")
        return
    for key in sorted(set(values) - set(spec)):
        problems.append(f"rules.json: „{where}.{key}“ ist unbekannt")
    for key, kind in spec.items():
        v = values.get(key)
        if key not in values:
            problems.append(f"rules.json: „{where}.{key}“ fehlt")
        elif v is None and key in MAY_BE_NULL:
            continue
        elif kind in (int, float):
            number = isinstance(v, (int, float)) and not isinstance(v, bool)
            if not number or (kind is int and v != int(v)):
                problems.append(f"rules.json: „{where}.{key}“ muss eine {'ganze ' if kind is int else ''}Zahl sein")
        elif not isinstance(v, kind) or v in ("", []):
            problems.append(f"rules.json: „{where}.{key}“ ist leer oder hat den falschen Typ")


def _check_ranges(run, engine, problems):
    def need(ok, text):
        if not ok:
            problems.append(f"rules.json: {text}")
    need(run["start_capital_eur"] > 0 and run["min_order_eur"] > 0, "Startkapital und Mindestorder müssen größer als 0 sein")
    need(0 < run["stop_min_pct"] <= run["stop_max_pct"] < 100, "stop_min_pct und stop_max_pct ergeben keinen Bereich")
    need(0 < run["max_position_pct"] <= 100 and 0 < run["max_sector_pct"] <= 100, "Höchstanteile müssen zwischen 0 und 100 liegen")
    need(run["max_volatility_pct"] > 0 and run["take_profit_review_pct"] > 0, "max_volatility_pct und take_profit_review_pct müssen größer als 0 sein")
    need(run["spread_pct"] >= 0 and run["fee_eur"] >= 0, "Spread und Gebühr dürfen nicht negativ sein")
    need(0 < engine["stop_gap_pct"] < 100 and engine["review_step_pct"] > 0, "stop_gap_pct und review_step_pct müssen größer als 0 sein")
    need(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", engine["round_time"]), "round_time muss HH:MM sein")


def _check_universe(u, problems):
    stocks = u.get("stocks") if isinstance(u, dict) else None
    if not isinstance(stocks, list) or not stocks:
        problems.append("universe.json: Die Aktienliste ist leer")
        return
    for s in [*stocks, {"sector": "-", **(u.get("benchmark") or {})}]:
        if not isinstance(s, dict) or not all(isinstance(s.get(k), str) and s[k] for k in ("symbol", "name", "sector", "ccy")):
            problems.append(f"universe.json: Eintrag unvollständig: {str(s)[:80]}")
            return
    if len({s["symbol"] for s in stocks}) != len(stocks):
        problems.append("universe.json: Eine Aktie steht doppelt in der Liste")
    if not all(isinstance(u.get(k), dict) for k in ("tradegate_isin", "europe_isin")):
        problems.append("universe.json: „tradegate_isin“ oder „europe_isin“ fehlt")


def _read(folder):
    missing = [f for f in FILES if not os.path.isfile(os.path.join(folder, f))]
    if missing:
        return None, [f"{', '.join(missing)} fehlt"]
    raw, problems = {}, []
    for name in FILES:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            try:
                raw[name] = json.load(f) if name.endswith(".json") else f.read()
            except ValueError as e:
                problems.append(f"{name} ist kein gültiges JSON ({e})")
    if problems:
        return None, problems
    rules, uni, texts, prompt = (raw[f] for f in FILES)
    if not isinstance(rules, dict) or not isinstance(texts, dict):
        return None, ["rules.json und texts.json müssen Objekte enthalten"]
    for where, spec in (("run", RUN_RULES), ("engine", ENGINE), ("control_group", CONTROL_GROUP)):
        _check_values(where, rules.get(where), spec, problems)
    for where, spec in {**OPTIONAL, "view": VIEW}.items():
        if where in rules:
            _check_values(where, rules[where], spec, problems)
    if not problems:
        _check_ranges(rules["run"], rules["engine"], problems)
    _check_universe(uni, problems)
    if not prompt.strip():
        problems.append("prompt.md ist leer")
    problems += [f"texts.json: „{k}“ fehlt" for k in TEXTS if not isinstance(texts.get(k), str) or not texts[k].strip()]
    if not isinstance(texts.get("prompt_version"), int):
        problems.append("texts.json: „prompt_version“ fehlt")
    if "{trigger}" not in str(texts.get("task_trigger")):
        problems.append("texts.json: In „task_trigger“ fehlt der Platzhalter {trigger}")
    if problems:
        return None, problems
    return types.SimpleNamespace(run=rules["run"], engine=rules["engine"], control_group=rules["control_group"], view=rules.get("view") or {},
                                 optional={k: rules.get(k) or {} for k in OPTIONAL}, stocks=uni["stocks"], benchmark=uni["benchmark"],
                                 tradegate_isin=uni["tradegate_isin"], europe_isin=uni["europe_isin"], prompt=prompt, texts=texts), []


# ---------------------------------------------------------------- access

_CACHE = {"key": None, "value": (None, [])}


def _load():
    """(profile or None, problems). Read again as soon as one of the files changes."""
    folder = paths.profile_dir()
    stamps = []
    for name in FILES:
        try:
            st = os.stat(os.path.join(folder, name))
            stamps.append((st.st_mtime_ns, st.st_size))
        except OSError:
            stamps.append(None)
    key = (folder, tuple(stamps))
    if _CACHE["key"] != key:
        _CACHE.update(value=_read(folder), key=key)
    return _CACHE["value"]


def current():
    """The profile, or None if there is no usable one. For views; whatever trades calls require()."""
    return _load()[0]


def problem():
    """What is wrong with the profile in one sentence, None if it is complete."""
    profile, problems = _load()
    if profile:
        return None
    more = f" (und {len(problems) - 4} weitere)" if len(problems) > 4 else ""
    return (f"Kein vollständiges Handelsprofil in {paths.profile_dir()}: {'; '.join(problems[:4])}{more}. "
            "Ohne Profil wird nicht gehandelt. Anleitung: README, „Handelsprofil“.")


def require():
    text = problem()
    if text:
        raise ProfileError(text)
    return current()


def engine(key):
    """One engine value, None without a profile."""
    p = current()
    return p.engine[key] if p else None


def optional(section):
    """Thresholds of an optional section, {} if the user has none."""
    p = current()
    return p.optional[section] if p else {}


def tradegate_isin():
    p = current()
    return p.tradegate_isin if p else {}


def europe_isin():
    p = current()
    return p.europe_isin if p else {}


def text(key, default=""):
    p = current()
    return p.texts.get(key) or default if p else default


def default_rules():
    """Rules of a new run, a fresh copy in the order of the file."""
    p = require()
    return json.loads(json.dumps({**p.run, "benchmark": p.benchmark, "universe": p.stocks}))


def round_time():
    """(hour, minute) of the daily round, None without a profile."""
    at = engine("round_time")
    return tuple(map(int, at.split(":"))) if at else None


def device_rules():
    """What the phone needs to give the same hints as the PC."""
    return {k: optional(k) for k in ("advisor", "backtest")}


def view():
    """What the app shows about the rules besides the rules of the run."""
    p = current()
    if not p:
        return None
    return {**p.view, "round_time": p.engine["round_time"], "review_step_pct": p.engine["review_step_pct"], "list_name": p.texts["list_name"],
            "start_capital_eur": p.run["start_capital_eur"], "hold_top": p.control_group["hold_top"], "hold_rsi_max": p.control_group["rsi_max"],
            "guide": p.texts.get("guide") or {}}


def fill(doc):
    """Puts the profile's values into the {placeholders} of a tool description. Without a profile they read "…"."""
    p = current()
    v = {}
    if p:
        g = "{:g}".format
        v = {"target": g(p.run["take_profit_review_pct"]), "min_order": g(p.run["min_order_eur"]), "stop_min": g(p.run["stop_min_pct"]),
             "stop_max": g(p.run["stop_max_pct"]), "stop_example": g(p.control_group["stop_pct"]), "short_days": p.engine["forecast_short_days"],
             "stop_gap": g(p.engine["stop_gap_pct"])}
    return re.sub(r"\{(\w+)\}", lambda m: str(v.get(m[1], "…")), doc)


# ---------------------------------------------------------------- command line

TIMER = """[Unit]
Description={name} Sim-Depot: Mo-Fr {at} Uhr

[Timer]
OnCalendar=Mon..Fri {at}
Persistent=true

[Install]
WantedBy=timers.target"""


def _main(argv):
    text = problem()
    if text:
        print(text, file=sys.stderr)
        return 1
    if argv[1:] == ["timer"]:
        print(TIMER.format(name=appinfo.NAME, at=engine("round_time")))
    elif argv[1:]:
        sys.exit(__doc__)
    else:
        p = current()
        print(f"Handelsprofil vollständig: {paths.profile_dir()} ({len(p.stocks)} Aktien, Regeln Version {p.run['version']}, "
              f"Anweisung Version {p.texts['prompt_version']})")
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
