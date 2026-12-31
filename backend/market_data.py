import yfinance as yf
import time
import logging
import queue
import re
from datetime import datetime
import demo
import market_store
from database import (get_positions, update_position_prices, update_position_earnings_date, get_connection,
                      get_setting, set_setting)

logger = logging.getLogger(__name__)

# In-memory quote cache: {symbol: {"price": float, "day_change_percent": float, "day_change_amount": float, "time": float}}
QUOTE_CACHE = {}
CACHE_TTL_SECONDS = 30

# FX cache: {"USDEUR": (rate, time)}
FX_CACHE = {}
FX_TTL_SECONDS = 60
FX_FAILED = {}   # currency -> time of the last failed lookup: without internet not every price asks again


class _SessionPool:
    """Reusable HTTP sessions (keep-alive): after the first request a quote needs no new TLS handshake, which cuts
    Tradegate from ~500 ms to ~100-150 ms. Each session serves one thread at a time, so this is thread-safe."""

    def __init__(self, factory):
        self._factory = factory
        self._free = queue.SimpleQueue()

    def get(self, url, **kw):
        try:
            s = self._free.get_nowait()
        except queue.Empty:
            s = self._factory()
        try:
            return s.get(url, **kw)
        finally:
            self._free.put(s)


def _tradegate_session():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    return s


def _yahoo_session():
    from curl_cffi import requests as creq  # same browser-like client yfinance uses
    return creq.Session(impersonate="chrome")


_TG_HTTP = _SessionPool(_tradegate_session)
_YAHOO_HTTP = _SessionPool(_yahoo_session)

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{}"
# Yahoo quotes from these venues are real time; Xetra, Euronext, SIX, LSE etc. come ~15 min delayed.
YAHOO_REALTIME_EXCHANGES = {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "CCY"}
# Prices quoted in a currency's minor unit (pence, cents) -> (major currency, divisor)
_MINOR_CCY = {"GBp": ("GBP", 100.0), "GBX": ("GBP", 100.0), "ZAc": ("ZAR", 100.0), "ILA": ("ILS", 100.0)}


_YQ_CACHE = {}
YQ_TTL_SECONDS = 3  # only merges back-to-back calls (symbol check + quote); callers keep their own caches


def yahoo_quote(symbol):
    """Last price from Yahoo's chart endpoint in one request (~150 ms) instead of yfinance's fast_info
    (2+ requests, 0.5-1.7 s). US quotes are real time, European exchanges ~15 min delayed (`delayed`);
    for those fetch_tradegate_quote has the real-time EUR price."""
    hit = _YQ_CACHE.get(symbol)
    if hit and time.time() - hit["time"] < YQ_TTL_SECONDS:
        return hit
    try:
        r = _YAHOO_HTTP.get(YAHOO_CHART_URL.format(symbol), params={"range": "1d", "interval": "1m"}, timeout=6)
        m = r.json()["chart"]["result"][0]["meta"]
    except Exception as e:
        logger.warning(f"Yahoo quote failed for {symbol}: {e}")
        return None
    price = m.get("regularMarketPrice")
    if not price:
        return None
    prev = m.get("previousClose") or m.get("chartPreviousClose")
    ccy = m.get("currency") or "EUR"
    ccy, div = _MINOR_CCY.get(ccy, (ccy, 1.0))
    now = time.time()
    state = "CLOSED"
    for name, key in (("PRE", "pre"), ("REGULAR", "regular"), ("POST", "post")):
        per = (m.get("currentTradingPeriod") or {}).get(key) or {}
        if per.get("start", 0) <= now < per.get("end", 0):
            state = name
    num = lambda v: v / div if v is not None else None
    q = _YQ_CACHE[symbol] = {"symbol": m.get("symbol") or symbol, "price": price / div, "prev_close": num(prev), "currency": ccy,
            "name": m.get("longName") or (m.get("shortName") or "").strip() or None,
            "exchange": m.get("fullExchangeName") or m.get("exchangeName"),
            "delayed": m.get("exchangeName") not in YAHOO_REALTIME_EXCHANGES,
            "quote_time": m.get("regularMarketTime"), "market_state": state,
            "day_high": num(m.get("regularMarketDayHigh")), "day_low": num(m.get("regularMarketDayLow")),
            "volume": m.get("regularMarketVolume"), "time": now}
    return q

# Analysis cache: {key: (data, time)}
ANALYSIS_CACHE = {}

# Search cache: {query: (results, time)}
SEARCH_CACHE = {}

# Radar cache: {"data": None, "time": 0}
RADAR_CACHE = {"data": None, "time": 0}
SWING_CACHE = {"data": None, "time": 0}

# Earnings cache: {symbol: (date_str, timestamp)}
EARNINGS_CACHE = {}
EARNINGS_CACHE_TTL = 12 * 3600

EXCHANGE_MAP = {
    "GER": "XETRA / Frankfurt",
    "XTER": "XETRA",
    "FRA": "Frankfurt",
    "STU": "Stuttgart",
    "MUN": "München",
    "HAM": "Hamburg",
    "HAN": "Hannover",
    "DUS": "Düsseldorf",
    "BER": "Berlin",
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NYQ": "NYSE",
    "ASE": "NYSE American",
    "BTS": "BATS",
    "LSE": "London",
    "SWX": "SIX Swiss",
    "EBS": "SIX Swiss",
    "PAR": "Euronext Paris",
    "AMS": "Euronext Amsterdam",
    "BRU": "Euronext Brüssel",
    "MIL": "Mailand",
    "TOR": "Toronto",
    "ASX": "Australien"
}

TYPE_MAP = {
    "EQUITY": "Aktie",
    "ETF": "ETF",
    "MUTUALFUND": "Fonds",
    "INDEX": "Index",
    "CRYPTOCURRENCY": "Krypto",
    "CURRENCY": "Währung"
}

SECTOR_MAP = {
    "Technology": "Technologie",
    "Healthcare": "Gesundheitswesen",
    "Financial Services": "Finanzen & Banken",
    "Consumer Cyclical": "Zyklischer Konsum",
    "Consumer Defensive": "Konsumgüter",
    "Industrials": "Industrie & Produktion",
    "Energy": "Energie & Öl",
    "Utilities": "Versorger",
    "Real Estate": "Immobilien",
    "Communication Services": "Kommunikation & Medien",
    "Basic Materials": "Rohstoffe & Chemie"
}

COUNTRY_LOOKUP = {
    "United States": ("USA", "🇺🇸", "Nordamerika"),
    "USA": ("USA", "🇺🇸", "Nordamerika"),
    "US": ("USA", "🇺🇸", "Nordamerika"),
    "Germany": ("Deutschland", "🇩🇪", "Europa"),
    "Deutschland": ("Deutschland", "🇩🇪", "Europa"),
    "DE": ("Deutschland", "🇩🇪", "Europa"),
    "United Kingdom": ("Großbritannien", "🇬🇧", "Europa"),
    "Großbritannien": ("Großbritannien", "🇬🇧", "Europa"),
    "GB": ("Großbritannien", "🇬🇧", "Europa"),
    "Ireland": ("Irland", "🇮🇪", "Europa"),
    "Irland": ("Irland", "🇮🇪", "Europa"),
    "IE": ("Irland", "🇮🇪", "Europa"),
    "France": ("Frankreich", "🇫🇷", "Europa"),
    "Frankreich": ("Frankreich", "🇫🇷", "Europa"),
    "FR": ("Frankreich", "🇫🇷", "Europa"),
    "Switzerland": ("Schweiz", "🇨🇭", "Europa"),
    "Schweiz": ("Schweiz", "🇨🇭", "Europa"),
    "CH": ("Schweiz", "🇨🇭", "Europa"),
    "Netherlands": ("Niederlande", "🇳🇱", "Europa"),
    "Niederlande": ("Niederlande", "🇳🇱", "Europa"),
    "NL": ("Niederlande", "🇳🇱", "Europa"),
    "Japan": ("Japan", "🇯🇵", "Asien-Pazifik"),
    "JP": ("Japan", "🇯🇵", "Asien-Pazifik"),
    "China": ("China", "🇨🇳", "Schwellenländer"),
    "CN": ("China", "🇨🇳", "Schwellenländer"),
    "Canada": ("Kanada", "🇨🇦", "Nordamerika"),
    "Kanada": ("Kanada", "🇨🇦", "Nordamerika"),
    "CA": ("Kanada", "🇨🇦", "Nordamerika"),
    "Sweden": ("Schweden", "🇸🇪", "Europa"),
    "SE": ("Schweden", "🇸🇪", "Europa"),
    "Austria": ("Österreich", "🇦🇹", "Europa"),
    "AT": ("Österreich", "🇦🇹", "Europa"),
    "Denmark": ("Dänemark", "🇩🇰", "Europa"),
    "DK": ("Dänemark", "🇩🇰", "Europa")
}

MONTH_NAMES = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
MONTH_FULL = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]

def get_eur_exchange_rate(currency="USD"):
    curr = currency.upper()
    if curr == "EUR":
        return 1.0
    if market_store.showing():
        return market_store.get("fx", curr, 3600, lambda: _found_rate(curr)) or _last_known_rate(curr)

    now = time.time()
    if curr in FX_CACHE and (now - FX_CACHE[curr][1]) < FX_TTL_SECONDS:
        return FX_CACHE[curr][0]

    if now - FX_FAILED.get(curr, 0) < FX_TTL_SECONDS:
        return _last_known_rate(curr)
    try:
        pair = f"EUR{curr}=X"
        price = (yahoo_quote(pair) or {}).get("price")
        if not price:
            ticker = yf.Ticker(pair)
            price = ticker.fast_info.last_price or ticker.info.get("regularMarketPrice")
        if price and price > 0:
            rate = 1.0 / price
            FX_CACHE[curr] = (rate, now)
            FX_FAILED.pop(curr, None)
            set_setting(f"fx_last_{curr}", rate)
            return rate
    except Exception as e:
        logger.warning(f"Failed to fetch exchange rate for {curr}: {e}")
    FX_FAILED[curr] = time.time()
    return _last_known_rate(curr)


