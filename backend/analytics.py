import logging
import time
from datetime import datetime
from typing import List, Dict, Any, Optional

import yfinance as yf

import demo
import market_store
from database import get_positions, get_transactions
from trade_history import calculate_closed_trades
from market_data import get_eur_exchange_rate, resolve_symbol_from_isin, SECTOR_MAP
from universe import is_fund

logger = logging.getLogger(__name__)

# Cache for dividend and metadata lookups: {key: (data, timestamp)}
DIVIDEND_CACHE: Dict[str, Any] = {}
METADATA_CACHE: Dict[str, Any] = {}
CACHE_TTL = 3600  # 1 hour

COUNTRY_MAP = {
    "United States": "USA",
    "United States of America": "USA",
    "Germany": "Deutschland",
    "United Kingdom": "Großbritannien",
    "Great Britain": "Großbritannien",
    "Ireland": "Irland",
    "France": "Frankreich",
    "Netherlands": "Niederlande",
    "Switzerland": "Schweiz",
    "Japan": "Japan",
    "China": "China",
    "Canada": "Kanada",
    "Australia": "Australien",
    "Sweden": "Schweden",
    "Denmark": "Dänemark",
    "Spain": "Spanien",
    "Italy": "Italien",
    "Austria": "Österreich",
    "Belgium": "Belgien",
    "Norway": "Norwegen",
    "Finland": "Finnland",
    "Luxembourg": "Luxemburg",
}

ISIN_COUNTRY_MAP = {
    "US": "USA",
    "DE": "Deutschland",
    "IE": "Irland",
    "GB": "Großbritannien",
    "FR": "Frankreich",
    "NL": "Niederlande",
    "CH": "Schweiz",
    "JP": "Japan",
    "CN": "China",
    "CA": "Kanada",
    "AU": "Australien",
    "SE": "Schweden",
    "DK": "Dänemark",
    "ES": "Spanien",
    "IT": "Italien",
    "AT": "Österreich",
    "BE": "Belgien",
    "NO": "Norwegen",
    "FI": "Finnland",
    "LU": "Luxemburg",
}

MONTH_NAMES = [
    (1, "Januar", "Jan"),
    (2, "Februar", "Feb"),
    (3, "März", "Mär"),
    (4, "April", "Apr"),
    (5, "Mai", "Mai"),
    (6, "Juni", "Jun"),
    (7, "Juli", "Jul"),
    (8, "August", "Aug"),
    (9, "September", "Sep"),
    (10, "Oktober", "Okt"),
    (11, "November", "Nov"),
    (12, "Dezember", "Dez"),
]

YEARLY = "Jährlich"
CONSUMER_GOODS = "Konsumgüter"

