"""DepotLive MCP server: gives an AI assistant (Claude, Antigravity/Gemini, ...) read-only tools
for the depot, stock fundamentals, a factor screen and the backtest evidence, plus the sim_* tools
with which the AI manages the paper-trading simulation (play money).

Run:  .venv/bin/python backend/mcp_server.py      (stdio transport)

Nothing here places real orders or changes real positions. The sim_* tools only append to the
simulation's tamper-proof ledger, and only within its frozen rules (see simulation.py).
"""
import contextlib
import functools
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)

import numpy as np  # noqa: E402
import yfinance as yf  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

import analytics  # noqa: E402
import backtest  # noqa: E402
import database  # noqa: E402
import history  # noqa: E402
import market_data as md  # noqa: E402
import paths  # noqa: E402
import quant  # noqa: E402
import rulebook  # noqa: E402
import tax_settings  # noqa: E402
import trade_history  # noqa: E402
import watchlists  # noqa: E402
import alert_rules  # noqa: E402
import simulation  # noqa: E402
from universe import UNIVERSE  # noqa: E402

FUND_CACHE = os.path.join(paths.cache_dir(), "mcp_fundamentals.json")
FUND_TTL_S = 20 * 3600
_FUND_MEM = {}


# ---------------------------------------------------------------- helpers

def _quiet(fn):
    """stdout is the MCP channel: anything the backend prints must go to stderr instead."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        with contextlib.redirect_stdout(sys.stderr):
            return fn(*a, **kw)
    return wrapper


def _filled(fn):
    """Tool descriptions name the user's own limits: the {placeholders} are filled from the profile when the server starts."""
    fn.__doc__ = rulebook.fill(fn.__doc__)
    return fn


def _r(v, d=2):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return None if np.isnan(f) or np.isinf(f) else round(f, d)


def _pct(v, d=1):
    """Yahoo ratio (0.18) -> percent (18.0)."""
    return _r(v * 100, d) if isinstance(v, (int, float)) else None


def _clean(x):
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items() if v is not None and v != "" and v != []}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    if isinstance(x, float):
        return _r(x)
    return x


def _resolve(query):
    """Ticker, ISIN or company name -> Yahoo symbol. Depot positions are matched first."""
    q = (query or "").strip()
    for p in database.get_positions():
        if q.upper() in {str(p.get("symbol") or "").upper(), str(p.get("isin") or "").upper()} \
                or q.lower() == str(p.get("name") or "").lower():
            if p.get("symbol") and not (len(p["symbol"]) == 12 and p["symbol"][:2].isalpha()):
                return p["symbol"]
            return md.resolve_query_to_symbol(p.get("isin") or q)
    return md.resolve_query_to_symbol(q)


def _held(symbol):
    for p in database.get_positions():
        if str(p.get("symbol") or "").upper() == symbol.upper():
            return p
    return None


def _load_fund_cache():
    if _FUND_MEM:
        return
    try:
        _FUND_MEM.update(json.load(open(FUND_CACHE)))
    except Exception:
        pass


def _save_fund_cache():
    try:
        paths.ensure_dir(os.path.dirname(FUND_CACHE))
        json.dump(_FUND_MEM, open(FUND_CACHE, "w"), default=str)
    except Exception:
        pass


def _df_rows(df, cols):
    if df is None or getattr(df, "empty", True):
        return None
    out = {}
    for idx, row in df.iterrows():
        out[str(idx)] = {c: _r(row[c], 3) for c in cols if c in row and row[c] is not None}
    return out


def fundamentals_for(symbol, max_age_s=FUND_TTL_S):
    """Quality, growth, valuation, balance sheet and analyst-revision data from Yahoo (cached ~20 h)."""
    _load_fund_cache()
    hit = _FUND_MEM.get(symbol)
    if hit and time.time() - hit.get("_ts", 0) < max_age_s:
        return hit
    t = yf.Ticker(symbol)
    try:
        i = t.info or {}
    except Exception:
        i = {}
    mcap = i.get("marketCap")
    fcf = i.get("freeCashflow")
    fpe = i.get("forwardPE")
    ed = None
    try:
        from market_data import get_earnings_date
        ed = get_earnings_date(symbol)
    except Exception:
        pass
    res = {
        "symbol": symbol,
        "name": i.get("longName") or i.get("shortName"),
        "type": i.get("quoteType"),
        "sector": i.get("sector"),
        "industry": i.get("industry"),
        "country": i.get("country"),
        "currency": i.get("financialCurrency") or i.get("currency"),
        "market_cap_bn": _r(mcap / 1e9, 1) if mcap else None,
        "next_earnings_date": ed,
        "quality": {
            "roe_pct": _pct(i.get("returnOnEquity")),
            "roa_pct": _pct(i.get("returnOnAssets")),
            "gross_margin_pct": _pct(i.get("grossMargins")),
            "operating_margin_pct": _pct(i.get("operatingMargins")),
            "net_margin_pct": _pct(i.get("profitMargins")),
        },
        "growth": {
            "revenue_growth_yoy_pct": _pct(i.get("revenueGrowth")),
            "earnings_growth_yoy_pct": _pct(i.get("earningsGrowth")),
        },
        "valuation": {
            "pe_trailing": _r(i.get("trailingPE"), 1),
            "pe_forward": _r(fpe, 1),
            "earnings_yield_forward_pct": _r(100 / fpe, 2) if fpe and fpe > 0 else None,
            "peg": _r(i.get("trailingPegRatio") or i.get("pegRatio")),
            "ev_ebitda": _r(i.get("enterpriseToEbitda"), 1),
            "price_to_book": _r(i.get("priceToBook"), 1),
            "fcf_yield_pct": _r(fcf / mcap * 100, 2) if fcf and mcap else None,
            "dividend_yield_pct": _r(i.get("dividendYield"), 2),
            "payout_ratio_pct": _pct(i.get("payoutRatio")),
        },
        "balance_sheet": {
            "debt_to_equity_pct": _r(i.get("debtToEquity"), 1),
            "current_ratio": _r(i.get("currentRatio")),
            "net_cash_bn": _r(((i.get("totalCash") or 0) - (i.get("totalDebt") or 0)) / 1e9, 2)
            if i.get("totalCash") is not None or i.get("totalDebt") is not None else None,
        },
        "risk": {
            "beta": _r(i.get("beta")),
            "short_pct_of_float": _pct(i.get("shortPercentOfFloat")),
            "insider_ownership_pct": _pct(i.get("heldPercentInsiders")),
        },
        "analysts": {
            "recommendation_mean_1buy_5sell": _r(i.get("recommendationMean")),
            "count": i.get("numberOfAnalystOpinions"),
            "target_mean": _r(i.get("targetMeanPrice")),
            "target_low": _r(i.get("targetLowPrice")),
            "target_high": _r(i.get("targetHighPrice")),
        },
    }
    # earnings estimate revisions: one of the more robust short/medium-term return signals
    try:
        trend = t.eps_trend
        if trend is not None and not trend.empty:
            rev = {}
            for per in ("0y", "+1y"):
                if per in trend.index:
                    cur, ago90 = trend.loc[per].get("current"), trend.loc[per].get("90daysAgo")
                    if cur and ago90:
                        rev[per] = _r((cur / ago90 - 1) * 100, 1)
            res["eps_estimate_change_90d_pct"] = rev or None
    except Exception:
        pass
    try:
        res["eps_revisions_30d"] = _df_rows(t.eps_revisions, ["upLast30days", "downLast30days"])
    except Exception:
        pass
    try:
        res["growth_estimates"] = _df_rows(t.growth_estimates, ["stockTrend", "indexTrend"])
    except Exception:
        pass
    try:
        cal = t.calendar or {}
        ed = cal.get("Earnings Date")
        res["next_earnings"] = str(ed[0]) if isinstance(ed, list) and ed else (str(ed) if ed else None)
        if cal.get("Ex-Dividend Date"):
            res["ex_dividend_date"] = str(cal["Ex-Dividend Date"])
    except Exception:
        pass
    res = _clean(res)
    res["_ts"] = time.time()
    _FUND_MEM[symbol] = res
    _save_fund_cache()
    return res


