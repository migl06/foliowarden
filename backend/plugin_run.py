"""What an installed plugin may do on the PC while it fetches a depot (the phone's side: frontend/src/local/plugins.js).

The plugin itself runs in the interface and never here. Each step comes as a request with the token of the running fetch:
a browser window that only reaches the hosts named in the manifest (plugin_net.py), a FinTS query to such a host, and at the
end positions and transactions, which this file checks and stores. A plugin gets nothing back about the depot or about other accounts.

What the user types (user name, PIN, TAN) stays in memory: never log or store it."""
import asyncio
import math
import os
import re
import secrets
import threading
import time
from datetime import datetime
from urllib.parse import urljoin

import logging

import currency
import fx
import paths
import plugins
import sealed
from database import (add_transaction, get_positions, get_setting, get_transactions, log_sync, replace_positions, set_setting)
from converted import from_broker, rounded
from i18n import msg, t
from plugin_net import BROWSER_ARGS, Proxy, allowed
from plugins import PluginError

logger = logging.getLogger(__name__)
IDLE_S = 900
ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}\d")
_session = None     # one fetch at a time


class Session:
    def __init__(self, manifest):
        self.manifest, self.token, self.used = manifest, secrets.token_urlsafe(24), time.time()
        self.pw = self.browser = self.context = self.page = self.proxy = None
        self.reachable = manifest["hosts"] + manifest.get("resources", [])     # pages only from hosts, their parts also from resources
        self.fints = None

    def check(self, url):
        if not allowed(url, self.manifest["hosts"]):
            raise PluginError(t("plug.host", name=self.manifest["name"]))
        return url

    def current(self):
        """The page, unless it was led to a host the plugin did not name."""
        if not self.page or self.page.is_closed():
            raise PluginError(t("sync_state.window_closed"))
        if self.page.url != "about:blank":
            self.check(self.page.url)
        return self.page

    async def open(self, url, visible=False, **_):
        from playwright.async_api import async_playwright
        self.check(url)
        await self.close_browser()
        self.pw = await async_playwright().start()
        self.proxy = Proxy(self.reachable)
        server = await self.proxy.start()
        try:
            self.browser = await self.pw.chromium.launch(headless=not visible, proxy={"server": server},
                                                         args=BROWSER_ARGS)
        except Exception:
            raise PluginError(t("plug.no_browser"))
        # No disguise: the browser says what it is and that it is automated (docs/plugins.md)
        # a context without a folder: cookies, storage and cache stay in memory and end with the browser
        self.context = await self.browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block", accept_downloads=False)
        self.context.set_default_timeout(15000)

        # The proxy stops what these two do not see. They know what the proxy does not: which request is a change of page.
        async def gate(route):
            r = route.request
            try:
                page = r.is_navigation_request() and r.frame.parent_frame is None
            except Exception:       # a new window has no frame yet
                page = True
            if r.url.startswith(("data:", "blob:")) or allowed(r.url, self.manifest["hosts"] if page else self.reachable):
                await route.continue_()
            else:
                await route.abort("blockedbyclient")

        async def refuse(socket):
            await socket.close(code=1008)

        await self.context.route("**/*", gate)
        await self.context.route_web_socket(lambda url: not allowed(url, self.reachable), refuse)
        self.page = await self.context.new_page()
        self.context.on("page", lambda p: asyncio.ensure_future(p.close()))
        await self.page.goto(url, timeout=20000)

    async def load(self, url, **_):
        await self.current().goto(self.check(url), timeout=20000)

    async def eval(self, script, **_):
        return await self.current().evaluate(script)

    async def fill(self, selector, value, **_):
        await self.current().locator(selector).first.fill(str(value))

    async def click(self, selector, **_):
        await self.current().locator(selector).first.click()

    async def find(self, selector, **_):
        found = self.current().locator(selector)
        n = await found.count()
        return {"count": n, "visible": n > 0 and await found.first.is_visible(), "text": ((await found.first.text_content()) or "").strip() if n else ""}

    async def document(self, url, name, **_):
        """Keeps a PDF of the broker beside the uploaded ones. Any other answer is given back, it may link to the PDF."""
        target = os.path.join(paths.ensure_dir(paths.postbox_dir()), (re.sub(r"[^\w\-]+", "_", str(name)).strip("_")[:120] or "document") + ".pdf")
        if os.path.exists(target):
            return {"state": "exists"}
        page = self.current()
        url = urljoin(page.url, url)
        for _ in range(10):         # each redirect is checked before it is followed
            r = await self.context.request.get(self.check(url), timeout=30000, max_redirects=0)
            if r.status not in (301, 302, 303, 307, 308) or not r.headers.get("location"):
                break
            url = urljoin(url, r.headers["location"])
        else:
            raise PluginError(t("plug.failed"))
        body = await r.body()
        if not body.startswith(b"%PDF"):
            return {"state": "other", "text": body[:2_000_000].decode("utf-8", "replace")}
        sealed.keep(os.path.dirname(target), os.path.basename(target), body, sealed.DOCUMENT, "postbox/")     # two steps may run at once
        return {"state": "saved"}

    async def pressed(self, **_):
        return False      # the button "read" only exists in the phone's window

    async def close_browser(self, **_):
        browser, pw, self.browser, self.pw, self.page, self.context = self.browser, self.pw, None, None, None, None
        for thing, end in ((browser, "close"), (pw, "stop")):
            if thing:
                try:
                    await getattr(thing, end)()
                except Exception as e:
                    logger.warning("Closing the plugin's browser: %s", type(e).__name__)
        if self.proxy:
            self.proxy.stop()
            self.proxy = None

    # FinTS runs in a thread of its own; the interface asks for its state until it is done
    async def fints_start(self, url, blz, bic, user, pin, **_):
        self.check(url)
        self.fints = {"status": "running", "code": None, "cancel": False}
        threading.Thread(target=_fints, args=(self.fints, url, str(blz), str(bic), str(user).strip(), str(pin).strip()), daemon=True).start()

    async def fints_state(self, code=None, **_):
        if not self.fints:
            raise PluginError(t("plug.failed"))
        if code is not None:
            self.fints.update(code=str(code).strip(), status="running")
        return {k: self.fints.get(k) for k in ("status", "prompt", "holdings", "error", "accounts")}


