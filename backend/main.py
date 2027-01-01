import os
import base64
import binascii
import sys
import asyncio
import json
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Optional
from urllib.parse import quote
from fastapi import Body, FastAPI, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, SecretStr
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

import ai_cli
import ai_models
import ai_provider
import ai_values
import appconfig
import appinfo
import applock
import backups
import browser_store
import demo
import i18n
from i18n import t
import paths
import tax
import tax_own
import tax_profiles
import tax_settings
import updates
import rulebook
from pdf_parser import import_pdf_document, scan_and_import_pdf_directory

from database import (
    init_db, get_positions, get_transactions,
    get_setting, set_setting, get_latest_sync_logs, log_sync
)
from market_data import (
    update_all_positions_quotes,
    get_stock_analysis, get_portfolio_analysis, search_stocks, get_analyst_radar,
    get_swing_trades_radar, get_portfolio_health_check
)
from trade_history import calculate_closed_trades
from analytics import (
    get_portfolio_analytics, get_portfolio_dividends, get_portfolio_structuring,
    calculate_all_time_profit
)
from known_stocks import KNOWN_SYMBOLS
import history
from history import get_portfolio_history, get_portfolio_stats
from scheduler import background_sync_worker, advisor_worker, next_advisor_run, alert_rules_worker
import advisor
from trading_calendar import market_closed_today, position_market_closed
import backtest
import watchlists
import alert_rules
import notifications
import comparisons
import converted
import depot_marks
import currency
import fx
import ki_chat
import dashboards
import datakey
import ki_dashboard
import ki_phone
import key_page
import mcp_access
import market_store
import mcp_share
import web_headers
import simulation
import safety
import sealed
import device_sync
import phone_state
import plugin_run
import plugins
import quiet
import surprise
import surprise_sim
import system
import uploads
import profile_form
import logging

PORT = int(os.environ.get("DEPOTLIVE_PORT", "8642"))

def _finite(o):
    """NaN / Infinity -> None (JSON null), recursively."""
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _finite(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_finite(v) for v in o]
    return o


class SafeJSONResponse(JSONResponse):
    """A single NaN from a data source (Yahoo delivers them now and then) must not turn a whole endpoint into HTTP 500:
    such values are sent as null, so the page still shows everything else. The reply carries the header
    X-Depotlive-Sanitized so that smoke.py (and the log) still make the data problem visible."""
    sanitized = False

    def render(self, content: Any) -> bytes:
        try:
            return super().render(content)
        except ValueError:
            self.sanitized = True
            logging.getLogger(__name__).warning("NaN/Infinity in einer API-Antwort durch null ersetzt")
            return super().render(_finite(content))

    def init_headers(self, headers=None):
        super().init_headers(headers)
        if self.sanitized:
            self.raw_headers.append((b"x-depotlive-sanitized", b"1"))


class _App(web_headers.SecurityHeaders, FastAPI):
    pass


app = _App(title=f"{appinfo.NAME} API", description="Portfolio tracker", default_response_class=SafeJSONResponse)

# The main server only listens on localhost. Only the desktop UI (and the Vite dev server) may call it,
# so other websites open in the browser cannot read the depot via fetch() or DNS rebinding.
# Both lists follow the address set in the app (appconfig.py), so they are updated in place.
_LOCAL_ORIGINS: list = []
_ALLOWED_HOSTS: list = []


def _follow_address():
    _ALLOWED_HOSTS[:] = appconfig.allowed_hosts()
    _LOCAL_ORIGINS[:] = appconfig.origins(PORT)


class _OwnNamesOnly(TrustedHostMiddleware):
    def __init__(self, app):
        super().__init__(app, allowed_hosts=[], www_redirect=False)
        self.allowed_hosts = _ALLOWED_HOSTS

    async def __call__(self, scope, receive, send):
        _follow_address()
        await super().__call__(scope, receive, send)


