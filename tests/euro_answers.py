"""Every answer of the depot's own pages for the invented depot on a fixed day, as a checksum: in euro the choice of a currency
(#74) must not change a single figure. tests/test_converted.py compares them with euro_answers.json, which was written with the
code from before the views converted:

    python tests/euro_answers.py [--full]      prints them, --full the answers themselves

A figure that changes on purpose needs a new file and a reason; never write one to make a test green."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATHS = ["/api/portfolio", "/api/portfolio?broker=Sample%20Broker", "/api/portfolio/analytics", "/api/portfolio/analysis", "/api/portfolio/history",
         "/api/portfolio/history?range=1D", "/api/portfolio/history?range=1W", "/api/portfolio/history?range=1M", "/api/portfolio/history/brokers",
         "/api/portfolio/stats", "/api/portfolio/closed-trades", "/api/portfolio/benchmark?id=sp500", "/api/portfolio/benchmark?id=msci_world",
         "/api/portfolio/benchmark?id=real", "/api/transactions?all=true", "/api/costs/yearly", "/api/watchlists", "/api/tax/summary", "/api/tax/yearly",
         "/api/tax/lots", "/api/advisor", "/api/portfolio/health-check", "/api/alerts", "/api/alert-rules", "/api/search?q=Demo",
         "/api/stock-analysis/AAA?period=1y", "/api/market/hot-stocks", "/api/analysts/radar", "/api/swing-trades", "/api/currency/rate"]
CLOCK = {"updated", "time", "updated_at", "added_at", "created_at", "generated_at", "next_run", "id", "refreshing"}      # the moment of the run
INSIDE = r"""
import asyncio, json, socket, sys
root, home, paths, clock = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), set(json.loads(sys.argv[4]))
runner = asyncio.Runner()
runner.get_loop()     # Windows connects the loop to itself while making it, so before the network goes away
def no(*a, **k): raise OSError("no network in this test")
socket.socket.connect = socket.getaddrinfo = no
import curl_cffi.requests
curl_cffi.requests.Session.request = no
sys.path[:0] = [root + "/backend"]
import demo
assert demo.main(["--home", home]) == 0
import main, market_data, yfinance
import database
main.advisor.init_alerts_table()
row = {"symbol": "NRTH.DEMO", "name": "Northlight Energy (Demo)", "weight": 20.0, "value": 3500.5, "fund": False, "features": {"uptrend": True},
       "momentum_rank_pct": 80, "unrealized_gain": 700.25, "tax_if_sold": 184.69, "history_3y": None, "earnings_date": None}
database.set_setting("advisor_last_result", json.dumps({"holdings": [row], "candidates": [], "total_value": 17000.0}))
yfinance.screen = lambda *a, **k: {"quotes": []}
yfinance.Tickers = lambda names: type("T", (), {"tickers": {n: yfinance.Ticker(n) for n in names.split()}})()
def plain(x):
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items() if k not in clock}
    return [plain(v) for v in x] if isinstance(x, list) else round(x, 6) + 0.0 if isinstance(x, float) else x
async def get(path):
    path, _, query = path.partition("?")
    sent = []
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
             "query_string": query.encode(), "headers": [(b"host", b"localhost")], "client": ("127.0.0.1", 1), "server": ("localhost", 80)}
    asked = [{"type": "http.request", "body": b"", "more_body": False}]
    async def receive():
        return asked.pop() if asked else await asyncio.sleep(60)
    async def send(message):
        sent.append(message)
    await main.app(scope, receive, send)
    body = b"".join(m.get("body", b"") for m in sent)
    return [sent[0]["status"], plain(json.loads(body))]
print("\n" + json.dumps({p: runner.run(get(p)) for p in paths}, ensure_ascii=False))
"""


def answers(root=ROOT, prepare="", paths=PATHS):
    """{path: [status, answer]}; `prepare` runs after the depot was created."""
    with tempfile.TemporaryDirectory(prefix="depotlive-euro-") as folder:
        with open(os.path.join(ROOT, "tools", "demo_world.py"), encoding="utf-8") as src, \
                open(os.path.join(folder, "sitecustomize.py"), "w", encoding="utf-8") as out:
            out.write(src.read())
        env = {**os.environ, "PYTHONPATH": folder, "FOLIO_DEMO_NOW": "2026-12-22T16:30:00", "TZ": "Europe/Berlin", "LC_ALL": "de_DE.UTF-8", "LANG": "de_DE.UTF-8",
               "HOME": folder, "DEPOTLIVE_HOME": os.path.join(folder, "other"), "DEPOTLIVE_DB": os.path.join(folder, "other.db")}
        code = INSIDE.replace("def plain(", prepare + "\ndef plain(")
        res = subprocess.run([sys.executable, "-W", "ignore", "-c", code, root, os.path.join(folder, "demo"), json.dumps(paths), json.dumps(sorted(CLOCK))],
                             cwd=folder, env=env, capture_output=True, text=True, timeout=600)
        if res.returncode:
            raise AssertionError(res.stderr[-4000:])
        return json.loads(res.stdout.rsplit("\n", 2)[-2])


def checksums(found):
    return {p: hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest()[:16] for p, a in found.items()}


if __name__ == "__main__":
    root = next((a for a in sys.argv[1:] if not a.startswith("-")), ROOT)
    found = answers(root)
    print(json.dumps(found if "--full" in sys.argv else checksums(found), ensure_ascii=False, indent=1))