# Known default values for popular dividend stocks
KNOWN_STOCK_DATA = {
    "DE0005190003": {
        "name": "BMW AG",
        "symbols": ["BMW", "BMW.DE"],
        "annual_dividend": 4.4,
        "currency": "EUR",
        "yield_percent": 7.0,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Zyklischer Konsum",
        "country": "Deutschland",
        "next_ex_date": "2026-05-14",
    },
    "DE0005200000": {
        "name": "Beiersdorf AG",
        "symbols": ["BEI", "BEI.DE"],
        "annual_dividend": 1.0,
        "currency": "EUR",
        "yield_percent": 1.3,
        "frequency": YEARLY,
        "payment_months": [4],
        "sector": CONSUMER_GOODS,
        "country": "Deutschland",
        "next_ex_date": "2026-04-24",
    },
    "DE0005552004": {
        "name": "DHL Group",
        "symbols": ["DHL", "DHL.DE"],
        "annual_dividend": 1.9,
        "currency": "EUR",
        "yield_percent": 3.2,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Industrie & Produktion",
        "country": "Deutschland",
        "next_ex_date": "2026-05-06",
    },
    "DE0005557508": {
        "name": "Deutsche Telekom",
        "symbols": ["DTE", "DTE.DE"],
        "annual_dividend": 0.77,
        "currency": "EUR",
        "yield_percent": 3.4,
        "frequency": YEARLY,
        "payment_months": [4],
        "sector": "Kommunikation & Medien",
        "country": "Deutschland",
        "next_ex_date": "2027-04-10",
    },
    "DE0006048432": {
        "name": "Henkel AG & Co. KGaA",
        "symbols": ["HEN3", "HEN3.DE"],
        "annual_dividend": 2.07,
        "currency": "EUR",
        "yield_percent": 2.4,
        "frequency": YEARLY,
        "payment_months": [4],
        "sector": CONSUMER_GOODS,
        "country": "Deutschland",
        "next_ex_date": "2026-04-28",
    },
    "DE0006231004": {
        "name": "Infineon Technologies AG",
        "symbols": ["IFX", "IFX.DE"],
        "annual_dividend": 0.35,
        "currency": "EUR",
        "yield_percent": 0.7,
        "frequency": YEARLY,
        "payment_months": [2],
        "sector": "Technologie",
        "country": "Deutschland",
        "next_ex_date": "2026-02-20",
    },
    "DE0007100000": {
        "name": "Mercedes-Benz Group",
        "symbols": ["MBG", "MBG.DE"],
        "annual_dividend": 5.30,
        "currency": "EUR",
        "yield_percent": 8.5,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Zyklischer Konsum",
        "country": "Deutschland",
        "next_ex_date": "2027-05-09",
    },
    "DE0007164600": {
        "name": "SAP SE",
        "symbols": ["SAP", "SAP.DE"],
        "annual_dividend": 2.20,
        "currency": "EUR",
        "yield_percent": 1.2,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Technologie",
        "country": "Deutschland",
        "next_ex_date": "2027-05-16",
    },
    "DE0007236101": {
        "name": "Siemens AG",
        "symbols": ["SIE", "SIE.DE"],
        "annual_dividend": 4.70,
        "currency": "EUR",
        "yield_percent": 2.7,
        "frequency": YEARLY,
        "payment_months": [2],
        "sector": "Industrie & Produktion",
        "country": "Deutschland",
        "next_ex_date": "2027-02-12",
    },
    "DE0008404005": {
        "name": "Allianz SE",
        "symbols": ["ALV", "ALV.DE"],
        "annual_dividend": 17.10,
        "currency": "EUR",
        "yield_percent": 4.8,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Finanzen & Banken",
        "country": "Deutschland",
        "next_ex_date": "2027-05-07",
    },
    "DE0008430026": {
        "name": "Münchener Rück / Munich Re",
        "symbols": ["MUV2", "MUV2.DE"],
        "annual_dividend": 15.00,
        "currency": "EUR",
        "yield_percent": 3.5,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Finanzen & Banken",
        "country": "Deutschland",
        "next_ex_date": "2027-05-02",
    },
    "DE000A1DAHH0": {
        "name": "Brenntag SE",
        "symbols": ["BNR", "BNR.DE"],
        "annual_dividend": 1.9,
        "currency": "EUR",
        "yield_percent": 3.5,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Rohstoffe & Chemie",
        "country": "Deutschland",
        "next_ex_date": "2026-05-21",
    },
    "DE000A1EWWW0": {
        "name": "adidas AG",
        "symbols": ["ADS", "ADS.DE"],
        "annual_dividend": 2.8,
        "currency": "EUR",
        "yield_percent": 1.7,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Zyklischer Konsum",
        "country": "Deutschland",
        "next_ex_date": "2026-05-08",
    },
    "DE000A1ML7J1": {
        "name": "Vonovia SE",
        "symbols": ["VNA", "VNA.DE"],
        "annual_dividend": 1.25,
        "currency": "EUR",
        "yield_percent": 7.0,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Immobilien",
        "country": "Deutschland",
        "next_ex_date": "2026-05-22",
    },
    "DE000BASF111": {
        "name": "BASF SE",
        "symbols": ["BAS", "BAS.DE"],
        "annual_dividend": 3.40,
        "currency": "EUR",
        "yield_percent": 7.2,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Rohstoffe & Chemie",
        "country": "Deutschland",
        "next_ex_date": "2027-05-03",
    },
    "DE000CBK1001": {
        "name": "Commerzbank AG",
        "symbols": ["CBK", "CBK.DE"],
        "annual_dividend": 1.1,
        "currency": "EUR",
        "yield_percent": 3.3,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Finanzen & Banken",
        "country": "Deutschland",
        "next_ex_date": "2026-05-21",
    },
    "DE000SYM9999": {
        "name": "Symrise AG",
        "symbols": ["SY1", "SY1.DE"],
        "annual_dividend": 1.25,
        "currency": "EUR",
        "yield_percent": 1.3,
        "frequency": YEARLY,
        "payment_months": [5],
        "sector": "Rohstoffe & Chemie",
        "country": "Deutschland",
        "next_ex_date": "2026-05-07",
    },
    "DE000ZAL1111": {
        "name": "Zalando SE",
        "symbols": ["ZAL", "ZAL.DE"],
        "annual_dividend": 0.0,
        "currency": "EUR",
        "yield_percent": 0.0,
        "frequency": "Keine",
        "payment_months": [],
        "sector": "Zyklischer Konsum",
        "country": "Deutschland",
        "next_ex_date": None,
    },
    "IE000S9YS762": {
        "name": "Linde plc",
        "symbols": ["LIN", "LIN.DE"],
        "annual_dividend": 5.56,
        "currency": "USD",
        "yield_percent": 1.3,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Rohstoffe & Chemie",
        "country": "Großbritannien",
        "next_ex_date": "2026-09-03",
    },
    "NL0010273215": {
        "name": "ASML Holding NV",
        "symbols": ["ASML", "ASML.AS"],
        "annual_dividend": 6.40,
        "currency": "EUR",
        "yield_percent": 0.9,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": "Technologie",
        "country": "Niederlande",
        "next_ex_date": "2026-10-31",
    },
    "US00724F1012": {
        "name": "Adobe Inc.",
        "symbols": ["ADBE", "ADB.DE"],
        "annual_dividend": 0.0,
        "currency": "USD",
        "yield_percent": 0.0,
        "frequency": "Keine",
        "payment_months": [],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": None,
    },
    "US02079K3059": {
        "name": "Alphabet Inc. (Class A)",
        "symbols": ["GOOGL", "ABEA.DE"],
        "annual_dividend": 0.80,
        "currency": "USD",
        "yield_percent": 0.5,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2026-09-08",
    },
    "US0231351067": {
        "name": "Amazon.com Inc.",
        "symbols": ["AMZN", "AMZ.DE"],
        "annual_dividend": 0.0,
        "currency": "USD",
        "yield_percent": 0.0,
        "frequency": "Keine",
        "payment_months": [],
        "sector": "Zyklischer Konsum",
        "country": "USA",
        "next_ex_date": None,
    },
    "US0378331005": {
        "name": "Apple Inc.",
        "symbols": ["AAPL", "APC.DE"],
        "annual_dividend": 1.04,
        "currency": "USD",
        "yield_percent": 0.5,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2026-08-08",
    },
    "US1491231015": {
        "name": "Caterpillar Inc.",
        "symbols": ["CAT", "CAT1.DE"],
        "annual_dividend": 6.52,
        "currency": "USD",
        "yield_percent": 1.1,
        "frequency": "Quartalsweise",
        "payment_months": [1, 4, 7, 10],
        "sector": "Industrie & Produktion",
        "country": "USA",
        "next_ex_date": "2027-01-22",
    },
    "US1667641005": {
        "name": "Chevron Corporation",
        "symbols": ["CVX", "CHV.DE"],
        "annual_dividend": 7.12,
        "currency": "USD",
        "yield_percent": 3.4,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": "Energie & Öl",
        "country": "USA",
        "next_ex_date": "2026-11-18",
    },
    "US17275R1023": {
        "name": "Cisco Systems, Inc.",
        "symbols": ["CSCO", "CIS.DE"],
        "annual_dividend": 1.68,
        "currency": "USD",
        "yield_percent": 1.3,
        "frequency": "Quartalsweise",
        "payment_months": [1, 4, 7, 10],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2027-01-04",
    },
    "US1729674242": {
        "name": "Citigroup Inc.",
        "symbols": ["C", "TRVC.DE"],
        "annual_dividend": 2.68,
        "currency": "USD",
        "yield_percent": 2.4,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": "Finanzen & Banken",
        "country": "USA",
        "next_ex_date": "2026-11-02",
    },
    "US1912161007": {
        "name": "Coca-Cola Co.",
        "symbols": ["KO", "CCC3.DE"],
        "annual_dividend": 1.94,
        "currency": "USD",
        "yield_percent": 3.0,
        "frequency": "Quartalsweise",
        "payment_months": [4, 7, 10, 12],
        "sector": CONSUMER_GOODS,
        "country": "USA",
        "next_ex_date": "2026-09-14",
    },
    "US1941621039": {
        "name": "Colgate-Palmolive Company",
        "symbols": ["CL", "CPA.DE"],
        "annual_dividend": 2.12,
        "currency": "USD",
        "yield_percent": 2.2,
        "frequency": "Quartalsweise",
        "payment_months": [1, 4, 7, 10],
        "sector": CONSUMER_GOODS,
        "country": "USA",
        "next_ex_date": "2027-01-21",
    },
    "US4781601046": {
        "name": "Johnson & Johnson",
        "symbols": ["JNJ", "JNJ.DE"],
        "annual_dividend": 4.96,
        "currency": "USD",
        "yield_percent": 3.1,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Gesundheitswesen",
        "country": "USA",
        "next_ex_date": "2026-08-25",
    },
    "US5801351017": {
        "name": "McDonald's Corporation",
        "symbols": ["MCD", "MDO.DE"],
        "annual_dividend": 7.72,
        "currency": "USD",
        "yield_percent": 2.7,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Zyklischer Konsum",
        "country": "USA",
        "next_ex_date": "2026-12-01",
    },
    "US5949181045": {
        "name": "Microsoft Corp.",
        "symbols": ["MSFT", "MSF.DE"],
        "annual_dividend": 3.00,
        "currency": "USD",
        "yield_percent": 0.8,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2026-11-19",
    },
    "US67066G1040": {
        "name": "Nvidia Corp.",
        "symbols": ["NVDA", "NVD.DE"],
        "annual_dividend": 0.04,
        "currency": "USD",
        "yield_percent": 0.03,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2026-09-11",
    },
    "US68389X1054": {
        "name": "Oracle Corporation",
        "symbols": ["ORCL", "ORC.DE"],
        "annual_dividend": 2.0,
        "currency": "USD",
        "yield_percent": 1.7,
        "frequency": "Quartalsweise",
        "payment_months": [1, 4, 7, 10],
        "sector": "Technologie",
        "country": "USA",
        "next_ex_date": "2027-01-08",
    },
    "US7134481081": {
        "name": "PepsiCo, Inc.",
        "symbols": ["PEP", "PEP.DE"],
        "annual_dividend": 5.92,
        "currency": "USD",
        "yield_percent": 4.2,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": CONSUMER_GOODS,
        "country": "USA",
        "next_ex_date": "2026-12-04",
    },
    "US7427181091": {
        "name": "Procter & Gamble",
        "symbols": ["PG", "PRG.DE"],
        "annual_dividend": 4.03,
        "currency": "USD",
        "yield_percent": 2.4,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": CONSUMER_GOODS,
        "country": "USA",
        "next_ex_date": "2026-10-18",
    },
    "US8552441094": {
        "name": "Starbucks Corporation",
        "symbols": ["SBUX", "SRB.DE"],
        "annual_dividend": 2.52,
        "currency": "USD",
        "yield_percent": 2.4,
        "frequency": "Quartalsweise",
        "payment_months": [2, 5, 8, 11],
        "sector": "Zyklischer Konsum",
        "country": "USA",
        "next_ex_date": "2026-11-13",
    },
    "US88160R1014": {
        "name": "Tesla Inc.",
        "symbols": ["TSLA", "TL0.DE"],
        "annual_dividend": 0.0,
        "currency": "USD",
        "yield_percent": 0.0,
        "frequency": "Keine",
        "payment_months": [],
        "sector": "Zyklischer Konsum",
        "country": "USA",
        "next_ex_date": None,
    },
    "US92826C8394": {
        "name": "Visa Inc.",
        "symbols": ["V", "3V64.DE"],
        "annual_dividend": 2.36,
        "currency": "USD",
        "yield_percent": 0.8,
        "frequency": "Quartalsweise",
        "payment_months": [3, 6, 9, 12],
        "sector": "Finanzen & Banken",
        "country": "USA",
        "next_ex_date": "2026-08-11",
    },
    "US9311421039": {
        "name": "Walmart Inc.",
        "symbols": ["WMT", "WMT.DE"],
        "annual_dividend": 0.99,
        "currency": "USD",
        "yield_percent": 0.8,
        "frequency": "Quartalsweise",
        "payment_months": [3, 5, 8, 12],
        "sector": CONSUMER_GOODS,
        "country": "USA",
        "next_ex_date": "2026-12-11",
    },
}

