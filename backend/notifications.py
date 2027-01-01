"""What the user wants to be told, and how (port: frontend/src/local/notify.js - keep both in sync).

Nothing is on until the user switches it on. settings['notify_config']:
  {"updated_at": ts, "kinds": {"<kind>": {"on", "app", "system", "ntfy", "value"}}}
"app" is the bell with its pop-ups, "system" the notification of the computer or phone, "ntfy" the push of the ntfy app.
Data safety warnings are always shown in the app (banner); the kind "safety" only adds the other ways.
"""
import json
import logging
import re
from datetime import datetime

from database import get_connection, get_setting, set_setting
from i18n import Msg, as_data, msg, t
from watchlists import now_iso

logger = logging.getLogger(__name__)

KEY = "notify_config"
BACKUP_KEY = "notify_before"   # what was set before the switch to "off unless switched on"
WAYS = ("app", "system", "ntfy")
# kind -> default threshold (None: has none here; the weight limit is the setting alerts_max_weight)
KINDS = {"buy": None, "weight": None, "earnings": 1, "move": 6, "market": None, "broker": 7,
         "alarms": None, "ki_done": None, "ki_failed": None, "safety": None}
ANALYSIS_KINDS = ("buy", "weight", "earnings", "move", "market", "broker")   # found by the advisor's scheduled run
EVENT_TYPES = ("rule", "ki_done", "ki_failed")   # happened once: the advisor's run never resolves them
_TYPE_KIND = {"momentum_buy": "buy", "dip": "buy", "concentration": "weight", "earnings": "earnings", "move": "move",
              "market": "market", "broker": "broker", "rule": "alarms", "ki_done": "ki_done", "ki_failed": "ki_failed"}
_OLD_SETTINGS = ("alerts_enabled", "alerts_min_severity", "alerts_morning_time", "alerts_interval_hours", "alerts_window_start",
                 "alerts_window_end", "alerts_weekends", "alerts_max_weight", "ntfy_server", "ntfy_topic", "app_url")


def _entry(kind, raw):
    raw = raw if isinstance(raw, dict) else {}
    out = {"on": raw.get("on") is True}
    for way in WAYS:
        out[way] = bool(raw.get(way, way == "app"))
    if kind == "safety":
        out["app"] = False
    if KINDS[kind] is not None:
        try:
            value = float(raw.get("value"))
        except (TypeError, ValueError):
            value = 0
        out["value"] = value if value > 0 else KINDS[kind]
    out["on"] = out["on"] and any(out[w] for w in WAYS)
    return out


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def config():
    kinds = _stored().get("kinds") or {}
    return {k: _entry(k, kinds.get(k)) for k in KINDS}


def raw():
    """The stored form, for the sync with the phone."""
    return {"updated_at": _stored().get("updated_at") or "", "kinds": config()}


def _write(kinds, updated_at):
    set_setting(KEY, json.dumps({"updated_at": updated_at, "kinds": kinds}))


def save(changes):
    """Changes single kinds: {kind: {on?, app?, system?, ntfy?, value?}}. A kind that is switched on needs a way."""
    kinds = config()
    for kind, change in (changes or {}).items():
        if kind not in KINDS or not isinstance(change, dict):
            continue
        new = {**kinds[kind], **change}
        if change.get("on") is True and not any(new.get(w) for w in WAYS):
            new["system" if kind == "safety" else "app"] = True
        kinds[kind] = _entry(kind, new)
    _write(kinds, now_iso())
    return kinds


def merge(theirs):
    """Takes over the phone's choice if it is newer."""
    if isinstance(theirs, dict) and (theirs.get("updated_at") or "") > (_stored().get("updated_at") or ""):
        kinds = theirs.get("kinds") or {}
        _write({k: _entry(k, kinds.get(k)) for k in KINDS}, theirs["updated_at"])


def on(kind):
    return config()[kind]["on"]


def value(kind):
    return config()[kind]["value"]


def analysis_needed():
    cfg = config()
    return any(cfg[k]["on"] for k in ANALYSIS_KINDS)


