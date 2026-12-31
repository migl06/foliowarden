"""
Sim-Depot watcher (no AI): every 15 minutes during trading hours it executes due stop-losses and moves the
trailing profit protection (simulation.tick) in both books. When a position newly reaches the target zone,
it starts an extra round (at most one per day and book): a Claude round for the AI agent, a rule round for the
control group. The same happens when a position the agent kept in the zone rises or falls back by some percentage
points (_recheck). Started by the systemd user timer foliowarden-simwatch.timer.
"""
import json
import os
import subprocess
import sys
from datetime import datetime

BACKEND = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BACKEND)

import backup_place  # noqa: E402
import database  # noqa: E402
import quiet  # noqa: E402
import rulebook  # noqa: E402
import safety  # noqa: E402
import simulation  # noqa: E402
import system  # noqa: E402


def _recheck(zone, state, looked_at):
    """zone: positions in the target zone plus those that were in it at the last check (a fall out of the
    zone is just what the agent is to be called for). Worth another look: they rose or fell back by
    review_step_pct percentage points since the last review (reference gain) or since their high since then.
    Returns the calls [(position, why)] and the new per-position state {key: {ref, peak}}. Pure arithmetic, no AI."""
    step = rulebook.require().engine["review_step_pct"]
    calls, out = [], {}
    for p in zone:
        key = f"{p['symbol']}:{p['opened_date']}"
        gain, s = p["gain_pct"], state.get(key)
        inside = "ZIEL_ERREICHT" in p["flags"]
        if s is None or looked_at:  # first sight, or a round has just looked at all positions
            if inside:
                out[key] = {"ref": gain, "peak": gain}
            continue
        s = {"ref": s["ref"], "peak": max(s["peak"], gain)}
        if gain >= s["ref"] + step:
            calls.append((p, f"weiter gestiegen auf {gain:+.1f} % (bei der letzten Prüfung {s['ref']:+.1f} %)"))
        elif s["peak"] - gain >= step and (inside or gain > 0):  # at a loss the agent could not sell anyway
            calls.append((p, f"{s['peak'] - gain:.1f} Prozentpunkte unter das Hoch von {s['peak']:+.1f} % zurückgefallen, jetzt {gain:+.1f} %"))
        out[key] = s
    return calls, out


def _zone_check(book, today):
    """Reason for an extra round, or None. Two causes, both only in the target zone and at most one extra round
    per day and book: (1) a position newly reached the zone; (2) a position the agent kept in the zone moved on
    (rose further or fell back from its high), see _recheck."""
    suffix = "" if book == "ki" else f"_{book}"
    with simulation.use_book(book):
        st = simulation.status(with_tick=False)
    if not st.get("run") or not st["run"]["active"]:
        return None
    seen = json.loads(database.get_setting(f"sim_zone_seen{suffix}", "") or "{}")
    extra = json.loads(database.get_setting(f"sim_extra_rounds{suffix}", "") or "{}")
    review = json.loads(database.get_setting(f"sim_zone_review{suffix}", "") or "{}")
    if review.get("run") != st["run"]["run_id"]:
        review = {"run": st["run"]["run_id"]}
    zone = [p for p in st["positions"] if "ZIEL_ERREICHT" in p["flags"]]
    tracked = [p for p in st["positions"] if p in zone or f"{p['symbol']}:{p['opened_date']}" in review.get("pos", {})]
    note_ts = st["notes"][0]["ts"] if st["notes"] else None  # every round ends with a journal entry
    calls, pos = _recheck(tracked, review.get("pos", {}), review.get("note_ts") != note_ts)
    new = [p for p in zone if f"{p['symbol']}:{p['opened_date']}" not in seen]
    calls = [(p, why) for p, why in calls if simulation.market_open(p["symbol"])]
    new = [p for p in new if simulation.market_open(p["symbol"])]
    blocked = extra.get(today, 0) >= 1 or (book == "ki" and (simulation._agent_info() or {}).get("running"))
    if blocked or not (new or calls):
        database.set_setting(f"sim_zone_review{suffix}", json.dumps({"run": review["run"], "note_ts": note_ts, "pos": pos}))
        return None
    for p in new + [c[0] for c in calls]:  # looked at now: the next call needs a fresh move
        key = f"{p['symbol']}:{p['opened_date']}"
        if p in zone:
            pos[key] = {"ref": p["gain_pct"], "peak": p["gain_pct"]}
        else:
            pos.pop(key, None)
    for p in new:
        seen[f"{p['symbol']}:{p['opened_date']}"] = today
    database.set_setting(f"sim_zone_seen{suffix}", json.dumps(seen))
    database.set_setting(f"sim_extra_rounds{suffix}", json.dumps({today: extra.get(today, 0) + 1}))
    database.set_setting(f"sim_zone_review{suffix}", json.dumps({"run": review["run"], "note_ts": note_ts, "pos": pos}))
    parts = []
    if new:
        parts.append("Zielzone erreicht: " + ", ".join(f"{p['name']} {p['gain_pct']:+.1f} %" for p in new))
    if calls:
        parts.append("Erneute Prüfung in der Zielzone: " + ", ".join(f"{p['name']} {why}" for p, why in calls))
    return " · ".join(parts)


