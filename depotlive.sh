#!/usr/bin/env bash
# FolioWarden launcher: start/stop the local server (systemd user service) and open it in the browser.
#   depotlive.sh [open|start|stop|restart|status|check|backup|install|uninstall|address|window]
#   restart: syntax/import check and tests first (a broken change never replaces the running server), backup, restart, smoke test.
#   check:   tests + data check (+ smoke test against the running server).
#   install: set up for this user (environment, interface, services, menu entry, icon); uninstall takes it back. --dry-run only shows.
#   address [name] / window [app|browser]: the name in the address and how the app opens.
#   backup:  data backup now (more: .venv/bin/python backend/safety.py list|restore <file>).
PORT="${DEPOTLIVE_PORT:-8642}"
URL="http://localhost:${PORT}"      # always works; the browser gets the chosen name (backend/launcher.py)
export DEPOTLIVE_PORT="$PORT"
UNIT="depotlive.service"
ROOT="$(dirname "$(readlink -f "$0")")"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY=python3           # before the first install
APP="$(sed -n 's/^ *"name": "\(.*\)",$/\1/p' "$ROOT/frontend/src/appname.json")"

notify() { command -v notify-send >/dev/null && notify-send -a "$APP" -i "$ROOT/frontend/public/icon.svg" "$APP" "$1"; }

wait_ready() {
  for _ in $(seq 1 60); do
    curl -s -o /dev/null "${URL}/api/settings" && return 0
    sleep 0.5
  done
  return 1
}

# Everything that must be fine before new code runs: it compiles, a running simulation has its rules, it imports, the offline tests pass.
preflight() {
  "$PY" -W ignore -m compileall -q "$ROOT/backend" "$ROOT/tests" >/dev/null || { echo "Syntaxfehler im Backend – nicht neu gestartet."; return 1; }
  "$PY" -W ignore "$ROOT/backend/safety.py" profile || { echo "Nicht neu gestartet."; return 1; }
  local tmp ok; tmp="$(mktemp -d)" || return 1      # an empty data folder: importing must not touch the real one
  (cd "$ROOT/backend" && DEPOTLIVE_HOME="$tmp" DEPOTLIVE_DB= DEPOTLIVE_PLAINTEXT=1 "$PY" -W ignore -c "import main") >/dev/null 2>&1; ok=$?
  rm -rf "$tmp"
  [ "$ok" = 0 ] || { echo "main.py lässt sich nicht importieren – nicht neu gestartet."; return 1; }
  (cd "$ROOT" && "$PY" -W ignore -m unittest discover -s tests -t . >/dev/null 2>&1) || { echo "Tests schlagen fehl (./depotlive.sh check) – nicht neu gestartet."; return 1; }
}

smoke() { "$PY" -W ignore "$ROOT/backend/smoke.py" "${URL}"; }

case "${1:-open}" in
  install|uninstall)
    "$PY" -W ignore "$ROOT/backend/install.py" "$@" ;;
  address|window)
    "$PY" -W ignore "$ROOT/backend/launcher.py" "$@" ;;
  check)
    (cd "$ROOT" && "$PY" -W ignore -m unittest discover -s tests -t . 2>&1 | tail -n 4) ; "$PY" -W ignore "$ROOT/backend/safety.py" check
    curl -s -o /dev/null "${URL}/api/settings" && smoke || echo "Server läuft nicht – Smoke-Test übersprungen." ;;
  backup)
    "$PY" -W ignore "$ROOT/backend/safety.py" backup ;;
  start)
    systemctl --user start "$UNIT" && wait_ready ;;
  stop)
    systemctl --user stop "$UNIT" && notify "$APP wurde beendet." ;;
  restart)
    preflight || { notify "Neustart abgebrochen: Prüfung fehlgeschlagen"; exit 1; }
    "$PY" -W ignore "$ROOT/backend/safety.py" backup >/dev/null
    systemctl --user restart "$UNIT" && wait_ready || { notify "$APP startet nicht. journalctl --user -u depotlive"; exit 1; }
    smoke && notify "$APP wurde neu gestartet." || notify "Neu gestartet, aber der Smoke-Test meldet Fehler." ;;
  status)
    systemctl --user --no-pager status "$UNIT" ;;
  open|*)
    if ! systemctl --user is-active --quiet "$UNIT"; then
      notify "$APP startet …"
      systemctl --user start "$UNIT"
    fi
    if wait_ready; then
      "$PY" -W ignore "$ROOT/backend/launcher.py" open
    else
      notify "$APP konnte nicht gestartet werden. Schon eingerichtet (./depotlive.sh install)? Details: journalctl --user -u depotlive"
      exit 1
    fi ;;
esac
