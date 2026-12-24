"""The form with which a new user creates the first trading profile (Sim tab).

It only creates: an existing profile is never changed, and nothing is written while a simulation runs. No field has a default
value on purpose, the strategy is the user's own. The instructions of the AI agent start as the neutral text in
example_profile/; the optional sections of rules.json (hints on the real depot) are left to the user's own editor.
"""
import json
import os
import re
import shutil
import tempfile

import paths
import rulebook
import simulation
from i18n import t, term

EXAMPLE_DIR = os.path.join(paths.ROOT, "example_profile")
SETUPS = ["Rücksetzer im Aufwärtstrend", "Am 20-Tage-Hoch (Ausbruch)", "Intakter Aufwärtstrend"]   # i18n-ok: stored in the profile
CURRENCIES = ("EUR", "USD", "CHF", "DKK", "SEK", "NOK")
# US stocks have no suffix; the others are the European exchanges whose hours the simulation can stand in for
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9-]{0,11}(\.(DE|SW|PA|AS|BR|LS|MI|MC|VI|HE|CO|ST|OL))?")


class FormError(Exception):
    """Nothing was written. The message says why."""


def _f(key, lo=None, hi=None, kind="number", **extra):
    return {"key": key, "type": kind, "min": lo, "max": hi, **extra}


SECTIONS = [
    {"id": "run", "fields": [
        _f("start_capital_eur", 100, 10_000_000),
        _f("min_order_eur", 1, 1_000_000),
        _f("max_position_pct", 1, 100),
        _f("max_sector_pct", 1, 100),
        _f("stop_min_pct", 0.5, 90),
        _f("stop_max_pct", 0.5, 90),
        _f("max_volatility_pct", 1, 500),
        _f("spread_pct", 0, 5),
        _f("fee_eur", 0, 100),
        _f("take_profit_review_pct", 0.5, 200),
        _f("quick_win_days", 1, 250, "int"),
        _f("trailing_from_pct", 0.5, 200, optional=True),
        _f("trailing_atr_mult", 0.5, 10),
        _f("trailing_min_pct", 0.5, 50),
        _f("breakeven_stop_at_pct", 0.5, 200, optional=True),
        _f("credit_dividends", kind="bool"),
    ]},
    {"id": "engine", "fields": [
        _f("round_time", kind="time"),
        _f("review_step_pct", 0.1, 100),
        _f("stop_gap_pct", 0.1, 50),
        _f("stop_near_pct", 0, 50),
        _f("payoff_win_pct", 0.5, 200),
        _f("crash_example_pct", 0, 100),
        _f("forecast_short_days", 1, 60, "int"),
        _f("forecast_mid_days", 1, 250, "int"),
        _f("score_6m", 0, 1),
        _f("score_3m", 0, 1),
        _f("score_1m", 0, 1),
        _f("overbought_rsi", 0, 100),
        _f("dip_return_pct", -50, 0),
        _f("dip_rsi", 0, 100),
        _f("breakout_dist_pct", -50, 0),
        _f("weak_rank_share", 0, 1),
        _f("good_setups", kind="setups", options=SETUPS),
    ]},
    {"id": "control_group", "fields": [
        _f("target_positions", 1, 50, "int"),
        _f("max_positions", 1, 50, "int"),
        _f("keep_top", 1, 500, "int"),
        _f("hold_top", 1, 500, "int"),
        _f("swap_top", 1, 500, "int"),
        _f("rsi_max", 0, 100),
        _f("stop_pct", 0.5, 90),
        _f("earnings_days", 0, 60, "int"),
    ]},
]


# ---------------------------------------------------------------- may a profile be created?

def _running():
    simulation.refresh_books()
    simulation.init_sim_tables()
    for book in list(simulation.BOOKS):
        with simulation.use_book(book):
            conn = simulation._conn()
            try:
                rows = simulation._load(conn)
            finally:
                conn.close()
            if simulation._active_state(rows, required=False):
                return True
    return False


def why_not():
    """None if the form may create a profile, otherwise the reason."""
    folder = paths.profile_dir()
    if os.path.exists(folder) and (not os.path.isdir(folder) or os.listdir(folder)):
        return t("profile.files_exist", folder=folder)
    if _running():
        return t("profile.still_running")
    return None


def form():
    reason = why_not()
    return {"allowed": reason is None, "reason": reason, "sections": [_shown(s) for s in SECTIONS]}


def _shown(section):
    """A section with its labels and help in the language of the app; the values of a choice stay the German identifiers."""
    fields = [{**f, "label": t(f"profile_field.{f['key']}"), "help": t(f"profile_field.{f['key']}_help"),
               **({"option_labels": [term("setup", o) for o in f["options"]]} if "options" in f else {})} for f in section["fields"]]
    return {"id": section["id"], "title": t(f"profile_section.{section['id']}"), "note": t(f"profile_section.{section['id']}_note"), "fields": fields}


# ---------------------------------------------------------------- stocks

def stock(symbol):
    """Name, currency and sector of a stock picked in the search, checked for whether the simulation can trade it."""
    import analytics
    import market_data
    sym = str(symbol or "").strip().upper()
    if not SYMBOL.fullmatch(sym):
        raise FormError(t("profile.wrong_exchange", symbol=sym or t("profile.empty_symbol")))
    q = market_data.yahoo_quote(sym)
    if not q:
        raise FormError(t("profile.no_quote", symbol=sym))
    if q.get("currency") not in CURRENCIES:
        raise FormError(t("profile.wrong_currency", symbol=sym, currency=q.get("currency") or "?"))
    sector = analytics.fetch_live_stock_metadata("", sym).get("sector")
    return {"symbol": sym, "name": q.get("name") or sym, "ccy": q["currency"], "sector": sector or "Sonstige"}   # i18n-ok: identifier


