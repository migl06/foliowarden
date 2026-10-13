import os
import asyncio
import socket
from typing import Any, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks, UploadFile, File, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from pdf_parser import import_pdf_document, scan_and_import_pdf_directory

from database import (
    init_db, get_positions, get_position_by_id, save_position,
    delete_position, clear_all_positions, get_transactions,
    get_setting, set_setting, get_latest_sync_logs
)
from market_data import (
    fetch_live_quote, update_all_positions_quotes, resolve_symbol_from_isin,
    get_stock_analysis, get_portfolio_analysis, search_stocks, get_analyst_radar,
    get_swing_trades_radar, get_portfolio_health_check
)
from trade_history import calculate_closed_trades
from analytics import (
    get_portfolio_analytics, get_portfolio_dividends, get_portfolio_structuring,
    calculate_all_time_profit
)
from autosync import (
    SYNC_STATE, run_ing_autosync, confirm_ing_2fa, submit_ing_2fa, cancel_ing_sync,
    run_musterbroker_autosync, submit_musterbroker_2fa, cancel_musterbroker_sync
)
from history import get_portfolio_history, get_portfolio_stats
from scheduler import background_sync_worker, advisor_worker, next_advisor_run
import advisor
import backtest

class CodeSubmit(BaseModel):
    code: str

PORT = int(os.environ.get("DEPOTLIVE_PORT", "8642"))