STEPS = {"open", "load", "eval", "fill", "click", "find", "document", "pressed", "close_browser", "fints_start", "fints_state"}


async def start(plugin_id):
    global _session
    plugins.code(plugin_id)      # still what was installed?
    m = plugins.manifest(plugin_id)
    if _session and time.time() - _session.used < IDLE_S:
        if _session.manifest["id"] != plugin_id:
            raise PluginError(t("sync_state.running"))
    if _session:
        await end(_session.token)
    _session = Session(m)
    log_sync(m["name"], "connecting", "Abruf gestartet")
    asyncio.create_task(_expire(_session))
    return {"token": _session.token, "platform": "pc"}


async def _expire(session):
    while session is _session:
        await asyncio.sleep(30)
        if session is _session and time.time() - session.used > IDLE_S:
            await end(session.token)


def _of(token):
    if not _session or not secrets.compare_digest(_session.token, str(token)):
        raise PluginError(t("sync_state.cancelled"))
    _session.used = time.time()
    return _session


async def step(token, name, args):
    session = _of(token)
    if name not in STEPS:
        raise PluginError(t("plug.failed"))
    try:
        return await getattr(session, name)(**args)
    except PluginError:
        raise
    except Exception as e:      # only the kind: Playwright quotes typed values in its messages
        logger.warning("Plugin %s, step %s: %s", session.manifest["id"], name, type(e).__name__)
        raise PluginError(t("plug.step", name=session.manifest["name"]))


async def end(token, failed=False):
    global _session
    if not _session or _session.token != token:
        return
    session, _session = _session, None
    if session.fints:
        session.fints["cancel"] = True
    if failed:
        log_sync(session.manifest["name"], "error", "Abruf nicht abgeschlossen")
    await session.close_browser()


async def finish(token, result):
    """Stores what the plugin brought and ends the fetch. Returns the message for the user."""
    session = _of(token)
    try:
        message = await asyncio.to_thread(save, session.manifest, result)
    except PluginError:
        await end(token, failed=True)
        raise
    await end(token)
    return message


# ---------------------------------------------------------------- FinTS, the interface of German banks

