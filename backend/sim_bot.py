"""
Regel-Depot: the control group without AI.

The thresholds come from the user's profile (rulebook.py, control_group).

Same frozen rules and the same candidate list (sim_candidates) as the AI agent, but fixed decision rules (rank,
trend, RSI) applied mechanically: no news, no fundamentals, no judgement. The AI agent works within the same
limits but decides itself; comparing both depots shows what its judgement adds.

Runs together with every AI round (sim_agent.py) and on its own when one of its positions reaches the target
zone (sim_watch.py). Manually:  .venv/bin/python backend/sim_bot.py [--trigger "<Anlass>"]
"""
import json
import os
import sys
from datetime import date

BACKEND = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BACKEND)

import numpy as np  # noqa: E402

import database  # noqa: E402
import rulebook  # noqa: E402
import simulation  # noqa: E402

SHORT_SETUP = {"Rücksetzer im Aufwärtstrend": "Rücksetzer", "Am 20-Tage-Hoch (Ausbruch)": "Ausbruch"}


def rules_text(run_rules):
    """The decision rules in words, for the app. Empty without a profile."""
    p = rulebook.current()
    if not p:
        return []
    c = p.control_group
    setups = [f"„{SHORT_SETUP.get(s, s)}“" for s in p.engine["good_setups"]]
    setups = " oder ".join([", ".join(setups[:-1]), setups[-1]] if len(setups) > 1 else setups)
    return [
        f"Verkaufen ab +{run_rules['take_profit_review_pct']:g} % (Zielzone), wenn die Aktie nicht mehr unter den Top {c['hold_top']} der Rangliste ist, "
        f"keinen Aufwärtstrend mehr hat oder überkauft ist (RSI über {c['rsi_max']:g}). Sonst halten, die Gewinnsicherung läuft mit.",
        f"Verkaufen im Plus, wenn die Aktie in den letzten {(1 - p.engine['weak_rank_share']) * 100:.0f} % der Rangliste steht oder keinen Aufwärtstrend "
        f"mehr hat und ein Top-{c['swap_top']}-Kandidat mit gutem Setup handelbar ist.",
        f"Kaufen: der Reihe nach die besten Werte der Rangliste (Top {c['keep_top']}) mit Setup {setups}, jede Branche nur einmal, "
        f"nicht in den {c['earnings_days']} Handelstagen vor Quartalszahlen.",
        f"Größe: etwa {100 // c['target_positions']} % des Depots je Position, höchstens {c['max_positions']} Positionen; "
        f"Stop-Loss −{c['stop_pct']:g} %.",
        "Keine Nachrichten, keine Fundamentaldaten, keine KI: nur die Rangliste und die festen Regeln.",
    ]


def _earnings_soon(symbol, limit):
    try:
        from market_data import get_earnings_date
        d = get_earnings_date(symbol)
    except Exception:
        return None
    if not d:
        return None
    days = int(np.busday_count(simulation._today(), date.fromisoformat(d[:10])))  # trading days, like the agent's rule
    return d if 0 <= days <= limit else None


def _record(info):
    database.set_setting("sim_bot_last", json.dumps(info, ensure_ascii=False))