def _found_rate(curr):
    rate = get_eur_exchange_rate(curr)
    return rate, curr not in FX_FAILED


def _last_known_rate(curr):
    # the last rate that worked (stored, so short-lived jobs have it too) is far closer than a fixed number
    last = get_setting(f"fx_last_{curr}", "")
    if last:
        return float(last)
    if curr == "USD":
        return 0.92
    elif curr == "GBP":
        return 1.17
    elif curr == "CHF":
        return 1.05
    return 1.0

def _has_daily_prices(symbol):
    """Yahoo knows some listings (mostly Stuttgart, .SG) only by today's quote or not at all: useless for charts and history."""
    try:
        r = _YAHOO_HTTP.get(YAHOO_CHART_URL.format(symbol), params={"range": "1mo", "interval": "1d"}, timeout=6)
        closes = r.json()["chart"]["result"][0]["indicators"]["quote"][0].get("close") or []
    except Exception as e:
        logger.debug(f"price history check failed for {symbol}: {e}")
        return False
    return sum(1 for c in closes if c) >= 5


def resolve_symbol_from_isin(isin):
    """Try to find the best German/European symbol for an ISIN"""
    if demo.is_demo(isin):
        return demo.symbol(isin)
    try:
        search = yf.Search(isin, max_results=5)
        if search and search.quotes:
            symbols = [q["symbol"] for q in search.quotes if q.get("symbol")]
            # German listings first, but only one with a price history (Stuttgart often has a single quote)
            for sym in sorted(symbols, key=lambda s: not s.endswith((".DE", ".F", ".SG"))):
                if _has_daily_prices(sym):
                    return sym
    except Exception as e:
        logger.error(f"Error resolving ISIN {isin}: {e}")
    return None

_RESOLVE_CACHE = {}  # query -> (symbol, time); a ticker/ISIN maps to the same symbol all day
RESOLVE_TTL_SECONDS = 6 * 3600


def resolve_query_to_symbol(query):
    """Resolves any user search query (company name, ISIN, ticker) to a valid ticker symbol (cached: this used to
    cost an extra Yahoo round trip on every live quote)."""
    if not query:
        return ""
    q = str(query).strip()
    hit = _RESOLVE_CACHE.get(q)
    if hit and time.time() - hit[1] < RESOLVE_TTL_SECONDS:
        return hit[0]
    sym, found = _resolve_query_to_symbol(q)
    if found:  # not cached when Yahoo was unreachable and the query just came back unchanged
        _RESOLVE_CACHE[q] = (sym, time.time())
    return sym


def _resolve_query_to_symbol(q):
    """-> (symbol, found)"""
    if demo.is_demo(q):
        return demo.symbol(q) or q, True
    # Check ISIN (12 chars, 2 letters prefix)
    if len(q) == 12 and q[:2].isalpha():
        resolved = resolve_symbol_from_isin(q)
        if resolved:
            return resolved, True
            
    # If it is a clean short symbol (e.g. AAPL, NVDA, SAP.DE, RHM.DE), test if it's already a valid ticker
    if ("." in q or "-" in q or q.isupper()) and " " not in q:
        if yahoo_quote(q):
            return q, True

    # Search Yahoo Finance for the best matching equity / ETF symbol
    try:
        search = yf.Search(q, max_results=5)
        if search and search.quotes:
            # Prioritize German exchanges (.DE, .F) if query looks German or has German quotes
            for quote in search.quotes:
                sym = quote.get("symbol", "")
                if quote.get("quoteType") in ("EQUITY", "ETF") and (sym.endswith(".DE") or sym.endswith(".F")):
                    return sym, True
            # Next, find first equity or ETF
            for quote in search.quotes:
                if quote.get("quoteType") in ("EQUITY", "ETF", "MUTUALFUND", "INDEX"):
                    return quote.get("symbol"), True
            return search.quotes[0].get("symbol"), True
    except Exception as e:
        logger.error(f"Error resolving query {q}: {e}")

    return q, False

def search_stocks(query: str, limit: int = 10):
    """Searches across all global stocks, ETFs and local depot positions with autocomplete details."""
    q_str = (query or "").strip()
    if not q_str:
        return []
    
    cache_key = q_str.lower()
    now = time.time()
    if cache_key in SEARCH_CACHE and (now - SEARCH_CACHE[cache_key][1]) < 120:
        return SEARCH_CACHE[cache_key][0]

    results = []
    seen = set()

    # 1. Match local portfolio positions first
    try:
        positions = get_positions()
        for p in positions:
            p_text = f"{p.get('name', '')} {p.get('symbol', '')} {p.get('isin', '')}".lower()
            if q_str.lower() in p_text:
                sym = p.get("symbol") or p.get("isin")
                if sym and sym not in seen:
                    seen.add(sym)
                    results.append({
                        "symbol": sym,
                        "name": p.get("name") or sym,
                        "exchange": "Im Depot",
                        "type": "Im Depot",
                        "isin": p.get("isin", ""),
                        "price": p.get("current_price"),
                        "day_change_percent": p.get("day_change_percent"),
                        "currency": "EUR"
                    })
    except Exception as e:
        logger.debug(f"Local position search error: {e}")

    # 2. Search Yahoo Finance (Global stocks, ETFs, indices)
    try:
        search = yf.Search(q_str, max_results=15)
        for quote in (search.quotes or []):
            sym = quote.get("symbol")
            if not sym or sym in seen:
                continue
            q_type = quote.get("quoteType", "EQUITY")
            if q_type == "FUTURE":
                continue

            seen.add(sym)
            raw_ex = quote.get("exchange", "")
            exchange_label = EXCHANGE_MAP.get(raw_ex, raw_ex)
            type_label = TYPE_MAP.get(q_type, q_type.capitalize() if q_type else "Aktie")

            name = (quote.get("shortname") or quote.get("longname") or sym).strip()
            name = " ".join(name.split())

            cached_quote = QUOTE_CACHE.get(sym.upper())
            price = cached_quote.get("price") if cached_quote else None
            change = cached_quote.get("day_change_percent") if cached_quote else None

            results.append({
                "symbol": sym,
                "name": name,
                "exchange": exchange_label,
                "type": type_label,
                "isin": quote.get("isin", ""),
                "price": price,
                "day_change_percent": change,
                "currency": "EUR"
            })
            if len(results) >= limit:
                break
    except Exception as e:
        logger.error(f"Error in search_stocks for '{q_str}': {e}")

    SEARCH_CACHE[cache_key] = (results, now)
    return results

_PRIMARY_CACHE = {}


def primary_listing(symbol, name):
    """Analysts cover the home listing (AMZN), not secondary ones (AMZ.DE). Finds the main symbol."""
    if "." not in symbol or not name:
        return None
    if symbol in _PRIMARY_CACHE:
        return _PRIMARY_CACHE[symbol]
    found = None
    try:
        query = " ".join(name.replace(",", " ").split()[:2])
        for q in yf.Search(query, max_results=8).quotes or []:
            sym = q.get("symbol", "")
            if q.get("quoteType") == "EQUITY" and "." not in sym and sym != symbol:
                found = sym
                break
    except Exception as e:
        logger.debug(f"primary listing lookup failed for {symbol}: {e}")
    _PRIMARY_CACHE[symbol] = found
    return found


def _found_earnings_date(sym):
    day = get_earnings_date(sym)
    return day, bool(day)


def get_earnings_date(symbol_or_ticker, info=None):
    """
    Returns the next quarterly earnings date as ISO string (YYYY-MM-DD), or None.
    Uses in-memory cache (12h TTL) and falls back to primary listing for European symbols.
    """
    if isinstance(symbol_or_ticker, str):
        if demo.is_demo(symbol_or_ticker):
            return None      # stored with the position
        sym = symbol_or_ticker.strip().upper()
        if market_store.showing():
            return market_store.get("earnings", sym, EARNINGS_CACHE_TTL, lambda: _found_earnings_date(sym))
        now = time.time()
        if sym in EARNINGS_CACHE and (now - EARNINGS_CACHE[sym][1]) < EARNINGS_CACHE_TTL:
            return EARNINGS_CACHE[sym][0]
        try:
            ticker = yf.Ticker(sym)
        except Exception:
            return None
    else:
        ticker = symbol_or_ticker
        sym = (getattr(ticker, "ticker", "") or "").strip().upper()
        now = time.time()
        if sym and sym in EARNINGS_CACHE and (now - EARNINGS_CACHE[sym][1]) < EARNINGS_CACHE_TTL:
            return EARNINGS_CACHE[sym][0]

    date_str = None
    try:
        cal = getattr(ticker, "calendar", None)
        dates = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if dates:
            d = dates[0] if isinstance(dates, list) else dates
            if hasattr(d, "strftime"):
                date_str = d.strftime("%Y-%m-%d")
            elif hasattr(d, "date"):
                date_str = d.date().strftime("%Y-%m-%d")
            elif isinstance(d, str):
                date_str = d[:10]
    except Exception as e:
        logger.debug(f"Calendar check failed for {sym}: {e}")

    if not date_str:
        if info is None:
            try:
                info = ticker.info or {}
            except Exception:
                info = {}
        ts = info.get("earningsTimestamp") or info.get("earningsTimestampStart")
        if ts:
            try:
                date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            except Exception:
                pass

    if not date_str and sym:
        prim = primary_listing(sym, (info.get("shortName") or info.get("longName") or "") if info else "")
        if prim and prim.upper() != sym:
            date_str = get_earnings_date(prim)

    if sym:
        EARNINGS_CACHE[sym] = (date_str, time.time())
    return date_str