# Fast lookup index by symbol or name fragments
SYMBOL_LOOKUP: Dict[str, dict] = {}
for isin_key, data in KNOWN_STOCK_DATA.items():
    SYMBOL_LOOKUP[isin_key.upper()] = data
    for s in data.get("symbols", []):
        SYMBOL_LOOKUP[s.upper()] = data


AMBIGUOUS_BRANDS = {"deutsche", "siemens", "johnson"}


def find_known_stock_data(isin: str, symbol: Optional[str] = None, name: Optional[str] = None) -> Optional[dict]:
    """Finds known stock entry by ISIN, symbol, or name fragment."""
    if isin and isin.upper() in SYMBOL_LOOKUP:
        return SYMBOL_LOOKUP[isin.upper()]

    if symbol and symbol.upper() in SYMBOL_LOOKUP:
        return SYMBOL_LOOKUP[symbol.upper()]

    # Check name heuristics
    if name:
        name_lower = name.lower()
        for k_isin, data in KNOWN_STOCK_DATA.items():
            k_name = data["name"].lower()
            # Check main brand word (e.g. "allianz", "basf", "tesla"); where other companies
            # start with the same word (Deutsche Bank, Siemens Energy) the whole name has to match
            main_word = k_name.split()[0]
            if (k_name if main_word in AMBIGUOUS_BRANDS else main_word) in name_lower:
                return data

    return None


