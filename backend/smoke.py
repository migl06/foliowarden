"""Smoke test against the RUNNING server: every parameterless GET endpoint must answer (no HTTP 5xx, valid JSON, no value
that had to be repaired). Run after every change:  python backend/smoke.py [base_url]   (exit code 1 on failures)
Slow endpoints that fetch from Yahoo can take a while; a timeout is only a warning."""
import json
import os
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n import t  # noqa: E402

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8642").rstrip("/")
SKIP = {"/api/dev/proxy", "/api/backup/export", "/api/search", "/api/sync/device/status"}   # downloads, side effects, need parameters
TIMEOUT = 90


def get(path):
    try:
        with urllib.request.urlopen(f"{BASE}{path}", timeout=TIMEOUT) as r:
            body, status, sanitized = r.read(), r.status, r.headers.get("X-Depotlive-Sanitized")
    except urllib.error.HTTPError as e:
        return path, e.code, f"HTTP {e.code}", None
    except TimeoutError:
        return path, None, t("check.smoke_timeout"), "warn"
    except Exception as e:
        return path, None, str(e), None
    try:
        json.loads(body)
    except ValueError:
        return path, status, t("check.smoke_json"), None
    if sanitized:
        return path, status, t("check.smoke_repaired"), "warn"
    return path, status, "ok", "ok"


def endpoints(spec):
    """The GET endpoints that answer without being told anything."""
    asks = lambda get: any(p.get("required") for p in get.get("parameters", ()))
    return sorted(p for p, v in spec["paths"].items() if "get" in v and "{" not in p and p not in SKIP and not p.startswith("/openapi") and not asks(v["get"]))


def main():
    if json.loads(urllib.request.urlopen(f"{BASE}/api/lock", timeout=15).read())["on"]:      # there is no password here
        print(t("check.smoke_locked"))
        return 0
    spec = json.load(urllib.request.urlopen(f"{BASE}/openapi.json", timeout=15))
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(get, endpoints(spec)))
    bad = [(p, why) for p, st, why, kind in results if kind is None]
    warn = [(p, why) for p, st, why, kind in results if kind == "warn"]
    for p, why in warn:
        print("  " + t("check.smoke_warn", path=p, why=why))
    for p, why in bad:
        print("  " + t("check.smoke_bad", path=p, why=why))
    print(t("check.smoke_sum", n=len(results), ok=len(results) - len(bad) - len(warn), warnings=len(warn), errors=len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(t("check.smoke_impossible", error=e))
        sys.exit(2)