_follow_address()
app.middleware("http")(applock.gate)       # what is added first comes last: host and origin, then the key, then the password
app.add_middleware(quiet.Middleware)       # before the password: that one looks into the database
app.middleware("http")(key_page.gate)
app.include_router(key_page.router)
app.include_router(applock.router)
app.include_router(backups.router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_LOCAL_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(_OwnNamesOnly)


@app.middleware("http")
async def refuse_foreign_writes(request: Request, call_next):
    """CORS only keeps other websites from reading the answer; a plain form POST would still be carried out. Browsers name
    the sending page in Origin on every cross-site write, so anything but the app itself is refused."""
    origin = request.headers.get("origin")
    _follow_address()
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin not in _LOCAL_ORIGINS:
        return SafeJSONResponse({"detail": t("err.foreign")}, status_code=403)
    return await call_next(request)


@app.on_event("startup")
async def startup_event():
    await key_page.begin(_start)


def _prepare_data():
    """Brings the tables and settings of an older version up to date."""
    init_db()
    i18n.migrate()
    advisor.init_alerts_table()
    notifications.migrate()
    simulation.init_sim_tables()
    comparisons.migrate()
    dashboards.migrate()


backups.prepare = _prepare_data


async def _start():
    """Everything that needs the data."""
    _prepare_data()
    if folder := paths.open_folder(paths.db_path()):
        logging.getLogger(__name__).warning("%s", t("crypt.folder_open", folder=folder))
    try:   # backup + integrity check on every start; a failure here must never keep the app from starting
        await asyncio.get_running_loop().run_in_executor(None, safety.maintain)
    except Exception as e:
        logging.getLogger(__name__).error("Sicherung/Prüfung beim Start fehlgeschlagen: %s", e)
    # Start background schedulers (price sync + advisor/alerts)
    asyncio.create_task(background_sync_worker())
    asyncio.create_task(advisor_worker())
    asyncio.create_task(alert_rules_worker())
    if AUTO_EXIT:
        asyncio.create_task(auto_exit_watcher())
    try:   # reachable for paired phones only; no network must not keep the app from starting
        await asyncio.wait_for(device_sync.start(_phone_sync), 15)
    except Exception as e:
        logging.getLogger(__name__).error("Handy-Sync nicht gestartet: %s", e)


@app.on_event("shutdown")
async def shutdown_event():
    await device_sync.stop()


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
        applock.tab(request, tab, bool(data.get("bye")))
    return {"tabs": len(_TABS)}


async def auto_exit_watcher():
    """Stops the server once every DepotLive tab has been closed (only after a tab was open at all), unless paired phones
    are to reach it in the background."""
    import time
    import logging
    while True:
        await asyncio.sleep(5)
        now = time.time()
        for k, t in list(_TABS.items()):
            if now - t > TAB_TIMEOUT_S:
                _TABS.pop(k, None)
        if not _TABS_SEEN["any"] or _TABS or device_sync.keeps_running():
            _TABS_SEEN["empty_since"] = None
            continue
        if _TABS_SEEN["empty_since"] is None:
            _TABS_SEEN["empty_since"] = now
        elif now - _TABS_SEEN["empty_since"] >= EXIT_GRACE_S:
            logging.getLogger(__name__).info("Alle %s-Tabs geschlossen – beende Server.", appinfo.NAME)
            system.stop_server()
            return

# Pydantic Schemas
class SettingsUpdate(BaseModel):
    sync_mode: str # "manual", "15m", "1h", "4h"

def _stock_keys(isin, name):
    """Keys under which a position and its booked transactions recognise the same stock. The portal can list a share under
    another ISIN and name than its transaction (another share class of the same company), so the user's
    alias table counts too."""
    up = str(name or "").strip().upper()
    keys = [isin, "name:" + up]
    for k, v in KNOWN_SYMBOLS.items():
        if k in up:
            keys.append("known:" + v["symbol"])
            break
    return [k for k in keys if k]


def _bought_today(broker=None, table=None):
    """Shares bought today and what they cost, per stock key: their day change starts at the purchase price, not at yesterday's close."""
    from datetime import date as _date
    from database import _tx_date_key
    today_key = _date.today().isoformat()
    bought = {}
    for t in converted.bookings(get_transactions(broker, None), table):
        if "BUY" not in str(t.get("type", "")).upper() and "KAUF" not in str(t.get("type", "")).upper():
            continue
        if _tx_date_key(t.get("date") or "") != today_key:
            continue
        sh = float(t.get("shares") or 0.0)
        tot = float(t.get("total_amount") or 0.0)
        px = tot / sh if sh > 0 and tot > 0 else float(t.get("price") or 0.0)
        for k in _stock_keys(t.get("isin"), t.get("name")):
            b = bought.setdefault(k, [0.0, 0.0])
            b[0] += sh
            b[1] += sh * px
    return bought


def calculate_portfolio_summary(positions, broker=None, table=None):
    """The depot as the pages show it. table: see converted.py."""
    positions = converted.holdings(positions, table)
    total_value = 0.0
    total_cost = 0.0
    total_day_change_amount = 0.0
    
    by_broker = {}

    enriched_positions = []
    closed_flags = []  # per position: its home market is closed today

    bought_today = _bought_today(broker, table)

    for pos in positions:
        shares = float(pos.get("shares", 0.0))
        buy_price = float(pos.get("buy_price", 0.0))
        current_price = float(pos.get("current_price") or buy_price)
        day_change_percent = float(pos.get("day_change_percent") or 0.0)
        day_change_amount = float(pos.get("day_change_amount") or 0.0)
        closed = position_market_closed(pos.get("isin"))  # nothing trades today (weekend, or Tradegate and home market shut)
        closed_flags.append(closed)
        if closed:
            day_change_percent = day_change_amount = 0.0
        
        pos_cost = round(shares * buy_price, 2)
        pos_value = round(shares * current_price, 2)
        pos_pl_amount = round(pos_value - pos_cost, 2)
        pos_pl_percent = round(((current_price - buy_price) / buy_price) * 100, 2) if buy_price > 0 else 0.0
        pos_day_change_total = round(shares * day_change_amount, 2)
        bt = next((bought_today[k] for k in _stock_keys(pos.get("isin"), pos.get("name")) if k in bought_today), None)
        n_new = min(bt[0], shares) if bt and not closed else 0.0
        if n_new > 0:
            new_price = buy_price if n_new >= shares else bt[1] / bt[0]
            pos_day_change_total = round((shares - n_new) * day_change_amount + n_new * (current_price - new_price), 2)
            if pos_value - pos_day_change_total > 0:
                day_change_percent = round(pos_day_change_total / (pos_value - pos_day_change_total) * 100, 2)

        total_value += pos_value
        total_cost += pos_cost
        total_day_change_amount += pos_day_change_total

        broker_name = pos.get("broker") or "?"
        if broker_name not in by_broker:
            by_broker[broker_name] = {"value": 0.0, "cost": 0.0, "profit_loss": 0.0, "count": 0}
        
        by_broker[broker_name]["value"] += pos_value
        by_broker[broker_name]["cost"] += pos_cost
        by_broker[broker_name]["profit_loss"] += pos_pl_amount
        by_broker[broker_name]["count"] += 1

        earnings_date = pos.get("next_earnings_date")
        if not earnings_date and (pos.get("symbol") or pos.get("isin")):
            try:
                from universe import is_fund
                from market_data import get_earnings_date
                sym = pos.get("symbol") or pos.get("isin")
                if not is_fund(sym, pos.get("name", "")):
                    earnings_date = get_earnings_date(sym)
                    if earnings_date:
                        from database import update_position_earnings_date
                        update_position_earnings_date(pos.get("isin"), earnings_date)
            except Exception:
                pass

        enriched_pos = dict(pos)
        enriched_pos.update({
            "total_cost": pos_cost,
            "total_value": pos_value,
            "profit_loss_amount": pos_pl_amount,
            "profit_loss_percent": pos_pl_percent,
            "day_change_total": pos_day_change_total,
            "day_change_percent": day_change_percent,
            "earnings_date": earnings_date
        })
        enriched_positions.append(enriched_pos)

    # Calculate portfolio weights
    for pos in enriched_positions:
        pos["weight"] = round((pos["total_value"] / total_value * 100), 1) if total_value > 0 else 0.0

    total_profit_loss = round(total_value - total_cost, 2)
    total_profit_loss_percent = round((total_profit_loss / total_cost * 100), 2) if total_cost > 0 else 0.0
    total_day_change_percent = round((total_day_change_amount / (total_value - total_day_change_amount) * 100), 2) if (total_value - total_day_change_amount) > 0 else 0.0
    # Wochenende oder Feiertag, an dem weder Tradegate noch die Heimatbörse handelt: keine Zahlen vom Vortag anzeigen.
    # An US-Feiertagen handelt Tradegate weiter, dort bleibt die Tagesänderung. Gesamtwert nur leer, wenn gar nichts handelt
    for pos, closed in zip(enriched_positions, closed_flags):
        if closed:
            pos["day_change_percent"] = pos["day_change_total"] = None
    if all(closed_flags) if closed_flags else market_closed_today():
        total_day_change_amount = total_day_change_percent = None

    # Round broker summaries
    for b in by_broker:
        by_broker[b]["value"] = round(by_broker[b]["value"], 2)
        by_broker[b]["cost"] = round(by_broker[b]["cost"], 2)
        by_broker[b]["profit_loss"] = round(by_broker[b]["profit_loss"], 2)
        cost = by_broker[b]["cost"]
        by_broker[b]["profit_loss_percent"] = round((by_broker[b]["profit_loss"] / cost * 100), 2) if cost > 0 else 0.0

    # All-time and dividend metrics
    all_time = calculate_all_time_profit(positions, broker=broker, table=table)
    dividends = get_portfolio_dividends(positions, table)
    div_by_isin = {d["isin"]: d for d in dividends.get("position_dividends", [])}

    for pos in enriched_positions:
        d_info = div_by_isin.get(pos.get("isin"), {})
        pos["next_ex_date"] = d_info.get("next_ex_date")
        pos["next_pay_date"] = d_info.get("next_pay_date")
        pos["days_until_ex"] = d_info.get("days_until_ex")
        pos["days_until_pay"] = d_info.get("days_until_pay")
        pos["dividend_payout"] = d_info.get("estimated_payout_eur")
        pos["dividend_yield"] = d_info.get("dividend_yield")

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
        "upcoming_dividends": dividends.get("upcoming_dividends", []),
        "day_change_amount": None if total_day_change_amount is None else round(total_day_change_amount, 2),
        "day_change_percent": total_day_change_percent,
        "by_broker": by_broker
    }

    if any(p.get("cost_day_missing") for p in positions):
        summary["cost_day_missing"] = True
    return {"summary": converted.marked(summary, table), "positions": enriched_positions}

def _shown(make, *args, today=False, **kwargs):
    """An answer for the depot's own pages: it may rest on stored market data. While newer data is on its way it carries
    `refreshing`, and the page asks again shortly (cache.js)."""
    with market_store.shown(today) as view:
        out = make(*args, **kwargs)
    return {**out, "refreshing": True} if view.refreshing else out


def _depot_view(make, *args, today=False, **kwargs):
    """_shown() in the chosen currency, which the answer names; in euro it says nothing about it."""
    def run():
        table = converted.depot()
        return converted.marked(make(*args, table=table, **kwargs), table)
    return _shown(run, today=today)


@app.get("/api/portfolio")
def get_portfolio(broker: Optional[str] = None):
    return _depot_view(calculate_portfolio_summary, get_positions(broker=broker), broker=broker)

@app.get("/api/portfolio/analytics")
def get_portfolio_analytics_endpoint(broker: Optional[str] = None):
    return _depot_view(get_portfolio_analytics, broker=broker)

@app.post("/api/portfolio/refresh-prices")
def refresh_portfolio_prices():
    update_all_positions_quotes(force=True)
    return _depot_view(calculate_portfolio_summary, get_positions())

@app.get("/api/search")
def search_endpoint(q: str = "", limit: int = 10):
    if not q or not q.strip():
        return {"results": []}
    return {"results": converted.listed(search_stocks(q.strip(), limit=limit), converted.newest())}

@app.get("/api/market/hot-stocks")
def hot_stocks_endpoint():
    from market_data import get_hot_stocks
    return converted.traded(get_hot_stocks(), converted.newest())

@app.get("/api/analysts/radar")
def analyst_radar_endpoint():
    return {"radar": converted.listed(get_analyst_radar(), converted.newest())}

@app.get("/api/swing-trades")
def swing_trades_endpoint():
    return {"swings": converted.listed(get_swing_trades_radar(), converted.newest())}

@app.get("/api/stock-analysis/{symbol_or_isin}")
def get_single_stock_analysis(symbol_or_isin: str, period: str = "1mo"):
    data = get_stock_analysis(symbol_or_isin, period=period)
    if not data:
        raise HTTPException(status_code=404, detail=t("err.stock"))
    return converted.stock(data, converted.newest())

@app.get("/api/portfolio/analysis")
def get_portfolio_analysis_summary():
    return _depot_view(get_portfolio_analysis)