def run_round(trigger=None):
    """One mechanical round in the Regel-Depot. Returns the list of actions (texts)."""
    with simulation.use_book("regel"):
        started = simulation._now()
        st = simulation.status()  # executes due stops first
        if not st.get("run") or not st["run"]["active"]:
            return []
        C, good, weak = rulebook.require().control_group, simulation._engine()["good_setups"], simulation._engine()["weak_rank_share"]
        actions, errors = [], []
        cands = simulation.candidates(limit=100)
        ranked = cands["ranked"]
        by_sym = {c["symbol"]: c for c in ranked}
        n = cands["eligible_count"]

        # 1) sell
        best = [c for c in ranked[:C["swap_top"]] if not c["held"] and c["tradable_now"] and c["setup"] in good]
        for p in st["positions"]:
            if not p["sellable"]:
                continue
            c = by_sym.get(p["symbol"])
            why = []
            if "ZIEL_ERREICHT" in p["flags"]:
                if not c or c["rank"] > C["hold_top"]:
                    why.append(f"nicht mehr unter den Top {C['hold_top']} (Rang {c['rank'] if c else '–'} von {n})")
                if c and not c["uptrend"]:
                    why.append("kein Aufwärtstrend mehr")
                if c and c["rsi"] > C["rsi_max"]:
                    why.append(f"überkauft (RSI {c['rsi']:.0f})")
            elif p["gain"] > 0 and best and (not c or c["rank"] > n * weak or not c["uptrend"]):
                why.append(f"schwach (Rang {c['rank'] if c else '–'} von {n}{', kein Aufwärtstrend' if c and not c['uptrend'] else ''}), "
                           f"besser: {best[0]['name']} (Rang {best[0]['rank']})")
            if why:
                try:
                    simulation.sell(p["symbol"], f"Regel-Depot ohne KI: {p['gain_pct']:+.1f} %, " + "; ".join(why) + ".")
                    actions.append(f"Verkauft {p['name']} ({p['gain_pct']:+.1f} %): " + "; ".join(why))
                except simulation.SimError as e:
                    errors.append(f"{p['name']}: {e}")

        # 2) buy: best candidates first (keep_top, then up to twice as many if slots are still empty), whole shares close to
        #    an equal weight, the last slot takes the rest of the cash -> invested about as fully as the AI agent
        st = simulation.status(with_tick=False)
        R = st["run"]["rules"]
        uni = {u["symbol"]: u for u in st["run"]["universe"]}
        held = {p["symbol"] for p in st["positions"]}
        sectors = {p["sector"] for p in st["positions"]}
        ranked = simulation.candidates(limit=2 * C["keep_top"])["ranked"]
        for c in ranked:
            st = simulation.status(with_tick=False)
            cash, total, npos = st["summary"]["cash"], st["summary"]["total_value"], len(st["positions"])
            if cash < R["min_order_eur"] or npos >= C["max_positions"] or (c["rank"] > C["keep_top"] and npos >= C["target_positions"]):
                if c["rank"] > C["keep_top"]:
                    break
                continue
            if c["symbol"] in held or c["sector"] in sectors or not c["tradable_now"] or c["setup"] not in good:
                continue
            if _earnings_soon(c["symbol"], C["earnings_days"]):
                continue
            q = simulation._live(c["symbol"], uni[c["symbol"]]["ccy"])
            if not q:
                continue
            ask = q["price"] * (1 + R["spread_pct"] / 100)
            target = cash if npos >= C["target_positions"] - 1 else total / C["target_positions"]
            shares = max(1, round(target / ask))
            amount = min(shares * ask * 1.0005, c.get("max_buy_eur") or 0, cash)
            if amount < R["min_order_eur"]:
                continue
            reason = (f"Regel-Depot ohne KI: Rang {c['rank']} von {n} der "
                      f"Momentum-Rangliste, Setup „{c['setup']}“, RSI {c['rsi']:.0f}, 6 Monate {c['mom_6m_pct']:+.1f} %, "
                      f"Jahresschwankung {c['vol_1y_pct']:.0f} %. Gekauft nach festen Regeln (ca. {100 // C['target_positions']} % je "
                      f"Position, Stop −{C['stop_pct']} %).")
            try:
                r = simulation.buy(c["symbol"], amount, stop_loss_pct=C["stop_pct"], reason=reason)
                actions.append(r["message"])
                held.add(c["symbol"])
                sectors.add(c["sector"])
            except simulation.SimError as e:
                errors.append(f"{c['name']}: {e}")

        summary = ("; ".join(actions) or "Keine Änderung: alle Positionen erfüllen die Halte-Regeln, kein passender Kauf.")
        if trigger:
            summary = f"Anlass: {trigger}. {summary}"
        try:
            simulation.note(f"Regel-Runde {started:%d.%m.%Y %H:%M}: {summary}" + (f" Abgelehnt: {'; '.join(errors)}" if errors else ""))
        except simulation.SimError:
            pass
        _record({"date": started.date().isoformat(), "started": started.isoformat(timespec="seconds"),
                 "finished": simulation._now().isoformat(timespec="seconds"), "running": False, "ok": True,
                 "trigger": trigger, "summary": summary, "model_name": "keine KI (feste Regeln)"})
        return actions


def main(trigger=None):
    database.init_db()
    simulation.init_sim_tables()
    if not simulation.any_market_open():
        print("Börsen geschlossen – keine Regel-Runde.")
        return 0
    if rulebook.problem():
        print(f"Regel-Runde angehalten. {rulebook.problem()}")
        return 1
    for a in run_round(trigger) or ["keine Änderung"]:
        print(a)
    return 0


if __name__ == "__main__":
    database.require()
    trig = sys.argv[sys.argv.index("--trigger") + 1] if "--trigger" in sys.argv else None
    sys.exit(main(trig))