def _spawn_live(*args):
    """A round of the real-money depot's own AI run, detached (like its own timer job); the simulation's jobs never wait for it."""
    system.start_detached([sys.executable, os.path.join(BACKEND, "sim_agent.py"), "--book", "live", *args],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _live_agent(today, now):
    """The real-money depot has its OWN AI run: same rules, same instructions, own decisions and own money. This starts its
    daily round (from the profile's time on, at most one attempt per day), continues one that hit the usage limit, and starts the extra rounds
    for its own positions. It only ever acts on the live book and never touches the simulation's rounds."""
    try:
        import broker
        if not broker.configured():
            return
        with simulation.use_book("live"):
            st = simulation.status(with_tick=False)
            running = (simulation._agent_info() or {}).get("running")
        if not st.get("run") or not st["run"]["active"] or running:
            return
        pending = json.loads(database.get_setting("sim_agent_retry_live", "") or "{}")
        if pending:
            if pending.get("date") != today or not simulation.any_market_open():
                database.set_setting("sim_agent_retry_live", "")
            elif now >= datetime.fromisoformat(pending["not_before"]):
                database.set_setting("sim_agent_retry_live", "")
                print("[live] Runde wird wiederholt")
                _spawn_live("--retry", *(["--trigger", pending["trigger"]] if pending.get("trigger") else []))
            return
        reason = _zone_check("live", today)
        if reason:
            print("[live]", reason)
            _spawn_live("--trigger", reason)
            return
        done = database.get_setting("sim_agent_regular_date_live", "") == today or database.get_setting("sim_live_round_tried", "") == today
        if not done and now.weekday() < 5 and (now.hour, now.minute) >= rulebook.round_time() and simulation.any_market_open(now):
            database.set_setting("sim_live_round_tried", today)
            print("[live] tägliche Runde des Echtgeld-Depots wird gestartet")
            _spawn_live()
    except Exception as e:   # the simulation's jobs must not depend on the broker
        print(f"[live] KI-Lauf nicht möglich: {e}")


def main():
    database.init_db()
    simulation.init_sim_tables()
    try:   # hourly backup + integrity check; the jobs below only write to the ledger while the data is sound
        res = safety.maintain()
        if not res["sim_ok"]:
            print("Sim angehalten, Datenprüfung schlägt an:\n  " + "\n  ".join(res["problems"]))
            return 1
    except Exception as e:
        print(f"Datenprüfung nicht möglich ({e}) – Sim läuft weiter")
    if rulebook.problem():
        print(f"Sim angehalten. {rulebook.problem()}")
        return 1
    for book in simulation.BOOKS:
        with simulation.use_book(book):
            for e in simulation.tick():
                d = e["data"] if isinstance(e["data"], dict) else json.loads(e["data"])
                print(f"[{book}] {e['kind']} {e['symbol']}: {d.get('reason')}")
    today = simulation._today().isoformat()
    _live_agent(today, datetime.now(simulation.BERLIN))
    reason = _zone_check("regel", today)
    if reason:
        import sim_bot
        print("[regel]", reason, "->", "; ".join(sim_bot.run_round(reason)) or "halten")
    pending = json.loads(database.get_setting("sim_agent_retry", "") or "{}")
    if pending:  # the AI round hit the Claude usage limit or failed: run it again once it is due
        if pending.get("date") != today or not simulation.any_market_open():
            database.set_setting("sim_agent_retry", "")
            print("[ki] Wiederholung verworfen: Handelsphase vorbei")
        elif datetime.now(simulation.BERLIN) >= datetime.fromisoformat(pending["not_before"]) and not (simulation._agent_info() or {}).get("running"):
            database.set_setting("sim_agent_retry", "")
            print("[ki] Runde wird wiederholt")
            cmd = [sys.executable, os.path.join(BACKEND, "sim_agent.py"), "--retry"] + (["--trigger", pending["trigger"]] if pending.get("trigger") else [])
            return subprocess.call(cmd)
        return 0  # still waiting: no new extra round into the same limit
    reason = _zone_check("ki", today)
    if reason:
        print("[ki]", reason)
        return subprocess.call([sys.executable, os.path.join(BACKEND, "sim_agent.py"), "--trigger", reason])
    return 0


if __name__ == "__main__":
    database.require()
    with quiet.watching():
        code = main()
    backup_place.finish(60)      # systemd ends what this service started together with it
    sys.exit(code)