def in_app():
    """False: no bell, no pop-ups, no card."""
    return any(c["on"] and c["app"] for c in config().values())


def kind_of(alert):
    return _TYPE_KIND.get(alert.get("type"))


def visible(alerts):
    cfg = config()
    return [a for a in alerts if (c := cfg.get(kind_of(a))) and c["on"] and c["app"]]


def migrate():
    """First start with these settings: remember what was set, then everything off. Own alarms stay, switched off.
    Their updated_at is kept, so that a device that migrates later doesn't undo an alarm switched on again meanwhile."""
    if get_setting(KEY, ""):
        return False
    import alert_rules
    data = alert_rules.load()
    armed = [r["id"] for r in data["rules"] if r.get("enabled", True)]
    old = {k: get_setting(k, "") for k in _OLD_SETTINGS if get_setting(k, "")}
    set_setting(BACKUP_KEY, json.dumps({"time": now_iso(), "settings": old, "armed_rules": armed}))
    for r in data["rules"]:
        r["enabled"] = False
    if armed:
        alert_rules.save(data)
    _write({k: _entry(k, None) for k in KINDS}, "")
    return True


# ---------------------------------------------------------------- sending

def deliver(kind, alerts):
    """Sends alerts ({title, message, priority}) of one kind on the chosen ways outside the app (max 5, then a summary).
    Returns the channels used."""
    cfg = config()[kind]
    if not cfg["on"] or not alerts:
        return []
    import applock
    import notifier
    out = applock.for_notification(alerts[:5])
    if len(alerts) > 5:
        out.append({"title": t("notice.more", n=len(alerts) - 5), "message": t("notice.more_text")})
    used = []
    for way, send in (("system", lambda a: notifier.send_desktop(a["title"], a["message"])),
                      ("ntfy", lambda a: notifier.send_ntfy(a["title"], a["message"], a.get("priority", 3), a.get("tags")))):
        if cfg[way] and any([send(a) for a in out]):
            used.append(way)
    return used


# The rounds of the AI report in German (sim_agent.py is frozen): "<book>, dd.mm. HH:MM: <text>"
_ROUND = re.compile(r"(\w+), (\d\d)\.(\d\d)\. (\d\d:\d\d): (.*)", re.S)
_ROUND_DONE = "Die Runde ist abgeschlossen."


def _round_text(kind, title, message):
    m = _ROUND.fullmatch(message)
    if not m or kind not in ("ki_done", "ki_failed"):
        return title, message
    day = {"date": f"{datetime.now().year}-{m[3]}-{m[2]}", "f": "short"}
    if kind == "ki_done" and m[5] == _ROUND_DONE:
        return msg("notice.ki_done"), msg("notice.ki_done_text", book=m[1], day=day, time={"date": m[4], "f": "time"})
    return msg("notice.ki_failed"), msg("notice.ki_failed_text", book=m[1], day=day, time={"date": m[4], "f": "time"}, text=m[5])


def event(kind, title, message, priority=3):
    """Something that happened once (a round of the AI): into the bell and out on the chosen ways."""
    cfg = config()[kind]
    if not cfg["on"]:
        return
    title, message = _round_text(kind, title, message)
    if cfg["app"]:
        import advisor
        advisor.init_alerts_table()
        now = datetime.now().isoformat(timespec="seconds")
        conn = get_connection()
        conn.execute("UPDATE alerts SET active = 0 WHERE type = ?", (kind,))   # only the latest one of a kind
        conn.execute("""INSERT INTO alerts (key, type, action, severity, title, message, evidence, data, created_at, updated_at)
                        VALUES (?,?,'INFO',?,?,?,'',?,?,?)""",
                     (f"{kind}:{now}", kind, "high" if priority >= 4 else "medium", title, message,
                      json.dumps({"i18n": {f: as_data(x) for f, x in (("title", title), ("message", message)) if isinstance(x, Msg)}}), now, now))
        conn.commit()
        conn.close()
    deliver(kind, [{"title": title, "message": message, "priority": priority}])