def _fund_public(f):
    return {k: v for k, v in f.items() if not k.startswith("_")}


def _technicals(symbol):
    hist = quant.load_history(symbol)
    f = quant.features(hist)
    if not f:
        return None
    out = {k: _r(v * 100 if k.startswith("mom_") and v is not None else v, 2)
           for k, v in f.items() if k not in ("vol_daily", "day_sigma")}
    out["history_3y"] = quant.rolling_positive_rate(hist, 3)
    out["history_5y"] = quant.rolling_positive_rate(hist, 5)
    close = hist["Close"]
    peak = close.cummax()
    out["max_drawdown_10y_pct"] = _r(float((close / peak - 1).min()) * 100, 1)
    if len(close) > 252 * 5:
        out["cagr_5y_pct"] = _r(((float(close.iloc[-1]) / float(close.iloc[-1 - 252 * 5])) ** (1 / 5) - 1) * 100, 1)
    return out


_UNIV_MOM = {"ts": 0, "moms": []}


def _universe_momentum():
    if time.time() - _UNIV_MOM["ts"] < 6 * 3600 and _UNIV_MOM["moms"]:
        return _UNIV_MOM["moms"]
    with ThreadPoolExecutor(8) as ex:
        feats = list(ex.map(lambda u: quant.features(quant.load_history(u["symbol"])), UNIVERSE))
    _UNIV_MOM["moms"] = [f["mom_12_1"] for f in feats if f and f.get("mom_12_1") is not None]
    _UNIV_MOM["ts"] = time.time()
    return _UNIV_MOM["moms"]


def _rank_pct(value, population):
    if value is None or not population:
        return None
    return _r(sum(1 for p in population if p <= value) / len(population) * 100, 0)


def _percentile_scores(rows, key, higher_better=True):
    vals = [(i, r[key]) for i, r in enumerate(rows) if r.get(key) is not None]
    if len(vals) < 3:
        return {}
    srt = sorted(v for _, v in vals)
    out = {}
    for i, v in vals:
        p = sum(1 for s in srt if s <= v) / len(srt) * 100
        out[i] = p if higher_better else 100 - p + 100 / len(srt)
    return out


def _screen_row(symbol, name=None, sector=None):
    f = fundamentals_for(symbol)
    tech = quant.features(quant.load_history(symbol)) or {}
    q, v, b = f.get("quality", {}), f.get("valuation", {}), f.get("balance_sheet", {})
    revs = (f.get("eps_estimate_change_90d_pct") or {})
    return {
        "symbol": symbol,
        "name": name or f.get("name"),
        "sector": sector or f.get("sector"),
        "mom_12_1_pct": _r((tech.get("mom_12_1") or 0) * 100, 1) if tech.get("mom_12_1") is not None else None,
        "uptrend": tech.get("uptrend"),
        "dist_sma200_pct": _r(tech.get("dist_sma200_pct"), 1),
        "drawdown_from_high_pct": _r(tech.get("drawdown_pct"), 1),
        "vol_annual_pct": _r(tech.get("vol_annual_pct"), 1),
        "rsi": _r(tech.get("rsi"), 0),
        "roe_pct": q.get("roe_pct"),
        "operating_margin_pct": q.get("operating_margin_pct"),
        "debt_to_equity_pct": b.get("debt_to_equity_pct"),
        "revenue_growth_pct": (f.get("growth") or {}).get("revenue_growth_yoy_pct"),
        "pe_forward": v.get("pe_forward"),
        "earnings_yield_fwd_pct": v.get("earnings_yield_forward_pct"),
        "fcf_yield_pct": v.get("fcf_yield_pct"),
        "dividend_yield_pct": v.get("dividend_yield_pct"),
        "eps_rev_90d_pct": revs.get("+1y", revs.get("0y")),
        "next_earnings": f.get("next_earnings"),
        "held": _held(symbol) is not None,
    }


def _score_rows(rows):
    """Percentile scores (0-100) per factor inside the screened set, plus an equal-weight composite."""
    comps = {
        "momentum": [_percentile_scores(rows, "mom_12_1_pct")],
        "quality": [_percentile_scores(rows, "roe_pct"), _percentile_scores(rows, "operating_margin_pct"),
                    _percentile_scores(rows, "debt_to_equity_pct", higher_better=False)],
        "value": [_percentile_scores(rows, "earnings_yield_fwd_pct"), _percentile_scores(rows, "fcf_yield_pct")],
        "revisions": [_percentile_scores(rows, "eps_rev_90d_pct")],
        "low_vol": [_percentile_scores(rows, "vol_annual_pct", higher_better=False)],
    }
    for i, r in enumerate(rows):
        scores = {}
        for name, parts in comps.items():
            vals = [p[i] for p in parts if i in p]
            if vals:
                scores[name] = round(sum(vals) / len(vals))
        r["scores"] = scores
        # momentum counts double: it is the only factor confirmed by DepotLive's own backtest
        w = {k: (2 if k == "momentum" else 1) for k in scores}
        r["composite"] = round(sum(scores[k] * w[k] for k in scores) / sum(w.values())) if scores else None
    return rows


# ---------------------------------------------------------------- server

INSTRUCTIONS = f"""DepotLive: the user's real depot (German broker accounts{rulebook.text('mcp_brokers')}, values in EUR) plus
market data, fundamentals and the app's own backtest. All tools are read-only, except the sim_* tools: they
trade the paper-trading simulation ("Sim-Depot", play money) that the AI manages under fixed rules. Never
confuse the Sim-Depot with the real depot.

Rules for any analysis with these tools:
1. Use numbers only from these tools or from web sources you cite with date and link. Never quote prices,
   multiples or news from memory. If data is missing (e.g. ETFs have no fundamentals), say so.
2. Benchmark: a cheap global ETF (MSCI World / FTSE All-World). Most active stock pickers trail it over 10+ years
   (S&P SPIVA), and frequent trading lowers private investors' returns (Barber & Odean 2000). A stock idea must
   explain why it is better than simply adding to the ETF.
3. Evidence hierarchy: (a) DepotLive backtest (tool backtest_evidence){rulebook.text("mcp_findings", ".")} (b) Academic factor research:
   quality/profitability, value, momentum, low volatility and positive analyst earnings revisions earned premiums
   over decades, but on diversified portfolios, with long dry spells - not as a guarantee for a single stock.
4. Always show the bear case, what would prove the thesis wrong, upcoming events (earnings dates) and the depot
   impact (weight, sector/country concentration, tax on sale via what_if).
   For exact current prices use get_quotes, not web search. Good candidates can go on a watchlist
   (watchlist_add, with a note on the thesis) once the user agrees. Price/risk triggers the user wants to
   be told about become alert rules (alert_metrics, then set_alert_rule with a clear German message).
5. Answer in German, verdict first, then reasons with numbers, then risks. No certainty language: nobody can find
   'sure' winners. The user makes the decisions; this is information, not financial advice.
"""

