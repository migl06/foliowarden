"""
Push notifications for advisor alerts.

- In-app: always (alerts table, polled by the frontend, shown as toast/system notification).
- ntfy: opt-in. Set a topic under Sync -> Benachrichtigungen and subscribe to it in the ntfy app
  (Android/iOS). Works while the phone app is closed. The server can be self-hosted.
"""
import logging
import requests

from database import get_setting

logger = logging.getLogger(__name__)

ACTION_LABEL = {"BUY": "Kaufen", "SELL": "Verkaufen", "REDUCE": "Reduzieren", "SWAP": "Tauschen", "INFO": "Info"}
NTFY_PRIORITY = {"info": 3, "medium": 4, "high": 5}


def _ntfy_target():
    from advisor import setting
    topic = (setting("ntfy_topic") or "").strip()
    server = (setting("ntfy_server") or "https://ntfy.sh").rstrip("/")
    return (server, topic) if topic else (None, None)


def send_ntfy(title, message, priority=3, tags=None):
    server, topic = _ntfy_target()
    if not topic:
        return False
    # JSON publishing keeps umlauts/emoji intact (HTTP headers would not)
    body = {"topic": topic, "title": title, "message": message, "priority": priority}
    if tags:
        body["tags"] = tags
    click = get_setting("app_url", "")
    if click:
        body["click"] = click
    try:
        r = requests.post(server, json=body, timeout=10)
        r.raise_for_status()
        return True
    except Exception as e:
        logger.warning(f"ntfy push failed: {e}")
        return False


def notify_alerts(alerts):
    """Send one push per alert (max 5, then a summary). Returns the channels used."""
    channels = ["app"]
    server, topic = _ntfy_target()
    if not topic or not alerts:
        return channels
    ordered = sorted(alerts, key=lambda a: {"high": 0, "medium": 1, "info": 2}[a["severity"]])
    ok = False
    for a in ordered[:5]:
        ok |= send_ntfy(f"{ACTION_LABEL.get(a['action'], 'Info')}: {a['title']}", a["message"], NTFY_PRIORITY[a["severity"]])
    if len(ordered) > 5:
        ok |= send_ntfy(f"DepotLive: {len(ordered) - 5} weitere Hinweise", "Details in der App unter Dashboard → Signale.")
    if ok:
        channels.append("ntfy")
    return channels