app = FastAPI(title="DepotLive API", description="Live Portfolio Tracker für Beispielbank und musterbroker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    init_db()
    advisor.init_alerts_table()
    # Start background schedulers (price sync + advisor/alerts)
    asyncio.create_task(background_sync_worker())
    asyncio.create_task(advisor_worker())
    if AUTO_EXIT:
        asyncio.create_task(auto_exit_watcher())


# ---------------------------------------------------------------- auto exit when the last browser tab closes

AUTO_EXIT = os.environ.get("DEPOTLIVE_AUTO_EXIT", "0") == "1"
TAB_TIMEOUT_S = 180      # background tabs may be throttled to ~1 heartbeat/minute
EXIT_GRACE_S = 20        # survives a page reload
_TABS: dict = {}
_TABS_SEEN = {"any": False, "empty_since": None}


@app.post("/api/heartbeat")
async def heartbeat(request: Request):
    import time
    try:
        data = await request.json()
    except Exception:
        data = {}
    tab = str(data.get("id") or "")[:64]
    if tab:
        if data.get("bye"):
            _TABS.pop(tab, None)
        else:
            _TABS[tab] = time.time()
            _TABS_SEEN["any"] = True
    return {"tabs": len(_TABS)}


async def auto_exit_watcher():
    """Stops the server once every DepotLive tab has been closed (only after a tab was open at all)."""
    import time
    import signal
    import logging
    while True:
        await asyncio.sleep(5)
        now = time.time()
        for k, t in list(_TABS.items()):
            if now - t > TAB_TIMEOUT_S:
                _TABS.pop(k, None)
        if not _TABS_SEEN["any"] or _TABS:
            _TABS_SEEN["empty_since"] = None
            continue
        if _TABS_SEEN["empty_since"] is None:
            _TABS_SEEN["empty_since"] = now
        elif now - _TABS_SEEN["empty_since"] >= EXIT_GRACE_S:
            logging.getLogger(__name__).info("Alle DepotLive-Tabs geschlossen – beende Server.")
            os.kill(os.getpid(), signal.SIGTERM)
            return

# Pydantic Schemas
class PositionCreate(BaseModel):
    broker: str # "Beispielbank" or "musterbroker"
    isin: str
    symbol: Optional[str] = ""
    wkn: Optional[str] = ""
    name: str
    shares: float
    buy_price: float

class PositionUpdate(BaseModel):
    broker: Optional[str] = None
    shares: Optional[float] = None
    buy_price: Optional[float] = None
    name: Optional[str] = None
    symbol: Optional[str] = None

class SettingsUpdate(BaseModel):
    sync_mode: str # "manual", "15m", "1h", "4h"
    bank_user: Optional[str] = None
    mb_user: Optional[str] = None

def calculate_portfolio_summary(positions, broker=None):
    total_value = 0.0
    total_cost = 0.0
    total_day_change_amount = 0.0
    
    by_broker = {
        "Beispielbank": {"value": 0.0, "cost": 0.0, "profit_loss": 0.0, "count": 0},
        "musterbroker": {"value": 0.0, "cost": 0.0, "profit_loss": 0.0, "count": 0}
    }

    enriched_positions = []
    
    for pos in positions:
        shares = float(pos.get("shares", 0.0))
        buy_price = float(pos.get("buy_price", 0.0))
        current_price = float(pos.get("current_price") or buy_price)
        day_change_percent = float(pos.get("day_change_percent") or 0.0)
        day_change_amount = float(pos.get("day_change_amount") or 0.0)
        
        pos_cost = round(shares * buy_price, 2)
        pos_value = round(shares * current_price, 2)
        pos_pl_amount = round(pos_value - pos_cost, 2)
        pos_pl_percent = round(((current_price - buy_price) / buy_price) * 100, 2) if buy_price > 0 else 0.0
        pos_day_change_total = round(shares * day_change_amount, 2)

        total_value += pos_value
        total_cost += pos_cost
        total_day_change_amount += pos_day_change_total

        broker_name = pos.get("broker", "Beispielbank")
        if broker_name not in by_broker:
            by_broker[broker_name] = {"value": 0.0, "cost": 0.0, "profit_loss": 0.0, "count": 0}
        
        by_broker[broker_name]["value"] += pos_value
        by_broker[broker_name]["cost"] += pos_cost
        by_broker[broker_name]["profit_loss"] += pos_pl_amount
        by_broker[broker_name]["count"] += 1

        enriched_pos = dict(pos)
        enriched_pos.update({
            "total_cost": pos_cost,
            "total_value": pos_value,
            "profit_loss_amount": pos_pl_amount,
            "profit_loss_percent": pos_pl_percent,
            "day_change_total": pos_day_change_total
        })
        enriched_positions.append(enriched_pos)

    # Calculate portfolio weights
    for pos in enriched_positions:
        pos["weight"] = round((pos["total_value"] / total_value * 100), 1) if total_value > 0 else 0.0

    total_profit_loss = round(total_value - total_cost, 2)
    total_profit_loss_percent = round((total_profit_loss / total_cost * 100), 2) if total_cost > 0 else 0.0
    total_day_change_percent = round((total_day_change_amount / (total_value - total_day_change_amount) * 100), 2) if (total_value - total_day_change_amount) > 0 else 0.0

    # Round broker summaries
    for b in by_broker:
        by_broker[b]["value"] = round(by_broker[b]["value"], 2)
        by_broker[b]["cost"] = round(by_broker[b]["cost"], 2)
        by_broker[b]["profit_loss"] = round(by_broker[b]["profit_loss"], 2)
        cost = by_broker[b]["cost"]
        by_broker[b]["profit_loss_percent"] = round((by_broker[b]["profit_loss"] / cost * 100), 2) if cost > 0 else 0.0

    # All-time and dividend metrics
    all_time = calculate_all_time_profit(positions, broker=broker)
    dividends = get_portfolio_dividends(positions)

    summary = {
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "total_profit_loss": total_profit_loss,
        "total_profit_loss_percent": total_profit_loss_percent,
        "unrealized_profit": total_profit_loss,
        "realized_profit": all_time["realized_profit"],
        "total_realized_profit": all_time["realized_profit"],
        "all_time_profit": all_time["all_time_profit"],
        "all_time_profit_percent": all_time["all_time_return_percent"],
        "all_time_return_percent": all_time["all_time_return_percent"],
        "annual_dividends": dividends["annual_dividend_income"],
        "day_change_amount": round(total_day_change_amount, 2),
        "day_change_percent": total_day_change_percent,
        "by_broker": by_broker
    }

    return {"summary": summary, "positions": enriched_positions}

@app.get("/api/portfolio")
def get_portfolio(broker: Optional[str] = None):
    positions = get_positions(broker=broker)
    return calculate_portfolio_summary(positions, broker=broker)

@app.get("/api/portfolio/analytics")
def get_portfolio_analytics_endpoint(broker: Optional[str] = None):
    return get_portfolio_analytics(broker=broker)

@app.post("/api/portfolio/refresh-prices")
def refresh_portfolio_prices():
    update_all_positions_quotes(force=True)
    positions = get_positions()
    return calculate_portfolio_summary(positions)

@app.get("/api/search")
def search_endpoint(q: str = "", limit: int = 10):
    if not q or not q.strip():
        return {"results": []}
    return {"results": search_stocks(q.strip(), limit=limit)}

@app.get("/api/analysts/radar")
def analyst_radar_endpoint():
    return {"radar": get_analyst_radar()}

@app.get("/api/swing-trades")
def swing_trades_endpoint():
    return {"swings": get_swing_trades_radar()}

@app.get("/api/stock-analysis/{symbol_or_isin}")
def get_single_stock_analysis(symbol_or_isin: str, period: str = "1mo"):
    data = get_stock_analysis(symbol_or_isin, period=period)
    if not data:
        raise HTTPException(status_code=404, detail="Aktie konnte nicht geladen werden")
    return data

@app.get("/api/portfolio/analysis")
def get_portfolio_analysis_summary():
    return get_portfolio_analysis()

@app.get("/api/portfolio/health-check")
def get_portfolio_health_check_summary():
    return get_portfolio_health_check()

@app.post("/api/positions")
def create_position(pos: PositionCreate):
    isin = pos.isin.strip().upper()
    symbol = pos.symbol.strip() if pos.symbol else (resolve_symbol_from_isin(isin) or isin)
    
    quote = fetch_live_quote(symbol or isin, force_refresh=True)
    current_price = quote["price"] if quote else pos.buy_price
    day_change_percent = quote["day_change_percent"] if quote else 0.0
    day_change_amount = quote["day_change_amount"] if quote else 0.0

    save_position({
        "broker": pos.broker,
        "symbol": symbol,
        "isin": isin,
        "wkn": pos.wkn or "",
        "name": pos.name,
        "shares": pos.shares,
        "buy_price": pos.buy_price,
        "current_price": current_price,
        "day_change_percent": day_change_percent,
        "day_change_amount": day_change_amount,
        "currency": "EUR"
    })
    return {"success": True, "message": "Position erfolgreich angelegt"}

@app.put("/api/positions/{position_id}")
def update_position(position_id: int, update: PositionUpdate):
    pos = get_position_by_id(position_id)
    if not pos:
        raise HTTPException(status_code=404, detail="Position nicht gefunden")
    
    if update.broker is not None:
        pos["broker"] = update.broker
    if update.shares is not None:
        pos["shares"] = update.shares
    if update.buy_price is not None:
        pos["buy_price"] = update.buy_price
    if update.name is not None:
        pos["name"] = update.name
    if update.symbol is not None:
        pos["symbol"] = update.symbol

    save_position(pos)
    return {"success": True, "message": "Position aktualisiert"}

@app.delete("/api/positions/{position_id}")
def remove_position(position_id: int):
    delete_position(position_id)
    return {"success": True, "message": "Position gelöscht"}

@app.post("/api/positions/clear-all")
def clear_portfolio():
    clear_all_positions()
    return {"success": True, "message": "Portfolio geleert"}

@app.post("/api/positions/reset-demo")
def reset_demo_portfolio():
    clear_all_positions()
    from database import init_db
    init_db()
    return {"success": True, "message": "Demo-Daten wiederhergestellt"}

@app.get("/api/transactions")
def list_transactions(broker: Optional[str] = None):
    return get_transactions(broker=broker, limit=500)

@app.post("/api/transactions/upload-pdf")
async def upload_pdf_transactions(files: list[UploadFile] = File(...)):
    """
    Imports historical broker Wertpapierabrechnung PDFs (Beispielbank, musterbroker, etc.)
    """
    upload_dir = os.path.join(os.path.dirname(__file__), "..", "pdf_uploads")
    os.makedirs(upload_dir, exist_ok=True)
    
    results = []
    total_imported = 0
    for file in files:
        if not file.filename.lower().endswith(".pdf"):
            results.append({"filename": file.filename, "success": False, "message": "Nur PDF-Dateien werden unterstützt."})
            continue
        try:
            content = await file.read()
            # Save copy to disk for safety & archive
            save_path = os.path.join(upload_dir, file.filename)
            with open(save_path, "wb") as f:
                f.write(content)
            
            res = import_pdf_document(content, filename=file.filename)
            results.append(res)
            if res.get("success"):
                total_imported += res.get("count", 0)
        except Exception as e:
            results.append({"filename": file.filename, "success": False, "message": f"Fehler beim Verarbeiten: {e}"})

    return {
        "success": total_imported > 0 or any(r.get("success") for r in results),
        "total_files": len(files),
        "imported_count": total_imported,
        "results": results
    }

@app.post("/api/transactions/scan-pdf-folder")
def scan_pdf_folder():
    upload_dir = os.path.join(os.path.dirname(__file__), "..", "pdf_uploads")
    return scan_and_import_pdf_directory(upload_dir)

@app.get("/api/portfolio/closed-trades")
def get_closed_trades(broker: Optional[str] = None):
    return calculate_closed_trades(broker=broker)

# AutoSync Endpoints
@app.get("/api/sync/status")
def get_sync_status():
    return {
        "state": SYNC_STATE,
        "logs": get_latest_sync_logs(10),
        "settings": {
            "sync_mode": get_setting("sync_mode", "manual"),
            "bank_last_sync": get_setting("bank_last_sync", "Nie")
        }
    }

class BrokerTriggerRequest(BaseModel):
    user: Optional[str] = None
    pin: Optional[str] = None
    postbox_from: Optional[str] = None  # dd.mm.yyyy, Startdatum für den Postbox-Download
    fints_product_id: Optional[str] = None  # optionale FinTS-Produkt-ID (Beispielbank)

@app.post("/api/sync/bank/trigger")
def trigger_ing_sync(background_tasks: BackgroundTasks, body: Optional[BrokerTriggerRequest] = None):
    user = (body.user if body and body.user else None) or get_setting("bank_user", "")
    pin = body.pin if body and body.pin else None
    if user:
        set_setting("bank_user", user)
    product_id = (body.fints_product_id if body and body.fints_product_id else None) or get_setting("fints_product_id", "")
    if body and body.fints_product_id is not None:
        set_setting("fints_product_id", body.fints_product_id)
    # PIN is strictly kept in memory and never persisted
    background_tasks.add_task(run_ing_autosync, user, pin, product_id)
    return {"success": True, "message": "Beispielbank Synchronisation gestartet."}

@app.post("/api/sync/bank/confirm-2fa")
def confirm_ing():
    success = confirm_ing_2fa()
    return {"success": success}

@app.post("/api/sync/bank/submit-2fa")
def submit_ing_code(body: CodeSubmit):
    success = submit_ing_2fa(body.code)
    return {"success": success}

@app.post("/api/sync/bank/cancel")
def cancel_ing():
    cancel_ing_sync()
    return {"success": True}

@app.post("/api/sync/musterbroker/trigger")
def trigger_musterbroker_sync(background_tasks: BackgroundTasks, body: Optional[BrokerTriggerRequest] = None):
    phone = (body.user if body and body.user else None) or get_setting("mb_user", "")
    pin = body.pin if body and body.pin else None
    if phone:
        set_setting("mb_user", phone)
    # PIN is strictly kept in memory and never persisted
    postbox_from = (body.postbox_from if body and body.postbox_from else None) or get_setting("mb_postbox_from", "01.01.2020")
    set_setting("mb_postbox_from", postbox_from)
    background_tasks.add_task(run_musterbroker_autosync, phone, pin, postbox_from)
    return {"success": True, "message": "musterbroker Synchronisation gestartet. Warte auf SMS-TAN..."}

@app.post("/api/sync/musterbroker/submit-2fa")
def submit_tp_code(body: CodeSubmit):
    success = submit_musterbroker_2fa(body.code)
    return {"success": success}

@app.post("/api/sync/musterbroker/cancel")
def cancel_tp():
    cancel_musterbroker_sync()
    return {"success": True}

@app.get("/api/settings")
def get_app_settings():
    return {
        "sync_mode": get_setting("sync_mode", "manual"),
        "bank_user": get_setting("bank_user", ""),
        "bank_configured": get_setting("bank_configured", "false"),
        "bank_last_sync": get_setting("bank_last_sync", "Nie"),
        "mb_user": get_setting("mb_user", ""),
        "mb_last_sync": get_setting("mb_last_sync", "Nie"),
        "mb_postbox_from": get_setting("mb_postbox_from", "01.01.2020"),
        "fints_product_id": get_setting("fints_product_id", "")
    }

@app.post("/api/settings")
def update_app_settings(settings: SettingsUpdate):
    set_setting("sync_mode", settings.sync_mode)
    if settings.bank_user is not None:
        set_setting("bank_user", settings.bank_user)
        set_setting("bank_configured", "true" if settings.bank_user else "false")
    if settings.mb_user is not None:
        set_setting("mb_user", settings.mb_user)
    return {"success": True, "message": "Einstellungen gespeichert"}

# ---------------------------------------------------------------- advisor & alerts

ALERT_SETTING_KEYS = list(advisor.DEFAULTS.keys()) + ["app_url"]


@app.get("/api/advisor")
def advisor_overview():
    import json
    from datetime import datetime
    alerts = advisor.list_alerts(active_only=True)
    res = advisor.get_last_result()
    last = res.get("run", {}).get("time")
    nxt = next_advisor_run(last_run=datetime.fromisoformat(last) if last else None)
    return {
        "alerts": alerts,
        "unread": sum(1 for a in alerts if not a["read"]),
        "holdings": res.get("holdings") or [],
        "candidates": res.get("candidates") or [],
        "backtest": backtest.get_stats(),
        "run": res.get("run") or {},
        "next_run": nxt.isoformat(timespec="minutes") if nxt else None,
        "running": advisor.STATE["running"],
        "backtest_state": backtest.STATE,
    }


@app.post("/api/advisor/run")
def advisor_run(background_tasks: BackgroundTasks):
    if advisor.STATE["running"]:
        return {"started": False, "message": "Analyse läuft bereits"}
    background_tasks.add_task(advisor.run, "manual")
    return {"started": True}


@app.get("/api/alerts")
def alerts_list(all: bool = False, limit: int = 100):
    alerts = advisor.list_alerts(active_only=not all, limit=limit)
    return {"alerts": alerts, "unread": sum(1 for a in alerts if a["active"] and not a["read"])}


@app.post("/api/alerts/read-all")
def alerts_read_all():
    advisor.mark_read(None)
    return {"success": True}


@app.post("/api/alerts/{alert_id}/read")
def alerts_read(alert_id: int):
    advisor.mark_read(alert_id)
    return {"success": True}


@app.post("/api/alerts/{alert_id}/dismiss")
def alerts_dismiss(alert_id: int):
    advisor.dismiss(alert_id)
    return {"success": True}


@app.get("/api/alerts/settings")
def alerts_settings_get():
    return {k: advisor.setting(k) if k in advisor.DEFAULTS else get_setting(k, "") for k in ALERT_SETTING_KEYS}


@app.post("/api/alerts/settings")
def alerts_settings_set(values: dict[str, Any]):
    for k, v in values.items():
        if k in ALERT_SETTING_KEYS:
            set_setting(k, str(v).strip() if not isinstance(v, bool) else ("true" if v else "false"))
    return {"success": True}


@app.post("/api/alerts/test")
def alerts_test():
    from notifier import send_ntfy
    ok = send_ntfy("DepotLive Test", "Benachrichtigungen funktionieren ✅")
    return {"success": ok, "message": "Test-Push gesendet" if ok else "Kein ntfy-Thema eingestellt oder Versand fehlgeschlagen"}


@app.get("/api/backtest")
def backtest_get():
    return {"stats": backtest.get_stats(), "state": backtest.STATE}


@app.post("/api/backtest/run")
def backtest_run(background_tasks: BackgroundTasks):
    if backtest.STATE["running"]:
        return {"started": False}
    background_tasks.add_task(backtest.run_backtest)
    return {"started": True}


# ---------------------------------------------------------------- phone app support

@app.get("/api/backup/export")
def backup_export():
    """All depot data in the phone app's backup format (one-time move PC -> phone)."""
    from database import get_connection
    conn = get_connection()
    positions = [dict(r) for r in conn.execute("SELECT * FROM positions").fetchall()]
    transactions = [dict(r) for r in conn.execute("SELECT * FROM transactions").fetchall()]
    logs = [dict(r) for r in conn.execute("SELECT * FROM sync_logs ORDER BY id DESC LIMIT 200").fetchall()]
    skip = {"backtest_stats", "advisor_last_result", "advisor_last_run"}
    settings = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM settings").fetchall() if r[0] not in skip}
    conn.close()
    alerts = advisor.list_alerts(active_only=False, limit=500)
    return {"app": "DepotLive", "version": 1, "source": "pc", "positions": positions, "transactions": transactions,
            "settings": settings, "alerts": alerts, "sync_logs": list(reversed(logs))}


_PROXY_SESSION = None


@app.get("/api/dev/proxy")
def dev_proxy(url: str):
    """Lets the on-device engine run in a desktop browser (?local=1): fetches Yahoo pages like a browser."""
    from urllib.parse import urlparse
    from fastapi.responses import Response
    global _PROXY_SESSION
    host = urlparse(url).hostname or ""
    if not (host == "yahoo.com" or host.endswith(".yahoo.com")):
        raise HTTPException(status_code=400, detail="Nur Yahoo-Adressen erlaubt")
    if _PROXY_SESSION is None:
        from curl_cffi import requests as creq
        _PROXY_SESSION = creq.Session(impersonate="chrome")
    r = _PROXY_SESSION.get(url, timeout=25)
    return Response(content=r.content, status_code=r.status_code, media_type="text/plain; charset=utf-8")


@app.get("/api/portfolio/history")
def portfolio_history():
    return get_portfolio_history()

@app.get("/api/portfolio/stats")
def portfolio_stats():
    return get_portfolio_stats()

@app.get("/api/ui-config")
def get_ui_config():
    import json
    raw = get_setting("ui_config", "")
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}