mcp = MCPServer(name="depotlive", title="DepotLive Depot & Aktienanalyse", instructions=INSTRUCTIONS)


@mcp.tool()
@_quiet
def depot_overview() -> dict:
    """The user's depot right now: totals (value, P/L, realized, dividends), every position with weight and P/L,
    sector/country split, concentration (momentum rank, trend, 3-year history, tax if sold). Start every depot question here."""
    from main import calculate_portfolio_summary
    port = calculate_portfolio_summary(database.get_positions())
    ana = analytics.get_portfolio_analytics()
    health = {h["symbol"]: h for h in md.get_portfolio_health_check().get("items", [])}
    positions = []
    for p in sorted(port["positions"], key=lambda x: -(x.get("total_value") or 0)):
        h = health.get(p.get("symbol"), {})
        positions.append({
            "name": p.get("name"), "symbol": p.get("symbol"), "isin": p.get("isin"), "broker": p.get("broker"),
            "shares": p.get("shares"), "buy_price": p.get("buy_price"), "price": p.get("current_price"),
            "value_eur": p.get("total_value"), "weight_pct": p.get("weight"),
            "pl_eur": p.get("profit_loss_amount"), "pl_pct": p.get("profit_loss_percent"),
            "day_pct": p.get("day_change_percent"),
            "is_fund": h.get("fund"),
            "momentum_rank_pct": h.get("momentum_rank_pct"), "uptrend": h.get("uptrend"),
            "volatility_pct": h.get("volatility_pct"), "history_3y_positive_pct": h.get("history_3y_positive_pct"),
            "tax_if_sold_eur": h.get("tax_if_sold"),
            "next_earnings_date": p.get("earnings_date"),
        })
    s = ana.get("structuring", {})
    return _clean({
        "summary": {k: v for k, v in port["summary"].items() if k != "by_broker"},
        "by_broker": port["summary"].get("by_broker"),
        "positions": positions,
        "sectors": s.get("sectors_list"),
        "countries": s.get("countries_list"),
        "concentration": s.get("diversification"),
        "dividends_annual_eur": (ana.get("dividends") or {}).get("annual_dividend_income"),
    })


@mcp.tool()
@_quiet
def analyze_stock(query: str) -> dict:
    """Full due-diligence data for ONE stock or ETF (ticker like 'MSFT' / 'SAP.DE', ISIN or company name):
    profile, fundamentals (quality, growth, valuation, balance sheet, analyst estimate revisions, next earnings),
    technicals (12-1 momentum and its rank vs. the app universe, trend vs. SMA200, volatility, drawdowns, 3/5-year
    historical win rate, 5-year CAGR), analyst consensus, the app's swing model incl. whether it has a backtested
    edge, and the user's position in it if held."""
    symbol = _resolve(query)
    a = md.get_stock_analysis(symbol, period="1y") or {}
    symbol = a.get("symbol") or symbol
    tech = _technicals(symbol)
    if tech:
        tech["momentum_rank_vs_universe_pct"] = _rank_pct((tech.get("mom_12_1") or 0) / 100, _universe_momentum())
    sw = a.get("swing_setup") or {}
    an = a.get("analysts") or {}
    pos = _held(symbol)
    position = None
    if pos:
        price = pos.get("current_price") or 0
        tax, gain = tax_settings.sale_estimate(pos["shares"], pos["buy_price"], price, pos)
        position = {"shares": pos["shares"], "buy_price": pos["buy_price"], "price": price,
                    "value_eur": _r(pos["shares"] * price), "unrealized_eur": _r(gain),
                    "tax_if_sold_eur": _r(tax), "broker": pos.get("broker")}
    return _clean({
        "symbol": symbol, "name": a.get("name"), "price": a.get("price"), "currency": a.get("currency"),
        "sector": a.get("sector"), "industry": a.get("industry"), "country": a.get("country"),
        "description": (a.get("description") or "")[:500],
        "range_52w": {"low": a.get("fifty_two_week_low"), "high": a.get("fifty_two_week_high"),
                      "position_pct": a.get("range_52_pct")},
        "fundamentals": _fund_public(fundamentals_for(symbol)),
        "technicals": tech,
        "analyst_consensus": {**(an.get("consensus") or {}), "ratings": an.get("ratings_summary"),
                              "latest": [{k: x.get(k) for k in ("firm", "date", "action", "rating", "target_price")}
                                         for x in (an.get("top_analysts") or [])[:5]]},
        "swing_model": {k: sw.get(k) for k in ("setup_type", "has_edge", "model",
                                               "backtest", "support", "resistance", "stop_loss",
                                               "stop_loss_percent")} if sw else None,
        "your_position": position,
    })


@mcp.tool()
@_quiet
def screen_ideas(max_results: int = 12, sector: str = "", extra_symbols: list[str] | None = None,
                 include_held: bool = True) -> dict:
    """Multi-factor screen over the app's stock universe (~40 US/EU large caps incl. former stars that lagged)
    plus any extra_symbols. Each stock gets percentile scores 0-100 inside the screened set for momentum,
    quality (ROE, operating margin, low debt), value (forward earnings yield, FCF yield), analyst EPS revisions
    and low volatility; composite = equal weights with momentum doubled (the only factor confirmed by the app's
    own backtest). Optional sector filter (substring, German or English). Use it to FIND candidates, then check
    each with analyze_stock and the news before suggesting anything."""
    univ = [dict(u) for u in UNIVERSE]
    known = {u["symbol"] for u in univ}
    for s in extra_symbols or []:
        sym = _resolve(s)
        if sym and sym not in known:
            univ.append({"symbol": sym, "name": None, "sector": None})
            known.add(sym)
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(lambda u: _safe(_screen_row, u["symbol"], u.get("name"), u.get("sector")), univ))
    rows = [r for r in rows if r]
    if sector:
        s = sector.lower()
        rows = [r for r in rows if s in str(r.get("sector") or "").lower()
                or s in str((_FUND_MEM.get(r["symbol"]) or {}).get("sector") or "").lower()]
    rows = _score_rows(rows)
    if not include_held:
        rows = [r for r in rows if not r["held"]]
    rows.sort(key=lambda r: -(r.get("composite") or 0))
    return _clean({
        "screened": len(rows),
        "results": rows[:max(1, min(max_results, 50))],
        "note": "Scores are relative within this small universe, not absolute. Factor premiums are long-run "
                "averages on diversified portfolios. Check every candidate with analyze_stock + current news.",
    })


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:
        logging.warning("screen row failed for %s: %s", a[:1], e)
        return None


