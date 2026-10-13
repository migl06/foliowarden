"""Candidate universe for buy/swap ideas and for the backtest.

Deliberately includes former stars that lagged (Intel, Bayer, VW, Boeing, PayPal, ...) so the
backtest is not just a list of the last decade's winners (survivorship bias).
"""

UNIVERSE = [
    # US large caps
    {"symbol": "MSFT", "name": "Microsoft", "sector": "Software"},
    {"symbol": "AAPL", "name": "Apple", "sector": "Consumer Tech"},
    {"symbol": "NVDA", "name": "NVIDIA", "sector": "Halbleiter"},
    {"symbol": "AMZN", "name": "Amazon", "sector": "E-Commerce & Cloud"},
    {"symbol": "GOOGL", "name": "Alphabet", "sector": "Internet"},
    {"symbol": "META", "name": "Meta Platforms", "sector": "Internet"},
    {"symbol": "TSLA", "name": "Tesla", "sector": "Auto"},
    {"symbol": "AMD", "name": "AMD", "sector": "Halbleiter"},
    {"symbol": "NFLX", "name": "Netflix", "sector": "Medien"},
    {"symbol": "V", "name": "Visa", "sector": "Zahlungsverkehr"},
    {"symbol": "MA", "name": "Mastercard", "sector": "Zahlungsverkehr"},
    {"symbol": "JPM", "name": "JPMorgan Chase", "sector": "Banken"},
    {"symbol": "COST", "name": "Costco", "sector": "Handel"},
    {"symbol": "LLY", "name": "Eli Lilly", "sector": "Pharma"},
    {"symbol": "JNJ", "name": "Johnson & Johnson", "sector": "Pharma"},
    {"symbol": "PG", "name": "Procter & Gamble", "sector": "Konsumgüter"},
    {"symbol": "KO", "name": "Coca-Cola", "sector": "Konsumgüter"},
    {"symbol": "XOM", "name": "Exxon Mobil", "sector": "Energie"},
    {"symbol": "LIN", "name": "Linde", "sector": "Chemie"},
    {"symbol": "INTC", "name": "Intel", "sector": "Halbleiter"},
    {"symbol": "BA", "name": "Boeing", "sector": "Luftfahrt"},
    {"symbol": "PYPL", "name": "PayPal", "sector": "Zahlungsverkehr"},
    {"symbol": "DIS", "name": "Walt Disney", "sector": "Medien"},
    {"symbol": "NKE", "name": "Nike", "sector": "Konsum"},
    {"symbol": "PFE", "name": "Pfizer", "sector": "Pharma"},
    # Europe
    {"symbol": "SAP.DE", "name": "SAP", "sector": "Software"},
    {"symbol": "SIE.DE", "name": "Siemens", "sector": "Industrie"},
    {"symbol": "ALV.DE", "name": "Allianz", "sector": "Versicherung"},
    {"symbol": "RHM.DE", "name": "Rheinmetall", "sector": "Rüstung"},
    {"symbol": "AIR.DE", "name": "Airbus", "sector": "Luftfahrt"},
    {"symbol": "MUV2.DE", "name": "Münchener Rück", "sector": "Versicherung"},
    {"symbol": "DTE.DE", "name": "Deutsche Telekom", "sector": "Telekom"},
    {"symbol": "MBG.DE", "name": "Mercedes-Benz", "sector": "Auto"},
    {"symbol": "VOW3.DE", "name": "Volkswagen", "sector": "Auto"},
    {"symbol": "BAYN.DE", "name": "Bayer", "sector": "Pharma & Agrar"},
    {"symbol": "BAS.DE", "name": "BASF", "sector": "Chemie"},
    {"symbol": "ASML.AS", "name": "ASML", "sector": "Halbleiter"},
    {"symbol": "MC.PA", "name": "LVMH", "sector": "Luxus"},
    {"symbol": "NOVO-B.CO", "name": "Novo Nordisk", "sector": "Pharma"},
]

# Market regime proxy (MSCI World ETF in EUR)
MARKET_PROXY = {"symbol": "EUNL.DE", "name": "iShares Core MSCI World"}

BROAD_ETF_HINTS = ("ETF", "FTSE", "MSCI", "ALL-WORLD", "ALL WORLD", "VANG", "ISHS", "ISHARES", "XTR", "AMUNDI", "MUL-AM", "S&P 500", "STOXX")


def is_fund(symbol, name=""):
    """ETF/fund heuristic: ETFs in the depot are stored with their ISIN as symbol or carry fund words in the name."""
    s = (symbol or "").upper()
    n = (name or "").upper()
    return s.startswith(("IE", "LU")) or any(h in n for h in BROAD_ETF_HINTS)