@app.post("/api/ui-config")
def save_ui_config(config: dict[str, Any]):
    import json
    set_setting("ui_config", json.dumps(config))
    return {"success": True}

@app.get("/api/network-info")
def get_network_info():
    """Returns local and tailscale IP addresses so user can easily connect from mobile"""
    ips = []
    try:
        import subprocess
        out = subprocess.check_output(["ip", "-4", "addr", "show"]).decode()
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("inet ") and not line.startswith("inet 127."):
                ip = line.split()[1].split("/")[0]
                label = "WLAN / Lokales Netzwerk" if "172.24." in ip or "192.168." in ip or "10." in ip else "Netzwerk"
                if ip.startswith("100."):
                    label = "Tailscale (Weltweit von überall)"
                ips.append({"ip": ip, "label": label, "url": f"http://{ip}:{PORT}"})
    except Exception:
        pass

    return {
        "local_url": f"http://localhost:{PORT}",
        "mobile_urls": ips
    }

@app.get("/DepotLive.apk")
def download_apk():
    from fastapi.responses import FileResponse
    apk_path = os.path.join(os.path.dirname(__file__), "..", "DepotLive.apk")
    if not os.path.exists(apk_path):
        raise HTTPException(status_code=404, detail="APK nicht gefunden")
    return FileResponse(apk_path, media_type="application/vnd.android.package-archive", filename="DepotLive.apk")

# Serve frontend build in production / single-server mode
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

DIST_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.exists(DIST_DIR):
    assets_dir = os.path.join(DIST_DIR, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
    async def serve_spa(full_path: str):
        # Allow API routes to be handled by FastAPI
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        file_path = os.path.join(DIST_DIR, full_path)
        if os.path.exists(file_path) and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(DIST_DIR, "index.html"))