@mcp.tool()
@_quiet
def compare_stocks(queries: list[str]) -> dict:
    """Side-by-side key numbers for 2-10 stocks (tickers, ISINs or names): momentum, trend, volatility, ROE,
    margins, debt, growth, forward P/E, FCF yield, dividend, EPS revisions, next earnings, plus relative factor
    scores within the compared set."""
    syms = [_resolve(q) for q in queries[:10]]
    with ThreadPoolExecutor(6) as ex:
        rows = [r for r in ex.map(lambda s: _safe(_screen_row, s), syms) if r]
    return _clean({"stocks": _score_rows(rows)})


@mcp.tool()
@_quiet
def what_if(sell: list[dict] | None = None, buy: list[dict] | None = None, fee_per_order_eur: float = 1.0) -> dict:
    """Simulate trades on the current depot before deciding. sell: [{"symbol": "COST", "fraction": 0.5}]
    (fraction of the position, default 1 = all). buy: [{"symbol": "SAP.DE", "amount_eur": 2000}].
    Returns estimated German capital-gains tax (26.375 %, ignores Sparerpauschbetrag/Verlusttopf), fees,
    cash needed/freed, and weights + top-1/top-3 concentration + sector split before and after."""
    from main import calculate_portfolio_summary
    port = calculate_portfolio_summary(database.get_positions())
    book = {}
    with ThreadPoolExecutor(6) as ex:  # warm the fundamentals cache for the sector split
        list(ex.map(lambda p: _safe(fundamentals_for, _resolve(p.get("isin") or p["symbol"])), port["positions"]))
    for p in port["positions"]:
        f = _FUND_MEM.get(p.get("symbol")) or _FUND_MEM.get(_resolve(p.get("isin") or p["symbol"])) or {}
        if not f.get("sector") and f.get("type") in ("ETF", "MUTUALFUND"):
            f = {**f, "sector": "ETF/Fonds"}
        book[p["symbol"]] = {"name": p.get("name"), "value": p.get("total_value") or 0,
                             "sector": f.get("sector") or p.get("sector") or "?"}
    before = {k: v["value"] for k, v in book.items()}
    sector_of = {k: v["sector"] for k, v in book.items()}
    tax_total, fees, freed, spent, lines = 0.0, 0.0, 0.0, 0.0, []
    positions = {p["symbol"]: p for p in port["positions"]}
    for s in sell or []:
        sym = _resolve(s.get("symbol", ""))
        p = positions.get(sym)
        if not p:
            lines.append({"symbol": sym, "error": "nicht im Depot"})
            continue
        frac = min(max(float(s.get("fraction", 1) or 1), 0), 1)
        shares = p["shares"] * frac
        tax, gain = tax_settings.sale_estimate(shares, p["buy_price"], p["current_price"] or 0, p)
        proceeds = shares * (p["current_price"] or 0)
        unknown = {"note": "tax not included: an exchange rate is missing"} if tax is None else {}
        tax = tax or 0.0
        tax_total += tax
        fees += fee_per_order_eur
        freed += proceeds - tax - fee_per_order_eur
        book[sym]["value"] -= proceeds
        lines.append({"action": "sell", "symbol": sym, "shares": _r(shares, 4), "proceeds_eur": _r(proceeds),
                      "gain_eur": _r(gain), "tax_eur": _r(tax), **unknown})
    for b in buy or []:
        sym = _resolve(b.get("symbol", ""))
        amt = float(b.get("amount_eur", 0) or 0)
        f = fundamentals_for(sym)
        fees += fee_per_order_eur
        spent += amt + fee_per_order_eur
        book.setdefault(sym, {"name": f.get("name"), "value": 0, "sector": f.get("sector") or "?"})
        book[sym]["value"] += amt
        sector_of[sym] = book[sym]["sector"]
        lines.append({"action": "buy", "symbol": sym, "amount_eur": _r(amt)})

    def profile(values):
        tot = sum(v for v in values.values() if v > 0) or 1
        w = sorted(((k, v / tot * 100) for k, v in values.items() if v > 0.5), key=lambda x: -x[1])
        sectors = {}
        for k, pct in w:
            sectors[sector_of.get(k, "?")] = sectors.get(sector_of.get(k, "?"), 0) + pct
        return {"total_eur": _r(tot), "weights_pct": {k: _r(p, 1) for k, p in w},
                "top1_pct": _r(w[0][1], 1) if w else 0, "top3_pct": _r(sum(p for _, p in w[:3]), 1),
                "sectors_pct": {k: _r(v, 1) for k, v in sorted(sectors.items(), key=lambda x: -x[1])}}

    return _clean({"orders": lines, "tax_eur": _r(tax_total), "fees_eur": _r(fees),
                   "cash_freed_eur": _r(freed), "cash_needed_eur": _r(spent),
                   "net_cash_eur": _r(freed - spent),
                   "before": profile(before), "after": profile({k: v["value"] for k, v in book.items()})})


@mcp.tool()
@_quiet
def trading_behaviour() -> dict:
    """How the user actually trades: closed trades with win rate, average win/loss, profit factor, average
    holding days, turnover vs. depot size, fees and taxes paid, best/worst trades, per-month activity.
    Use it to check for overtrading and behavioural patterns, not just stock picks."""
    stats = history.get_portfolio_stats()
    closed = trade_history.calculate_closed_trades()
    depot_value = sum((p.get("current_price") or 0) * (p.get("shares") or 0) for p in database.get_positions())
    to = stats.get("turnover")
    return _clean({
        "stats": stats,
        "turnover_vs_depot_x": _r(to / depot_value, 1) if to and depot_value else None,
        "closed_summary": closed.get("summary"),
        "recent_closed_trades": closed.get("closed_trades", [])[:20],
    })


@mcp.tool(description="The user's latest buy/sell/dividend transactions (newest first). broker: "
                      + rulebook.text("mcp_broker_names", "'' or the name of a broker") + ".")
@_quiet
def transactions(limit: int = 50, broker: str = "") -> dict:
    return {"transactions": _clean(database.get_transactions(broker=broker or None, limit=max(1, min(limit, 500))))}


@mcp.tool()
@_quiet
def backtest_evidence() -> dict:
    """Results of DepotLive's own 10-year walk-forward backtest (~40 stocks): which rules historically had an
    edge (12-1 momentum, RSI oversold) and which did not (swing statuses vs. buy & hold, SMA200 trend break),
    plus calibration of the win-probability model. Use it to judge how much any app signal is worth."""
    st = dict(backtest.get_stats() or {})
    st.pop("symbols", None)
    return _clean(st)


@mcp.tool()
@_quiet
def analyst_radar() -> dict:
    """Stocks from the app's watch universe with the biggest analyst upside (mean target vs. price, rating,
    latest top-analyst call). Analyst targets are often too optimistic; treat as a lead, not a signal."""
    return {"radar": _clean(md.get_analyst_radar())}


@mcp.tool()
@_quiet
def search_stock(query: str, limit: int = 8) -> dict:
    """Find tickers/ISINs for a company name or partial ticker (Yahoo search + depot positions)."""
    return {"results": _clean(md.search_stocks(query, limit=limit))}