PRIMARY_TICKERS = {
    "2PP.DE": "PYPL",
    "3V64.DE": "V",
    "ADB.DE": "ADBE",
    "AMZ.DE": "AMZN",
    "APC.DE": "AAPL",
    "CAT1.DE": "CAT",
    "CCC3.DE": "KO",
    "CHV.DE": "CVX",
    "CIS.DE": "CSCO",
    "CPA.DE": "CL",
    "FB2A.DE": "META",
    "INL.DE": "INTC",
    "LIN.DE": "LIN",
    "MDO.DE": "MCD",
    "MSF.DE": "MSFT",
    "NFC.DE": "NFLX",
    "NVD.DE": "NVDA",
    "NWT.DE": "WFC",
    "ORC.DE": "ORCL",
    "PEP.DE": "PEP",
    "SRB.DE": "SBUX",
    "TL0.DE": "TSLA",
    "TRVC.DE": "C",
    "TSA.DE": "TSLA",
    "WMT.DE": "WMT",
}


def _count_days(meta):
    """Days until the ex and pay date, as of today."""
    today_d = datetime.now().date()
    if meta["next_ex_date"]:
        try:
            meta["days_until_ex"] = (datetime.strptime(meta["next_ex_date"], "%Y-%m-%d").date() - today_d).days
        except Exception:
            pass
    if meta["next_pay_date"]:
        try:
            meta["days_until_pay"] = (datetime.strptime(meta["next_pay_date"], "%Y-%m-%d").date() - today_d).days
        except Exception:
            pass