def extract_analyst_intelligence(ticker, symbol, current_price_eur, eur_rate):
    """
    Extracts deep Wall Street & European analyst intelligence:
    - Consensus price targets (Min / Mean / Max) and Upside
    - Recommendation breakdown (Strong Buy, Buy, Hold, Sell) and overall score
    - Latest individual analyst actions (newest first)
    """
    intelligence = {
        "has_analysts": False,
        "consensus": None,
        "ratings_summary": None,
        "top_analysts": []
    }

    # 1. Consensus price targets
    try:
        targets = getattr(ticker, "analyst_price_targets", None) or {}
        mean_p = targets.get("mean")
        high_p = targets.get("high")
        low_p = targets.get("low")
        if mean_p and mean_p > 0 and eur_rate:
            mean_eur = round(mean_p * eur_rate, 2)
            high_eur = round(high_p * eur_rate, 2) if high_p else mean_eur
            low_eur = round(low_p * eur_rate, 2) if low_p else mean_eur
            upside = round(((mean_eur - current_price_eur) / current_price_eur) * 100, 1) if current_price_eur > 0 else 0.0
            high_upside = round(((high_eur - current_price_eur) / current_price_eur) * 100, 1) if current_price_eur > 0 else 0.0
            intelligence["has_analysts"] = True
            intelligence["consensus"] = {
                "mean_target": mean_eur,
                "high_target": high_eur,
                "low_target": low_eur,
                "upside_percent": upside,
                "high_upside_percent": high_upside,
                "current_price": current_price_eur
            }
    except Exception as e:
        logger.debug(f"Failed to extract analyst price targets for {symbol}: {e}")

    # 2. Recommendation breakdown
    try:
        rec_sum = getattr(ticker, "recommendations_summary", None)
        if rec_sum is not None and not rec_sum.empty:
            row = rec_sum.iloc[0].to_dict()
            s_buy = int(row.get("strongBuy", 0))
            buy = int(row.get("buy", 0))
            hold = int(row.get("hold", 0))
            sell = int(row.get("sell", 0))
            s_sell = int(row.get("strongSell", 0))
            tot = s_buy + buy + hold + sell + s_sell
            if tot > 0:
                intelligence["has_analysts"] = True
                score = round((s_buy * 5 + buy * 4 + hold * 3 + sell * 2 + s_sell * 1) / tot, 2)
                intelligence["ratings_summary"] = {
                    "strong_buy": s_buy,
                    "buy": buy,
                    "hold": hold,
                    "sell": sell,
                    "strong_sell": s_sell,
                    "total": tot,
                    "score": score,
                    "label": "Starker Kauf" if score >= 4.3 else "Kauf" if score >= 3.6 else "Halten" if score >= 2.5 else "Verkauf"
                }
    except Exception as e:
        logger.debug(f"Failed to extract recommendations summary for {symbol}: {e}")

    # 3. Individual Analyst Ratings & Historical Accuracy
    try:
        ud = getattr(ticker, "upgrades_downgrades", None)
        if (ud is None or ud.empty) and "." in symbol:
            base_sym = symbol.split(".")[0]
            try:
                base_t = yf.Ticker(base_sym)
                ud = getattr(base_t, "upgrades_downgrades", None)
            except Exception:
                pass

        if ud is not None and not ud.empty:
            analysts_list = []
            seen_firms = set()

            for idx, r in ud.head(40).iterrows():
                firm = (r.get("Firm") or "").strip()
                if not firm or firm in seen_firms:
                    continue
                seen_firms.add(firm)

                to_grade_raw = str(r.get("ToGrade") or "")
                to_low = to_grade_raw.lower()
                if any(x in to_low for x in ["strong buy", "buy", "outperform", "overweight", "positive", "kauf"]):
                    grade_label = "Kauf"
                    grade_type = "BUY"
                elif any(x in to_low for x in ["underperform", "underweight", "sell", "reduce", "negative", "verkauf"]):
                    grade_label = "Verkauf"
                    grade_type = "SELL"
                else:
                    grade_label = "Halten"
                    grade_type = "HOLD"

                action_raw = str(r.get("priceTargetAction") or r.get("Action") or "").strip()
                if action_raw.lower() in ("raises", "up"):
                    action_label = "Kursziel erhöht"
                elif action_raw.lower() in ("lowers", "down"):
                    action_label = "Kursziel gesenkt"
                elif action_raw.lower() in ("maintains", "reit", "main"):
                    action_label = "Bestätigt"
                elif action_raw.lower() in ("announces", "init"):
                    action_label = "Neu aufgenommen"
                else:
                    action_label = action_raw or "Aktualisiert"

                curr_target = float(r.get("currentPriceTarget") or 0.0)
                prior_target = float(r.get("priorPriceTarget") or 0.0)

                target_eur = round(curr_target * eur_rate, 2) if curr_target > 0 and eur_rate else None
                prior_eur = round(prior_target * eur_rate, 2) if prior_target > 0 and eur_rate else None

                upside_pct = None
                if target_eur and current_price_eur > 0:
                    upside_pct = round(((target_eur - current_price_eur) / current_price_eur) * 100, 1)

                date_str = idx.strftime("%d.%m.%Y") if hasattr(idx, "strftime") else str(idx).split("T")[0]

                analysts_list.append({
                    "firm": firm,
                    "date": date_str,
                    "grade": grade_label,
                    "grade_type": grade_type,
                    "grade_raw": to_grade_raw,
                    "action": action_label,
                    "target_price": target_eur,
                    "prior_target_price": prior_eur,
                    "upside_percent": upside_pct
                })

            # newest first (yfinance delivers them by date already)
            intelligence["top_analysts"] = analysts_list
            if analysts_list:
                intelligence["has_analysts"] = True
    except Exception as e:
        logger.debug(f"Failed to extract analyst upgrades/downgrades for {symbol}: {e}")

    return intelligence