@mcp.tool()
@_quiet
def depot_history() -> dict:
    """Depot value over time (sampled to max ~60 points) with invested capital, to judge the real track record."""
    h = history.get_portfolio_history() or {}
    pts = h.get("points") or h.get("history") or []
    if len(pts) > 60:
        step = len(pts) / 60
        pts = [pts[int(i * step)] for i in range(60)] + [pts[-1]]
    return _clean({**{k: v for k, v in h.items() if k not in ("points", "history")}, "points": pts})


def _isin_of(symbol, query):
    """ISIN for the real-time Tradegate price: the query itself, the simulation's lists or a depot position."""
    import re
    isin_re = r"[A-Z]{2}[A-Z0-9]{9}\d"
    q = (query or "").strip().upper()
    if re.fullmatch(isin_re, q):
        return q
    known = rulebook.tradegate_isin().get(symbol) or rulebook.europe_isin().get(symbol)
    if known:
        return known
    for p in database.get_positions():
        if str(p.get("symbol") or "").upper() == symbol.upper() and re.fullmatch(isin_re, p.get("isin") or ""):
            return p["isin"]
    return None


@mcp.tool()
@_quiet
def get_quotes(queries: list[str]) -> dict:
    """Current market price for 1-20 stocks/ETFs (ticker, ISIN or name): price in the listing currency and in EUR,
    day change, previous close, day range, exchange, market state (PRE/REGULAR/POST/CLOSED) and the quote time.
    Yahoo quotes are real time for US exchanges and ~15 min delayed for European ones (delayed_15min=true).
    tradegate_eur is the real-time EUR price (mid of bid/ask) from Tradegate (8-22 h, also before the US open); the
    simulation books US stocks at it and European stocks while their home exchange is open. Use this tool
    instead of web search for exact prices."""
    from datetime import datetime, timezone

    def one(q):
        sym = _resolve(q)
        y = md.yahoo_quote(sym)
        isin = _isin_of(sym, q)
        tg = md.fetch_tradegate_quote(isin) if isin else None
        if not y and not tg:
            return None
        y = y or {}
        price, prev, cur = y.get("price"), y.get("prev_close"), y.get("currency") or "EUR"
        rate = md.get_eur_exchange_rate(cur) if price and cur != "EUR" else 1.0
        ts = y.get("quote_time")
        out = {
            "query": q, "symbol": sym, "isin": isin, "name": y.get("name"), "exchange": y.get("exchange"),
            "market_state": y.get("market_state"), "currency": cur if price else None, "price": _r(price, 4),
            "price_eur": _r(price * rate, 2) if price else None, "previous_close": _r(prev, 4),
            "day_change_pct": _r((price / prev - 1) * 100, 2) if price and prev else None,
            "day_low": _r(y.get("day_low"), 4), "day_high": _r(y.get("day_high"), 4), "volume": y.get("volume"),
            "quote_time": datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds") if ts else None,
            "delayed_15min": y.get("delayed") if price else None,
        }
        if tg:
            out["tradegate_eur"] = {"price": tg.get("mid") or tg["price"], "last_trade": tg["price"],
                                    "bid": _r(tg.get("bid"), 4), "ask": _r(tg.get("ask"), 4),
                                    "day_change_pct": tg.get("day_change_percent"), "day_low": _r(tg.get("day_low"), 4),
                                    "day_high": _r(tg.get("day_high"), 4), "realtime": True}
        return _clean(out)

    with ThreadPoolExecutor(8) as ex:
        quotes = list(ex.map(lambda q: _safe(one, q) or {"query": q, "error": "kein Kurs gefunden"}, queries[:20]))
    return {"quotes": quotes}


PRIVATE_ERR = {"ok": False, "error": "Diese Watchlist ist privat - die KI hat darauf keinen Zugriff."}


def _is_private(ref):
    wl = watchlists.find(watchlists.load(), ref)
    return bool(wl and wl.get("private"))


@mcp.tool()
@_quiet
def list_watchlists() -> dict:
    """The user's watchlists with every stock, its live price (EUR), day change, change since it was added,
    note, optional target price and distance to it. Items the AI added are marked added_by='ki'.
    Lists the user marked private are not shown and cannot be changed."""
    return _clean(watchlists.with_quotes(include_private=False))


@mcp.tool()
@_quiet
def watchlist_add(symbol: str, watchlist: str = "Meine Watchlist", note: str = "", target_price: float | None = None) -> dict:
    """Put a stock on a watchlist (list is created if needed; adding an existing stock updates note/target).
    Write a short German note with the thesis and the key numbers (e.g. 'Qualität+Momentum, KGV 18, Zahlen am
    28.10.'), so the user sees in the app why it is there. Only add after the user agreed or asked for it."""
    if _is_private(watchlist):
        return PRIVATE_ERR
    sym = _resolve(symbol)
    q = md.fetch_live_quote(sym) or {}
    f = _FUND_MEM.get(sym) or {}
    wl = watchlists.add_item(watchlist, sym, name=f.get("name") or q.get("name"), note=note or None,
                             target_price=target_price, added_price=q.get("price"), added_by="ki")
    return {"ok": True, "watchlist": wl["name"], "symbol": sym, "price_eur_at_add": q.get("price"),
            "items": [i["symbol"] for i in wl["items"]]}


@mcp.tool()
@_quiet
def watchlist_remove(symbol: str, watchlist: str = "Meine Watchlist") -> dict:
    """Remove a stock from a watchlist (only when the user asks for it)."""
    if _is_private(watchlist):
        return PRIVATE_ERR
    sym = _resolve(symbol)
    ok = watchlists.remove_item(watchlist, sym) or watchlists.remove_item(watchlist, symbol)
    return {"ok": ok, "symbol": sym, "watchlist": watchlist}


@mcp.tool()
@_quiet
def watchlist_create(name: str) -> dict:
    """Create a new, empty watchlist (e.g. 'KI-Ideen', 'Dividenden')."""
    if _is_private(name):
        return PRIVATE_ERR
    wl = watchlists.create(name)
    return {"ok": True, "id": wl["id"], "name": wl["name"]}


@mcp.tool()
@_quiet
def gains_by_stock() -> dict:
    """Profit per stock over the user's whole history: realized gains from closed trades, unrealized gains of
    open positions, dividends and the combined total, plus overall totals. Use it for 'what earned/lost me money'."""
    from main import calculate_portfolio_summary
    port = calculate_portfolio_summary(database.get_positions())
    stats = history.get_portfolio_stats() or {}
    closed = trade_history.calculate_closed_trades().get("closed_trades", [])
    divs = {d.get("isin") or d.get("name"): d for d in
            (analytics.get_portfolio_analytics().get("dividends") or {}).get("position_dividends", [])}
    rows = {}

    def row(key, name):
        return rows.setdefault(key, {"name": name, "realized_eur": 0.0, "trades": 0, "unrealized_eur": 0.0,
                                     "open_value_eur": 0.0, "dividends_annual_eur": 0.0})
    for t in closed:
        r = row(t.get("isin") or t.get("name"), t.get("name"))
        r["realized_eur"] += t.get("realized_profit") or 0
        r["trades"] += 1
    for p in port["positions"]:
        r = row(p.get("isin") or p.get("name"), p.get("name"))
        r.update(symbol=p.get("symbol"), unrealized_eur=p.get("profit_loss_amount") or 0,
                 unrealized_pct=p.get("profit_loss_percent"), open_value_eur=p.get("total_value") or 0)
        d = divs.get(p.get("isin")) or divs.get(p.get("name")) or {}
        r["dividends_annual_eur"] = d.get("annual_dividend_total") or 0
    for r in rows.values():
        r["total_eur"] = r["realized_eur"] + r["unrealized_eur"]
    out = sorted(rows.values(), key=lambda r: -r["total_eur"])
    return _clean({
        "stocks": out,
        "totals": {"realized_eur": sum(r["realized_eur"] for r in out), "unrealized_eur": sum(r["unrealized_eur"] for r in out),
                   "fees_eur": stats.get("fees_total"), "taxes_eur": stats.get("taxes_total")},
    })


