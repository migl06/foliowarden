#!/usr/bin/env bash
# DepotLive launcher: start/stop the local server (systemd user service) and open it in the browser.
#   depotlive.sh [open|start|stop|restart|status]
PORT="${DEPOTLIVE_PORT:-8642}"
URL="http://localhost:${PORT}"
UNIT="depotlive.service"

notify() { command -v notify-send >/dev/null && notify-send -a DepotLive -i "$(dirname "$(readlink -f "$0")")/frontend/public/icon.svg" "DepotLive" "$1"; }

wait_ready() {
  for _ in $(seq 1 60); do
    curl -s -o /dev/null "${URL}/api/settings" && return 0
    sleep 0.5
  done
  return 1
}

case "${1:-open}" in
  start)
    systemctl --user start "$UNIT" && wait_ready ;;
  stop)
    systemctl --user stop "$UNIT" && notify "DepotLive wurde beendet." ;;
  restart)
    systemctl --user restart "$UNIT" && wait_ready && notify "DepotLive wurde neu gestartet." ;;
  status)
    systemctl --user --no-pager status "$UNIT" ;;
  open|*)
    if ! systemctl --user is-active --quiet "$UNIT"; then
      notify "DepotLive startet …"
      systemctl --user start "$UNIT"
    fi
    if wait_ready; then
      xdg-open "$URL" >/dev/null 2>&1 &
    else
      notify "DepotLive konnte nicht gestartet werden. Details: journalctl --user -u depotlive"
      exit 1
    fi ;;
esac
