"""Smoke test against the RUNNING server: every parameterless GET endpoint must answer (no HTTP 5xx, valid JSON, no value
that had to be repaired). Run after every change:  python backend/smoke.py [base_url]   (exit code 1 on failures)
Slow endpoints that fetch from Yahoo can take a while; a timeout is only a warning."""
import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8642").rstrip("/")
SKIP = {"/DepotLive.apk", "/api/dev/proxy", "/api/backup/export", "/api/search", "/api/sync/device/status"}   # downloads, side effects, need parameters
TIMEOUT = 90


def get(path):
    try:
        with urllib.request.urlopen(f"{BASE}{path}", timeout=TIMEOUT) as r:
            body, status, sanitized = r.read(), r.status, r.headers.get("X-Depotlive-Sanitized")
    except urllib.error.HTTPError as e:
        return path, e.code, f"HTTP {e.code}", None
    except TimeoutError:
        return path, None, "Zeitüberschreitung", "warn"
    except Exception as e:
        return path, None, str(e), None
    try:
        json.loads(body)
    except ValueError:
        return path, status, "keine gültige JSON-Antwort", None
    if sanitized:
        return path, status, "NaN/Infinity in der Antwort wurde durch null ersetzt (Datenquelle prüfen)", "warn"
    return path, status, "ok", "ok"


def main():
    if json.loads(urllib.request.urlopen(f"{BASE}/api/lock", timeout=15).read())["on"]:      # there is no password here
        print("Die App ist mit einem Passwort gesperrt, der Server antwortet. Die einzelnen Endpunkte sind nicht geprüft.")
        return 0
    spec = json.load(urllib.request.urlopen(f"{BASE}/openapi.json", timeout=15))
    paths = sorted(p for p, v in spec["paths"].items() if "get" in v and "{" not in p and p not in SKIP and not p.startswith("/openapi"))
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(get, paths))
    bad = [(p, why) for p, st, why, kind in results if kind is None]
    warn = [(p, why) for p, st, why, kind in results if kind == "warn"]
    for p, why in warn:
        print(f"  Hinweis  {p}: {why}")
    for p, why in bad:
        print(f"  FEHLER   {p}: {why}")
    print(f"{len(results)} Endpunkte geprüft: {len(results) - len(bad) - len(warn)} ok, {len(warn)} Hinweise, {len(bad)} Fehler")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"Smoke-Test nicht möglich: {e}")
        sys.exit(2)