@mcp.tool()
@_quiet
def trade_probabilities(query: str, target_short_pct: float, target_long_pct: float, stop_pct: float = 10.0,
                        short_days: int = 15, long_days: int = 60, entry_price: float | None = None,
                        stop_long_pct: float | None = None) -> dict:
    """Probabilities for a swing-trade plan, computed (not guessed) with DepotLive's barrier model, which the
    10-year backtest showed to be well calibrated (predicted 31 % -> 30.5 % actual, 71 % -> 73 %).
    Plan A: chance to reach +target_short_pct before -stop_pct within short_days trading days (5 = 1 week,
    15 = 3 weeks, 20 = 4 weeks), plus the share still OPEN at the end of Plan A (= trades that go into Plan B).
    Plan B: chance to reach +target_long_pct before -stop_long_pct (default = stop_pct) within long_days
    (max 60 = ~3 months) trading days from entry.
    Also: expected return incl. costs vs. simply holding, the typical daily move and how many standard deviations
    the short target is. The model assumes no special edge for the stock: anything you claim above these numbers
    must be justified by concrete evidence. entry_price (EUR) defaults to the current price."""
    symbol = _resolve(query)
    hist = quant.load_history(symbol)
    f = quant.features(hist)
    if not f:
        return {"error": f"Keine Kurshistorie für {symbol}"}
    q = md.fetch_live_quote(symbol) or {}
    price = q.get("price") or f["price"]
    entry = entry_price or price
    gap = (price / entry - 1) * 100 if entry else 0.0  # current price vs planned entry
    vol = f["vol_daily"]
    short_days, long_days = max(1, int(short_days)), max(2, min(int(long_days), 60))
    up_s, up_l = target_short_pct - gap, target_long_pct - gap
    dn = stop_pct + gap
    dn_l = (stop_long_pct or stop_pct) + gap
    short = quant.barrier_model(up_s, dn, vol, horizon=short_days)
    long = quant.barrier_model(up_l, dn_l, vol, horizon=long_days)
    sigma_short = (np.log(1 + target_short_pct / 100) / (vol * np.sqrt(short_days))) if vol else None
    bt = (backtest.get_stats() or {}).get("swing_calibration")
    return _clean({
        "symbol": symbol, "price_eur": _r(price), "entry_eur": _r(entry),
        "stop_eur": _r(entry * (1 - stop_pct / 100)),
        "stop_long_eur": _r(entry * (1 - (stop_long_pct or stop_pct) / 100)), "target_short_eur": _r(entry * (1 + target_short_pct / 100)),
        "target_long_eur": _r(entry * (1 + target_long_pct / 100)),
        "typical_daily_move_pct": _r(vol * 100, 2), "volatility_annual_pct": _r(f["vol_annual_pct"], 1),
        "short_target_in_sigmas": _r(sigma_short, 2),
        "plan_a": {"trading_days": short_days, "p_target_pct": short["p_target"], "p_stop_first_pct": short["p_stop"],
                   "p_still_open_pct": short["p_timeout"], "expected_return_pct": short["expected_return_pct"],
                   "edge_vs_hold_pct": short["edge_vs_hold_pct"]},
        "plan_b": {"trading_days": long_days, **long},
        "model_calibration_backtest": bt,
        "note": "Zufallspfad-Modell mit normaler Aktienrendite (7 % p.a.) und der Volatilität der letzten 60 Tage. "
                "Kein Vorteil eingerechnet - so viel Chance hat die Aktie allein durch ihre Schwankung.",
    })

@mcp.tool()
@_quiet
def alert_metrics(query: str) -> dict:
    """Current values of every metric an alert rule can watch, for one stock (or 'DEPOT'): price (EUR),
    day_change_pct, volatility_pct, day_sigma, rsi, dist_sma200_pct, dist_sma50_pct, drawdown_pct, volume_ratio.
    Call it before set_alert_rule to pick sensible thresholds."""
    sym = "DEPOT" if query.strip().upper() == "DEPOT" else _resolve(query)
    m = alert_rules.metrics_for(sym)
    return {"symbol": sym, "metrics": {k: _r(v) for k, v in m.items() if not k.startswith("_")},
            "available": {k: {"label": v[0], "unit": v[1], "meaning": v[2]} for k, v in alert_rules.METRICS.items()}}


@mcp.tool()
@_quiet
def list_alert_rules() -> dict:
    """All alert rules (the user's and the AI's) with status, last trigger and value. created_by='ki' = set by AI."""
    rules = alert_rules.load()["rules"]
    return _clean({"rules": [{**r, "description": alert_rules.describe(r)} for r in rules]})


@mcp.tool()
@_quiet
def set_alert_rule(symbol: str, metric: str, op: str, value: float, message: str = "", days: int | None = None,
                   repeat: str = "once", rule_id: str = "") -> dict:
    """Create (or, with rule_id, change) an alert that notifies the user's phone/PC when a condition is met.
    symbol: ticker/ISIN/name, or 'DEPOT' for the whole depot (metrics price = depot value, day_change_pct).
    metric: price | day_change_pct | change_pct (needs days) | volatility_pct | day_sigma | rsi | dist_sma200_pct |
            dist_sma50_pct | drawdown_pct | volume_ratio.   op: 'above' | 'below'.
    message: short German text shown in the notification, e.g. 'SAP unter 180 € - Nachkauf laut Plan prüfen'.
    repeat: 'once' (default, disables itself after firing) or 'daily' (max. once per day).
    Only create alerts the user asked for or agreed to."""
    sym = "DEPOT" if symbol.strip().upper() == "DEPOT" else _resolve(symbol)
    name = None if sym == "DEPOT" else ((_FUND_MEM.get(sym) or {}).get("name") or (md.fetch_live_quote(sym) or {}).get("name"))
    rule = {"id": rule_id or None, "symbol": sym, "name": name, "metric": metric, "op": op, "value": value,
            "days": days, "message": message, "repeat": repeat, "enabled": True}
    r = alert_rules.upsert(rule, created_by="ki")
    return {"ok": True, "rule": {**r, "description": alert_rules.describe(r)},
            "note": "Wird am PC alle 5 min und auf dem Handy nach dem nächsten Sync alle ~15 min geprüft."}