# ---------------------------------------------------------------- checking and writing

def _value(field, raw, problems):
    label, kind = t(f"profile_field.{field['key']}"), field["type"]
    if raw is None or raw == "" or raw == []:
        if not field.get("optional"):
            problems.append(t("profile.missing", label=label))
        return None
    if kind == "bool":
        if not isinstance(raw, bool):
            problems.append(t("profile.choose_yes_no", label=label))
        return raw
    if kind == "time":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(raw)):
            problems.append(t("profile.time_format", label=label))
        return raw
    if kind == "setups":
        if not isinstance(raw, list) or any(s not in field["options"] for s in raw):
            problems.append(t("profile.unknown_choice", label=label))
        return raw
    try:
        v = float(str(raw).strip().replace(",", "."))
    except ValueError:
        problems.append(t("profile.not_a_number", label=label))
        return None
    if not field["min"] <= v <= field["max"]:     # NaN fails this too
        problems.append(t("profile.out_of_range", label=label, min=f"{field['min']:g}", max=f"{field['max']:g}"))
    elif kind == "int" and v != int(v):
        problems.append(t("profile.whole_number", label=label))
    return int(v) if v.is_integer() else v


def _stock(s):
    if not isinstance(s, dict):
        return None
    out = {k: str(s.get(k) or "").strip()[:80] for k in ("symbol", "name", "sector", "ccy")}
    return out if all(out.values()) and SYMBOL.fullmatch(out["symbol"]) and out["ccy"] in CURRENCIES else None


def _check_together(run, engine, control, problems):
    """What a single range cannot see."""
    def need(ok, text):
        if not ok:
            problems.append(text)
    need(run["stop_min_pct"] <= run["stop_max_pct"], t("profile.stop_order"))
    need(run["stop_min_pct"] <= control["stop_pct"] <= run["stop_max_pct"], t("profile.control_stop"))
    need(run["trailing_from_pct"] or run["breakeven_stop_at_pct"], t("profile.one_protection"))
    need(run["min_order_eur"] <= run["start_capital_eur"] * run["max_position_pct"] / 100,
         t("profile.order_too_big"))
    need(control["target_positions"] <= control["max_positions"], t("profile.too_many_targets"))
    need(engine["forecast_short_days"] <= engine["forecast_mid_days"], t("profile.forecast_order"))
    need(engine["score_6m"] + engine["score_3m"] + engine["score_1m"] > 0, t("profile.no_weight"))


def build(values, stocks, benchmark):
    """The contents of rules.json and universe.json from what the form sends. Raises FormError with every problem."""
    problems, rules = [], {}
    values = values if isinstance(values, dict) else {}
    for section in SECTIONS:
        given = values.get(section["id"]) if isinstance(values.get(section["id"]), dict) else {}
        rules[section["id"]] = {f["key"]: _value(f, given.get(f["key"]), problems) for f in section["fields"]}
    picked = [_stock(s) for s in stocks] if isinstance(stocks, list) else []
    bench = _stock({"sector": "-", **benchmark}) if isinstance(benchmark, dict) else None
    if not picked:
        problems.append(t("profile.no_stock"))
    elif not all(picked):
        problems.append(t("profile.stock_incomplete"))
    elif len({s["symbol"] for s in picked}) != len(picked):
        problems.append(t("profile.stock_twice"))
    if not bench:
        problems.append(t("profile.no_benchmark"))
    if not problems:
        _check_together(rules["run"], rules["engine"], rules["control_group"], problems)
    if problems:
        raise FormError("\n".join(problems))
    # the app sells whole positions only and the agent's tools say "only in profit": not a choice here
    rules["run"] = {"version": 1, **rules["run"], "sell_only_in_profit": True, "partial_sells": False}
    bench = {k: bench[k] for k in ("symbol", "name", "ccy")}
    return rules, {"stocks": picked, "benchmark": bench, "tradegate_isin": {}, "europe_isin": {}}


def create(values, stocks, benchmark):
    """Writes the profile in one step: complete or not at all."""
    reason = why_not()
    if reason:
        raise FormError(reason)
    rules, universe = build(values, stocks, benchmark)
    folder = paths.profile_dir()
    paths.ensure_dir(os.path.dirname(folder))
    tmp = tempfile.mkdtemp(prefix=".profil-", dir=os.path.dirname(folder))      # mode 700
    try:
        for name, data in (("rules.json", rules), ("universe.json", universe)):
            with open(paths.ensure_private_file(os.path.join(tmp, name)), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        for name in ("texts.json", "prompt.md"):
            shutil.copyfile(os.path.join(EXAMPLE_DIR, name), paths.ensure_private_file(os.path.join(tmp, name)))
        _, problems = rulebook._read(tmp)
        if problems:
            raise FormError("\n".join(problems))
        try:
            os.rename(tmp, folder)      # fails if someone else has put files there in the meantime
        except OSError:
            raise FormError(why_not() or t("profile.cannot_create", folder=folder))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"message": t("profile.saved")}
