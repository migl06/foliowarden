#!/usr/bin/env bash
# FolioWarden Startup Script

cd "$(dirname "$0")"
PORT="${DEPOTLIVE_PORT:-8642}"
export DEPOTLIVE_PORT="$PORT"

# Activate Python Virtual Environment
if [ -d ".venv" ]; then
    source .venv/bin/activate
else
    echo "Virtual environment .venv not found. Creating..."
    python3 -m venv .venv || echo "Could not create .venv. Is Python 3.12 or newer with the venv module installed?" >&2
    source .venv/bin/activate
    pip install -r requirements.txt || echo "Installing the Python packages failed (messages above)." >&2
fi

# a text of frontend/src/locales in the user's language
say() { python3 -W ignore backend/i18n.py "$@" 2>/dev/null || echo "Message $1 unavailable: is Python 3.12 or newer installed?"; }

echo "=========================================================="
echo "  🚀 FolioWarden Portfolio Tracker                          "
echo "=========================================================="
printf '  💻 %-18s %s\n' "$(say run.local)" "http://localhost:${PORT}"
printf '     %-18s %s\n' "$(say run.or)" "$(python3 -c 'import sys; sys.path.insert(0, "backend"); import appconfig; print(appconfig.url(int(sys.argv[1])))' "$PORT")"
echo "=========================================================="
say run.ctrl_c
echo ""

cd backend
python3 -m uvicorn main:app --host 127.0.0.1 --port "$PORT" --reload