@mcp.tool()
@_quiet
def delete_alert_rule(rule_id: str) -> dict:
    """Delete an alert rule (only when the user asks for it)."""
    return {"ok": alert_rules.delete(rule_id)}


# ---------------------------------------------------------------- prompts (the analysis playbooks)

@mcp.prompt(title="Depot-Check")
def depot_check() -> str:
    """Complete review of the depot: risks, weak spots, concrete next steps."""
    c = {k: f"{v:g}" for k, v in rulebook.optional("depot_check").items()}
    detail = f"Einzelaktie mit Gewicht > {c['detail_from_pct']} %" if c else "größere Einzelaktie"
    cluster = (f"Einzeltitel > {c['position_pct']} %, Top-3 > {c['top3_pct']} %, ein Sektor > {c['sector_pct']} % oder ein Land > {c['country_pct']} %"
               if c else "auffällig hohe Anteile einzelner Titel, Sektoren oder Länder")
    return f"""Mach einen gründlichen Depot-Check mit den DepotLive-Tools.

1. Hole depot_overview, trading_behaviour und backtest_evidence.
2. Für jede {detail}: analyze_stock. Suche zusätzlich im Web nach den wichtigsten News der
   letzten 4 Wochen (Quelle + Datum angeben). ETFs nur kurz bewerten (Kosten, Überschneidung).
3. Bewerte:
   - Klumpenrisiko: {cluster} klar benennen.
   - Je Position eine Ampel (grün: halten/ausbauen, gelb: beobachten, rot: These prüfen) mit 2-3 Zahlen als Begründung:
     Qualität (ROE, Marge, Schulden), Bewertung (Forward-KGV, FCF-Rendite), Momentum-Rang + Trend,
     Gewinnrevisionen, nächster Quartalstermin.
   - Kein Verkauf nur weil der Kurs unter die 200-Tage-Linie fällt (im Backtest kein guter Verkaufsgrund) und
     keine Swing-Signale ohne has_edge=true als Argument.
   - Handelsverhalten: Umschlag im Verhältnis zur Depotgröße, Haltedauer, Gebühren + Steuern. Wenn häufig
     gehandelt wird, ehrlich ansprechen, was das im Vergleich zu Buy & Hold kostet.
4. Für jeden Umschichtungsvorschlag: what_if rechnen (Steuer, neue Gewichte). Nur vorschlagen, wenn der Vorteil
   die Steuer + Kosten klar überwiegt.
5. Ausgabe: zuerst 3-5 Kernaussagen, dann Tabelle der Positionen mit Ampel, dann konkrete Schritte nach
   Priorität, dann Risiken/Unsicherheiten. Vergleich immer gegen 'einfach einen MSCI-World-ETF halten'."""


@mcp.prompt(title="Aktie prüfen")
def aktie_pruefen(aktie: str) -> str:
    """Due diligence on one stock: buy, watch or avoid?"""
    return f"""Prüfe die Aktie '{aktie}' gründlich, als würdest du eine Kaufentscheidung vorbereiten.

1. analyze_stock('{aktie}'), depot_overview (passt sie ins Depot?), backtest_evidence.
2. Websuche: letzte Quartalszahlen + Ausblick, wichtige News der letzten 3 Monate, laufende Risiken
   (Klagen, Regulierung, Schulden, Management). Immer Quelle + Datum.
3. Bewerte in fünf Blöcken, jeweils mit Zahlen und einer Note 1-5:
   - Geschäftsqualität: ROE, Margen und deren Stabilität, Burggraben (Marke, Netzwerkeffekt, Kostenvorteil).
   - Wachstum: Umsatz/Gewinn, Richtung der Analysten-Gewinnschätzungen (Revisionen).
   - Bewertung: Forward-KGV, FCF-Rendite, EV/EBITDA, PEG - im Verhältnis zu Wachstum und Branche.
   - Momentum/Trend: 12-1-Momentum und Rang, Lage zur 200-Tage-Linie (hohes Momentum mit
     Aufwärtstrend ist im eigenen Backtest belegt).
   - Risiko: Volatilität, max. Drawdown, Verschuldung, Termin der nächsten Zahlen, Klumpenrisiko im Depot.
4. Bear-Case: Die 3 stärksten Gegenargumente. Was müsste passieren, damit die These falsch ist?
5. Fazit: KAUFEN PRÜFEN / BEOBACHTEN / MEIDEN, mit Begründung, sinnvoller maximaler Depotgewichtung und warum
   das besser ist als den Betrag in einen MSCI-World-ETF zu stecken. Bei Kauf: what_if mit konkretem Betrag.
Keine Gewissheiten versprechen; sag klar, wo Daten fehlen."""


@mcp.prompt(title="Neue Aktien-Ideen")
def ideen_finden(budget_eur: str = "", schwerpunkt: str = "") -> str:
    """Find well-founded new stock ideas that fit the depot."""
    return f"""Finde gut begründete neue Aktien-Ideen für mein Depot.{f' Budget: {budget_eur} EUR.' if budget_eur else ''}{f' Schwerpunkt: {schwerpunkt}.' if schwerpunkt else ''}

1. depot_overview: Welche Sektoren/Länder fehlen oder sind übergewichtet?
2. screen_ideas (ggf. mit sector-Filter; eigene Ideen über extra_symbols ergänzen, z. B. Qualitätsfirmen aus
   unterrepräsentierten Sektoren). Nimm die 5-8 besten nach composite, bevorzugt mit Aufwärtstrend,
   positiven Gewinnrevisionen und vernünftiger Bewertung (keine Value-Fallen: billig + fallende Schätzungen).
3. Für die 3 besten: analyze_stock + Websuche (aktuelle News, Quartalszahlen, Risiken) mit Quellen.
4. Prüfe die Depotwirkung mit what_if (Klumpen, Sektoren). Keine Idee, die das Depot einseitiger macht.
5. Prüfe list_watchlists: Stehen dort schon Ideen? Bewerte sie mit.
6. Ausgabe: Tabelle der Kandidaten mit Faktor-Scores, dann je Top-Idee: These in 2 Sätzen, Zahlen, Bear-Case,
   nächster Termin, vorgeschlagene Gewichtung. Am Ende ehrlich: Wäre ein Welt-ETF hier die bessere Wahl?
Biete am Ende an, die Top-Ideen mit Notiz (These + Kennzahlen + nächster Termin) auf die Watchlist
'KI-Ideen' zu setzen (watchlist_add) - nur nach meinem OK.
Nichts ist 'sicher'; ziel auf eine robuste, breit begründete Auswahl statt auf Kursraketen."""


# ---------------------------------------------------------------- Sim-Depot (paper trading, play money)

def _sim(fn, *a, **kw):
    """Rule violations come back as {"ok": false, "error": ...} so the AI can read why and adjust."""
    try:
        return _clean(fn(*a, **kw))
    except simulation.SimError as e:
        return {"ok": False, "error": str(e)}