def _load_metadata(isin, symbol):
    """(metadata, whether Yahoo really answered, whether it failed)"""
    meta = {
        "sector": "Sonstige",
        "country": "Sonstige",
        "live_country": None,   # as reported by Yahoo, not guessed from the ISIN
        "dividend_rate": None,
        "dividend_yield": None,
        "currency": "EUR",
        "next_ex_date": None,
        "next_pay_date": None,
        "days_until_ex": None,
        "days_until_pay": None,
    }
    good = failed = False

    # ISIN default for country
    if isin and len(isin) >= 2:
        meta["country"] = ISIN_COUNTRY_MAP.get(isin[:2].upper(), "Sonstige")

    lookup_sym = symbol
    if not lookup_sym or len(lookup_sym) == 12:
        lookup_sym = resolve_symbol_from_isin(isin) or isin

    if lookup_sym:
        try:
            ticker = yf.Ticker(lookup_sym)
            fast = getattr(ticker, "fast_info", None)
            info = getattr(ticker, "info", None) or {}

            # Sector
            raw_sector = info.get("sector")
            if raw_sector:
                meta["sector"] = SECTOR_MAP.get(raw_sector, raw_sector)

            # Country
            raw_country = info.get("country")
            if raw_country:
                meta["country"] = meta["live_country"] = COUNTRY_MAP.get(raw_country, raw_country)

            # Currency
            curr = getattr(fast, "currency", info.get("currency", "EUR"))
            if curr:
                meta["currency"] = curr

            # Dividend info
            meta["dividend_rate"] = info.get("dividendRate")
            raw_yield = info.get("dividendYield")
            if raw_yield is not None:
                # yfinance usually returns percentage like 0.72 or 1.31
                meta["dividend_yield"] = round(raw_yield if raw_yield > 0.05 else raw_yield * 100, 2)

            # Helper for calendar dates
            def _extract_date(val):
                if val is None:
                    return None
                if hasattr(val, "strftime"):
                    return val.strftime("%Y-%m-%d")
                if hasattr(val, "date"):
                    return val.date().strftime("%Y-%m-%d")
                if isinstance(val, (int, float)) and val > 1e8:
                    try:
                        return datetime.fromtimestamp(val).strftime("%Y-%m-%d")
                    except Exception:
                        return None
                if isinstance(val, str) and len(val) >= 10:
                    return val[:10]
                return None

            cal = getattr(ticker, "calendar", None) or {}
            ex_date_val = cal.get("Ex-Dividend Date") if isinstance(cal, dict) else None
            pay_date_val = cal.get("Dividend Date") if isinstance(cal, dict) else None

            meta["next_ex_date"] = _extract_date(ex_date_val) or _extract_date(info.get("exDividendDate"))
            meta["next_pay_date"] = _extract_date(pay_date_val) or _extract_date(info.get("dividendDate"))

            # Fallback to primary US listing if local listing is empty or outdated
            prim_sym = PRIMARY_TICKERS.get(lookup_sym)
            if prim_sym and (not meta["next_ex_date"] or meta["dividend_rate"] is None):
                try:
                    p_ticker = yf.Ticker(prim_sym)
                    p_info = getattr(p_ticker, "info", None) or {}
                    p_cal = getattr(p_ticker, "calendar", None) or {}
                    if meta["dividend_rate"] is None:
                        meta["dividend_rate"] = p_info.get("dividendRate")
                    if meta["dividend_yield"] is None:
                        p_raw_yield = p_info.get("dividendYield")
                        if p_raw_yield is not None:
                            meta["dividend_yield"] = round(p_raw_yield if p_raw_yield > 0.05 else p_raw_yield * 100, 2)
                    p_ex = _extract_date(p_cal.get("Ex-Dividend Date") if isinstance(p_cal, dict) else None) or _extract_date(p_info.get("exDividendDate"))
                    p_pay = _extract_date(p_cal.get("Dividend Date") if isinstance(p_cal, dict) else None) or _extract_date(p_info.get("dividendDate"))
                    if p_ex:
                        meta["next_ex_date"] = p_ex
                    if p_pay:
                        meta["next_pay_date"] = p_pay
                except Exception:
                    pass
            good = bool(info.get("quoteType") or info.get("sector"))     # Yahoo answers without an error, but empty, too
            _count_days(meta)

        except Exception as e:
            logger.warning(f"Error fetching yfinance metadata for {lookup_sym}: {e}")
            failed = True

    return meta, good, failed


def fetch_live_stock_metadata(isin: str, symbol: Optional[str] = None) -> dict:
    """
    Fetches fundamental metadata (sector, country, dividend yield/rate, ex-date, pay-date) from yfinance,
    with local caching.
    """
    if demo.is_demo(symbol or isin):
        meta = demo.metadata(symbol or isin)
        if meta:
            return meta
    cache_key = (isin or symbol or "").upper()
    if market_store.showing():
        meta = {**market_store.get("meta", cache_key, CACHE_TTL, lambda: _found_metadata(isin, symbol, cache_key)),
                "days_until_ex": None, "days_until_pay": None}
        _count_days(meta)      # stored on an earlier day
        return meta

    now = time.time()
    if cache_key in METADATA_CACHE:
        cached, ts = METADATA_CACHE[cache_key]
        if (now - ts) < CACHE_TTL:
            return cached

    meta, _, failed = _load_metadata(isin, symbol)
    # after a failure ask again in two minutes, not in an hour
    METADATA_CACHE[cache_key] = (meta, now - (CACHE_TTL - 120) if failed else now)
    return meta