@app.get("/api/portfolio/health-check")
def get_portfolio_health_check_summary():
    return converted.advised(get_portfolio_health_check(), "items", converted.depot())

# Positions are read-only: they come exclusively from the broker sync and PDF statements.
_READ_ONLY = "err.read_only"


@app.post("/api/positions")
@app.put("/api/positions/{position_id}")
@app.delete("/api/positions/{position_id}")
@app.post("/api/positions/clear-all")
@app.post("/api/positions/reset-demo")
def positions_read_only(position_id: Optional[int] = None):
    raise HTTPException(status_code=403, detail=t(_READ_ONLY))


@app.get("/api/transactions")
def list_transactions(broker: Optional[str] = None, all: bool = False):
    return converted.bookings(get_transactions(broker=broker, limit=None if all else 500, originals=True), converted.depot())

@app.post("/api/transactions/upload-pdf")
async def upload_pdf_transactions(request: Request):
    """
    Imports security statements (PDF, form field "files"). Field "broker": whose they are; without it the text of the statement decides.
    """
    try:
        files, broker = await uploads.receive(request)
    except uploads.Broken:
        raise HTTPException(status_code=400, detail=t("pdf.broken_upload"))
    results = await run_in_threadpool(uploads.evaluate, files, broker, import_pdf_document)
    total_imported = sum(r.get("count", 0) for r in results if r.get("success"))

    return {
        "success": total_imported > 0 or any(r.get("success") for r in results),
        "total_files": len(files),
        "imported_count": total_imported,
        "message": t("pdf.imported", n=total_imported),
        "results": results
    }

@app.post("/api/transactions/scan-pdf-folder")
def scan_pdf_folder():
    return scan_and_import_pdf_directory(paths.pdf_dir())


@app.get("/api/documents")
def list_documents():
    """The uploaded statements and the documents plugins fetched, newest first."""
    found = [(os.stat(f.path), f.name) for f in sealed.documents()]
    return {"documents": [{"name": name, "size": st.st_size, "time": st.st_mtime} for st, name in sorted(found, key=lambda x: -x[0].st_mtime)]}


@app.get("/api/documents/open")
def open_document(name: str):
    """One PDF for the viewer of the browser. Encrypted files are only opened in memory, and the browser keeps no copy."""
    found = next((f for f in sealed.documents() if f.name == name), None)      # only what is in the folder, never a path from outside
    if not found:
        raise HTTPException(status_code=404, detail=t("docs.gone"))
    try:
        content = sealed.read(*found)
    except (sealed.Damaged, datakey.Unavailable) as e:
        raise HTTPException(status_code=409, detail=str(e))
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(os.path.basename(name), safe='')}",
        "Cache-Control": "no-store"})

@app.get("/api/portfolio/closed-trades")
def get_closed_trades(broker: Optional[str] = None):
    table = converted.depot()
    return converted.marked(calculate_closed_trades(broker, table), table)

# ---------------------------------------------------------------- plugins: the shop and the fetches (plugins.py, plugin_run.py)

@app.exception_handler(plugins.PluginError)
async def _plugin_error(request: Request, e: plugins.PluginError):
    return SafeJSONResponse({"detail": str(e)}, status_code=400)


@app.get("/api/plugins")
def list_plugins():
    """What is installed, with the last fetch. Works without a network."""
    last = plugin_run.last_syncs()
    return {"installed": [{**m, "last_sync": last.get(m["name"])} for m in plugins.installed()]}


@app.get("/api/plugins/shop")
def plugin_shop():
    return {"configured": bool(plugins.local_source() or plugins.repository()), "plugins": plugins.catalogue()}


@app.post("/api/plugins/{plugin_id}/install")
def install_plugin(plugin_id: str):
    return plugins.install(plugin_id)


@app.post("/api/plugins/{plugin_id}/remove")
def remove_plugin(plugin_id: str):
    plugins.remove(plugin_id)
    return {"success": True}


@app.get("/api/plugins/{plugin_id}/code")
def plugin_code(plugin_id: str):
    return {"code": plugins.code(plugin_id)}


class PluginResult(BaseModel):
    positions: list[dict] = []
    transactions: list[dict] = []


@app.post("/api/plugins/{plugin_id}/start")
async def start_plugin(plugin_id: str, request: Request):
    started = await plugin_run.start(plugin_id)
    applock.fetching(request, True)
    return started


@app.post("/api/plugins/run/{token}/finish")
async def finish_plugin(token: str, body: PluginResult, request: Request):
    applock.fetching(request, False)
    return {"message": await plugin_run.finish(token, body.model_dump())}


@app.post("/api/plugins/run/{token}/end")
async def end_plugin(token: str, request: Request):
    applock.fetching(request, False)
    await plugin_run.end(token, failed=True)
    return {"success": True}


@app.post("/api/plugins/run/{token}/step/{name}")
async def plugin_step(token: str, name: str, args: dict = Body(default={})):
    return {"result": await plugin_run.step(token, name, args)}


@app.get("/api/settings")
def get_app_settings():
    return {"sync_mode": get_setting("sync_mode", "manual"), "surprise_news": surprise.news()}

@app.post("/api/settings")
def update_app_settings(settings: SettingsUpdate):
    set_setting("sync_mode", settings.sync_mode)
    return {"success": True, "message": "Einstellungen gespeichert"}

class ModelChoice(BaseModel):
    task: str
    model: Optional[str] = None
    effort: Optional[str] = None


@app.get("/api/ai-models")
def ai_models_get():
    """Also the answer to every change below. Reading "values" ends a consent that was given for another provider or program."""
    return {**ai_models.view(), "provider": ai_provider.view(), "programs": ai_cli.view(), "values": ai_values.view()}


class ValuesChoice(BaseModel):
    on: bool
    recipient: str = ""     # whom the user was shown


@app.post("/api/ai-models/values")
def ai_values_set(body: ValuesChoice):
    try:
        ai_values.choose(body.on, body.recipient)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return ai_models_get()


@app.post("/api/ai-models")
def ai_models_set(body: ModelChoice):
    if not ai_models.choose(body.task, body.model, body.effort):
        raise HTTPException(status_code=400, detail=t("common.save_failed") if body.model is None else t("models.bad_id"))
    return ai_models_get()


class Provider(BaseModel):
    active: bool
    url: str = ""
    models: dict[str, str] = {}
    efforts: dict[str, str] = {}
    key: Optional[SecretStr] = None     # shows as stars if it ever ends up in a message


@app.post("/api/ai-models/provider")
def ai_provider_set(body: Provider):
    try:
        if body.active:
            ai_provider.save(body.url, body.models, body.key.get_secret_value() if body.key else None, body.efforts)
        else:
            ai_provider.use_claude()
        ai_cli.stop()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return ai_models_get()


@app.delete("/api/ai-models/provider/key")
def ai_provider_forget_key():
    ai_provider.forget_key()
    return ai_models_get()


def _try_both(dashboard, chat):
    def attempt(check):
        try:
            check()
        except ai_provider.AskError as e:
            return str(e)

    with ThreadPoolExecutor(2) as pool:
        runs = {"dashboard": pool.submit(attempt, dashboard), "chat": pool.submit(attempt, chat)}
        return {task: run.result() for task, run in runs.items()}


@app.post("/api/ai-models/provider/test")
def ai_provider_test():
    """Tries both models with the stored settings -> {task: null or what is wrong}. No depot data are sent."""
    if not ai_provider.active():
        raise HTTPException(status_code=400, detail=t("provider.save_first"))

    return _try_both(ki_dashboard.test_provider, ki_chat.test_provider)


class Program(BaseModel):
    """What to start is not among the fields on purpose, see ai_cli.py."""
    program: str
    models: dict[str, str] = {}
    efforts: dict[str, str] = {}


@app.post("/api/ai-models/program")
def ai_program_set(body: Program):
    try:
        ai_cli.use(body.program, body.models, body.efforts)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    ai_provider.use_claude()
    return ai_models_get()


@app.post("/api/ai-models/program/test")
def ai_program_test():
    """As the test of the provider, for the program switched on."""
    if not ai_cli.active():
        raise HTTPException(status_code=400, detail=t("cli.save_first"))
    return _try_both(ki_dashboard.test_provider, lambda: ki_chat.test_program(PORT))


# ---------------------------------------------------------------- address, window and browser storage (PC only)

class AppSettings(BaseModel):
    host: Optional[str] = None
    window: Optional[str] = None


