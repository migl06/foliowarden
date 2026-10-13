#!/usr/bin/env bash
# DepotLive Startup Script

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
echo "  🚀 DepotLive Portfolio Tracker (Beispielbank & musterbroker)    "
echo "=========================================================="
echo "  💻 Lokal (Linux):   http://localhost:${PORT}"
echo "  📱 Smartphone WLAN: http://198.51.100.10:${PORT}"
echo "  🌐 Tailscale:       http://203.0.113.100:${PORT}"
echo "=========================================================="
echo "Drücke STRG+C zum Beenden."
echo ""

cd backend
python3 -m uvicorn main:app --host 0.0.0.0 --port "$PORT" --reload