def _found_metadata(isin, symbol, cache_key):
    meta, good, failed = _load_metadata(isin, symbol)
    if good and not failed:
        METADATA_CACHE[cache_key] = (meta, time.time())
    return meta, good and not failed


def warm_metadata(positions: List[dict]) -> None:
    """Fetches the metadata of all positions in parallel; the loops over the positions then read it from the cache."""
    market_store.spread(lambda p: fetch_live_stock_metadata(isin=(p.get("isin") or "").strip(), symbol=(p.get("symbol") or "").strip()), positions)


def position_profile(pos: dict) -> tuple:
    """(sector, country) of a position: Yahoo first, then the app's own table (Yahoo knows no sector for some listings)."""
    isin, symbol, name = ((pos.get(k) or "").strip() for k in ("isin", "symbol", "name"))
    known = find_known_stock_data(isin=isin, symbol=symbol, name=name) or {}
    meta = fetch_live_stock_metadata(isin=isin, symbol=symbol)
    sector = meta.get("sector")
    if not sector or sector == "Sonstige":
        sector = known.get("sector") or ("ETF / Sonstige" if is_fund(symbol, name) else "Sonstige")
    return sector, meta.get("live_country") or known.get("country") or meta.get("country") or "Sonstige"


def calculate_all_time_profit(positions: Optional[List[dict]] = None, broker: Optional[str] = None, table=None) -> dict:
    """
    Calculates portfolio all-time profit:
    Combines open positions unrealized profit with closed trades realized profit.
    """
    if positions is None:
        positions = get_positions(broker=broker)

    open_cost = 0.0
    open_value = 0.0

    for pos in positions:
        shares = float(pos.get("shares", 0.0))
        buy_price = float(pos.get("buy_price", 0.0))
        current_price = float(pos.get("current_price") or buy_price)

        open_cost += shares * buy_price
        open_value += shares * current_price

    open_cost = round(open_cost, 2)
    open_value = round(open_value, 2)
    unrealized_profit = round(open_value - open_cost, 2)
    unrealized_profit_percent = round((unrealized_profit / open_cost * 100), 2) if open_cost > 0 else 0.0

    closed_data = calculate_closed_trades(broker, table)
    closed_summary = closed_data.get("summary", {})
    closed_trades = closed_data.get("closed_trades", [])

    realized_profit = round(closed_summary.get("total_realized_profit", 0.0), 2)
    closed_cost = sum(float(t.get("cost_basis") or 0.0) for t in closed_trades if t.get("cost_basis") is not None)
    closed_cost = round(closed_cost, 2)

    all_time_profit = round(unrealized_profit + realized_profit, 2)
    total_invested_cost = round(open_cost + closed_cost, 2) if (open_cost + closed_cost) > 0 else open_cost
    all_time_return_percent = round((all_time_profit / total_invested_cost * 100), 2) if total_invested_cost > 0 else 0.0

    return {
        "total_value": open_value,
        "total_cost": open_cost,
        "unrealized_profit": unrealized_profit,
        "unrealized_profit_percent": unrealized_profit_percent,
        "realized_profit": realized_profit,
        "closed_cost": closed_cost,
        "total_invested_cost": total_invested_cost,
        "all_time_profit": all_time_profit,
        "all_time_return_percent": all_time_return_percent,
        "closed_trades_count": closed_summary.get("closed_trades_count", 0),
        "winning_trades_count": closed_summary.get("winning_trades_count", 0),
        "losing_trades_count": closed_summary.get("losing_trades_count", 0),
        "win_rate": closed_summary.get("win_rate", 0.0),
    }