def get_analyst_radar():
    """
    Returns curated high-conviction market picks from top Wall Street & European analysts.
    """
    now = time.time()
    if RADAR_CACHE["data"] and (now - RADAR_CACHE["time"]) < 600:
        return RADAR_CACHE["data"]

    picks = [
        {"symbol": "NVDA", "name": "NVIDIA Corp.", "sector": "Künstliche Intelligenz"},
        {"symbol": "MSFT", "name": "Microsoft Corp.", "sector": "Cloud & Software"},
        {"symbol": "AAPL", "name": "Apple Inc.", "sector": "Consumer Tech"},
        {"symbol": "AMZN", "name": "Amazon.com Inc.", "sector": "E-Commerce & Cloud"},
        {"symbol": "GOOGL", "name": "Alphabet Inc.", "sector": "Online-Suche & KI"},
        {"symbol": "SAP.DE", "name": "SAP SE", "sector": "Unternehmenssoftware (DAX)"},
        {"symbol": "RHM.DE", "name": "Rheinmetall AG", "sector": "Verteidigung (DAX)"},
        {"symbol": "ALV.DE", "name": "Allianz SE", "sector": "Versicherung (DAX)"},
        {"symbol": "TSLA", "name": "Tesla Inc.", "sector": "E-Mobilität & Robotik"}
    ]

    from concurrent.futures import ThreadPoolExecutor

    radar_list = []

    def _fetch_radar_item(item):
        try:
            analysis = get_stock_analysis(item["symbol"], period="1mo")
            if not analysis:
                return None
            analysts = analysis.get("analysts") or {}
            consensus = analysts.get("consensus") or {}
            top = analysts.get("top_analysts", [])
            best_analyst = top[0] if top else None

            return {
                "symbol": analysis["symbol"],
                "name": analysis["name"],
                "sector": item["sector"],
                "price": analysis["price"],
                "day_change_percent": analysis["day_change_percent"],
                "upside_percent": consensus.get("upside_percent") or analysis.get("target_upside"),
                "mean_target": consensus.get("mean_target") or analysis.get("target_price"),
                "high_target": consensus.get("high_target"),
                "recommendation": analysis.get("recommendation"),
                "total_ratings": (analysts.get("ratings_summary") or {}).get("total"),
                "earnings_date": analysis.get("earnings_date"),
                "top_analyst": {
                    "firm": best_analyst["firm"],
                    "date": best_analyst["date"],
                    "target_price": best_analyst["target_price"],
                    "upside_percent": best_analyst["upside_percent"]
                } if best_analyst else None
            }
        except Exception as e:
            logger.debug(f"Radar pick error for {item['symbol']}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=6) as executor:
        results = executor.map(_fetch_radar_item, picks)
        for r in results:
            if r:
                radar_list.append(r)

    RADAR_CACHE["data"] = radar_list
    RADAR_CACHE["time"] = now
    return radar_list

def calculate_swing_trade_setup(hist, curr_price_eur, eur_rate, market_cap_eur=None, pe_ratio=None, low_52_eur=None, consensus_upside=None):
    """
    Swing-trade levels plus an honest assessment of them:
    - Support/resistance, buy range, ATR-based stop, targets, CRV
    - Probabilities (target first / stop first / neither within 20 trading days) from a
      Monte-Carlo barrier model, i.e. what a random walk with normal equity drift would do
    - Expected trade return after costs vs. simply holding for the same time
    - Historical hit rate of the same signal type from the walk-forward backtest (if available)
    """
    if hist is None or hist.empty or len(hist) < 60 or not curr_price_eur or curr_price_eur <= 0:
        return None

    try:
        import rulebook
        from quant import features, barrier_model, touch_probability, SWING_HORIZON_DAYS
        from backtest import get_swing_status_stats

        close, high, low = hist['Close'], hist['High'], hist['Low']
        f = features(hist)
        px = curr_price_eur
        atr = round(max(f["atr"] * eur_rate, px * 0.005), 2)

        sma20_raw = float(close.tail(20).mean())
        std20_raw = float(close.tail(20).std())
        sma20 = round(sma20_raw * eur_rate, 2)
        sma50 = round(f["sma50"] * eur_rate, 2)
        sma200 = round(f["sma200"] * eur_rate, 2) if f["sma200"] else None
        bb_upper = round((sma20_raw + 2 * std20_raw) * eur_rate, 2)
        bb_lower = round((sma20_raw - 2 * std20_raw) * eur_rate, 2)
        rsi = round(f["rsi"], 1)

        low_20 = round(float(low.tail(20).min()) * eur_rate, 2)
        high_20 = round(float(high.tail(20).max()) * eur_rate, 2)
        low_60 = round(float(low.tail(60).min()) * eur_rate, 2)
        high_60 = round(float(high.tail(60).max()) * eur_rate, 2)

        # Support: strongest floor below the price, resistance: nearest ceiling above it
        supports = [s for s in [bb_lower, sma50, low_20, sma200] if s and s < px * 0.995]
        support = max(supports) if supports else round(px - 2 * atr, 2)
        major_support = min(low_20, low_60, support)
        resistances = [r for r in [bb_upper, high_20, high_60] if r and r > px * 1.005]
        resistance = min(resistances) if resistances else round(px + 2 * atr, 2)
        major_resistance = max(high_20, high_60, resistance)

        buy_range_min = round(support * 0.995, 2)
        buy_range_max = round(min(support + 0.5 * atr, support * 1.03), 2)

        # Stop one ATR below support, but never closer than 1.5 ATR to the price (noise) and max -15 %
        stop_loss = round(max(min(support - atr, px - 1.5 * atr), px * 0.85), 2)
        stop_loss_pct = round((px - stop_loss) / px * 100, 1)

        target_1 = round(max(resistance, px + atr), 2)
        target_1_pct = round((target_1 - px) / px * 100, 1)
        target_2 = round(max(major_resistance, target_1 + atr), 2)
        target_2_pct = round((target_2 - px) / px * 100, 1)

        crv = round((target_1 - px) / max(px - stop_loss, 0.01), 2)
        channel_span = max(resistance - support, 0.01)
        channel_pos = round(max(0.0, min(100.0, (px - support) / channel_span * 100.0)), 1)

        if rsi < 30:
            setup_type = "Überverkauft (RSI < 30)"
        elif f["uptrend"]:
            setup_type = "Aufwärtstrend-Rücksetzer"
        elif sma200 and px < sma200:
            setup_type = "Unter 200-Tage-Linie (Abwärtstrend)"
        else:
            setup_type = "Seitwärts / ohne klaren Trend"

        if buy_range_min <= px <= buy_range_max:
            status, status_label, status_color = "IN_BUY_ZONE", "An der Unterstützung", "emerald"
        elif px > buy_range_max and (px - buy_range_max) / px <= 0.035:
            status, status_label, status_color = "NEAR_BUY_ZONE", "Knapp über Unterstützung", "sky"
        elif px >= resistance * 0.98:
            status, status_label, status_color = "RESISTANCE_ZONE", "Am Widerstand", "purple"
        else:
            status, status_label, status_color = "WAIT_FOR_DIP", "Kanalmitte", "amber"

        model = barrier_model(target_1_pct, stop_loss_pct, f["vol_daily"])
        model_t2 = barrier_model(target_2_pct, stop_loss_pct, f["vol_daily"])
        win_probability_percent = int(round(model["p_target"]))
        bt = get_swing_status_stats(status)

        # STRICT SIGNAL FILTER: Only declare a buy signal if there is a compelling, low-risk setup (no bad CRV, no buying at resistance, no huge stop)
        # The thresholds are the user's own (profile, swing_signal); without them there is no buy signal.
        sig = rulebook.optional("swing_signal")
        is_clear_signal = bool(
            sig and
            model["edge_vs_hold_pct"] > 0 and
            (bt is None or bt["edge_vs_hold_pct"] > 0) and
            crv >= sig["crv_min"] and
            status != "RESISTANCE_ZONE" and
            stop_loss_pct <= sig["stop_max_pct"] and
            target_1_pct >= stop_loss_pct * sig["target_per_stop"]
        )
        has_edge = is_clear_signal

        de = lambda v: f"{v:+.2f}".replace(".", ",")
        edge_txt = (f"Im Schnitt bringt ein 4-Wochen-Trade hier voraussichtlich {de(model['expected_return_pct'])} % (nach Kosten), "
                    f"einfaches Halten {de(model['hold_return_pct'])} %.")
        if bt:
            edge_txt += f" Früher brachten solche Trades im Schnitt {de(bt['avg_return_pct'])} %, Halten {de(bt['hold_return_pct'])} %."

        if sig and crv >= sig["strong_crv_min"] and status in ("IN_BUY_ZONE", "NEAR_BUY_ZONE") and stop_loss_pct <= sig["strong_stop_max_pct"]:
            action_hint = f"Top-Kaufsignal: Extrem starker Swing-Trade mit CRV von {crv}:1 an der Unterstützung. Geringes Risiko: Stop bei {stop_loss} € (-{stop_loss_pct} %), Ziel {target_1} € (+{target_1_pct} %). " + edge_txt
        elif has_edge:
            action_hint = f"Klares Kaufsignal: Überzeugendes Chance-Risiko-Verhältnis von {crv}:1 an Unterstützung. Stop {stop_loss} € (-{stop_loss_pct} %), Ziel {target_1} € (+{target_1_pct} %). " + edge_txt
        elif status == "RESISTANCE_ZONE" or (sig and (crv < sig["weak_crv_max"] or stop_loss_pct > sig["weak_stop_min_pct"])):
            action_hint = f"Kein Kauf empfohlen (Zu hohes Risiko): Das Chance-Risiko-Verhältnis ({crv}:1) ist ungünstig bzw. Kurs liegt am Widerstand. Stop-Risiko (-{stop_loss_pct} %) ist zu hoch für das verbleibende Potenzial (+{target_1_pct} %)."
        else:
            action_hint = f"Warten auf Rücksetzer: Aktuell kein klares Signal (CRV {crv}:1). Warten bis der Kurs näher an die Unterstützung ({support} €) kommt."

        quality = "Mega-Cap, profitabel" if (market_cap_eur or 0) > 80e9 and pe_ratio and 0 < pe_ratio < 95 else \
            "Large-Cap, profitabel" if (market_cap_eur or 0) > 15e9 and pe_ratio and 0 < pe_ratio < 95 else \
            "Profitabel" if pe_ratio and 0 < pe_ratio < 95 else "Ohne stabile Gewinne / unbekannt"

        long_target_3 = round(px * (1 + consensus_upside / 100), 2) if consensus_upside else None
        targets = [
            {"key": "t1", "label": "1. Kursziel", "source": "Widerstand", "price": target_1, "percent": target_1_pct,
             "horizon": f"bis {SWING_HORIZON_DAYS} Handelstage", "probability": model["p_target"],
             "p_stop": model["p_stop"], "p_neither": model["p_timeout"],
             "probability_note": "erreicht, bevor der Stop greift"},
            {"key": "t2", "label": "2. Kursziel", "source": "Ausbruch / nächster Widerstand", "price": target_2, "percent": target_2_pct,
             "horizon": f"bis {SWING_HORIZON_DAYS} Handelstage", "probability": model_t2["p_target"],
             "p_stop": model_t2["p_stop"], "p_neither": model_t2["p_timeout"],
             "probability_note": "erreicht, bevor der Stop greift"},
        ]
        if long_target_3 and consensus_upside > 0:
            targets.append({"key": "t3", "label": "Analysten-Kursziel", "source": "Ø Analysten-Konsens", "price": long_target_3,
                            "percent": round(consensus_upside, 1), "horizon": "12 Monate",
                            "probability": touch_probability(consensus_upside, f["vol_daily"], 252),
                            "probability_note": "mindestens einmal erreicht (ohne Stop)"})
        stop_info = {"price": stop_loss, "percent": stop_loss_pct, "probability": model["p_stop"],
                     "probability_note": "Stop greift vor dem 1. Kursziel"}
        long_target_3_pct = round(consensus_upside, 1) if consensus_upside else None

        plan_a = {
            "title": "Plan A: Swing-Trade (Long)",
            "time_horizon": f"bis {SWING_HORIZON_DAYS} Handelstage",
            "win_probability_percent": win_probability_percent,
            "stop_probability_percent": int(round(model["p_stop"])),
            "timeout_probability_percent": int(round(model["p_timeout"])),
            "target_price": target_1,
            "profit_potential_percent": target_1_pct,
            "max_risk_price": stop_loss,
            "max_risk_percent": stop_loss_pct,
            "crv": crv,
            "expected_return_percent": model["expected_return_pct"],
            "hold_return_percent": model["hold_return_pct"],
            "edge_vs_hold_percent": model["edge_vs_hold_pct"],
            "has_edge": has_edge,
            "summary": (f"Modell: {model['p_target']} % Ziel zuerst, {model['p_stop']} % Stop zuerst, {model['p_timeout']} % weder noch. " + edge_txt),
            "target_1": target_1, "target_1_pct": target_1_pct, "time_horizon_1": "1 bis 2 Wochen",
            "target_2": target_2, "target_2_pct": target_2_pct, "time_horizon_2": "2 bis 4 Wochen",
            "target_3": long_target_3, "target_3_pct": long_target_3_pct, "time_horizon_3": "Analysten-Kursziel (12 Monate)",
        }

        plan_b = {
            "strategy": "STRICT_STOP_LOSS",
            "title": "Plan B: Stop-Loss einhalten",
            "action": (f"Fällt der Kurs unter {stop_loss} € (-{stop_loss_pct} %), ist das Trade-Szenario widerlegt: verkaufen statt verbilligen. "
                       "Wer die Aktie stattdessen langfristig halten will, sollte das vor dem Kauf entscheiden – nicht erst nach dem Verlust."),
            "time_horizon": "Sofort bei Stop",
            "rebound_horizon": "Sofort bei Stop",
            "safety_rating": quality,
            "safety_percent": None,
            "fundamental_thesis": f"Qualitäts-Einstufung: {quality} (KGV {pe_ratio if pe_ratio else '–'}). Das ist eine Beschreibung, keine Erholungsgarantie.",
        }

        # Short side (mirror image)
        short_entry_min = round(resistance * 0.985, 2)
        short_entry_max = round(resistance * 1.015, 2)
        short_stop_loss = round(max(major_resistance, resistance + atr, px + 1.5 * atr), 2)
        short_stop_loss_pct = round((short_stop_loss - px) / px * 100, 1)
        short_target_1 = round(min((resistance + support) / 2, px - atr), 2)
        short_profit_1_pct = round((px - short_target_1) / px * 100, 1)
        short_target_2 = round(min(support, short_target_1 - atr), 2)
        short_profit_2_pct = round((px - short_target_2) / px * 100, 1)
        short_crv = round((px - short_target_1) / max(short_stop_loss - px, 0.01), 2)
        short_model = barrier_model(short_profit_1_pct, short_stop_loss_pct, f["vol_daily"], drift_pa=-0.07)
        short_edge = bool(short_model["expected_return_pct"] > 0)
        short_setup = {
            "title": "Short-Setup (Korrektur & Put)",
            "verdict": "ATTRACTIVE" if short_edge and status == "RESISTANCE_ZONE" else "AVOID" if not short_edge else "NEUTRAL",
            "verdict_label": ("Modell sieht leicht positiven Erwartungswert" if short_edge
                              else "Negativer Erwartungswert (Aktien steigen langfristig, Short kostet)"),
            "action": (f"Modell: {short_model['p_target']} % Ziel zuerst, {short_model['p_stop']} % Stop zuerst. "
                       f"Erwarteter Ertrag {short_model['expected_return_pct']:+.2f} % nach Kosten (ohne Optionsschein-Aufgeld/Finanzierung)."),
            "win_probability_percent": int(round(short_model["p_target"])),
            "crv": short_crv,
            "entry_range_min": short_entry_min, "entry_range_max": short_entry_max,
            "stop_loss": short_stop_loss, "stop_loss_percent": short_stop_loss_pct,
            "target_1": short_target_1, "profit_1_percent": short_profit_1_pct, "time_horizon_1": "1 bis 2 Wochen",
            "target_2": short_target_2, "profit_2_percent": short_profit_2_pct, "time_horizon_2": "2 bis 4 Wochen",
            "summary": f"Ziel 1 +{short_profit_1_pct} %, Ziel 2 +{short_profit_2_pct} %, Stop -{short_stop_loss_pct} %.",
        }

        return {
            "current_price": px,
            "support": support, "resistance": resistance,
            "major_support": major_support, "major_resistance": major_resistance,
            "buy_range_min": buy_range_min, "buy_range_max": buy_range_max,
            "stop_loss": stop_loss, "stop_loss_percent": stop_loss_pct,
            "target_1": target_1, "target_1_percent": target_1_pct,
            "target_2": target_2, "target_2_percent": target_2_pct,
            "target_3": long_target_3, "target_3_percent": long_target_3_pct,
            "crv": crv,
            "channel_position_percent": channel_pos,
            "channel_width_percent": round(channel_span / px * 100, 1),
            "rsi": rsi, "sma20": sma20, "sma50": sma50, "sma200": sma200,
            "atr": atr, "volatility_annual_percent": round(f["vol_annual_pct"], 1),
            "momentum_12_1_percent": round(f["mom_12_1"] * 100, 1) if f["mom_12_1"] is not None else None,
            "uptrend": f["uptrend"],
            "setup_type": setup_type,
            "status": status, "status_label": status_label, "status_color": status_color,
            "action_hint": action_hint,
            "win_probability_percent": win_probability_percent,
            "model": model,
            "backtest": bt,
            "has_edge": has_edge,
            "targets": targets, "stop_info": stop_info,
            "plan_a": plan_a, "plan_b": plan_b, "short_setup": short_setup,
        }
    except Exception as e:
        logger.debug(f"Error computing swing trade setup: {e}")
        return None

def get_swing_trades_radar():
    """
    Returns curated high-probability swing trade opportunities currently
    in attractive buy ranges, trading channels, or oversold rebound zones.
    """
    now = time.time()
    if SWING_CACHE["data"] and (now - SWING_CACHE["time"]) < 600:
        return SWING_CACHE["data"]

    from concurrent.futures import ThreadPoolExecutor

    # Curated watchlist of active swing trading instruments across US Tech & European Leaders
    watchlist = [
        {"symbol": "NVDA", "name": "NVIDIA Corp.", "sector": "KI & Halbleiter"},
        {"symbol": "TSLA", "name": "Tesla Inc.", "sector": "E-Mobilität & Robotik"},
        {"symbol": "AMZN", "name": "Amazon.com Inc.", "sector": "E-Commerce & Cloud"},
        {"symbol": "GOOGL", "name": "Alphabet Inc.", "sector": "Online-Suche & KI"},
        {"symbol": "MSFT", "name": "Microsoft Corp.", "sector": "Cloud & Software"},
        {"symbol": "AAPL", "name": "Apple Inc.", "sector": "Consumer Tech"},
        {"symbol": "META", "name": "Meta Platforms", "sector": "Social Media & KI"},
        {"symbol": "SAP.DE", "name": "SAP SE", "sector": "Software (DAX)"},
        {"symbol": "RHM.DE", "name": "Rheinmetall AG", "sector": "Rüstung (DAX)"},
        {"symbol": "ALV.DE", "name": "Allianz SE", "sector": "Finanzen (DAX)"},
        {"symbol": "SIE.DE", "name": "Siemens AG", "sector": "Industrie (DAX)"},
        {"symbol": "MBG.DE", "name": "Mercedes-Benz Group", "sector": "Automobil (DAX)"},
        {"symbol": "AIR.DE", "name": "Airbus SE", "sector": "Luft- & Raumfahrt"},
        {"symbol": "AMD", "name": "Advanced Micro Devices", "sector": "Halbleiter"},
        {"symbol": "NFLX", "name": "Netflix Inc.", "sector": "Streaming"},
        {"symbol": "V", "name": "Visa Inc.", "sector": "Zahlungstechnologie"}
    ]

    # Also add user's active portfolio holdings if not already present
    try:
        from database import get_positions
        positions = get_positions()
        existing_syms = {w["symbol"].upper() for w in watchlist}
        for pos in positions:
            sym = (pos.get("symbol") or "").strip()
            if sym and sym.upper() not in existing_syms and not sym.startswith("IE") and not sym.startswith("LU"):
                watchlist.append({
                    "symbol": sym,
                    "name": pos.get("name", sym),
                    "sector": "Aus deinem Depot"
                })
                existing_syms.add(sym.upper())
    except Exception as e:
        logger.debug(f"Could not append portfolio stocks to swing radar: {e}")

    swings_list = []

    def _fetch_swing_item(item):
        try:
            analysis = get_stock_analysis(item["symbol"], period="6mo")
            if not analysis:
                return None
            setup = analysis.get("swing_setup")
            if not setup:
                return None

            return {
                "symbol": analysis["symbol"],
                "name": analysis["name"],
                "sector": item["sector"],
                "price": analysis["price"],
                "day_change_percent": analysis["day_change_percent"],
                "swing": setup,
                "earnings_date": analysis.get("earnings_date"),
                # "dual engine" = trade has a measurable edge AND the stock is in a long-term uptrend
                "is_dual_engine": bool(setup.get("has_edge") and setup.get("uptrend")),
                "longterm_safety_percent": None,
                "longterm_horizon": None,
            }
        except Exception as e:
            logger.debug(f"Swing radar error for {item['symbol']}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=6) as executor:
        results = executor.map(_fetch_swing_item, watchlist)
        for r in results:
            if r:
                swings_list.append(r)

    import rulebook
    sig = rulebook.optional("swing_signal")      # the user's thresholds; without them no trade counts as good

    def _calc_recommendation_score(item):
        s = item.get("swing") or {}
        crv = s.get("crv") or 0.0
        status = s.get("status")
        stop_pct = s.get("stop_loss_percent") or 0.0
        t1_pct = s.get("target_1_percent") or 0.0
        has_edge = s.get("has_edge", False)

        # STRICT CRITERIA: A real swing trade must have a favorable risk/reward profile (CRV),
        # not be at resistance, and have controlled stop-loss risk
        is_top = bool(sig and crv >= sig["crv_min"] and status != "RESISTANCE_ZONE" and stop_pct <= sig["stop_max_pct"]
                      and t1_pct >= stop_pct * sig["target_per_stop"])
        is_exceptional = bool(is_top and crv >= sig["strong_crv_min"] and status in ("IN_BUY_ZONE", "NEAR_BUY_ZONE") and stop_pct <= sig["strong_stop_max_pct"])
        is_high_risk = bool(status == "RESISTANCE_ZONE" or t1_pct < stop_pct
                            or sig and (crv < sig["weak_crv_max"] or stop_pct > sig["weak_stop_min_pct"]))

        item["is_top_swing"] = is_top
        item["is_exceptional"] = is_exceptional
        item["is_high_risk"] = is_high_risk

        if is_exceptional:
            quality_score = 100.0 + crv * 10.0
        elif is_top:
            quality_score = 50.0 + crv * 5.0
        elif is_high_risk:
            quality_score = -50.0 - (10.0 - crv)
        else:
            quality_score = crv * 2.0

        item["recommendation_score"] = round(quality_score, 2)
        if "swing" in item:
            item["swing"]["is_top_swing"] = is_top
            item["swing"]["is_exceptional"] = is_exceptional
            item["swing"]["is_high_risk"] = is_high_risk
            item["swing"]["recommendation_score"] = round(quality_score, 2)
        return quality_score

    swings_list.sort(key=_calc_recommendation_score, reverse=True)

    # Assign clear 1. bis X. recommendation ranks
    for rank, item in enumerate(swings_list, 1):
        item["rank"] = rank
        if "swing" in item:
            item["swing"]["rank"] = rank

    SWING_CACHE["data"] = swings_list
    SWING_CACHE["time"] = now
    return swings_list

def fetch_live_quote(symbol_or_isin, force_refresh=False):
    """Fetches real-time price, day change, and currency for a symbol or ISIN"""
    if demo.is_demo(symbol_or_isin):
        return demo.quote(symbol_or_isin)
    now = time.time()
    key = symbol_or_isin.upper()

    if not force_refresh and key in QUOTE_CACHE:
        cached = QUOTE_CACHE[key]
        if (now - cached["time"]) < CACHE_TTL_SECONDS:
            return cached

    symbol = resolve_query_to_symbol(symbol_or_isin) or symbol_or_isin

    try:
        yq = yahoo_quote(symbol)
        if yq:
            last_price, prev_close, currency = yq["price"], yq["prev_close"], yq["currency"]
        else:
            ticker = yf.Ticker(symbol)
            info = ticker.fast_info
            last_price = getattr(info, "last_price", None)
            prev_close = getattr(info, "previous_close", None)
            currency = getattr(info, "currency", "EUR")

        if last_price is None:
            ticker = yf.Ticker(symbol)
            full_info = ticker.info
            last_price = full_info.get("regularMarketPrice")
            prev_close = full_info.get("regularMarketPreviousClose")
            currency = full_info.get("currency", "EUR")

        if last_price is not None:
            eur_rate = get_eur_exchange_rate(currency)
            price_eur = round(last_price * eur_rate, 2)
            
            if prev_close and prev_close > 0:
                day_change_amount = round((last_price - prev_close) * eur_rate, 2)
                day_change_percent = round(((last_price - prev_close) / prev_close) * 100, 2)
            else:
                day_change_amount = 0.0
                day_change_percent = 0.0

            result = {
                "symbol": symbol,
                "price": price_eur,
                "currency": "EUR",
                "day_change_percent": day_change_percent,
                "day_change_amount": day_change_amount,
                "time": now,
                "raw_price": round(last_price, 2),
                "raw_currency": currency,
                "name": (yq or {}).get("name"),
            }
            QUOTE_CACHE[key] = result
            QUOTE_CACHE[symbol.upper()] = result
            return result
    except Exception as e:
        logger.error(f"Failed to fetch live quote for {symbol_or_isin}: {e}")

    if key in QUOTE_CACHE:
        return QUOTE_CACHE[key]

    return None

TRADEGATE_URL = "https://www.tradegatebsx.com/refresh.php"


def _tg_num(v):
    """Tradegate mixes floats and German number strings ("1.234,50")."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:  # prices from 1.000 € on come with a (non-breaking) space as thousands separator: "1 371,60"
        return float(re.sub(r"\s", "", str(v)).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def fetch_tradegate_quote(isin):
    """Real-time EUR quote from Tradegate (trades 8-22 h, also during US hours). Yahoo's German
    exchange quotes are 15 min delayed and thin, so this is the primary source for depot positions."""
    if not isin or len(isin) != 12 or demo.is_demo(isin):
        return None
    try:
        r = _TG_HTTP.get(TRADEGATE_URL, params={"isin": isin}, timeout=8)
        j = r.json() if r.status_code == 200 and r.text.strip() else None
    except Exception as e:
        logger.warning(f"Tradegate quote failed for {isin}: {e}")
        return None
    if not j:
        return None
    bid, ask = _tg_num(j.get("bid")), _tg_num(j.get("ask"))
    last = _tg_num(j.get("last")) or (round((bid + ask) / 2, 4) if bid and ask else None)
    prev = _tg_num(j.get("close"))
    if not last:
        return None
    mid = (bid + ask) / 2 if bid and ask and 0 <= ask - bid < 0.01 * ask else None
    return {"symbol": isin, "price": round(last, 2), "currency": "EUR", "mid": round(mid, 4) if mid else None,
            "day_change_percent": round((last - prev) / prev * 100, 2) if prev else 0.0,
            "day_change_amount": round(last - prev, 2) if prev else 0.0,
            "time": time.time(), "raw_price": round(last, 2), "raw_currency": "EUR", "source": "tradegate",
            "bid": bid, "ask": ask, "prev_close": prev, "day_high": _tg_num(j.get("high")), "day_low": _tg_num(j.get("low"))}


def _quote_isin(pos, tx_isins):
    """Positions the broker portal lists without ISIN ("…_NAME", plugin_run.save) use the ISIN of their booked transactions."""
    import re
    isin = pos.get("isin") or ""
    if "_" not in isin:
        return isin
    norm = lambda n: re.sub(r"[^A-Z0-9]", "", (n or "").upper())
    name = norm(pos.get("name"))
    for tx_name, tx_isin in tx_isins:
        if name and (name in tx_name or tx_name in name):
            return tx_isin
    return isin


def update_all_positions_quotes(force=True):
    import re
    from concurrent.futures import ThreadPoolExecutor
    from database import get_transactions
    positions = get_positions()
    updated, prices = [], []
    tx_isins = [(re.sub(r"[^A-Z0-9]", "", (t.get("name") or "").upper()), t["isin"])
                for t in get_transactions(limit=None) if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", t.get("isin") or "")]
    quote_isin = {p.get("isin"): _quote_isin(p, tx_isins) for p in positions}
    from trading_calendar import position_market_closed, tradegate_usable
    with ThreadPoolExecutor(6) as ex:
        tg = dict(zip([p.get("isin") for p in positions],
                      ex.map(lambda p: fetch_tradegate_quote(quote_isin[p.get("isin")]) if tradegate_usable(quote_isin[p.get("isin")]) else None, positions)))

    for pos in positions:
        isin = pos.get("isin")
        symbol = pos.get("symbol") or isin

        quote = tg.get(isin) or fetch_live_quote(symbol, force_refresh=force)
        if not quote and isin:
            quote = fetch_live_quote(isin, force_refresh=force)
        if quote and position_market_closed(quote_isin[isin]):  # nothing trades today: no day change
            quote = {**quote, "day_change_percent": 0.0, "day_change_amount": 0.0}

        if quote:
            prices.append((isin, quote["price"], quote["day_change_percent"], quote["day_change_amount"]))
            updated.append({
                "isin": isin,
                "symbol": quote["symbol"],
                "price": quote["price"],
                "change": quote["day_change_percent"]
            })

        # Update next earnings date if applicable
        from universe import is_fund
        if not is_fund(symbol, pos.get("name", "")):
            ed = get_earnings_date(symbol)
            if ed and ed != pos.get("next_earnings_date"):
                try:
                    update_position_earnings_date(isin, ed)
                except Exception:
                    pass
    update_position_prices(prices)
    return updated

def get_stock_analysis(symbol_or_isin, period="1mo"):
    """
    Returns deep fundamental analysis and chart history for a stock or ETF
    """
    cache_key = f"{symbol_or_isin.upper()}_{period}"
    now = time.time()
    if cache_key in ANALYSIS_CACHE and (now - ANALYSIS_CACHE[cache_key][1]) < 180:
        return ANALYSIS_CACHE[cache_key][0]

    symbol = resolve_query_to_symbol(symbol_or_isin) or symbol_or_isin

    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}
        fast = ticker.fast_info

        currency = getattr(fast, "currency", info.get("currency", "EUR"))
        eur_rate = get_eur_exchange_rate(currency)

        current_price = getattr(fast, "last_price", info.get("regularMarketPrice", 0.0))
        current_price_eur = round(current_price * eur_rate, 2) if current_price else 0.0

        prev_close = getattr(fast, "previous_close", info.get("regularMarketPreviousClose", 0.0))
        day_change_pct = round(((current_price - prev_close) / prev_close) * 100, 2) if prev_close else 0.0

        # Fundamentals
        pe_ratio = info.get("trailingPE") or info.get("forwardPE")
        pe_ratio = round(pe_ratio, 1) if pe_ratio else None

        raw_market_cap = info.get("marketCap") or getattr(fast, "market_cap", None)
        market_cap_eur = round(raw_market_cap * eur_rate, 0) if raw_market_cap else None

        high_52 = info.get("fiftyTwoWeekHigh") or getattr(fast, "year_high", None)
        low_52 = info.get("fiftyTwoWeekLow") or getattr(fast, "year_low", None)

        high_52_eur = round(high_52 * eur_rate, 2) if high_52 else None
        low_52_eur = round(low_52 * eur_rate, 2) if low_52 else None

        # 52w range percentage (where does the stock sit between low and high: 0% to 100%)
        range_52_pct = 50
        if high_52_eur and low_52_eur and (high_52_eur - low_52_eur) > 0:
            range_52_pct = round(((current_price_eur - low_52_eur) / (high_52_eur - low_52_eur)) * 100, 1)
            range_52_pct = max(0, min(100, range_52_pct))

        div_yield = info.get("dividendYield")
        div_yield_pct = 0.0
        if div_yield:
            # yfinance returns dividendYield already as a percentage (e.g. 0.74 for 0.74%, 4.1 for 4.1%)
            div_yield_pct = round(div_yield if div_yield > 0.05 else div_yield * 100, 2)

        # Analyst ratings
        recommendation = info.get("recommendationKey", "none")
        target_price = info.get("targetMeanPrice")
        target_price_eur = round(target_price * eur_rate, 2) if target_price else None

        target_upside = None
        if target_price_eur and current_price_eur > 0:
            target_upside = round(((target_price_eur - current_price_eur) / current_price_eur) * 100, 1)

        raw_sector = info.get("sector", "ETF / Sonstige")
        sector = SECTOR_MAP.get(raw_sector, raw_sector)
        industry = info.get("industry", "")

        # Fetch Chart points
        # intraday bars for short periods (same as frontend/src/local/market.js INTRADAY)
        intraday = {"1d": "5m", "5d": "30m"}.get(period)
        hist = ticker.history(period=period, interval=intraday) if intraday else ticker.history(period=period)
        chart_points = []
        if not hist.empty:
            fmt = "%H:%M" if period == "1d" else "%d.%m %H h" if period == "5d" else "%d.%m" if period == "1mo" else "%m.%y"
            has_ohlc = all(k in hist.columns for k in ["Open", "High", "Low", "Close"])
            for d in hist.index:
                c = float(hist.loc[d, "Close"])
                o = float(hist.loc[d, "Open"]) if has_ohlc else c
                h = float(hist.loc[d, "High"]) if has_ohlc else c
                l = float(hist.loc[d, "Low"]) if has_ohlc else c
                chart_points.append({
                    "date": d.strftime(fmt),
                    "full_date": d.strftime("%d.%m.%Y %H:%M") if hasattr(d, "strftime") else str(d),
                    "close": round(c * eur_rate, 2),
                    "open": round(o * eur_rate, 2),
                    "high": round(h * eur_rate, 2),
                    "low": round(l * eur_rate, 2),
                    "close_orig": round(c, 2),
                    "open_orig": round(o, 2),
                    "high_orig": round(h, 2),
                    "low_orig": round(l, 2),
                })

        # Historical series for Swing Trade calculations (ensure at least 6 months for moving averages)
        from quant import load_history
        hist_for_swing = load_history(symbol)
        if hist_for_swing is None or len(hist_for_swing) < 260:
            try:
                hist_for_swing = ticker.history(period="2y")
            except Exception:
                hist_for_swing = hist
        else:
            hist_for_swing = hist_for_swing.tail(520)

        country_raw = info.get("country", "")
        # Extract dividend payout months if available
        payout_months = []
        try:
            divs = ticker.dividends
            if not divs.empty:
                payout_months = sorted(list(set(d.month for d in divs.tail(4).index)))
        except Exception:
            pass

        # Deep Analyst Intelligence
        analysts = extract_analyst_intelligence(ticker, symbol, current_price_eur, eur_rate)
        if not analysts.get("consensus") or ((analysts.get("ratings_summary") or {}).get("total") or 0) < 3:
            prim = primary_listing(symbol, info.get("shortName") or info.get("longName") or "")
            if prim:
                try:
                    pt = yf.Ticker(prim)
                    p_rate = get_eur_exchange_rate(getattr(pt.fast_info, "currency", "USD") or "USD")
                    alt = extract_analyst_intelligence(pt, prim, current_price_eur, p_rate)
                    if alt.get("consensus"):
                        alt["source_symbol"] = prim
                        analysts = alt
                        pinfo = pt.info or {}
                        recommendation = pinfo.get("recommendationKey", recommendation)
                        if pinfo.get("targetMeanPrice"):
                            target_price_eur = round(pinfo["targetMeanPrice"] * p_rate, 2)
                            target_upside = round((target_price_eur - current_price_eur) / current_price_eur * 100, 1) if current_price_eur > 0 else None
                except Exception as e:
                    logger.debug(f"analyst fallback {prim} failed: {e}")
        consensus_upside = (analysts.get("consensus") or {}).get("upside_percent") or target_upside

        swing_setup = calculate_swing_trade_setup(
            hist_for_swing,
            current_price_eur,
            eur_rate,
            market_cap_eur=market_cap_eur,
            pe_ratio=pe_ratio,
            low_52_eur=low_52_eur,
            consensus_upside=consensus_upside
        )

        earnings_date = get_earnings_date(ticker, info)
        if not earnings_date and symbol:
            prim = primary_listing(symbol, info.get("shortName") or info.get("longName") or "")
            if prim and prim.upper() != symbol.upper():
                earnings_date = get_earnings_date(prim)

        result = {
            "symbol": symbol,
            "isin": symbol_or_isin if (symbol_or_isin and len(symbol_or_isin) == 12) else (info.get("isin") or ""),
            "name": info.get("shortName") or info.get("longName") or symbol,
            "price": current_price_eur,
            "price_orig": round(current_price, 2) if current_price else None,
            "original_currency": currency,
            "eur_rate": round(eur_rate, 4),
            "day_change_percent": day_change_pct,
            "currency": "EUR",
            "pe_ratio": pe_ratio,
            "market_cap": market_cap_eur,
            "fifty_two_week_high": high_52_eur,
            "fifty_two_week_low": low_52_eur,
            "fifty_two_week_high_orig": round(high_52, 2) if high_52 else None,
            "fifty_two_week_low_orig": round(low_52, 2) if low_52 else None,
            "range_52_pct": range_52_pct,
            "dividend_yield": div_yield_pct,
            "recommendation": recommendation,
            "target_price": target_price_eur,
            "target_price_orig": round(target_price, 2) if target_price else None,
            "target_upside": target_upside,
            "sector": sector,
            "industry": industry,
            "country": country_raw,
            "website": info.get("website", ""),
            "payout_months": payout_months,
            "description": info.get("longBusinessSummary", "")[:350] + "..." if info.get("longBusinessSummary") else "",
            "chart_points": chart_points,
            "analysts": analysts,
            "swing_setup": swing_setup,
            "earnings_date": earnings_date
        }

        ANALYSIS_CACHE[cache_key] = (result, now)
        return result
    except Exception as e:
        logger.error(f"Error fetching analysis for {symbol_or_isin}: {e}")
        return None

_HOT_STOCKS_CACHE = {"time": 0, "data": None}
HOT_STOCKS_TTL = 120  # 2 minutes

def get_hot_stocks():
    """
    Returns the most active and hottest stocks with trading volume, traded shares,
    price, day change, and turnover.
    """
    now = time.time()
    if _HOT_STOCKS_CACHE["data"] and (now - _HOT_STOCKS_CACHE["time"]) < HOT_STOCKS_TTL:
        return _HOT_STOCKS_CACHE["data"]

    def _fmt_vol(v):
        if not v:
            return "0 Stk."
        if v >= 1_000_000_000:
            return f"{v / 1_000_000_000:.2f} Mrd. Stk."
        if v >= 1_000_000:
            return f"{v / 1_000_000:.1f} Mio. Stk."
        if v >= 1_000:
            return f"{v / 1_000:.0f} Tsd. Stk."
        return f"{v} Stk."

    def _fmt_turnover(v, curr="USD"):
        sym = "€" if curr == "EUR" else "$"
        if not v:
            return f"0 {sym}"
        if v >= 1_000_000_000:
            return f"{v / 1_000_000_000:.2f} Mrd. {sym}"
        if v >= 1_000_000:
            return f"{v / 1_000_000:.1f} Mio. {sym}"
        return f"{v:.0f} {sym}"

    global_actives = []
    try:
        res = yf.screen("most_actives")
        quotes = res.get("quotes", [])
        for q in quotes[:12]:
            vol = q.get("regularMarketVolume") or 0
            px = q.get("regularMarketPrice") or 0
            curr = q.get("currency", "USD")
            chg = q.get("regularMarketChangePercent") or 0
            turnover = vol * px
            global_actives.append({
                "symbol": q.get("symbol"),
                "name": q.get("shortName") or q.get("longName") or q.get("symbol"),
                "price": round(float(px), 2),
                "currency": curr,
                "day_change_percent": round(float(chg), 2),
                "volume": int(vol),
                "volume_fmt": _fmt_vol(vol),
                "turnover": round(turnover, 0),
                "turnover_fmt": _fmt_turnover(turnover, curr),
                "region": "GLOBAL"
            })
    except Exception as e:
        logger.warning(f"Error fetching global most actives: {e}")

    dax_actives = []
    try:
        dax_symbols = "MBG.DE IFX.DE SAP.DE BMW.DE DTE.DE DBK.DE RHM.DE SIE.DE ALV.DE VOW3.DE"
        tickers = yf.Tickers(dax_symbols)
        for sym, t in tickers.tickers.items():
            fi = t.fast_info
            vol = getattr(fi, "last_volume", 0) or 0
            px = getattr(fi, "last_price", 0) or 0
            prev = getattr(fi, "previous_close", 0) or px
            chg = ((px - prev) / prev * 100) if prev else 0.0
            turnover = vol * px
            dax_actives.append({
                "symbol": sym,
                "name": sym.replace(".DE", ""),
                "price": round(float(px), 2),
                "currency": "EUR",
                "day_change_percent": round(float(chg), 2),
                "volume": int(vol),
                "volume_fmt": _fmt_vol(vol),
                "turnover": round(turnover, 0),
                "turnover_fmt": _fmt_turnover(turnover, "EUR"),
                "region": "DAX"
            })
        dax_actives.sort(key=lambda x: x["volume"], reverse=True)
    except Exception as e:
        logger.warning(f"Error fetching dax actives: {e}")

    result = {
        "global": global_actives,
        "dax": dax_actives,
    }
    _HOT_STOCKS_CACHE["time"] = now
    _HOT_STOCKS_CACHE["data"] = result
    return result

def get_portfolio_analysis(positions=None, table=None):
    """Aggregates rich portfolio insights: sector diversification, country/region allocation, 12-month dividend schedule, top/bottom movers, risk check.
    positions: defaults to the real depot; the Sim-Depot passes its own. table: see converted.py."""
    import converted
    positions = converted.holdings(get_positions() if positions is None else positions, table)
    if not positions:
        return {
            "sectors": [],
            "countries": [],
            "regions": [],
            "dividends": {
                "total_annual": 0.0,
                "yield_portfolio": 0.0,
                "yield_cost": 0.0,
                "monthly_average": 0.0,
                "monthly_calendar": [{"month": m, "name": MONTH_NAMES[m-1], "fullName": MONTH_FULL[m-1], "amount": 0.0, "stocks": []} for m in range(1, 13)],
                "stocks": []
            },
            "diversification": {
                "rating": "Keine Daten",
                "score": 0,
                "risk_level": "Unbekannt",
                "position_count": 0,
                "sector_count": 0,
                "country_count": 0,
                "top_1_name": "-",
                "top_1_weight": 0.0,
                "top_3_weight": 0.0,
                "recommendations": ["Fügen Sie Positionen hinzu, um die Analyse zu aktivieren."],  # i18n-ok: shown via advice
                "advice": [{"k": "structure.advice_empty"}]
            },
            "estimated_annual_dividends": 0.0,
            "top_performers": [],
            "bottom_performers": []
        }

    # same source as get_portfolio_analytics(), so both views show the same sectors and dividends
    from analytics import get_position_dividend_info, position_profile, warm_metadata
    warm_metadata(positions)
    total_value = sum(pos.get("shares", 0) * (pos.get("current_price") or pos.get("buy_price", 0)) for pos in positions)
    total_cost = sum(pos.get("shares", 0) * pos.get("buy_price", 0) for pos in positions)

    sectors_dict = {}
    countries_dict = {}
    regions_dict = {}
    annual_dividends = 0.0
    movers = []
    dividend_stocks = []
    
    # 12 monthly slots: 1 to 12
    monthly_calendar_map = {m: {"month": m, "name": MONTH_NAMES[m-1], "fullName": MONTH_FULL[m-1], "amount": 0.0, "stocks": []} for m in range(1, 13)}

    for pos in positions:
        shares = pos.get("shares", 0)
        curr_price = pos.get("current_price") or pos.get("buy_price", 0)
        pos_val = round(shares * curr_price, 2)
        
        sym = pos.get("symbol") or pos.get("isin")
        info = get_position_dividend_info(pos, table)

        # Sector
        sector, country = position_profile(pos)
        if sector not in sectors_dict:
            sectors_dict[sector] = {"value": 0.0, "stocks": []}
        sectors_dict[sector]["value"] += pos_val
        sectors_dict[sector]["stocks"].append({"name": pos.get("name"), "symbol": sym, "value": pos_val})

        # Country & Region
        country_name, country_flag, region_name = COUNTRY_LOOKUP.get(country) or (country, "", "Global / Sonstige")

        if country_name not in countries_dict:
            countries_dict[country_name] = {"name": country_name, "flag": country_flag, "region": region_name, "value": 0.0, "stocks": []}
        countries_dict[country_name]["value"] += pos_val
        countries_dict[country_name]["stocks"].append({"name": pos.get("name"), "value": pos_val})

        if region_name not in regions_dict:
            regions_dict[region_name] = {"name": region_name, "value": 0.0}
        regions_dict[region_name]["value"] += pos_val

        # Dividends
        div_yield = info["dividend_yield"] or 0.0
        stock_annual_payout = info["annual_dividend_total"]
        annual_dividends += stock_annual_payout

        payout_months = info["payment_months"]

        if div_yield > 0 and stock_annual_payout > 0:
            payout_months_short = ", ".join([MONTH_NAMES[m-1] for m in payout_months if 1 <= m <= 12])
            per_month_share = round(stock_annual_payout / len(payout_months), 2) if payout_months else 0.0
            
            dividend_stocks.append({
                "name": pos.get("name"),
                "symbol": sym,
                "isin": pos.get("isin"),
                "shares": shares,
                "current_price": curr_price,
                "position_value": pos_val,
                "dividend_yield": div_yield,
                "annual_payout": stock_annual_payout,
                "monthly_payout": round(stock_annual_payout / 12, 2),
                "payout_months": payout_months,
                "payout_months_names": payout_months_short
            })

            for m in payout_months:
                if 1 <= m <= 12:
                    monthly_calendar_map[m]["amount"] += per_month_share
                    monthly_calendar_map[m]["stocks"].append({
                        "name": pos.get("name"),
                        "amount": per_month_share
                    })

        # Movers / Performance
        buy_price = pos.get("buy_price", 0)
        profit_pct = round(((curr_price - buy_price) / buy_price) * 100, 2) if buy_price > 0 else 0.0
        movers.append({
            "name": pos.get("name"),
            "symbol": sym,
            "broker": pos.get("broker"),
            "value": round(pos_val, 2),
            "profit_pct": profit_pct,
            "day_change_pct": pos.get("day_change_percent", 0.0)
        })

    # Sector breakdown list
    sectors_list = []
    for sec, data in sectors_dict.items():
        val = round(data["value"], 2)
        pct = round((val / total_value * 100), 1) if total_value > 0 else 0.0
        sectors_list.append({
            "name": sec,
            "value": val,
            "percent": pct,
            "count": len(data["stocks"]),
            "stocks": sorted(data["stocks"], key=lambda s: s["value"], reverse=True)
        })
    sectors_list.sort(key=lambda x: x["value"], reverse=True)

    # Country breakdown list
    countries_list = []
    for c_name, data in countries_dict.items():
        val = round(data["value"], 2)
        pct = round((val / total_value * 100), 1) if total_value > 0 else 0.0
        countries_list.append({
            "name": c_name,
            "flag": data["flag"],
            "region": data["region"],
            "value": val,
            "percent": pct,
            "count": len(data["stocks"])
        })
    countries_list.sort(key=lambda x: x["value"], reverse=True)

    # Region breakdown list
    regions_list = []
    for r_name, data in regions_dict.items():
        val = round(data["value"], 2)
        pct = round((val / total_value * 100), 1) if total_value > 0 else 0.0
        regions_list.append({
            "name": r_name,
            "value": val,
            "percent": pct
        })
    regions_list.sort(key=lambda x: x["value"], reverse=True)

    # Sort dividend stocks
    dividend_stocks.sort(key=lambda x: x["annual_payout"], reverse=True)
    monthly_calendar = []
    for m in range(1, 13):
        item = monthly_calendar_map[m]
        item["amount"] = round(item["amount"], 2)
        monthly_calendar.append(item)

    # Diversification & Risk Analysis
    sorted_positions = sorted(movers, key=lambda x: x["value"], reverse=True)
    pos_count = len(positions)
    top_1_val = sorted_positions[0]["value"] if sorted_positions else 0.0
    top_1_pct = round((top_1_val / total_value * 100), 1) if total_value > 0 else 0.0
    top_1_name = sorted_positions[0]["name"] if sorted_positions else "-"
    top_3_val = sum(p["value"] for p in sorted_positions[:3])
    top_3_pct = round((top_3_val / total_value * 100), 1) if total_value > 0 else 0.0

    # Rating calculation
    recommendations, advice = [], []   # advice: the same sentences as keys, for the app's language
    if top_1_pct > 40:
        rating = "Erhöhtes Klumpenrisiko"
        score = 55
        risk_level = "Erhöht"
        recommendations.append(f"Position '{top_1_name}' dominiert mit {top_1_pct}% das Gesamtdepot.")  # i18n-ok
        advice.append({"k": "structure.advice_top1", "v": {"name": top_1_name, "share": {"pct": top_1_pct, "d": 2}}})
    elif top_3_pct > 75 and pos_count >= 5:
        rating = "Konzentriert"
        score = 68
        risk_level = "Moderat"
        recommendations.append(f"Die Top-3 Positionen machen {top_3_pct}% aus. Erwäge breitere Zukäufe.")  # i18n-ok
        advice.append({"k": "structure.advice_top3", "v": {"share": {"pct": top_3_pct, "d": 2}}})
    elif pos_count >= 8 and top_1_pct <= 20:
        rating = "Optimal diversifiziert"
        score = 95
        risk_level = "Niedrig"
        recommendations.append("Hervorragende Balance über Einzelwerte und Branchen.")  # i18n-ok
        advice.append({"k": "structure.advice_great"})
    else:
        rating = "Gute Basis-Streuung"
        score = 82
        risk_level = "Solide"
        recommendations.append("Gesunde Verteilung. Weitere Titel können das Klumpenrisiko noch weiter senken.")  # i18n-ok
        advice.append({"k": "structure.advice_ok"})

    if len(sectors_list) <= 2:
        recommendations.append(f"Nur {len(sectors_list)} Branchen abgedeckt. Zukäufe in defensive Sektoren wie Gesundheit oder Konsum prüfen.")  # i18n-ok
        advice.append({"k": "structure.advice_few", "v": {"n": len(sectors_list)}})
    else:
        recommendations.append(f"Solide Branchenverteilung über {len(sectors_list)} verschiedene Sektoren.")  # i18n-ok
        advice.append({"k": "structure.advice_sectors", "v": {"n": len(sectors_list)}})

    diversification = {
        "rating": rating,
        "score": score,
        "risk_level": risk_level,
        "position_count": pos_count,
        "sector_count": len(sectors_list),
        "country_count": len(countries_list),
        "top_1_name": top_1_name,
        "top_1_weight": top_1_pct,
        "top_3_weight": top_3_pct,
        "recommendations": recommendations,
        "advice": advice
    }

    # Sort movers
    movers.sort(key=lambda x: x["profit_pct"], reverse=True)
    top_performers = movers[:3]
    bottom_performers = sorted(movers, key=lambda x: x["profit_pct"])[:3]

    div_yield_portfolio = round((annual_dividends / total_value * 100), 2) if total_value > 0 else 0.0
    div_yield_cost = round((annual_dividends / total_cost * 100), 2) if total_cost > 0 else 0.0

    return {
        "sectors": sectors_list,
        "countries": countries_list,
        "regions": regions_list,
        "dividends": {
            "total_annual": round(annual_dividends, 2),
            "yield_portfolio": div_yield_portfolio,
            "yield_cost": div_yield_cost,
            "monthly_average": round(annual_dividends / 12, 2),
            "monthly_calendar": monthly_calendar,
            "stocks": dividend_stocks
        },
        "diversification": diversification,
        "estimated_annual_dividends": round(annual_dividends, 2),
        "top_performers": top_performers,
        "bottom_performers": bottom_performers
    }

def get_portfolio_health_check():
    """
    Per-holding verdict derived from the advisor's latest run (no hard-coded claims):
    trend, momentum rank, weight, historical 3-year outcome, open hints and tax if sold.
    """
    import advisor
    res = advisor.get_last_result()
    alerts = advisor.list_alerts(active_only=True)
    by_symbol = {}
    for a in alerts:
        by_symbol.setdefault(a.get("symbol"), []).append(a)

    items = []
    for h in res.get("holdings") or []:
        f = h.get("features") or {}
        hs = by_symbol.get(h["symbol"], [])
        actions = {a["action"] for a in hs}
        if "REDUCE" in actions:
            verdict, badge = "REDUCE", "Gewicht reduzieren"
        elif f and f.get("uptrend") is False and not h.get("fund"):
            verdict, badge = "HOLD_WATCH", "Halten, Trend schwach"
        else:
            verdict, badge = "HOLD", "Halten"
        hist3 = h.get("history_3y") or {}
        items.append({
            "symbol": h["symbol"], "name": h["name"], "total_value": h["value"], "weight": h["weight"],
            "fund": h.get("fund"), "momentum_rank_pct": h.get("momentum_rank_pct"),
            "uptrend": f.get("uptrend"), "dist_sma200_pct": f.get("dist_sma200_pct"),
            "volatility_pct": f.get("vol_annual_pct"),
            "history_3y_positive_pct": hist3.get("positive_pct"), "history_3y_worst_pct": hist3.get("worst_pct"),
            "history_3y_samples": hist3.get("samples"),
            "unrealized_gain": h.get("unrealized_gain"), "tax_if_sold": h.get("tax_if_sold"),
            "verdict": verdict, "verdict_badge": badge,
            "alerts": [{"id": a["id"], "title": a["title"], "action": a["action"], "severity": a["severity"]} for a in hs],
        })
    return {
        "items": items,
        "total_value": res.get("total_value", 0.0),
        "run": res.get("run"),
        "candidates": res.get("candidates") or [],
    }