def _fints(state, url, blz, bic, user, pin):
    try:
        state.update(holdings=_fints_holdings(state, url, blz, bic, user, pin), status="done")
    except Exception as e:
        kind = {"FinTSClientPINError": "pin", "FinTSClientTemporaryAuthError": "locked", "FinTSConnectionError": "connection",
                "TimeoutError": "timeout"}.get(type(e).__name__, "no_depot" if state.get("accounts") is not None and str(e) == "no_depot" else "other")
        logger.warning("FinTS: %s", type(e).__name__)
        state.update(status="error", error=kind)


def _fints_answer(client, answer, state):
    """Waits for the approval in the bank's app, or for the TAN the user types."""
    from fints.client import NeedTANResponse
    end = time.time() + 120
    while isinstance(answer, NeedTANResponse):
        decoupled = bool(getattr(answer, "decoupled", False))
        state.update(status="approve" if decoupled else "tan", prompt=None if decoupled else str(answer.challenge or ""))
        while not decoupled and state["code"] is None:
            if state["cancel"] or time.time() > end:
                raise TimeoutError
            time.sleep(0.5)
        if decoupled:
            time.sleep(2)
        if state["cancel"] or time.time() > end:
            raise TimeoutError
        code, state["code"] = state["code"] or "", None
        answer = client.send_tan(answer, code)
    state["status"] = "running"
    return answer


def _fints_holdings(state, url, blz, bic, user, pin):
    from fints.client import FinTS3Client, FinTS3PinTanClient, FinTSOperations, NeedTANResponse
    from fints.models import SEPAAccount
    client = FinTS3PinTanClient(blz, user, pin, url, product_id=get_setting("fints_product_id", "") or "DepotLive")
    client.connection.session.max_redirects = 0       # the PIN goes to the host that was checked, never on to another
    out, depots, state["accounts"] = [], 0, []
    with client:
        if isinstance(client.init_tan_response, NeedTANResponse):
            client.init_tan_response = _fints_answer(client, client.init_tan_response, state)
        for acc in FinTS3Client.get_information(client).get("accounts") or []:
            kind, product = str(acc.get("type", "")), str(acc.get("product_name", ""))
            state["accounts"].append(product)
            if not ((acc.get("supported_operations") or {}).get(FinTSOperations.GET_HOLDINGS) or kind.lower() in ("30", "80", "wp")
                    or "depot" in product.lower()):
                continue
            depots += 1
            res = _fints_answer(client, client.get_holdings(SEPAAccount(acc.get("iban"), bic, acc.get("account_number"),
                                                                        acc.get("subaccount_number"), blz)), state)
            for h in res or []:
                pieces = float(h.pieces or 0)
                price = float(h.market_value) if h.market_value else float(h.total_value) / pieces if h.total_value and pieces else 0.0
                out.append({"isin": h.ISIN, "name": h.name or h.ISIN, "shares": pieces, "price": price,
                            "buy_price": float(h.acquisitionprice) if h.acquisitionprice else None})
    if not depots:
        raise RuntimeError("no_depot")
    return out


# ---------------------------------------------------------------- checking and storing the result

def _num(value, low=0.0):
    value = float(value or 0)
    if not math.isfinite(value) or value < low or value > 1e12:
        raise ValueError(value)
    return value


def _date(value):
    value = str(value or "")
    datetime.strptime(value, "%d.%m.%Y" if "." in value else "%Y-%m-%d")
    return value


def _unit(row, broker):
    """(currency, parts of one) a holding or booking is in. Without `currency` it is euro; an unknown one is never taken for euro."""
    code = row.get("currency")
    found = (currency.EURO, 1) if code in (None, "") else currency.unit(code)
    if not found:
        raise PluginError(t("plug.currency", name=broker, currency=str(code)[:20]))
    return found