def get_position_dividend_info(pos: dict, table=None) -> dict:
    """
    Resolves comprehensive dividend intelligence for a single position:
    annual dividend per share in EUR, yield %, payout frequency, payment months, next ex-date.
    `table`: the position is converted already (converted.py), what is expected follows at the newest rate.
    """
    isin = pos.get("isin", "").strip()
    symbol = pos.get("symbol", "").strip()
    name = pos.get("name", "").strip()
    shares = float(pos.get("shares", 0.0))
    buy_price = float(pos.get("buy_price", 0.0))
    current_price = float(pos.get("current_price") or buy_price)

    # 1. Check known defaults
    known = find_known_stock_data(isin=isin, symbol=symbol, name=name)

    # 2. Check live / cached yfinance data
    meta = fetch_live_stock_metadata(isin=isin, symbol=symbol)

    own = table.now if table else lambda euros: euros
    eur_rate = own(get_eur_exchange_rate(meta.get("currency", "EUR")))

    annual_div_per_share_eur = 0.0
    yield_pct = 0.0
    frequency = "Keine"
    payment_months = []
    next_ex_date = None

    if known:
        frequency = known.get("frequency", "Quartalsweise")
        payment_months = list(known.get("payment_months", []))
        yield_pct = float(known.get("yield_percent", 0.0))
        next_ex_date = known.get("next_ex_date")

        # Convert known annual dividend to EUR
        k_curr = known.get("currency", "EUR")
        k_eur_rate = own(get_eur_exchange_rate(k_curr))
        annual_div_per_share_eur = round(float(known.get("annual_dividend", 0.0)) * k_eur_rate, 2)

    # If live yfinance has fresh dividendRate or dividendYield, enrich / update
    yf_rate = meta.get("dividend_rate")
    yf_yield = meta.get("dividend_yield")
    yf_ex_date = meta.get("next_ex_date")

    if yf_ex_date:
        next_ex_date = yf_ex_date

    if yf_rate and yf_rate > 0:
        annual_div_per_share_eur = round(yf_rate * eur_rate, 2)
    elif annual_div_per_share_eur == 0.0 and yf_yield and yf_yield > 0 and current_price > 0:
        annual_div_per_share_eur = round(current_price * (yf_yield / 100), 2)

    if yf_yield and yf_yield > 0:
        yield_pct = yf_yield
    elif current_price > 0 and annual_div_per_share_eur > 0:
        yield_pct = round((annual_div_per_share_eur / current_price) * 100, 2)

    # If frequency is not yet determined
    if not payment_months and annual_div_per_share_eur > 0:
        is_german = isin.startswith("DE")
        if is_german:
            frequency = "Jährlich"
            payment_months = [5]
        else:
            frequency = "Quartalsweise"
            payment_months = [3, 6, 9, 12]

    next_ex_date = meta.get("next_ex_date") or next_ex_date
    next_pay_date = meta.get("next_pay_date")
    days_until_ex = meta.get("days_until_ex")
    days_until_pay = meta.get("days_until_pay")

    num_payouts = len(payment_months) or (4 if frequency == "Quartalsweise" else 1)
    payout_per_share_eur = round(annual_div_per_share_eur / num_payouts, 2) if num_payouts > 0 else 0.0
    estimated_payout_eur = round(shares * payout_per_share_eur, 2)
    annual_total = round(shares * annual_div_per_share_eur, 2)

    return {
        "name": name,
        "symbol": symbol or (known["symbols"][0] if known and known.get("symbols") else isin),
        "isin": isin,
        "shares": shares,
        "current_price": current_price,
        "annual_dividend_per_share": annual_div_per_share_eur,
        "dividend_yield": yield_pct,
        "annual_dividend_total": annual_total,
        "payout_frequency": frequency,
        "payment_months": payment_months,
        "next_ex_date": next_ex_date,
        "next_pay_date": next_pay_date,
        "days_until_ex": days_until_ex,
        "days_until_pay": days_until_pay,
        "payout_per_share": payout_per_share_eur,
        "estimated_payout_eur": estimated_payout_eur,
    }


def get_portfolio_dividends(positions: List[dict], table=None) -> dict:
    """
    Computes total portfolio dividend metrics:
    - annual_dividend_income: total EUR/year
    - portfolio_dividend_yield: weighted yield %
    - monthly_distribution: array of 12 items (Jan-Dec) with expected monthly income and paying stocks
    - position_dividends: detailed breakdown per position
    """
    warm_metadata(positions)
    position_dividends = []
    annual_income = 0.0
    total_value = 0.0

    # Initialize monthly distribution structure (1..12)
    monthly_data = {
        m: {
            "month": m,
            "month_name": name,
            "short_month": sname,
            "amount": 0.0,
            "stocks": []
        }
        for m, name, sname in MONTH_NAMES
    }

    for pos in positions:
        shares = float(pos.get("shares", 0.0))
        buy_price = float(pos.get("buy_price", 0.0))
        current_price = float(pos.get("current_price") or buy_price)
        pos_val = shares * current_price
        total_value += pos_val

        div_info = get_position_dividend_info(pos, table)
        position_dividends.append(div_info)

        annual_income += div_info["annual_dividend_total"]

        # Distribute into months
        months = div_info.get("payment_months") or []
        if months and div_info["annual_dividend_total"] > 0:
            per_payout = round(div_info["annual_dividend_total"] / len(months), 2)
            for m in months:
                if 1 <= m <= 12:
                    monthly_data[m]["amount"] = round(monthly_data[m]["amount"] + per_payout, 2)
                    monthly_data[m]["stocks"].append({
                        "name": div_info["name"],
                        "symbol": div_info["symbol"],
                        "amount": per_payout
                    })

    annual_income = round(annual_income, 2)
    portfolio_yield = round((annual_income / total_value * 100), 2) if total_value > 0 else 0.0

    upcoming_dividends = []
    for div in position_dividends:
        dex = div.get("days_until_ex")
        dpay = div.get("days_until_pay")
        if (dex is not None and dex >= -1) or (dpay is not None and dpay >= -1):
            upcoming_dividends.append({
                "name": div["name"],
                "symbol": div["symbol"],
                "isin": div["isin"],
                "shares": div["shares"],
                "next_ex_date": div.get("next_ex_date"),
                "days_until_ex": dex,
                "next_pay_date": div.get("next_pay_date"),
                "days_until_pay": dpay,
                "payout_per_share": div.get("payout_per_share", 0.0),
                "estimated_payout_eur": div.get("estimated_payout_eur", 0.0),
                "annual_dividend_total": div.get("annual_dividend_total", 0.0),
                "dividend_yield": div.get("dividend_yield", 0.0),
            })

    upcoming_dividends.sort(
        key=lambda x: (
            x["days_until_ex"] if x["days_until_ex"] is not None and x["days_until_ex"] >= 0 else 999,
            x["days_until_pay"] if x["days_until_pay"] is not None and x["days_until_pay"] >= 0 else 999
        )
    )

    monthly_distribution = [monthly_data[m] for m in range(1, 13)]

    return {
        "annual_dividend_income": annual_income,
        "portfolio_dividend_yield": portfolio_yield,
        "monthly_distribution": monthly_distribution,
        "position_dividends": position_dividends,
        "upcoming_dividends": upcoming_dividends,
    }


