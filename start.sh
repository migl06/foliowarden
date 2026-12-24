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
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
fi

echo "=========================================================="
echo "  🚀 FolioWarden Portfolio Tracker (Beispielbank & musterbroker)    "
echo "=========================================================="
echo "  💻 Lokal (Linux):   http://localhost:${PORT}"
echo "     oder:            $(python3 -c 'import sys; sys.path.insert(0, "backend"); import appconfig; print(appconfig.url(int(sys.argv[1])))' "$PORT")"
echo "=========================================================="
echo "Drücke STRG+C zum Beenden."
echo ""

cd backend
python3 -m uvicorn main:app --host 127.0.0.1 --port "$PORT" --reload