def checked(manifest, result):
    """(positions, transactions) with known fields only, pence already as pounds. One wrong value refuses the whole result: half a depot
    is worse than none."""
    broker = manifest["name"]

    def whole(row, source, names):
        """The amounts in whole units of their currency; only what is not in euro names it."""
        code, parts = _unit(source, broker)
        return row if code == currency.EURO else {**row, **{k: row[k] / parts for k in names}, "currency": code}

    try:
        positions = [whole({"isin": p["isin"] if p.get("isin") else None, "wkn": str(p.get("wkn") or "")[:10], "name": str(p["name"]).strip()[:200],
                      "shares": _num(p["shares"]), "price": _num(p.get("price")), "buy_price": _num(p.get("buy_price"))}, p, ("price", "buy_price"))
                     for p in (result.get("positions") or [])[:5000]]
        booked = [whole({"broker": broker, "isin": str(x["isin"]), "name": str(x["name"])[:200], "type": x["type"], "shares": _num(x["shares"]),
                   "price": _num(x.get("price")), "total_amount": _num(x.get("total_amount")), "fees": _num(x.get("fees"), -1e12),
                   "taxes": _num(x.get("taxes"), -1e12), "date": _date(x["date"]), "order_no": str(x["order_no"])[:80] if x.get("order_no") else None,
                   "source_file": f"{broker} {str(x.get('source') or 'Plugin')[:60]}"}, x, ("price", "total_amount", "fees", "taxes")) for x in (result.get("transactions") or [])[:20000]]
        if any(p["isin"] and not ISIN.fullmatch(p["isin"]) or not p["name"] for p in positions):
            raise ValueError("isin")
        if any(not ISIN.fullmatch(x["isin"]) or x["type"] not in ("BUY", "SELL", "DIVIDEND") for x in booked):
            raise ValueError("booking")
    except (KeyError, TypeError, ValueError, AttributeError):
        raise PluginError(t("plug.bad_result", name=broker))
    return [p for p in positions if p["shares"] > 0], [x for x in booked if x["shares"] > 0]


def _in_euro(broker, positions, booked):
    """Both in euro as they are stored, with the amounts of the broker beside them: a booking at the rate of its day, a holding at the
    newest. Without a rate nothing is stored."""
    def rate_on(ccy, day=None):
        table = tables.get(ccy) or tables.setdefault(ccy, fx.fresh(ccy))
        found = table.near(day or datetime.now().strftime("%Y-%m-%d"))
        if not found:
            raise PluginError(t("plug.no_rate", name=broker, currency=ccy, day=day or datetime.now().strftime("%d.%m.%Y")))
        return found[0]

    tables, bookings, holdings = {}, [], []
    for x in booked:
        ccy = x.pop("currency", None)
        bookings.append(from_broker(x, ccy, rate_on(ccy, x["date"]), "ecb") if ccy else x)
    for p in positions:
        ccy = p.pop("currency", None)
        if not ccy:
            holdings.append({**p, "own": None})
            continue
        now = rate_on(ccy)
        holdings.append({**p, "price": rounded(p["price"] / now, 6), "buy_price": p["buy_price"] / now, "own": (ccy, p["buy_price"])})
    return holdings, bookings


def _cost_rate(before, ccy, shares, price, now):
    """Units per euro for the purchase price of a holding. No purchase day is known, so what is held keeps the rate of the day it was
    first seen, or its cost would change with every fetch; only what was added counts at today's."""
    if not before or before.get("orig_currency") != ccy or not (before.get("orig_rate") or 0) > 0 or not (before.get("orig_buy_price") or 0) > 0:
        return now
    had, cost = before["shares"] * before["orig_buy_price"], shares * price
    return before["orig_rate"] if cost <= had * 1.000001 else cost / (had / before["orig_rate"] + (cost - had) / now)


def _find_isin(name, known):
    up = name.upper().strip()
    return next((isin for other, isin in known if other and (other in up or up in other)), None)


def _as_told(m, before):
    """The purchase price in the currency of the broker, if all parts of the holding are in the same one."""
    if not m["priced"]:       # then the stored price stays, and what goes with it
        return {k: before[k] for k in ("orig_currency", "orig_buy_price", "orig_rate") if k in before}
    kinds = {own and own[0] for own, _ in m["told"]}
    if len(kinds) != 1 or None in kinds or not m["cost"]:
        return {}
    ccy, cost = kinds.pop(), sum(own[1] * shares for own, shares in m["told"])
    price = rounded(cost / m["shares"], 6)
    return {"orig_currency": ccy, "orig_buy_price": price, "orig_rate": rounded(_cost_rate(before, ccy, m["shares"], price, cost / m["cost"]), 9)}


