"""
The ways out of the app: a desktop notification and ntfy (set a topic under Sync -> Benachrichtigungen and subscribe to it
in the ntfy app; works while the phone app is closed, the server can be self-hosted). Whether something is sent at all is
decided in notifications.py.
"""
import logging
import shutil
import subprocess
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


def send_desktop(title, message):
    if not shutil.which("notify-send"):
        return False
    try:
        subprocess.Popen(["notify-send", "-a", "DepotLive", "--", title, message])
        return True
    except OSError as e:
        logger.warning(f"desktop notification failed: {e}")
        return False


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
