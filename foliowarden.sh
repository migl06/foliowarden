#!/usr/bin/env bash
# FolioWarden launcher: start/stop the local server (systemd user service) and open it in the browser.
#   foliowarden.sh [open|start|stop|restart|status|check|backup|encrypt|decrypt|encryption|password|install|uninstall|address|window]
#   restart: syntax/import check and tests first (a broken change never replaces the running server), backup, restart, smoke test.
#   check:   tests + data check (+ smoke test against the running server).
#   install: set up for this user (environment, interface, services, menu entry, icon); uninstall takes it back. --dry-run only shows.
#   address [name] / window [app|browser]: the name in the address and how the app opens.
#   encrypt | decrypt:  encrypts an existing data folder or undoes it; stops the app and its timers meanwhile (backend/encrypt_data.py).
#   encryption [status|delete-plain|new-code|show <file>]
#   password [status|reset|off]: the optional password of the app; reset takes the recovery code (backend/applock.py).
#   backup:  data backup now (more: .venv/bin/python backend/safety.py list|restore <file>).
PORT="${DEPOTLIVE_PORT:-8642}"
URL="http://localhost:${PORT}"      # always works; the browser gets the chosen name (backend/launcher.py)
export DEPOTLIVE_PORT="$PORT"
UNIT="foliowarden.service"
OLD_UNIT="depotlive.service"        # the former name: a set-up stays under it until `install` has taken it over, never both
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
if [ -e "$UNITS/$OLD_UNIT" ] || [ -L "$UNITS/$OLD_UNIT" ]; then
  UNIT="$OLD_UNIT"
fi
ROOT="$(dirname "$(readlink -f "$0")")"
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY=python3           # before the first install
# a text of frontend/src/locales in the user's language: say <key> [name=value …]
say() { "$PY" -W ignore "$ROOT/backend/i18n.py" "$@" 2>/dev/null || echo "Message $1 unavailable: is Python 3.12 or newer installed?"; }
command -v "$PY" >/dev/null || echo "python3 is missing. Install Python 3.12 or newer, then run ./foliowarden.sh install" >&2
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  case "${1:-open}" in install|uninstall) ;; *) echo "Not set up yet (no .venv). Run: ./foliowarden.sh install" >&2 ;; esac
fi
if [ "$UNIT" = "$OLD_UNIT" ]; then
  case "${1:-open}" in install|uninstall) ;; *) say run.old_names >&2 ;; esac
fi
APP="$(sed -n 's/^ *"name": "\(.*\)",$/\1/p' "$ROOT/frontend/src/appname.json")"

notify() { command -v notify-send >/dev/null && notify-send -a "$APP" -i "$ROOT/frontend/public/icon.svg" "$APP" "$1"; }
fail() { echo "$1" >&2; notify "$1"; }      # also in the terminal: there may be no desktop to show it

wait_ready() {
  for _ in $(seq 1 60); do
    curl -s -o /dev/null "${URL}/api/settings" && return 0
    sleep 0.5
  done
  return 1
}

# Everything that must be fine before new code runs: it compiles, a running simulation has its rules, it imports, the offline tests pass.
preflight() {
  "$PY" -W ignore -m compileall -q "$ROOT/backend" "$ROOT/tests" >/dev/null || { say run.syntax; return 1; }
  "$PY" -W ignore "$ROOT/backend/safety.py" profile || { say run.not_restarted; return 1; }
  local tmp ok; tmp="$(mktemp -d)" || return 1      # an empty data folder: importing must not touch the real one
  (cd "$ROOT/backend" && DEPOTLIVE_HOME="$tmp" DEPOTLIVE_DB= DEPOTLIVE_PLAINTEXT=1 "$PY" -W ignore -c "import main") >/dev/null 2>&1; ok=$?
  rm -rf "$tmp"
  [ "$ok" = 0 ] || { say run.no_import; return 1; }
  (cd "$ROOT" && "$PY" -W ignore -m unittest discover -s tests -t . >/dev/null 2>&1) || { say run.tests_fail; return 1; }
}

# Stops the app and its timers for a command and starts exactly those again, whatever happens. A round that is running is not stopped.
RESTED=()      # not local: the trap runs after the function is gone
wake_up() {
  local u back=()
  for u in "${RESTED[@]}"; do [[ "$u" == *-wake-* ]] || back+=("$u"); done
  [ "${#back[@]}" = 0 ] || systemctl --user start "${back[@]}"
  # single wake-ups vanish when stopped: they are planned anew
  for u in "${back[@]}"; do
    [[ "$u" != *-wake.timer ]] || systemctl --user start --no-block "${u%.timer}.service"
  done
}
at_rest() {
  mapfile -t RESTED < <(systemctl --user list-units --plain --no-legend --state=active "foliowarden*.timer" "depotlive*.timer" "$UNIT" | awk '{print $1}')
  trap wake_up EXIT
  [ "${#RESTED[@]}" = 0 ] || systemctl --user stop "${RESTED[@]}"
  "$@"
}

smoke() { "$PY" -W ignore "$ROOT/backend/smoke.py" "${URL}"; }

case "${1:-open}" in
  install|uninstall)
    "$PY" -W ignore "$ROOT/backend/install.py" "$@" ;;
  address|window)
    "$PY" -W ignore "$ROOT/backend/launcher.py" "$@" ;;
  check)
    (cd "$ROOT" && "$PY" -W ignore -m unittest discover -s tests -t . 2>&1 | tail -n 4) ; "$PY" -W ignore "$ROOT/backend/safety.py" check
    curl -s -o /dev/null "${URL}/api/settings" && smoke || say run.no_server ;;
  backup)
    "$PY" -W ignore "$ROOT/backend/safety.py" backup ;;
  encrypt|decrypt)
    at_rest "$PY" -W ignore "$ROOT/backend/encrypt_data.py" "$1" ;;
  encryption)
    "$PY" -W ignore "$ROOT/backend/encrypt_data.py" "${@:2}" ;;
  password)
    "$PY" -W ignore "$ROOT/backend/applock.py" "${@:2}" ;;
  start)
    systemctl --user start "$UNIT" && wait_ready ;;
  stop)
    systemctl --user stop "$UNIT" && notify "$(say run.stopped)" ;;
  restart)
    preflight || { notify "$(say run.aborted)"; exit 1; }
    "$PY" -W ignore "$ROOT/backend/safety.py" backup >/dev/null
    systemctl --user restart "$UNIT" && wait_ready || { fail "$(say run.no_start unit="$UNIT")"; exit 1; }
    smoke && notify "$(say run.restarted)" || notify "$(say run.smoke_failed)" ;;
  status)
    systemctl --user --no-pager status "$UNIT" ;;
  open|*)
    if ! systemctl --user is-active --quiet "$UNIT"; then
      notify "$(say run.starting)"
      systemctl --user start "$UNIT"
    fi
    if wait_ready; then
      "$PY" -W ignore "$ROOT/backend/launcher.py" open
    else
      fail "$(say run.open_failed unit="$UNIT")"
      exit 1
    fi ;;
esac