def get_portfolio_structuring(positions: List[dict]) -> dict:
    """
    Computes portfolio structuring:
    - Sector allocation: {sector_name: {value, percentage, count, symbols}}
    - Country/Region allocation: {country_name: {value, percentage, count}}
    - Concentration/Diversification score: top 1 weight, top 3 weight, status ("Ausgewogen", "Mäßig konzentriert", "Klumpenrisiko")
    """
    warm_metadata(positions)
    total_value = sum(
        float(p.get("shares", 0.0)) * float(p.get("current_price") or p.get("buy_price", 0.0))
        for p in positions
    )

    sector_dict: Dict[str, dict] = {}
    country_dict: Dict[str, dict] = {}
    position_weights = []

    for pos in positions:
        shares = float(pos.get("shares", 0.0))
        buy_price = float(pos.get("buy_price", 0.0))
        current_price = float(pos.get("current_price") or buy_price)
        pos_val = round(shares * current_price, 2)

        isin = pos.get("isin", "").strip()
        symbol = pos.get("symbol", "").strip()
        name = pos.get("name", "").strip()

        # Check known stock defaults first
        known = find_known_stock_data(isin=isin, symbol=symbol, name=name)
        sector, country = position_profile(pos)

        disp_sym = symbol or (known["symbols"][0] if known and known.get("symbols") else isin)

        # Sector aggregation
        if sector not in sector_dict:
            sector_dict[sector] = {
                "value": 0.0,
                "percentage": 0.0,
                "count": 0,
                "symbols": []
            }
        sector_dict[sector]["value"] = round(sector_dict[sector]["value"] + pos_val, 2)
        sector_dict[sector]["count"] += 1
        if disp_sym not in sector_dict[sector]["symbols"]:
            sector_dict[sector]["symbols"].append(disp_sym)

        # Country aggregation
        if country not in country_dict:
            country_dict[country] = {
                "value": 0.0,
                "percentage": 0.0,
                "count": 0
            }
        country_dict[country]["value"] = round(country_dict[country]["value"] + pos_val, 2)
        country_dict[country]["count"] += 1

        weight = round((pos_val / total_value * 100), 2) if total_value > 0 else 0.0
        position_weights.append({
            "name": name,
            "symbol": disp_sym,
            "value": pos_val,
            "weight": weight
        })

    # Calculate percentages
    for s_name, s_data in sector_dict.items():
        s_data["percentage"] = round((s_data["value"] / total_value * 100), 1) if total_value > 0 else 0.0

    for c_name, c_data in country_dict.items():
        c_data["percentage"] = round((c_data["value"] / total_value * 100), 1) if total_value > 0 else 0.0

    # Diversification & Concentration Score
    position_weights.sort(key=lambda x: x["weight"], reverse=True)
    top_1_weight = round(position_weights[0]["weight"], 1) if position_weights else 0.0
    top_3_weight = round(sum(p["weight"] for p in position_weights[:3]), 1) if position_weights else 0.0

    if not positions:
        status = "Ausgewogen"
    elif top_1_weight > 35.0 or top_3_weight > 70.0:
        status = "Klumpenrisiko"
    elif top_1_weight > 20.0 or top_3_weight > 45.0:
        status = "Mäßig konzentriert"
    else:
        status = "Ausgewogen"

    diversification = {
        "top_1_weight": top_1_weight,
        "top_3_weight": top_3_weight,
        "status": status,
    }

    # Lists for charting convenience
    sectors_list = [
        {"name": k, **v}
        for k, v in sorted(sector_dict.items(), key=lambda item: item[1]["value"], reverse=True)
    ]
    countries_list = [
        {"name": k, **v}
        for k, v in sorted(country_dict.items(), key=lambda item: item[1]["value"], reverse=True)
    ]

    return {
        "sector_allocation": sector_dict,
        "country_allocation": country_dict,
        "diversification": diversification,
        "sectors_list": sectors_list,
        "countries_list": countries_list,
    }


def get_portfolio_analytics(broker: Optional[str] = None, table=None) -> dict:
    """
    Main entry point for GET /api/portfolio/analytics:
    Aggregates all-time performance, portfolio structuring, and dividend intelligence.
    """
    import converted
    positions = converted.holdings(get_positions(broker=broker), table)
    all_time = calculate_all_time_profit(positions, broker=broker, table=table)
    structuring = get_portfolio_structuring(positions)
    dividends = get_portfolio_dividends(positions, table)

    summary = {
        **all_time,
        "annual_dividends": dividends["annual_dividend_income"],
        "dividend_yield": dividends["portfolio_dividend_yield"],
    }

    return {
        "summary": summary,
        "structuring": structuring,
        "dividends": dividends,
    }