def _app_info():
    cfg = appconfig.load()
    active = appconfig.active_host()
    browser = appconfig.app_browser()
    return {"name": appinfo.NAME, "host": cfg["host"], "active": active, "window": cfg["window"], "port": PORT,
            "url": appconfig.url(PORT, active), "browser": os.path.basename(browser) if browser else None}


@app.get("/api/app")
def get_app_address():
    return _app_info()


@app.post("/api/app")
def set_app_address(body: AppSettings):
    try:
        appconfig.save(body.host, body.window)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _app_info()


@app.get("/api/ui-storage")
def get_ui_storage():
    return {"values": browser_store.load()}


@app.post("/api/ui-storage")
def save_ui_storage(changes: dict[str, Any]):
    browser_store.merge(changes)
    return {"success": True}

# ---------------------------------------------------------------- advisor & alerts

ALERT_SETTING_KEYS = list(advisor.DEFAULTS.keys()) + ["app_url"]


@app.get("/api/advisor")
def advisor_overview():
    import json
    from datetime import datetime
    alerts = notifications.visible(advisor.list_alerts(active_only=True))
    res = advisor.get_last_result()
    last = res.get("run", {}).get("time")
    nxt = next_advisor_run(last_run=datetime.fromisoformat(last) if last else None)
    return converted.advised({
        "bell": notifications.in_app(),
        "alerts": alerts,
        "unread": sum(1 for a in alerts if not a["read"]),
        "holdings": res.get("holdings") or [],
        "candidates": res.get("candidates") or [],
        "backtest": backtest.get_stats(),
        "run": res.get("run") or {},
        "next_run": nxt.isoformat(timespec="minutes") if nxt else None,
        "running": advisor.STATE["running"],
        "backtest_state": backtest.STATE,
    }, "holdings", converted.depot())


@app.post("/api/advisor/run")
def advisor_run(background_tasks: BackgroundTasks):
    if advisor.STATE["running"]:
        return {"started": False, "message": t("sig.already")}
    background_tasks.add_task(advisor.run, "manual")
    return {"started": True}


@app.get("/api/alerts")
def alerts_list(all: bool = False, limit: int = 100):
    alerts = notifications.visible(advisor.list_alerts(active_only=not all, limit=limit))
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


@app.get("/api/notifications")
def notifications_get():
    return {"kinds": notifications.config()}


@app.post("/api/notifications")
def notifications_set(body: dict[str, Any]):
    return {"kinds": notifications.save(body.get("kinds"))}


@app.get("/api/language")
def language_get():
    return i18n.settings()