@mcp.tool()
@_quiet
@_filled
def sim_status() -> dict:
    """The paper-trading simulation ("Sim-Depot", play money) that YOU manage: frozen rules, cash, every open
    position with gain after spread, stop-loss, days held, sellable yes/no and flags (ZIEL_ERREICHT = +{target} % reached:
    let it run, take the profit or swap - your call, SCHNELLGEWINN = target reached within a few trading days, STOP_NAH), sector split,
    closed trades and the result vs. the MSCI World ETF. Stop-losses are executed before this returns. sessions: today's
    opening hours per exchange plus the next trading day (next_day, closed_days = days without trading in between).
    summary.payoff: what one stop-out costs compared with one win and which share of trades must win (text = in words).
    Per position stop_dist_atr: how many normal daily ranges (atr_pct) the stop lies below the price.
    Start every simulation round here."""
    def run():
        st = simulation.status()
        if not st.get("run"):
            return {"ok": False, "error": "Es läuft keine Simulation. Der Nutzer startet sie in der App im Konto „Simulation“."}
        run_info = {k: v for k, v in st["run"].items() if k != "universe"}
        simulation.stop_distance_atr(st["positions"])
        return {"run": run_info, "summary": st["summary"], "positions": st["positions"], "sectors": st["sectors"],
                "closed_trades": st["closed"][:15], "market_open": st["market"], "sessions": st.get("sessions"), "integrity": st["integrity"],
                "last_journal": st["notes"][:1]}
    return _sim(run)


@mcp.tool()
@_quiet
def sim_candidates(limit: int = 25) -> dict:
    """Ranked buy candidates for the Sim-Depot: only the allowed blue chips that pass the volatility rule, with
    momentum score/rank, setup (Rücksetzer im Aufwärtstrend / Intakter Aufwärtstrend / Ausbruch / Überkauft /
    Kein Aufwärtstrend), 6m/3m/1m/5d returns, RSI, volatility, whether it is tradable right now and max_buy_eur
    (cash and the per-stock/per-sector caps). swap_hints name open positions in profit
    that reached the target zone or are weak in the ranking, with the strongest alternatives: hints, not orders."""
    return _sim(simulation.candidates, max(5, min(int(limit or 25), 90)))


@mcp.tool()
@_quiet
@_filled
def sim_buy(symbol: str, amount_eur: float, reason: str, stop_loss_pct: float = 0.0, stop_loss_eur: float = 0.0,
            target_short_pct: float | None = None, target_mid_pct: float | None = None,
            prob_short_pct: float | None = None, prob_mid_pct: float | None = None) -> dict:
    """Buy a stock in the Sim-Depot at the live price (+ spread), whole shares, for up to amount_eur (min. {min_order} EUR).
    symbol: Yahoo ticker from sim_candidates (e.g. 'V', 'SAP.DE'). A stop-loss is mandatory: stop_loss_pct
    ({stop_min}-{stop_max}, e.g. {stop_example} = {stop_example} % below the buy price) or stop_loss_eur. reason: your own analysis (technical,
    fundamental, event, news with date). Also give your honest expectations: target_short_pct (gain expected
    within 1-{short_days} trading days), target_mid_pct (1-2 months), prob_short_pct / prob_mid_pct (probability in %).
    They are stored and evaluated later. Rejected orders return the violated rule."""
    plan = {k: v for k, v in {"target_short_pct": target_short_pct, "target_mid_pct": target_mid_pct,
                              "prob_short_pct": prob_short_pct, "prob_mid_pct": prob_mid_pct}.items() if v is not None}
    return _sim(simulation.buy, symbol, amount_eur, stop_loss_pct=stop_loss_pct or None,
                stop_loss_eur=stop_loss_eur or None, reason=reason, plan=plan or None)


@mcp.tool()
@_quiet
@_filled
def sim_sell(symbol: str, reason: str) -> dict:
    """Sell a WHOLE Sim-Depot position at the live price (- spread). Only allowed in profit and for >= {min_order} EUR;
    losses are only realised by the stop-loss. reason: why selling beats holding (e.g. target reached, better
    candidate, broken setup)."""
    return _sim(simulation.sell, symbol, reason=reason)


@mcp.tool()
@_quiet
@_filled
def sim_raise_stop(symbol: str, new_stop_eur: float, reason: str) -> dict:
    """Raise (trail) the stop-loss of a Sim-Depot position. Stops can only go up. The app prescribes the corridor:
    from break-even (paid price incl. spread) up to {stop_gap} % below the current price; nothing in between -{stop_min} % and
    break-even (normal noise). sim_status shows the current corridor per position (stop_range_min_eur /
    stop_range_max_eur). If the run has automatic profit protection (rules: trailing_from_pct set), the app also moves the
    stop by itself; otherwise only you set it, where you want inside the corridor."""
    return _sim(simulation.raise_stop, symbol, new_stop_eur, reason=reason)


@mcp.tool()
@_quiet
def sim_journal(text: str) -> dict:
    """Write the round summary into the Sim-Depot journal (shown in the app): what you bought/sold and why, which
    positions you kept and why holding beats the best alternative, market view, plan for the next round."""
    return _sim(simulation.note, text)


@mcp.prompt(title="Sim-Runde")
def sim_runde() -> str:
    """One trading round for the Sim-Depot (the same instructions the daily automatic run gets)."""
    return rulebook.require().prompt + "\n\nFühre jetzt eine Runde durch."


@mcp.prompt(title="Watchlist prüfen")
def watchlist_pruefen(watchlist: str = "") -> str:
    """Review the stocks on a watchlist: which are ready to buy, which should go."""
    return f"""Geh meine Watchlist{f" '{watchlist}'" if watchlist else "en"} durch (list_watchlists).
1. compare_stocks über alle Werte, für die 3 interessantesten zusätzlich analyze_stock + aktuelle News (Quelle + Datum).
2. Pro Aktie: Gilt die Notiz/These noch? Abstand zum Kursziel, Momentum + Trend, Bewertung, Gewinnrevisionen,
   nächster Quartalstermin.
3. Einteilung: 'Kaufreif prüfen' / 'Weiter beobachten' / 'Streichen', jeweils mit 1-2 Sätzen Begründung.
4. Schlage Aktualisierungen der Notizen vor und setze sie nach meinem OK mit watchlist_add um."""


@mcp.prompt(title="Verkaufen oder halten?")
def verkaufen_oder_halten(aktie: str) -> str:
    """Decide on an existing position: hold, add, trim or sell, including taxes."""
    return f"""Soll ich meine Position '{aktie}' halten, aufstocken, reduzieren oder verkaufen?

1. analyze_stock('{aktie}'), depot_overview, backtest_evidence, trading_behaviour.
2. Websuche nach aktuellen News und den letzten Zahlen (Quelle + Datum).
3. Frage nicht 'Liege ich im Plus/Minus?' (Einstandskurs ist für die Zukunft irrelevant), sondern:
   'Würde ich die Aktie heute zu diesem Preis neu kaufen?' Prüfe, ob die ursprüngliche These noch gilt
   (Qualität, Wachstum, Revisionen, Bewertung, Momentum).
4. Rechne mit what_if die Steuer und Kosten eines (Teil-)Verkaufs und was mit dem Erlös passieren würde.
5. Fazit mit klarer Empfehlung und den Bedingungen, unter denen du sie ändern würdest."""


if __name__ == "__main__":
    database.require()
    database.init_db()
    simulation.init_sim_tables()
    mcp.run("stdio")