def save(manifest, result):
    from known_stocks import KNOWN_SYMBOLS
    from market_data import fetch_live_quote, update_all_positions_quotes
    from trade_history import open_lot_cost_basis
    broker = manifest["name"]
    positions, booked = checked(manifest, result)
    if not positions:                    # an empty answer never clears the depot
        raise PluginError(t("plug.empty", name=broker))
    own = {p["isin"]: p for p in get_positions(broker=broker, originals=True)}
    positions, booked = _in_euro(broker, positions, booked)
    for x in booked:
        add_transaction(x)
    known = [((x.get("name") or "").upper().strip(), x["isin"]) for x in get_transactions(limit=None) + get_positions()
             if ISIN.fullmatch(x.get("isin") or "")]
    merged = {}
    for p in positions:
        alias = next((v for k, v in KNOWN_SYMBOLS.items() if k in p["name"].upper()), None)
        isin = p["isin"] or (alias or {}).get("isin") or _find_isin(p["name"], known) or \
            f"{manifest['monogram']}_{re.sub(r'[^A-Z0-9]+', '_', (p['wkn'] or p['name']).upper())}"
        m = merged.setdefault(isin, {**p, "isin": isin, "symbol": (alias or {}).get("symbol"), "shares": 0.0, "cost": 0.0, "priced": True, "told": []})
        m["shares"] = round(m["shares"] + p["shares"], 6)
        m["cost"] += p["buy_price"] * p["shares"]
        m["told"].append((p["own"], p["shares"]))
        m["priced"] = m["priced"] and p["buy_price"] > 0
        m["price"] = p["price"] or m["price"]
    rows = []
    for m in merged.values():
        prev = own.get(m["isin"]) or {}
        told = _as_told(m, prev)
        buy = prev.get("buy_price") or m["price"] if not m["priced"] else told["orig_buy_price"] / told["orig_rate"] if told else m["cost"] / m["shares"]
        lot_shares, lot_avg = open_lot_cost_basis(m["isin"], broker=broker)
        if booked and lot_avg > 0 and abs(lot_shares - m["shares"]) < 0.001:
            buy, told = lot_avg, {}      # exact from the bookings, what the portal shows is rounded
        symbol = m["symbol"] or prev.get("symbol")
        if not symbol:
            symbol = (fetch_live_quote(m["isin"] if ISIN.fullmatch(m["isin"]) else m["name"]) or {}).get("symbol") or m["name"]
        rows.append({"isin": m["isin"], "symbol": symbol, "wkn": m["wkn"], "name": prev.get("name") or m["name"], "shares": m["shares"],
                     "buy_price": round(buy, 6 if told else 4), "current_price": m["price"] or None, "day_change_percent": None, "day_change_amount": None,
                     "currency": "EUR", **told})
    replace_positions(broker, rows)      # all or nothing
    if "transactions" not in manifest.get("provides", []):
        for r in rows:                   # the broker tells no purchases: one start lot per holding, replaced by a real statement later
            lot = {"broker": broker, "isin": r["isin"], "name": r["name"], "type": "BUY", "shares": r["shares"], "price": r["buy_price"],
                   "total_amount": round(r["shares"] * r["buy_price"], 2), "fees": 0.0, "taxes": 0.0, "order_no": f"{broker}-{r['isin']}",
                   "date": datetime.now().strftime("%Y-%m-%d"), "source_file": f"{broker} Direkt-Depot"}  # i18n-ok: how it is stored
            if r.get("orig_currency"):
                price = r["orig_buy_price"]
                lot = from_broker({**lot, "price": price, "total_amount": rounded(r["shares"] * price, 2)}, r["orig_currency"], r["orig_rate"], "ecb")
            add_transaction(lot)
    update_all_positions_quotes(force=True)
    remember_sync(broker)
    message = msg("plug.done", n=len(rows), name=broker)
    log_sync(broker, "success", message)
    return message


def last_syncs():
    import json
    try:
        return json.loads(get_setting("broker_last_sync", "") or "{}")
    except ValueError:
        return {}


def remember_sync(broker):
    import json
    set_setting("broker_last_sync", json.dumps({**last_syncs(), broker: datetime.now().strftime("%d.%m.%Y %H:%M")}, ensure_ascii=False))