@app.post("/api/language")
def language_set(body: dict[str, Any]):
    try:
        return i18n.save(body.get("choice"), body.get("seen"), body.get("region"), body.get("region_seen"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/currency")
def currency_get():
    return currency.view()


@app.post("/api/currency")
def currency_set(body: dict[str, Any]):
    try:
        return currency.save(body.get("currency"))
    except ValueError:
        raise HTTPException(status_code=400, detail=t("err.currency"))


@app.get("/api/currency/rate")
def currency_rate(of: Optional[str] = None):
    """The newest rate of the chosen currency and its day, and `missing` if the depot stays in euro all the same (converted.py);
    for euro nobody is asked. of: another currency, for a target typed in it."""
    if of is not None:
        if of not in currency.CURRENCIES:
            raise HTTPException(status_code=400, detail=t("err.currency"))
        rate, day = fx.rates(of).latest() or (None, None)
        return {"currency": of, "rate": rate, "day": day}

    def newest(code):
        rate, day = fx.rates(code).latest() or (None, None)
        gap = converted.missing()
        return {"currency": code, "rate": rate, "day": day, **({"missing": gap["day"]} if gap else {})}
    return _shown(newest, currency.view()["currency"])


@app.get("/api/depot-marks")  # i18n-ok
def depot_marks_get():
    return depot_marks.view()


@app.post("/api/depot-marks")  # i18n-ok
def depot_marks_set(body: dict[str, Any]):
    return depot_marks.save(body.get("marks"))


@app.get("/api/comparisons")
def comparisons_get():
    return comparisons.view()


@app.post("/api/comparisons")
def comparisons_set(body: dict[str, Any]):
    return comparisons.save(body.get("items"))


@app.get("/api/surprise")
def surprise_get():
    return {**surprise.config(), "banner_day": surprise.banner_day()}


@app.post("/api/surprise")
def surprise_set(body: dict[str, Any]):
    return surprise.save(body)


@app.post("/api/surprise/banner")
def surprise_banner(body: Optional[dict[str, Any]] = None):
    return {"banner": surprise.claim(depot=(body or {}).get("depot") or "real")}   # i18n-ok: a field of the request


@app.post("/api/alerts/test")
def alerts_test():
    from notifier import send_desktop, send_ntfy
    sent = [name for name, ok in (("System", send_desktop(t("notice.test"), t("notice.test_text"))),
                                  ("ntfy", send_ntfy(t("notice.test"), t("notice.test_text")))) if ok]
    return {"success": bool(sent), "message": t("notice.test_sent", ways=" + ".join(sent)) if sent else
            t("notice.nothing_sent")}


@app.get("/api/backtest")
def backtest_get():
    return {"stats": backtest.get_stats(), "state": backtest.STATE}


@app.post("/api/backtest/run")
def backtest_run(background_tasks: BackgroundTasks):
    if backtest.STATE["running"]:
        return {"started": False}
    background_tasks.add_task(backtest.run_backtest)
    return {"started": True}


# ---------------------------------------------------------------- phone sync (transport: device_sync.py, over iroh)

def _phone_sync(request: dict) -> dict:
    """Not while a backup is put back."""
    with quiet.job() as free:
        if not free:
            raise quiet.Closed(t("backups.closed"))
        return _exchange_with_phone(request)


def _exchange_with_phone(request: dict) -> dict:
    """One exchange with a paired phone: merge its watchlists + alert rules two-way (union, newer edit wins, explicit
    deletions win), then hand back everything including the merged state. A phone that names the stamp of its last sync
    ("have") only gets told that nothing changed; older apps don't send one and always get everything."""
    for store, theirs in ((watchlists, request.get("watchlists")), (alert_rules, request.get("alert_rules"))):
        mine = store.load()
        merged = store.merge(mine, theirs)
        if merged != mine:
            store.save(merged)
    notifications.merge(request.get("notify_config"))
    comparisons.merge(request.get("comparisons_config"))
    surprise.merge(request.get("surprise_config"), request.get("surprise_events"))
    depot_marks.merge(request.get("depot_marks"))
    tax_settings.merge(request.get("tax_config"))
    currency.merge(request.get("currency_config"))
    stamp, depot_at = phone_state.stamp()   # before the export: what changes meanwhile is fetched next time
    if request.get("have") == stamp:
        return {"unchanged": True, "stamp": stamp, "depot_at": depot_at, "surprise_events": surprise.events(),
                **ki_phone.package(request.get("ki_values"), full=False)}
    data = json.loads(SafeJSONResponse(backup_export()).body)   # same clean-up (NaN, ...) as the HTTP answers
    data["settings"] = surprise.phone_settings(data["settings"], request)
    log_sync("Handy-Sync", "success", "Erfolgreich mit Smartphone synchronisiert")
    return {"data": data, "stamp": stamp, "depot_at": depot_at, "surprise_events": surprise.events(),
            **ki_phone.package(request.get("ki_values"), full=True)}


@app.post("/api/sync/device/pair")
async def device_pair():
    return await device_sync.begin_pairing()


@app.post("/api/sync/device/cancel")
async def device_cancel():
    await device_sync.cancel_pairing()
    return {"success": True}


@app.get("/api/sync/device/status")
def device_status():
    return device_sync.status()


@app.post("/api/sync/device/confirm")
async def device_confirm(body: dict[str, Any]):
    return {"success": device_sync.confirm(body.get("id"), body.get("allow") is True)}


@app.post("/api/sync/device/keep-running")
async def device_keep_running(body: dict[str, Any]):
    device_sync.set_keep_running(body.get("on") is True)
    return {"success": True}


@app.post("/api/sync/device/remove")
async def device_remove(body: dict[str, Any]):
    return {"success": await device_sync.remove(body.get("id"))}


@app.get("/api/backup/export")
def backup_download():
    """The export as a file for people: it says first that it is not encrypted, whatever the database is."""
    return {"notice": t("backup.plain_notice"), "encrypted": False, **backup_export()}


def backup_export():
    """All depot data in the phone app's backup format."""
    from database import get_connection, row_of
    conn = get_connection()
    positions = [row_of(r, originals=True) for r in conn.execute("SELECT * FROM positions").fetchall()]
    transactions = [row_of(r, originals=True) for r in conn.execute("SELECT * FROM transactions").fetchall()]
    logs = [dict(r) for r in conn.execute("SELECT * FROM sync_logs ORDER BY id DESC LIMIT 200").fetchall()]
    skip = {"backtest_stats", "advisor_last_result", "advisor_last_run", "watchlists", "alert_rules", notifications.BACKUP_KEY,
            "language", "language_seen", "format_region", "format_region_seen",   # every device has its own
            surprise.EVENTS_KEY,
            applock.KEY, applock.WAIT_KEY}
    settings = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM settings").fetchall() if r[0] not in skip}
    conn.close()
    alerts = advisor.list_alerts(active_only=False, limit=500)
    return {"app": "DepotLive", "version": 1, "source": "pc", "positions": positions, "transactions": transactions,
            "settings": settings, "alerts": alerts, "sync_logs": list(reversed(logs)),
            "watchlists": watchlists.load(), "alert_rules": alert_rules.load(), "sim_snapshot": _sim_snapshot(),
            "device_rules": rulebook.device_rules()}


_PROXY_SESSION = None


@app.get("/api/dev/proxy")
def dev_proxy(url: str):
    """Lets the on-device engine run in a desktop browser (?local=1): fetches Yahoo pages like a browser."""
    from urllib.parse import urlparse
    from fastapi.responses import Response
    global _PROXY_SESSION
    invented = demo.chart(urlparse(url).path.rsplit("/", 1)[-1]) if "/v8/finance/chart/" in url else None
    if invented:
        return SafeJSONResponse(invented)
    host = urlparse(url).hostname or ""
    if not (host == "yahoo.com" or host.endswith(".yahoo.com") or host == "www.tradegatebsx.com"):
        raise HTTPException(status_code=400, detail=t("err.proxy_host"))
    if _PROXY_SESSION is None:
        from curl_cffi import requests as creq
        _PROXY_SESSION = creq.Session(impersonate="chrome")
    r = _PROXY_SESSION.get(url, timeout=25)
    return Response(content=r.content, status_code=r.status_code, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------- watchlists (also writable via the MCP server)

class WatchlistIn(BaseModel):
    name: str = ""
    private: Optional[bool] = None


class WatchItemIn(BaseModel):
    symbol: str
    name: Optional[str] = None
    note: Optional[str] = None
    target_price: Optional[float] = None
    currency: Optional[str] = None


@app.get("/api/watchlists")
def watchlists_get():
    table = converted.newest()
    return converted.marked(watchlists.with_quotes(table=table), table)


@app.post("/api/watchlists")
def watchlists_create(body: WatchlistIn):
    return watchlists.create(body.name, private=bool(body.private))


@app.post("/api/watchlists/{wl_id}/update")
def watchlists_rename(wl_id: str, body: WatchlistIn):
    try:
        return watchlists.update_list(wl_id, name=body.name, private=body.private)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.delete("/api/watchlists/{wl_id}")
def watchlists_delete(wl_id: str):
    return {"success": watchlists.delete(wl_id)}


@app.post("/api/watchlists/{wl_id}/items")
def watchlists_add(wl_id: str, body: WatchItemIn):
    from market_data import fetch_live_quote, resolve_query_to_symbol
    sym = resolve_query_to_symbol(body.symbol) or body.symbol
    q = fetch_live_quote(sym) or {}
    try:
        return watchlists.add_item(wl_id, sym, name=body.name, note=body.note, target_price=body.target_price,
                                   added_price=q.get("price"), added_by="app", currency=body.currency)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/watchlists/{wl_id}/items/{symbol}")
def watchlists_remove(wl_id: str, symbol: str):
    return {"success": watchlists.remove_item(wl_id, symbol)}


@app.get("/api/alert-rules")
def alert_rules_get():
    return {"rules": alert_rules.load()["rules"], "metrics": {k: {"label": t(f"metric.{k}"), "unit": v[1]} for k, v in alert_rules.METRICS.items()}}


@app.post("/api/alert-rules")
def alert_rules_upsert(rule: dict[str, Any]):
    try:
        stored = alert_rules.upsert(rule, created_by="app")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if rule.get("enabled") and not notifications.on("alarms"):
        notifications.save({"alarms": {"on": True}})   # switching an alarm on is asking to be told
    return stored


@app.delete("/api/alert-rules/{rule_id}")
def alert_rules_delete(rule_id: str):
    return {"success": alert_rules.delete(rule_id)}


@app.post("/api/alert-rules/check")
def alert_rules_check():
    return {"fired": alert_rules.evaluate()}


@app.get("/api/portfolio/history/brokers")
def portfolio_history_brokers():
    return _depot_view(history.get_broker_histories)

@app.get("/api/portfolio/history")
def portfolio_history(range: Optional[str] = None, currency: Optional[str] = None):
    """Daily history; range=1D|1W|1M returns intraday points (5 min / 15 min / hourly). currency=EUR: in euro whatever is chosen,
    to stand beside the simulation."""
    if currency == "EUR":
        return _shown(get_portfolio_history)
    if range in ("1D", "1W", "1M"):
        # today's bars on closes of an earlier day would be off by a split or by what came after the last visit
        return _depot_view(history.get_portfolio_intraday, range, today=True)
    return _depot_view(get_portfolio_history)

@app.get("/api/portfolio/stats")
def portfolio_stats():
    return _depot_view(get_portfolio_stats)

@app.get("/api/health")
def health():
    """Data safety status: integrity, sim ledger vs. backups, golden replay. The UI shows a banner when ok is false."""
    import broker
    return {**i18n.fresh(safety.status()), "live": broker.public_status(), "demo": os.path.exists(paths.demo_path())}


class DashboardSave(BaseModel):
    depot: str
    dashboards: list[dict[str, Any]]


@app.get("/api/dashboards")
def get_dashboards():
    return dashboards.view()


@app.post("/api/dashboards")
def save_dashboards(body: DashboardSave):
    try:
        return {"success": True, "dashboards": dashboards.save(body.depot, body.dashboards)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# ---------------------------------------------------------------- KI-Dashboard (only used by the PC version)

def _sim_payload(book, run_id=None):
    import sim_account
    with simulation.use_book(book):
        try:
            return sim_account.account(run_id)
        except simulation.SimError:
            return {}


def _sim_look(book):
    """A book of the simulation as it stands, for reading: nothing gets booked, and a book that is not set up is empty."""
    import sim_account
    try:
        with simulation.use_book(book):
            return sim_account.account(None, with_tick=False)
    except simulation.SimError:
        return {}


ki_dashboard.LOADERS.update(
    portfolio=lambda: calculate_portfolio_summary(get_positions()), history=lambda: get_portfolio_history(), stats=lambda: get_portfolio_stats(),
    closed=lambda: calculate_closed_trades(), analytics=lambda: get_portfolio_analytics(), trades=lambda: get_transactions(limit=None),
    watchlists=lambda: watchlists.with_quotes(), sim=_sim_payload, benchmark=lambda name: get_benchmark_endpoint(name),
    tax=lambda: get_tax_yearly(), tax_now=lambda: get_tax_summary(), costs=lambda: _costs_yearly(get_transactions(limit=None)), lots=lambda: get_tax_lots(),
    alerts=lambda: notifications.visible(advisor.list_alerts(active_only=False, limit=500)), alert_rules=lambda: alert_rules.load()["rules"],
    metric=lambda key: alert_rules.METRICS.get(key, (key,))[0], health=lambda: get_portfolio_health_check(), backtest=lambda: backtest.get_stats(),
    radar=lambda: get_analyst_radar(), swings=lambda: get_swing_trades_radar(), book=_sim_look,
    broker_history=lambda: history.get_broker_histories(), stock_history=lambda: history.get_stock_history())


class KiCards(BaseModel):
    cards: list[dict[str, Any]]


class KiAsk(KiCards):
    text: str
    card_id: Optional[str] = None
    earlier: list[str] = []
    groups: list[dict[str, Any]] = []
    depot: str = "real"
    request: Optional[str] = None


def _ki(fn, *args):
    try:
        return fn(*args)
    except ki_dashboard.AskError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/ki/blocks")
def ki_blocks():
    ki_dashboard.preload()
    return ki_dashboard.blocks()


@app.post("/api/ki/data")
def ki_data(body: KiCards):
    return ki_dashboard.data(body.cards)


@app.post("/api/ki/ask")
def ki_ask(body: KiAsk):
    return _ki(ki_dashboard.ask, body.text, body.cards, body.card_id, body.earlier, body.groups, body.depot, body.request, PORT)


class KiCancel(BaseModel):
    request: str


@app.post("/api/ki/cancel")
def ki_cancel(body: KiCancel):
    return {"cancelled": ki_dashboard.cancel(body.request)}


class KiQuestion(BaseModel):
    text: str
    account: str = "real"
    tab: str = ""
    earlier: list[dict[str, Any]] = []


class KiTool(BaseModel):
    token: str
    tool: str
    args: dict[str, Any] = {}


@app.post("/api/ki/chat")
def ki_chat_ask(body: KiQuestion):
    return _ki(ki_chat.ask, body.text, body.account, body.tab, body.earlier, PORT)


@app.post("/api/ki/chat/tool")
def ki_chat_tool(body: KiTool):
    """For kichat_mcp.py while a question runs; the token is only valid that long."""
    return _ki(ki_chat.tool, body.token, body.tool, body.args)


# ---------------------------------------------------------------- access for other AIs (MCP), see mcp_share.py

app.router.routes.append(Route(mcp_share.PATH, endpoint=mcp_share.HttpEndpoint(PORT), include_in_schema=False))


class McpShare(BaseModel):
    name: str
    scopes: list[str]
    amounts: bool = False
    expires_on: Optional[str] = None


def _mcp_view():
    """What the page needs: the shares, the log and where an AI program finds the server and the data."""
    private = [paths.data_dir(), os.path.dirname(os.path.abspath(paths.db_path())), paths.pdf_dir()]
    private = [p for p in dict.fromkeys(private) if not any(p != q and p.startswith(q + os.sep) for q in private)]
    return {"scopes": [{"id": k, "label": label, "hint": hint} for k, (label, hint) in mcp_access.SCOPES.items()],
            "shares": mcp_access.shares(), "calls": mcp_access.calls(),
            "connect": {"name": mcp_share.SERVER_NAME, "url": f"http://127.0.0.1:{PORT}{mcp_share.PATH}", "command": os.path.abspath(sys.executable),
                        "args": [os.path.abspath(mcp_share.__file__)], "env": paths.moved_by_env(), "token_env": mcp_share.TOKEN_ENV},
            "private_folders": private, "hosts": appconfig.allowed_hosts()}


def _mcp_save(fn, *args):
    try:
        return fn(*args)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/mcp")
def mcp_shares():
    return _mcp_view()


@app.post("/api/mcp/shares")
def mcp_share_create(body: McpShare):
    """The only answer that ever contains the token."""
    share, token = _mcp_save(mcp_access.create, body.name, body.scopes, body.amounts, body.expires_on)
    return SafeJSONResponse({"share": share, "token": token, "view": _mcp_view()}, headers={"Cache-Control": "no-store"})


@app.post("/api/mcp/shares/{share_id}")
def mcp_share_update(share_id: str, body: McpShare):
    if not _mcp_save(mcp_access.update, share_id, body.name, body.scopes, body.amounts, body.expires_on):
        raise HTTPException(status_code=404, detail=t("mcp.gone"))
    return _mcp_view()


@app.post("/api/mcp/shares/{share_id}/revoke")
def mcp_share_revoke(share_id: str):
    mcp_access.revoke(share_id)
    return _mcp_view()


@app.delete("/api/mcp/shares/{share_id}")
def mcp_share_remove(share_id: str):
    mcp_access.remove(share_id)
    return _mcp_view()


class UpdateSettings(BaseModel):
    weekly: bool


@app.get("/api/update")
def update_view():
    return updates.view()


@app.post("/api/update")
def update_settings(body: UpdateSettings):
    return updates.set_weekly(body.weekly)


@app.post("/api/update/check")
def update_check():
    return updates.check_now()


@app.get("/api/portfolio/benchmark")
def benchmark_line(id: str = "sp500", range: Optional[str] = None, currency: Optional[str] = None):
    """A line for the value chart, in the currency of the depot it is drawn with."""
    return converted.line(get_benchmark_endpoint(id, range), converted.asked(currency))


def get_benchmark_endpoint(id: str = "sp500", range: Optional[str] = None):
    """
    Returns close points of one comparison (comparisons.py), or of another depot, in euro.
    Supports intraday range=1D, 1W, 1M or daily history.
    """
    if id in ("sim_ki", "sim_regel"):  # the other Sim-Depot as comparison line in the value chart
        with simulation.use_book(id[4:]):
            pts = simulation.equity_curve()["points"]
        return {"id": id, "symbol": id, "label": simulation.BOOKS[id[4:]]["name"],
                "points": [{"date": p["date"], "close": p["value"]} for p in pts]}
    if id == "real":
        from history import get_portfolio_history
        pts = get_portfolio_history().get("points", [])
        return {"id": "real", "symbol": "real", "label": "Echtgeld",
                "points": [{"date": p["date"], "close": p["value"]} for p in pts]}
    from history import get_benchmark_history
    return get_benchmark_history(benchmark_id=id, range_mode=range)


@app.get("/api/costs/yearly")
def get_costs_yearly():
    table = converted.depot()
    return converted.marked(_costs_yearly(converted.bookings(get_transactions(limit=None), table)), table)


def _costs_yearly(txs):
    """Fees (Spesen) and taxes per year, split by transaction type and broker, plus the biggest cost items."""
    from collections import defaultdict
    from database import _tx_date_key
    years = {}
    for t in txs:
        fees, taxes = float(t.get("fees") or 0), float(t.get("taxes") or 0)
        if not fees and not taxes:
            continue
        year = _tx_date_key(t.get("date") or "")[:4] or "?"
        y = years.setdefault(year, {"year": year, "fees": 0.0, "taxes": 0.0, "count": 0,
                                    "by_type": defaultdict(lambda: {"fees": 0.0, "taxes": 0.0, "count": 0}),
                                    "by_broker": defaultdict(lambda: {"fees": 0.0, "taxes": 0.0})})
        ty = str(t.get("type") or "?").upper()
        y["fees"] += fees; y["taxes"] += taxes; y["count"] += 1
        bt = y["by_type"][ty]; bt["fees"] += fees; bt["taxes"] += taxes; bt["count"] += 1
        bb = y["by_broker"][t.get("broker") or "?"]; bb["fees"] += fees; bb["taxes"] += taxes
    out = []
    for y in sorted(years.values(), key=lambda v: v["year"]):
        out.append({"year": y["year"], "fees": round(y["fees"], 2), "taxes": round(y["taxes"], 2),
                    "total": round(y["fees"] + y["taxes"], 2), "count": y["count"],
                    "by_type": {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in y["by_type"].items()},
                    "by_broker": {k: {kk: round(vv, 2) for kk, vv in v.items()} for k, v in y["by_broker"].items()}})
    top = sorted((t for t in txs if (t.get("fees") or 0) + (t.get("taxes") or 0) > 0),
                 key=lambda t: -((t.get("fees") or 0) + (t.get("taxes") or 0)))[:10]
    return {"years": out,
            "fees_total": round(sum(y["fees"] for y in out), 2),
            "taxes_total": round(sum(y["taxes"] for y in out), 2),
            "top": [{"date": t["date"], "name": t.get("name"), "type": t.get("type"), "broker": t.get("broker"),
                     "fees": t.get("fees") or 0, "taxes": t.get("taxes") or 0} for t in top]}


@app.get("/api/tax/lots")
def get_tax_lots():
    """The purchases behind each position, for holdings that are tax-free after a holding period."""
    from trade_history import open_lots
    return {"positions": open_lots(get_positions())}


def _tax_off():
    """What the tax views get while no country is chosen: nothing is calculated."""
    if tax_settings.load()["country"]:
        return None
    return {"off": True, "chosen": tax_settings.view()["chosen"], "unknown_country": tax_settings.unknown_country()}


def _tax_basis():
    """(sales, dividends, answers of the user, holdings) for tax.py. Holdings only where the average price counts, else None."""
    from trade_history import average_trades, calculate_closed_trades, dividends
    cfg = {**tax_settings.load(), "names": tax_settings.names()}
    txs = tax_settings.bookings(tax_settings.rates(cfg["country"]))
    p = tax.profile(cfg["country"], date.today().year)
    how = tax.basis(p)
    if how["order"] == "average":
        closed, held = average_trades(lambda t: tax.old_until(p, cfg, t), how["fees"], txs)
    else:
        closed, held = calculate_closed_trades(txs=txs)["closed_trades"], None
    return closed, dividends(txs), cfg, held


@app.get("/api/tax/yearly")
def get_tax_yearly():
    """Per year: gains, losses and dividends per broker, the pots over all brokers, allowance, loss carried forward, estimated tax."""
    if off := _tax_off():
        return {**off, "years": []}
    return _shown(_tax_yearly)


def _tax_yearly():
    from trade_history import parse_date
    closed, dividends, cfg, _ = _tax_basis()
    paid = {}
    for t in tax_settings.bookings(tax_settings.rates(cfg["country"])):
        if t.get("taxes"):
            y = str(parse_date(t.get("date", "")).year)
            paid[y] = paid.get(y, 0.0) + float(t["taxes"])
    paid = {y: None if v != v else v for y, v in paid.items()}      # a rate is missing: no sum to name
    return {"years": tax.yearly(closed, cfg, paid, dividends), **_tax_rules_now(cfg)}


def _tax_rules_now(cfg):
    p, table = tax.profile(cfg["country"], date.today().year), tax_settings.rates(cfg["country"])
    named = {}
    if table is not None:      # the currency of the rules, and the newest rate that was used
        rate, day = table.latest() or (None, None)
        named = {"currency": table.ccy, "ecb": {"rate": rate, "day": day} if rate else None}
    return {**named, "rate_percent": tax.rate_percent(p, cfg), "missing": p["missing"], "basis": tax.basis(p), "country": cfg["country"],
            "checked": tax_settings.origin(p)["checked"], "unknown_country": tax_settings.unknown_country()}


@app.get("/api/tax/summary")
def get_tax_summary():
    """This year's tax and allowance, with the losses of earlier years."""
    if off := _tax_off():
        return off
    def make():
        closed, dividends, cfg, _ = _tax_basis()
        return {**_tax_rules_now(cfg), **tax.summary(closed, cfg, date.today().year, dividends)}
    return _shown(make)


class TaxSimulateRequest(BaseModel):
    isin: str
    broker: Optional[str] = None
    shares: Optional[float] = None
    price: Optional[float] = None


@app.post("/api/tax/simulate")
def simulate_tax(req: TaxSimulateRequest):
    """
    Simulates selling a position and calculates expected capital gains tax and net proceeds.
    """
    positions = get_positions()
    pos = next((p for p in positions if p.get("isin") == req.isin and req.broker in (None, p.get("broker"))), None)
    if not pos:
        raise HTTPException(status_code=404, detail=t("err.position"))

    shares_held = float(pos.get("shares") or 0.0)
    shares_to_sell = float(req.shares) if req.shares is not None and req.shares > 0 else shares_held
    shares_to_sell = min(shares_held, shares_to_sell)

    buy_price = float(pos.get("buy_price") or 0.0)
    current_price = float(req.price) if req.price is not None and req.price > 0 else float(pos.get("current_price") or buy_price)

    if off := _tax_off():
        return off
    from trade_history import average_lots, open_lots
    closed, dividends, cfg, held = _tax_basis()
    table = tax_settings.rates(cfg["country"])
    if table is not None:
        current_price, buy_price = table.now(current_price), None      # without the day of the purchase there is no rate for it
    if held is None:
        booked = open_lots([pos], with_cost=True, txs=tax_settings.bookings(table))[0]
        lots = [(lot["date"], lot["shares"], lot["cost"]) for lot in booked["lots"]] if booked["unknown"] < 1e-4 else []
    else:
        lots = average_lots(held, pos)
    by_lots = bool(lots)
    if by_lots:
        lots[-1] = (lots[-1][0], shares_held, lots[-1][2])      # the rounded shares may miss a trace of the holding
    else:
        lots = [("", shares_held, buy_price)]
    lots = [(bought, n, None if cost != cost else cost) for bought, n, cost in lots]
    result = tax.sale(closed, cfg, date.today().isoformat(), {"isin": req.isin, "name": pos.get("name"), "broker": pos.get("broker")},
                      lots, shares_to_sell, current_price, dividends)
    return {
        "isin": req.isin,
        "name": pos.get("name"),
        "shares_to_sell": shares_to_sell,
        "shares_remaining": round(max(0.0, shares_held - shares_to_sell), 4),
        "sell_price": current_price,
        "buy_price": round(result["cost_basis"] / shares_to_sell, 4) if by_lots and shares_to_sell and "cost_basis" in result else None if by_lots and shares_to_sell else buy_price,
        "by_lots": by_lots,
        **_tax_rules_now(cfg),
        **result,
    }


@app.get("/api/tax/settings")
def get_tax_settings():
    return tax_settings.view()


@app.post("/api/tax/settings")
def update_tax_settings(body: dict[str, Any]):
    changes = dict(body)
    if "sparerpauschbetrag" in changes:     # its name before there were profiles
        changes["allowance"] = changes.pop("sparerpauschbetrag")
    try:
        tax_settings.save(changes)
    except ValueError:
        raise HTTPException(status_code=400, detail=t("err.tax_setting"))
    return {"sparerpauschbetrag": tax_settings.load()["allowance"], **tax_settings.view()}


class TaxRulesText(BaseModel):
    text: str = ""
    pdf: str = ""          # a PDF in base64, read on this computer


@app.post("/api/tax/own/draft")
def draft_tax_rules(body: TaxRulesText):
    """What the chosen AI makes of the user's text. Nothing counts yet."""
    try:
        text = body.text
        if body.pdf:
            if len(body.pdf) > 14_000_000:
                raise tax_own.NotUsable("too_long")
            text += "\n" + tax_own.text_of_pdf(base64.b64decode(body.pdf, validate=True))
        entry = tax_own.draft(text)
    except tax_own.NotUsable as e:
        raise HTTPException(status_code=400, detail=t(f"tax.own_{e}"))
    except binascii.Error:
        raise HTTPException(status_code=400, detail=t("tax.own_unreadable"))
    except tax_profiles.Refused:
        raise HTTPException(status_code=422, detail=t("tax.own_unclear"))
    except ai_provider.AskError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"code": entry["code"], "name": entry["name"], "currency": entry["currency"], "not_covered": entry["not_covered"],
            "values": tax_profiles.changes(None, entry["profile"])}


class TaxCountry(BaseModel):
    country: str = ""


@app.post("/api/tax/own/prompt")
def tax_rules_prompt(body: TaxCountry):
    """The question to copy into any AI."""
    try:
        return {"prompt": tax_own.prompt(body.country)}
    except tax_own.NotUsable as e:
        raise HTTPException(status_code=400, detail=t(f"tax.own_{e}"))


@app.post("/api/tax/own/research")
def research_tax_rules(body: TaxCountry):
    """Claude Code looks the rules up on the web. Only the country name leaves the computer."""
    try:
        return {"text": tax_own.research(body.country)}
    except tax_own.NotUsable as e:
        raise HTTPException(status_code=400, detail=t(f"tax.own_{e}"))
    except ai_provider.AskError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/tax/own/save")
def save_tax_rules(body: dict[str, Any]):
    """Takes over the draft that was shown and chooses it."""
    code = str(body.get("code"))
    if not tax_own.save(code):
        raise HTTPException(status_code=409, detail=t("tax.profiles_again"))
    tax_settings.save({"country": code})
    return tax_settings.view()


@app.post("/api/tax/own/currency")
def set_tax_rules_currency(body: dict[str, Any]):
    """The currency of own rules from before it was asked for: {code, currency}."""
    try:
        tax_own.set_currency(body.get("code"), body.get("currency"))
    except ValueError:
        raise HTTPException(status_code=400, detail=t("err.tax_setting"))
    return tax_settings.view()


@app.post("/api/tax/own/delete")
def delete_tax_rules(body: dict[str, Any]):
    chosen = tax_settings.load()["country"]
    tax_own.delete(str(body.get("code")))
    if chosen == body.get("code"):
        tax_settings.save({"country": None})
    return tax_settings.view()


@app.post("/api/tax/profiles/check")
def check_tax_profiles():
    """Looks for newer tax profiles, only when the user asks. Nothing is taken over yet."""
    try:
        return tax_profiles.check()
    except tax_profiles.Refused as e:
        raise HTTPException(status_code=502, detail=t(f"tax.refused_{e}"))
    except OSError:
        raise HTTPException(status_code=502, detail=t("tax.profiles_unreachable"))


@app.post("/api/tax/profiles/apply")
def apply_tax_profiles(body: dict[str, Any]):
    """Takes over the profiles the last check showed, named by their checksum."""
    try:
        tax_profiles.apply(body.get("files"))
    except tax_profiles.Refused:
        raise HTTPException(status_code=409, detail=t("tax.profiles_again"))
    return tax_settings.view()


# ---------------------------------------------------------------- Sim-Depot (paper trading by the AI)
# Read-only for the UI (plus start/end and "run a round now"). Buying and selling is only possible for the AI
# through the MCP tools, and only within the frozen rules (simulation.py).

def _sim_call(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except simulation.SimError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _sim_snapshot():
    """Read-only copy of the Sim-Depot (AI + control group + real-money run, if connected) for the phone: it only shows the data, rounds run on the PC."""
    import sim_account
    from datetime import datetime

    def safe(fn):
        try:
            return fn()
        except simulation.SimError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": t("err.unreadable", error=str(e))}

    import broker
    if broker.configured() and broker.LIVE_BOOK not in simulation.BOOKS:
        with simulation.use_book(broker.LIVE_BOOK):   # registers the real-money book once the connection exists
            pass
    snap = {"saved_at": datetime.now().isoformat(timespec="seconds"), "status": safe(simulation.status),
            "ledger": safe(simulation.ledger), "history": safe(simulation.equity_curve), "books": {},
            "live": broker.public_status()}   # the phone shows the real-money tab and its banner from this, read-only
    for book in list(simulation.BOOKS):
        with simulation.use_book(book):
            snap["books"][book] = {"account": safe(sim_account.account), "analysis": safe(sim_account.analysis),
                                   "surprise": safe(lambda: surprise_sim.basis(book))}
    return snap


@app.get("/api/sim")
def sim_status(run: Optional[int] = None):
    return _sim_call(simulation.status, run)


def _sim_book(book):
    if book not in simulation.BOOKS:
        raise HTTPException(status_code=400, detail=t("sim.unknown_book"))
    return simulation.use_book(book)


@app.get("/api/sim/account")
def sim_account_data(run: Optional[int] = None, book: str = "ki"):
    """Sim-Depot (book ki = AI agent, regel = control group) in the same shapes as the real depot endpoints."""
    import sim_account
    with _sim_book(book):
        return _sim_call(sim_account.account, run)


@app.get("/api/sim/account/analysis")
def sim_account_analysis(run: Optional[int] = None, book: str = "ki"):
    import sim_account
    with _sim_book(book):
        return _sim_call(sim_account.analysis, run)


@app.get("/api/sim/ledger")
def sim_ledger(run: Optional[int] = None):
    return _sim_call(simulation.ledger, run)


@app.get("/api/sim/history")
def sim_history(run: Optional[int] = None):
    return _sim_call(simulation.equity_curve, run)


@app.get("/api/sim/profile")
def sim_profile_form():
    """The form a new user creates the first trading profile with."""
    return profile_form.form()


@app.get("/api/sim/profile/stock")
def sim_profile_stock(symbol: str = ""):
    if not symbol:
        return {}
    try:
        return profile_form.stock(symbol)
    except profile_form.FormError as e:
        raise HTTPException(status_code=400, detail=str(e))


class NewProfile(BaseModel):
    values: dict[str, Any]
    stocks: list[dict[str, Any]]
    benchmark: Optional[dict[str, Any]] = None


@app.post("/api/sim/profile")
def sim_profile_create(body: NewProfile):
    try:
        return profile_form.create(body.values, body.stocks, body.benchmark)
    except profile_form.FormError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/sim/start")
def sim_start():
    """Starts the AI depot and the control group without AI at the same moment with the same rules."""
    r = _sim_call(simulation.start)
    with simulation.use_book("regel"):
        try:
            simulation.end("Neue Simulation gestartet")
        except simulation.SimError:
            pass
        _sim_call(simulation.start)
    try:
        import sim_bot
        if simulation.any_market_open():
            sim_bot.run_round("Start der Simulation")   # goes into the log: i18n-ok
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"control group first round failed: {e}")
    return r


@app.post("/api/sim/end")
def sim_end():
    r = _sim_call(simulation.end, "Vom Nutzer in der App beendet")   # goes into the log: i18n-ok
    with simulation.use_book("regel"):
        try:
            simulation.end("Zusammen mit dem KI-Depot beendet")   # goes into the log: i18n-ok
        except simulation.SimError:
            pass
    return r


class LiveStart(BaseModel):
    capital: float


@app.post("/api/live/start")
def live_start(body: LiveStart):
    """Starts a run of the real-money depot with the amount the AI agent may manage. Never started together with the sim books."""
    import broker
    if not broker.configured():
        raise HTTPException(status_code=400, detail=t("sim.live_not_set_up"))
    with simulation.use_book(broker.LIVE_BOOK):
        return _sim_call(simulation.start, body.capital)


@app.post("/api/live/end")
def live_end():
    import broker
    if not broker.configured():
        raise HTTPException(status_code=400, detail=t("sim.live_not_set_up"))
    with simulation.use_book(broker.LIVE_BOOK):
        return _sim_call(simulation.end, "Vom Nutzer in der App beendet")   # goes into the log: i18n-ok


@app.post("/api/live/agent/run")
def live_agent_run():
    """Starts one round of the real-money depot's own AI run in the background (same guards as the daily one)."""
    import broker
    import subprocess
    import sys
    if not broker.configured():
        raise HTTPException(status_code=400, detail=t("sim.live_not_set_up"))
    with simulation.use_book(broker.LIVE_BOOK):
        info = simulation._agent_info() or {}
    if info.get("running"):
        raise HTTPException(status_code=409, detail=t("sim.agent_running"))
    if not simulation.any_market_open():
        raise HTTPException(status_code=400, detail=t("sim.closed_live"))
    system.start_detached([sys.executable, os.path.join(os.path.dirname(__file__), "sim_agent.py"), "--book", "live", "--manual"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"started": True, "message": t("sim.round_started_live")}


@app.post("/api/sim/agent/run")
def sim_agent_run():
    """Starts one AI round in the background (same guard as the daily timer: only while exchanges are open)."""
    import subprocess
    import sys
    info = simulation._agent_info() or {}
    if info.get("running"):
        raise HTTPException(status_code=409, detail=t("sim.agent_running"))
    if not simulation.any_market_open():
        raise HTTPException(status_code=400, detail=t("sim.closed"))
    system.start_detached([sys.executable, os.path.join(os.path.dirname(__file__), "sim_agent.py"), "--manual"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"started": True, "message": t("sim.round_started")}


# Serve frontend build in production / single-server mode
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

DIST_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")


def _built_file(path):
    """The file of the built interface behind a URL path, or None. "..", "//etc" or a link must never lead out of that folder."""
    root = os.path.realpath(DIST_DIR)
    try:
        found = os.path.realpath(os.path.join(root, path))
        return found if found.startswith(root + os.sep) and os.path.isfile(found) else None
    except ValueError:      # a NUL character in the path
        return None


def _to_own_name(request):
    """A page asked for as localhost or 127.0.0.1 is sent on to the app's own name, or None. Only browsers asking for a page
    are sent: scripts (smoke test, tools) may not be able to look up such a name."""
    url = request.url
    name = appconfig.redirect_host(url.hostname)
    # "uebernehmen" is the one visit at the old address that stores the saved views (frontend/src/storage.js)
    if not name or request.method != "GET" or "text/html" not in request.headers.get("accept", "") or "uebernehmen" in request.query_params:
        return None
    # views not copied yet would be lost under the new name: first the visit that copies them
    target = url.include_query_params(uebernehmen=1) if browser_store.pending() else url.replace(hostname=name)
    return RedirectResponse(str(target), status_code=307, headers={"Cache-Control": "no-store"})


assets_dir = os.path.join(DIST_DIR, "assets")
if os.path.exists(assets_dir):
    app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
async def serve_spa(full_path: str, request: Request):
    # Allow API routes to be handled by FastAPI
    # a page in place of these would tell an MCP client that there is a login to be found
    if full_path.startswith(("api/", ".well-known/")):
        raise HTTPException(status_code=404, detail="Not Found")
    file_path = _built_file(full_path)
    no_cache = {
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
        "Expires": "0",
        "Content-Security-Policy": web_headers.PAGE,
    }
    if file_path and not full_path.endswith(".html"):
        return FileResponse(file_path)
    moved = _to_own_name(request)
    if moved:
        return moved
    page = file_path or os.path.join(DIST_DIR, "index.html")
    if not os.path.isfile(page):      # the interface is not built
        raise HTTPException(status_code=404, detail="Not Found")
    with open(page, encoding="utf-8") as f:      # the page says which system the commands it names are for (frontend/src/i18n.js)
        html = f.read().replace("<head>", f'<head><meta name="app-system" content="{system.NAME}">', 1)
    return HTMLResponse(html, headers=no_cache)
