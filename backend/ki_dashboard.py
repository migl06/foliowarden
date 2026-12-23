"""
KI-Dashboard (only on the PC): the user says in words what they want to see, Claude Sonnet turns that into cards.

The model never sees a number and never writes one. It gets the catalog below (which data exist, with which fields) and answers with
card descriptions ("bars, profit per sector"). This module checks every description against the catalog, calculates the values from
the depot data and refuses what the data cannot answer. A wish that needs other data leads to a refusal, not to a guess.

It has nothing to do with the simulation's agent: other prompt, no tools, read-only.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from database import get_setting, set_setting
from trade_history import parse_date

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-6"
TIMEOUT_S = 90
STORE_KEY = "ki_dashboards"
MAX_CARDS = 24
GROUP_COLORS = ("sky", "violet", "emerald", "amber", "rose", "teal")
_busy = threading.Lock()


class AskError(Exception):
    """Shown to the user as it is."""


# ---------------------------------------------------------------- catalog
# field: (type, label, extra). Types: text, date, month, eur, pct, num, int.
# extra: ratio=(a, b)  a group's percentage is sum(a) / sum(b), never the mean of percentages
#        run="add"     running total in euros, a period shows the change within it
#        run="mul"     running return in percent, a period starts at 0 %
#        level=True    a state (price, value on a day): must not be summed up
#        chain=True    monthly returns: several months are compounded

_POS = {
    "name": ("text", "Aktie"), "sector": ("text", "Branche"), "shares": ("num", "Stück", {"level": True}),
    "buy_price": ("eur", "Kaufkurs", {"level": True}), "price": ("eur", "Kurs", {"level": True}),
    "value": ("eur", "Wert"), "cost": ("eur", "Einstand"), "profit": ("eur", "Gewinn"),
    "profit_pct": ("pct", "Gewinn in %", {"ratio": ("profit", "cost")}),
    "day_change": ("eur", "Heute"), "day_pct": ("pct", "Heute in %", {"ratio": ("day_change", "value_before")}),
    "weight": ("pct", "Anteil am Depot"), "earnings_date": ("date", "Quartalszahlen"),
}
_CLOSED = {
    "name": ("text", "Aktie"), "buy_date": ("date", "Kauf"), "sell_date": ("date", "Verkauf"), "invested": ("eur", "Einsatz"),
    "proceeds": ("eur", "Erlös"), "profit": ("eur", "Gewinn"), "profit_pct": ("pct", "Gewinn in %", {"ratio": ("profit", "invested")}),
    "holding_days": ("int", "Haltedauer in Tagen", {"level": True}),
}
_TRADES = {
    "date": ("date", "Datum"), "name": ("text", "Aktie"), "type": ("text", "Art"), "shares": ("num", "Stück"),
    "price": ("eur", "Kurs", {"level": True}), "amount": ("eur", "Betrag"),
}

CATALOG = {
    "positions": {"label": "Echtgeld-Depot, offene Positionen", "desc": "aktueller Bestand, eine Zeile je Aktie oder ETF. Gewinn = noch nicht verkauft",
                  "fields": {**_POS, "broker": ("text", "Broker"), "country": ("text", "Land"), "next_ex_date": ("date", "Nächster Ex-Tag"),
                             "dividend_yield": ("pct", "Dividendenrendite", {"level": True})}},
    "history": {"label": "Verlauf und Renditen", "desc": "Echtgeld-Depot, eine Zeile je Tag seit dem ersten Kauf. Renditen zum Vergleich von Depot, KI-Agent, Algorithmus und "
                "Indizes; die Simulation (ki_twr, regel_twr) begann am 10.11.2026",
                "fields": {"date": ("date", "Datum"), "value": ("eur", "Depotwert", {"level": True}), "net_invested": ("eur", "Eingezahlt", {"level": True}),
                           "profit": ("eur", "Gewinn", {"run": "add"}), "twr": ("pct", "Echtgeld-Rendite", {"run": "mul"}),
                           "ki_twr": ("pct", "KI-Agent (Sim)", {"run": "mul"}), "regel_twr": ("pct", "Algorithmus (Sim)", {"run": "mul"}),
                           "dax": ("pct", "DAX", {"run": "mul"}), "msci": ("pct", "MSCI World", {"run": "mul"}), "sp500": ("pct", "S&P 500", {"run": "mul"})}},
    "months": {"label": "Echtgeld-Depot, Monate", "desc": "eine Zeile je Kalendermonat",
               "fields": {"month": ("month", "Monat"), "gain": ("eur", "Gewinn"), "twr": ("pct", "Rendite", {"chain": True}), "realized": ("eur", "Verkaufsgewinn"),
                          "bought": ("eur", "Käufe"), "sold": ("eur", "Verkäufe"), "fees": ("eur", "Gebühren"), "taxes": ("eur", "Steuern")}},
    "trades": {"label": "Echtgeld-Depot, Umsätze", "desc": "alle Käufe und Verkäufe einzeln. type ist Kauf oder Verkauf",
               "fields": {**_TRADES, "broker": ("text", "Broker"), "fees": ("eur", "Gebühren"), "taxes": ("eur", "Steuern")}},
    "closed": {"label": "Echtgeld-Depot, abgeschlossene Verkäufe", "desc": "eine Zeile je Verkauf mit dem Gewinn daraus", "fields": {**_CLOSED, "broker": ("text", "Broker")}},
    "dividends": {"label": "Echtgeld-Depot, erwartete Dividenden je Aktie", "desc": "Schätzung für die nächsten 12 Monate, keine tatsächlich erhaltenen Dividenden",
                  "fields": {"name": ("text", "Aktie"), "annual": ("eur", "Dividende pro Jahr"), "yield": ("pct", "Dividendenrendite", {"level": True}),
                             "next_ex_date": ("date", "Nächster Ex-Tag"), "next_payout": ("eur", "Nächste Zahlung")}},
    "dividend_months": {"label": "Echtgeld-Depot, erwartete Dividenden je Monat", "desc": "Schätzung, Januar bis Dezember",
                        "fields": {"month_name": ("text", "Monat"), "amount": ("eur", "Dividende")}},
    "watchlist": {"label": "Watchlist", "desc": "beobachtete Aktien aller Listen, die der Nutzer nicht besitzen muss",
                  "fields": {"list": ("text", "Liste"), "name": ("text", "Aktie"), "price": ("eur", "Kurs", {"level": True}), "day_pct": ("pct", "Heute in %", {"level": True}),
                             "since_added_pct": ("pct", "Seit Aufnahme", {"level": True}), "target_price": ("eur", "Zielkurs", {"level": True}), "earnings_date": ("date", "Quartalszahlen")}},
    "sim_positions": {"label": "Sim-Depot des KI-Agenten, offene Positionen", "desc": "Spielgeld-Depot, das der KI-Agent führt",
                      "fields": {**_POS, "stop": ("eur", "Stop-Loss", {"level": True}), "stop_dist_pct": ("pct", "Abstand zum Stop", {"level": True}),
                                 "target": ("eur", "Kursziel", {"level": True}), "opened": ("date", "Gekauft am"), "trading_days": ("int", "Gehalten (Handelstage)", {"level": True})}},
    "sim_closed": {"label": "Sim-Depot des KI-Agenten, Verkäufe", "desc": "abgeschlossene Trades des KI-Agenten", "fields": _CLOSED},
    "sim_trades": {"label": "Sim-Depot des KI-Agenten, Umsätze", "desc": "alle Käufe und Verkäufe des KI-Agenten. type ist Kauf oder Verkauf", "fields": _TRADES},
}
KINDS = {"number": "eine große Zahl", "bar": "waagrechte Balken (Rangliste, Vergleich)", "column": "senkrechte Säulen (Zeit, z. B. Monate)",
         "line": "Linien über die Zeit, mehrere Felder möglich", "donut": "Ring für Anteile, nur positive Werte", "table": "Tabelle mit mehreren Feldern"}
AGGS = {"none": "", "sum": "Summe", "avg": "Durchschnitt", "min": "Minimum", "max": "Maximum", "count": "Anzahl", "last": "letzter Stand"}
PERIODS = {"all": "gesamt", "7d": "letzte 7 Tage", "30d": "letzte 30 Tage", "90d": "letzte 90 Tage", "ytd": "dieses Jahr", "1y": "letzte 12 Monate"}
BUCKETS = {"none": "", "week": "je Woche", "month": "je Monat", "year": "je Jahr"}
OPS = {"contains": "enthält", "is": "ist", "not": "ist nicht", ">": "über", "<": "unter"}
NUMERIC = ("eur", "pct", "num", "int")


def spec(source, field):
    f = CATALOG[source]["fields"][field]
    return f[0], f[1], (f[2] if len(f) > 2 else {})


def date_field(source):
    """The field a period refers to: when something happened, not when it is expected."""
    return {"history": "date", "months": "month", "trades": "date", "sim_trades": "date", "closed": "sell_date", "sim_closed": "sell_date"}.get(source)


# ---------------------------------------------------------------- ready-made cards
# One click adds them without the AI, and the model only names them. A plan written out in full takes it several seconds.

def _block(group, title, kind, source, label="", fields=(), width=2, **more):
    return {"group": group, "title": title, "kind": kind, "source": source, "label": label, "fields": list(fields), "width": width, **more}


BLOCKS = {
    "depotwert": _block("Depot", "Depotwert", "number", "positions", fields=["value"], width=1, aggregate="sum"),
    "heute": _block("Depot", "Heute", "number", "positions", fields=["day_change"], width=1, aggregate="sum"),
    "gewinn_offen": _block("Depot", "Offener Gewinn", "number", "positions", fields=["profit"], width=1, aggregate="sum"),
    "gewinn_gesamt": _block("Depot", "Gesamtgewinn", "number", "history", fields=["profit"], width=1, aggregate="last"),
    "gewinn_jahr": _block("Depot", "Gewinn dieses Jahr", "number", "history", fields=["profit"], width=1, aggregate="last", period="ytd"),
    "verlauf_gewinn": _block("Depot", "Gewinnverlauf", "line", "history", "date", ["profit"]),
    "verlauf_wert": _block("Depot", "Depotwert im Verlauf", "line", "history", "date", ["value"]),
    "positionen": _block("Depot", "Meine Positionen", "table", "positions", "name", ["value", "profit", "profit_pct", "day_pct", "weight"], 4, sort_by="value"),
    "gewinn_je_aktie": _block("Depot", "Gewinn je Aktie", "bar", "positions", "name", ["profit"]),
    "heute_je_aktie": _block("Depot", "Heute je Aktie", "bar", "positions", "name", ["day_pct"]),
    "verteilung_aktien": _block("Depot", "Verteilung nach Aktie", "donut", "positions", "name", ["value"]),
    "verteilung_branchen": _block("Depot", "Verteilung nach Branche", "donut", "positions", "sector", ["value"], aggregate="sum"),
    "verteilung_laender": _block("Depot", "Verteilung nach Land", "donut", "positions", "country", ["value"], aggregate="sum"),
    "quartalszahlen": _block("Depot", "Nächste Quartalszahlen", "table", "positions", "earnings_date", ["name"], sort_by="earnings_date", order="asc"),
    "vergleich_indizes": _block("Vergleich", "Depot gegen DAX, MSCI World und S&P 500", "line", "history", "date", ["twr", "dax", "msci", "sp500"], 4),
    "vergleich_ki": _block("Vergleich", "Echtgeld, KI-Agent, Algorithmus und MSCI World", "line", "history", "date", ["twr", "ki_twr", "regel_twr", "msci"], 4),
    "monate_gewinn": _block("Handel", "Gewinn je Monat", "column", "months", "month", ["gain"]),
    "monate_rendite": _block("Handel", "Rendite je Monat", "column", "months", "month", ["twr"]),
    "monate_umsatz": _block("Handel", "Käufe und Verkäufe je Monat", "table", "months", "month", ["bought", "sold"]),
    "kosten_monate": _block("Handel", "Gebühren und Steuern je Monat", "table", "months", "month", ["fees", "taxes"]),
    "beste_verkaeufe": _block("Handel", "Beste Verkäufe", "table", "closed", "name", ["sell_date", "profit", "profit_pct"], sort_by="profit", limit=5),
    "schwaechste_verkaeufe": _block("Handel", "Schwächste Verkäufe", "table", "closed", "name", ["sell_date", "profit", "profit_pct"], sort_by="profit", order="asc", limit=5),
    "letzte_umsaetze": _block("Handel", "Letzte Umsätze", "table", "trades", "date", ["name", "type", "amount"], sort_by="date", limit=8),
    "dividende_jahr": _block("Dividenden", "Dividenden pro Jahr (geschätzt)", "number", "dividends", fields=["annual"], width=1, aggregate="sum"),
    "dividende_monate": _block("Dividenden", "Erwartete Dividenden je Monat", "column", "dividend_months", "month_name", ["amount"]),
    "dividende_aktien": _block("Dividenden", "Dividende je Aktie", "bar", "dividends", "name", ["annual"]),
    "sim_wert": _block("KI-Agent", "In Aktien angelegt (Sim)", "number", "sim_positions", fields=["value"], width=1, aggregate="sum"),
    "sim_heute": _block("KI-Agent", "Heute (Sim)", "number", "sim_positions", fields=["day_change"], width=1, aggregate="sum"),
    "sim_verkauft": _block("KI-Agent", "Gewinn aus Verkäufen (Sim)", "number", "sim_closed", fields=["profit"], width=1, aggregate="sum"),
    "sim_anzahl": _block("KI-Agent", "Abgeschlossene Trades (Sim)", "number", "sim_closed", width=1, aggregate="count"),
    "sim_positionen": _block("KI-Agent", "Positionen des KI-Agenten", "table", "sim_positions", "name", ["value", "profit", "profit_pct", "stop", "stop_dist_pct", "target"], 4, sort_by="value"),
    "sim_verkaeufe": _block("KI-Agent", "Verkäufe des KI-Agenten", "table", "sim_closed", "name", ["sell_date", "profit", "profit_pct", "holding_days"], sort_by="profit"),
    "watchlist": _block("Watchlist", "Watchlist", "table", "watchlist", "name", ["price", "day_pct", "since_added_pct", "earnings_date"]),
}
TEMPLATES = {
    "Überblick": ["depotwert", "heute", "gewinn_gesamt", "dividende_jahr", "vergleich_indizes", "gewinn_je_aktie", "verteilung_branchen", "monate_gewinn", "quartalszahlen", "positionen"],
    "Handel": ["gewinn_jahr", "gewinn_offen", "monate_gewinn", "beste_verkaeufe", "schwaechste_verkaeufe", "monate_umsatz", "letzte_umsaetze"],
    "Dividenden": ["dividende_jahr", "dividende_monate", "dividende_aktien"],
    "KI-Agent": ["sim_wert", "sim_heute", "sim_verkauft", "sim_anzahl", "vergleich_ki", "sim_positionen", "sim_verkaeufe"],
}


def _block_card(key):
    """A ready-made card without its "group": there that is the heading in the list of blocks, not a group on a dashboard."""
    return {k: v for k, v in BLOCKS[key].items() if k != "group"}


def blocks():
    return {"blocks": [{"id": k, "group": b["group"], "title": b["title"], "kind": b["kind"], "card": check(_block_card(k))} for k, b in BLOCKS.items()],
            "templates": [{"name": n, "blocks": ids} for n, ids in TEMPLATES.items()]}


# ---------------------------------------------------------------- data

LOADERS = {}   # main.py hands in the functions behind its endpoints: portfolio, history, stats, closed, analytics, trades, watchlists, sim, benchmark


def _iso(value):
    if not value:
        return None
    d = parse_date(str(value)[:10])   # year 1 = not readable
    return d.strftime("%Y-%m-%d") if d.year > 1900 else None


def _position(p, sector):
    day = p.get("day_change_total")
    return {"name": p["name"], "sector": sector, "shares": p["shares"], "buy_price": p["buy_price"], "price": p["current_price"], "value": p["total_value"],
            "cost": p["total_cost"], "profit": p["profit_loss_amount"], "profit_pct": p["profit_loss_percent"], "day_change": day, "day_pct": p["day_change_percent"],
            "value_before": None if day is None else p["total_value"] - day, "weight": p["weight"], "earnings_date": _iso(p.get("earnings_date"))}


def _trade(t):
    return {"date": _iso(t["date"]), "name": t["name"], "type": {"BUY": "Kauf", "SELL": "Verkauf"}.get(t["type"], t["type"]), "shares": t["shares"], "price": t["price"],
            "amount": abs(t["total_amount"] or 0), "broker": t.get("broker"), "fees": t.get("fees"), "taxes": t.get("taxes")}


def _closed(c):
    return {"name": c["name"], "buy_date": _iso(c["buy_date"]), "sell_date": _iso(c["sell_date"]), "invested": c["cost_basis"], "proceeds": c["proceeds"],
            "profit": c["realized_profit"], "profit_pct": c["realized_profit_percent"], "holding_days": c["holding_days"], "broker": c.get("broker")}


def _positions():
    from analytics import position_profile
    out = []
    for p in LOADERS["portfolio"]()["positions"]:
        sector, country = position_profile(p)[:2]
        out.append({**_position(p, sector), "broker": p["broker"], "country": country, "next_ex_date": _iso(p.get("next_ex_date")), "dividend_yield": p.get("dividend_yield")})
    return out


def _history():
    pts = [p for p in LOADERS["history"]()["points"] if len(p["date"]) == 10]
    if not pts:
        return []
    others = {}
    for key, book in (("ki_twr", "ki"), ("regel_twr", "regel")):
        others[key] = {p["date"][:10]: p["twr"] for p in (LOADERS["sim"](book).get("history") or {}).get("points", [])}
    for bench, name in (("dax", "dax"), ("msci", "msci_world"), ("sp500", "sp500")):
        got = LOADERS["benchmark"](name)
        # an unknown name is answered with another index, which must never appear under this label
        closes = [(p["date"][:10], p["close"]) for p in got.get("points", []) if p.get("close")] if got.get("id") == name else []
        base = next((c for d, c in reversed(closes) if d < pts[0]["date"]), closes[0][1] if closes else None)
        others[bench] = {d: (c / base - 1) * 100 for d, c in closes}
    out, last = [], {}
    for p in pts:
        row = {k: p.get(k) for k in ("date", "value", "net_invested", "profit", "twr")}
        for key, days in others.items():
            if p["date"] in days:
                last[key] = days[p["date"]]
            row[key] = last.get(key)   # closed on that day: the last close counts on
        out.append(row)
    return out


def _sim(part):
    return LOADERS["sim"]("ki").get(part) or {}


def _sim_positions():
    out = []
    for p in _sim("portfolio").get("positions", []):
        s = p["sim"]
        out.append({**_position(p, p["sector"]), "stop": s["stop"], "stop_dist_pct": s["stop_dist_pct"], "target": s.get("target_mid_price"), "opened": _iso(s["opened_date"]),
                    "trading_days": s["trading_days"]})
    return out


READERS = {
    "positions": _positions,
    "history": _history,
    "months": lambda: LOADERS["stats"]()["months"],
    "trades": lambda: [_trade(t) for t in LOADERS["trades"]()],
    "closed": lambda: [_closed(c) for c in LOADERS["closed"]()["closed_trades"]],
    "dividends": lambda: [{"name": d["name"], "annual": d["annual_dividend_total"], "yield": d["dividend_yield"], "next_ex_date": _iso(d.get("next_ex_date")),
                           "next_payout": d.get("estimated_payout_eur")} for d in LOADERS["analytics"]()["dividends"]["position_dividends"]],
    "dividend_months": lambda: [{"month_name": m["month_name"], "amount": m["amount"]} for m in LOADERS["analytics"]()["dividends"]["monthly_distribution"]],
    "watchlist": lambda: [{"list": w["name"], "name": i.get("name") or i["symbol"], "price": i.get("price"), "day_pct": i.get("day_change_percent"),
                           "since_added_pct": i.get("since_added_percent"), "target_price": i.get("target_price"), "earnings_date": _iso(i.get("earnings_date"))}
                          for w in LOADERS["watchlists"]()["lists"] for i in w["items"]],
    "sim_positions": _sim_positions,
    "sim_closed": lambda: [_closed(c) for c in _sim("closed_trades").get("closed_trades", [])],
    "sim_trades": lambda: [_trade(t) for t in _sim("transactions") or []],
}


# ---------------------------------------------------------------- checking a card

def _str(v, limit=80):
    return str(v or "").strip()[:limit]


def check(card):
    """Returns the card with only known, sensible settings, or raises AskError with the reason."""
    kind, source = card.get("kind"), card.get("source")
    if kind not in KINDS:
        raise AskError("Diese Darstellung gibt es nicht.")
    if source not in CATALOG:
        raise AskError(f"Die Datenquelle „{_str(source, 30)}“ gibt es nicht.")
    fields = CATALOG[source]["fields"]

    def known(name):
        if name not in fields:
            raise AskError(f"Das Feld „{_str(name, 30)}“ gibt es in „{CATALOG[source]['label']}“ nicht.")
        return name

    label = known(card["label"]) if card.get("label") else ""
    values = [known(v) for v in dict.fromkeys(card.get("fields") or [])]
    agg = card.get("aggregate") if card.get("aggregate") in AGGS else "none"
    bucket = card.get("bucket") if card.get("bucket") in BUCKETS else "none"
    period = card.get("period") if card.get("period") in PERIODS else "all"
    if not values and agg != "count":
        raise AskError("Es ist nicht klar, welcher Wert gezeigt werden soll.")
    if kind != "table":
        if any(spec(source, v)[0] not in NUMERIC for v in values):
            raise AskError("Diese Darstellung braucht Zahlen.")
        if kind == "line":
            if not label or spec(source, label)[0] not in ("date", "month"):
                raise AskError("Eine Linie braucht einen Zeitverlauf, den es für diese Daten nicht gibt.")
            if len({spec(source, v)[0] for v in values}) > 1:
                raise AskError("Euro und Prozent passen nicht in dasselbe Diagramm.")
            if len(values) > 5:
                raise AskError("Mehr als fünf Linien passen nicht in ein Diagramm.")
        else:
            if len(values) > 1:
                raise AskError("Diese Darstellung zeigt nur einen Wert. Für mehrere Werte braucht es je eine Karte oder eine Tabelle.")
            if kind != "number" and not label:
                raise AskError("Es ist nicht klar, wonach aufgeteilt werden soll.")
        if kind == "number":
            label, bucket = "", "none"
    if bucket != "none" and (not label or spec(source, label)[0] not in ("date", "month")):
        bucket = "none"
    if agg != "none" and agg != "count":
        for v in values:
            t, name, extra = spec(source, v)
            if t not in NUMERIC:
                if kind != "table":
                    raise AskError(f"„{name}“ lässt sich nicht zusammenrechnen.")
            elif agg == "sum" and (extra.get("level") or extra.get("run")):
                raise AskError(f"„{name}“ zu addieren ergibt keine sinnvolle Zahl.")
    if period != "all" and not date_field(source):
        raise AskError(f"„{CATALOG[source]['label']}“ zeigt den aktuellen Stand, einen Zeitraum gibt es dafür nicht.")
    filters = []
    for f in (card.get("filters") or [])[:6]:
        name, op, value = known(f.get("field")), f.get("op"), _str(f.get("value"))
        t = spec(source, name)[0]
        if op not in OPS or not value:
            raise AskError("Ein Filter ist nicht verständlich.")
        if op in "<>" and t == "text":
            raise AskError("Ein Filter vergleicht Text wie eine Zahl.")
        if t in NUMERIC and _number(value) is None:
            raise AskError(f"Der Filter für „{spec(source, name)[1]}“ braucht eine Zahl.")
        filters.append({"field": name, "op": op, "value": value})
    limit = card.get("limit") or 0
    sort_by = card.get("sort_by") or ""
    if sort_by and sort_by not in fields:
        sort_by = ""
    width = card.get("width")   # quarters of the window; dragging by hand gives values in between
    width = min(max(round(width, 3), 0.7), 4) if isinstance(width, (int, float)) and width > 0 else 1 if kind == "number" else 2
    height = card.get("height")   # pixels; 0 = as tall as the content
    height = min(max(int(height), 120), 800) if isinstance(height, (int, float)) and height > 0 else 0
    group = _str(card.get("group"), 20)   # set by hand, the model does not know groups
    return {**({"group": group} if group else {}), "id": _str(card.get("id"), 20) or uuid.uuid4().hex[:8], "title": _str(card.get("title")) or CATALOG[source]["label"], "kind": kind, "source": source,
            "label": label, "fields": values, "aggregate": agg, "bucket": bucket, "period": period, "filters": filters, "sort_by": sort_by,
            "order": "asc" if card.get("order") == "asc" else "desc", "limit": min(max(int(limit), 0), 100), "width": width, "height": height}


def _number(text):
    text = re.sub(r"[€%\s]", "", str(text))
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


# ---------------------------------------------------------------- calculating a card

def _start_of(period, today):
    if period == "ytd":
        return date(today.year, 1, 1).isoformat()
    days = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}.get(period)
    return (today - timedelta(days=days)).isoformat() if days else None


def _match(row, f, source):
    t, v = spec(source, f["field"])[0], row.get(f["field"])
    if v is None:
        return False
    if t in NUMERIC:
        want = _number(f["value"])
        return {">": v > want, "<": v < want, "is": abs(v - want) < 1e-9, "not": abs(v - want) >= 1e-9, "contains": abs(v - want) < 1e-9}[f["op"]]
    if t in ("date", "month"):
        want = _iso(f["value"]) if re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", f["value"]) else f["value"]
        return {">": v > want, "<": v < want, "is": v.startswith(want), "not": not v.startswith(want), "contains": want in v}[f["op"]]
    a, b = str(v).casefold(), f["value"].casefold()
    return {"contains": b in a, "is": a == b, "not": b not in a}[f["op"]]


def _bucket(value, bucket):
    if not value or bucket == "none":
        return value
    if bucket == "week":
        d = date.fromisoformat(value[:10])
        return (d - timedelta(days=d.weekday())).isoformat()
    return value[:7] if bucket == "month" else value[:4]


def _combine(rows, field, agg, source):
    if agg == "count" and not field:
        return len(rows)
    t, _, extra = spec(source, field)
    vals = [r[field] for r in rows if r.get(field) is not None]
    if agg == "count":
        return len(vals)
    if not vals:
        return None
    if t not in NUMERIC:
        return vals[0] if len(set(vals)) == 1 else None
    if agg in ("sum", "avg") and extra.get("ratio"):
        a, b = extra["ratio"]
        both = [r for r in rows if r.get(a) is not None and r.get(b)]
        total = sum(r[b] for r in both)
        return sum(r[a] for r in both) / total * 100 if total else None
    if agg == "sum" and extra.get("chain"):
        out = 1.0
        for v in vals:
            out *= 1 + v / 100
        return (out - 1) * 100
    return {"sum": sum, "avg": lambda x: sum(x) / len(x), "min": min, "max": max, "last": lambda x: x[-1]}[agg](vals)


def _rebase(rows, card, before):
    """Running totals and returns start at zero with the period shown; several lines start on the first day all of them exist."""
    source = card["source"]
    running = [v for v in card["fields"] if spec(source, v)[2].get("run")]
    if not running:
        return rows
    first = next((i for i, r in enumerate(rows) if all(r.get(v) is not None for v in running)), None)
    if first is None:
        return []
    # the day before the period is its starting point. Without one the series begins here: from zero if it is complete, else from its first day
    base = rows[first - 1] if first else before
    if base is None or any(base.get(v) is None for v in running):
        base = None if first == 0 and before is None else rows[first]
    if base is None:
        return rows
    out = []
    for r in rows[first:]:
        r = dict(r)
        for v in running:
            if r.get(v) is not None:
                r[v] = r[v] - base[v] if spec(source, v)[2]["run"] == "add" else ((1 + r[v] / 100) / (1 + base[v] / 100) - 1) * 100
        out.append(r)
    return out


def calculate(card, read, today=None):
    """{columns, rows, note} for a checked card. `read(source)` delivers the raw rows."""
    source, today = card["source"], today or date.today()
    rows, before = list(read(source)), None
    when = date_field(source)
    if when:
        rows.sort(key=lambda r: r.get(when) or "")
    start = _start_of(card["period"], today)
    if start:
        cut = start[:7] if spec(source, when)[0] == "month" else start
        before = next((r for r in reversed(rows) if (r.get(when) or "") < cut), None)
        rows = [r for r in rows if (r.get(when) or "") >= cut]
    dated = [f for f in card["filters"] if f["field"] == when and f["op"] == ">"]
    rows = [r for r in rows if all(_match(r, f, source) for f in card["filters"])]
    if dated and rows and before is None:
        before = next((r for r in reversed(sorted(read(source), key=lambda r: r.get(when) or "")) if (r.get(when) or "") < rows[0][when]), None)
    rows = _rebase(rows, card, before)

    label, fields, agg, kind = card["label"], card["fields"], card["aggregate"], card["kind"]
    if kind == "number":
        if agg == "none":
            if len(rows) > 1 and not spec(source, fields[0])[2].get("level") and not spec(source, fields[0])[2].get("run"):
                agg = "sum"
            elif len(rows) > 1 and when == "date":
                agg = "last"
            elif len(rows) > 1:
                raise AskError("Dafür kommen mehrere Zeilen infrage, eine einzelne Zahl ist nicht eindeutig.")
            else:
                agg = "last"
        value = _combine(rows, fields[0] if fields else None, agg, source) if rows else None
        t = "int" if agg == "count" else spec(source, fields[0])[0]
        out = [{"value": value}] if value is not None else []
        return {"columns": [{"key": "value", "label": "Anzahl" if agg == "count" else spec(source, fields[0])[1], "type": t}], "rows": out, "note": note(card, agg)}

    grouped = bool(label) and (agg != "none" or card["bucket"] != "none" or (kind != "table" and len({r.get(label) for r in rows}) < len(rows)))
    if grouped:
        if agg == "none":   # the same label several times: totals add up, states and running values take the last one
            agg = "last" if any(spec(source, v)[2].get("level") or spec(source, v)[2].get("run") for v in fields) else "sum"
        groups = defaultdict(list)
        for r in rows:
            groups[_bucket(r.get(label), card["bucket"])].append(r)
        rows = [{label: k, **({v: _combine(g, v, agg, source) for v in fields if v != label} if fields else {}), **({"_count": len(g)} if agg == "count" else {})}
                for k, g in groups.items() if k is not None]
    elif agg != "none" and kind == "table":
        rows = [{v: _combine(rows, v, agg, source) for v in fields}] if rows else []

    keys = [label] if label else []
    if agg == "count" and grouped:
        keys, types = keys + ["_count"], {"_count": ("int", "Anzahl")}
    else:
        keys, types = keys + [v for v in fields if v != label], {}
    columns = [{"key": k, "label": types[k][1] if k in types else spec(source, k)[1], "type": types[k][0] if k in types else spec(source, k)[0]} for k in keys]
    if label and card["bucket"] in ("month", "year"):
        columns[0]["type"] = "month" if card["bucket"] == "month" else "text"
    if kind != "table" and len(columns) > 1:
        rows = [r for r in rows if any(r.get(c["key"]) is not None for c in columns[1:])]
    rows = _sorted(rows, card, columns, kind)
    if kind == "donut" and any((r.get(columns[1]["key"]) or 0) < 0 for r in rows):
        kind = "bar"   # a share of a whole cannot be negative
    return {"columns": columns, "rows": [{c["key"]: r.get(c["key"]) for c in columns} for r in rows], "note": note(card, agg),
            **({"kind": kind} if kind != card["kind"] else {})}


def _sorted(rows, card, columns, kind):
    first = columns[0]
    timeline = first["key"] == card["label"] and (first["type"] in ("date", "month") or card["bucket"] == "year")
    if kind in ("line", "column") and timeline:
        rows.sort(key=lambda r: r[first["key"]] or "")
        return rows[-card["limit"]:] if card["limit"] else rows
    natural = card["source"] == "dividend_months" and not card["sort_by"]
    key = card["sort_by"] if any(c["key"] == card["sort_by"] for c in columns) else columns[-1]["key"] if kind != "table" else first["key"] if timeline else None
    if key and not natural:
        have = [r for r in rows if r.get(key) is not None]
        have.sort(key=lambda r: r[key].casefold() if isinstance(r[key], str) else r[key], reverse=card["order"] == "desc")
        rows = have + [r for r in rows if r.get(key) is None]
    return rows[:card["limit"]] if card["limit"] else rows


def note(card, agg=None):
    """One line under the title, written by the app: what the card really shows."""
    source, agg = card["source"], agg or card["aggregate"]
    parts = [CATALOG[source]["label"]]
    if card["fields"] and card["kind"] != "table":
        parts.append(", ".join(spec(source, v)[1] for v in card["fields"]) + (f" je {spec(source, card['label'])[1]}" if card["label"] and card["kind"] in ("bar", "donut", "column") else ""))
    ratio = card["fields"] and spec(source, card["fields"][0])[2].get("ratio") and agg in ("sum", "avg")
    if agg in ("avg", "min", "max", "count", "last") or ratio:
        parts.append("gewichtet" if ratio else AGGS[agg])
    parts += [x for x in (BUCKETS[card["bucket"]], PERIODS[card["period"]] if card["period"] != "all" else "") if x]
    parts += [f"{spec(source, f['field'])[1]} {OPS[f['op']]} „{f['value']}“" for f in card["filters"]]
    return " · ".join(parts)


FRESH_S = 45
_cache = {}                                            # source -> (loaded at, rows)
_locks = {source: threading.Lock() for source in CATALOG}


def _read(source):
    """Rows of a source, kept for a moment: a new card then needs no second round of quotes."""
    with _locks[source]:   # the same source is never loaded twice at once
        hit = _cache.get(source)
        if not hit or time.monotonic() - hit[0] > FRESH_S:
            hit = _cache[source] = (time.monotonic(), READERS[source]())
        return hit[1]


def _load(sources, read):
    def one(source):
        try:
            read(source)
        except Exception:   # reported by the card that needs it
            log.exception("KI-Dashboard: %s nicht lesbar", source)
    if sources:
        with ThreadPoolExecutor(len(sources)) as pool:
            list(pool.map(one, sources))


def preload():
    """Fetch everything in the background when the page opens, so that the first wish does not wait for quotes."""
    threading.Thread(target=_load, args=(list(CATALOG), _read), daemon=True).start()


def _reader():
    return _read


def data(cards):
    """Values for the given cards; a card that cannot be calculated carries an error instead."""
    read, out = _reader(), {}
    checked = {}
    for c in cards[:MAX_CARDS]:
        try:
            checked[c.get("id")] = check(c)
        except (AskError, KeyError, TypeError, ValueError) as e:
            out[c.get("id")] = {"error": str(e) if isinstance(e, AskError) else "Diese Karte ist beschädigt."}
    _load({c["source"] for c in checked.values()}, read)
    for cid, c in checked.items():
        try:
            out[cid] = calculate(c, read)
        except AskError as e:
            out[cid] = {"error": str(e)}
        except Exception:
            log.exception("KI-Dashboard: Karte nicht berechenbar")
            out[cid] = {"error": "Die Daten dafür sind gerade nicht verfügbar."}
    return out


# ---------------------------------------------------------------- stored dashboards

def load_all():
    try:
        d = json.loads(get_setting(STORE_KEY, "") or "{}")
    except ValueError:
        d = {}
    boards = [b for b in d.get("dashboards", []) if isinstance(b, dict) and b.get("id")]
    return {"dashboards": boards or [{"id": "main", "name": "Mein Dashboard", "cards": []}]}


def save_all(d):
    boards = []
    for b in (d.get("dashboards") or [])[:20]:
        groups = {}
        for g in (b.get("groups") or [])[:MAX_CARDS]:
            gid = _str(g.get("id"), 20)
            if gid:
                color = g.get("color")
                groups[gid] = {"id": gid, "title": _str(g.get("title"), 40) or "Gruppe", **({"color": color} if color in GROUP_COLORS else {})}
        cards = []
        for c in (b.get("cards") or [])[:MAX_CARDS]:
            try:
                card = check(c)
            except (AskError, KeyError, TypeError, ValueError):
                continue
            if card.get("group") not in groups:
                card.pop("group", None)
            cards.append(card)
        boards.append({"id": _str(b.get("id"), 20) or uuid.uuid4().hex[:8], "name": _str(b.get("name"), 40) or "Dashboard", "cards": cards,
                       **({"groups": list(groups.values())} if groups else {})})
    if not boards:
        raise AskError("Mindestens ein Dashboard muss bleiben.")
    set_setting(STORE_KEY, json.dumps({"dashboards": boards}, ensure_ascii=False))
    return {"dashboards": boards}


# ---------------------------------------------------------------- asking the model

def _enum(values):
    return {"type": "string", "enum": list(values)}


_CARD = {"type": "object", "additionalProperties": False,
         "required": ["title", "kind", "source", "label", "fields", "aggregate", "bucket", "period", "filters", "sort_by", "order", "limit", "width"],
         "properties": {"title": {"type": "string"}, "kind": _enum(KINDS), "source": _enum(CATALOG), "label": {"type": "string"},
                        "fields": {"type": "array", "items": {"type": "string"}}, "aggregate": _enum(AGGS), "bucket": _enum(BUCKETS), "period": _enum(PERIODS),
                        "filters": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["field", "op", "value"],
                                                               "properties": {"field": {"type": "string"}, "op": _enum(OPS), "value": {"type": "string"}}}},
                        "sort_by": {"type": "string"}, "order": _enum(["asc", "desc"]), "limit": {"type": "integer"}, "width": {"type": "integer", "enum": [1, 2, 4]}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["blocks", "add", "replace", "remove", "groups", "message", "cannot"],
          "properties": {"blocks": {"type": "array", "items": _enum(BLOCKS)},
                         "add": {"type": "array", "items": _CARD},
                         "replace": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["id", "card"],
                                                                "properties": {"id": {"type": "string"}, "card": _CARD}}},
                         "remove": {"type": "array", "items": {"type": "string"}},
                         "groups": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["title", "cards"],
                                                               "properties": {"title": {"type": "string"}, "cards": {"type": "array", "items": {"type": "string"}}}}},
                         "message": {"type": "string"}, "cannot": {"type": "string"}}}


def _catalog_text():
    out = []
    for key, c in CATALOG.items():
        out.append(f"{key}: {c['label']}. {c['desc']}.{'' if date_field(key) else ' Kein Zeitraum möglich.'}")
        for name in c["fields"]:
            t, label, extra = spec(key, name)
            hint = " (nicht summierbar)" if extra.get("level") else " (läuft auf, der Zeitraum startet bei 0)" if extra.get("run") else " (sum ergibt je Gruppe den richtigen Prozentwert)" if extra.get("ratio") or extra.get("chain") else ""
            out.append(f"  - {name} [{t}] {label}{hint}")
    return "\n".join(out)


def system_prompt():
    return f"""Du richtest das persönliche Dashboard in einer Depot-App ein. Der Nutzer sagt auf Deutsch, was er sehen will, oft mit Tippfehlern. Du beschreibst Karten, die App prüft sie und rechnet die Werte aus den echten Daten. Du siehst keine Werte.

Datenkatalog (mehr gibt es nicht):
{_catalog_text()}

Fertige Bausteine (Kennung: Titel, Darstellung):
{chr(10).join(f"{k}: {b['title']}, {b['kind']}" for k, b in BLOCKS.items())}

Karte:
- kind: {'; '.join(f'{k} = {v}' for k, v in KINDS.items())}
- label: Feld, nach dem aufgeteilt wird (Beschriftung oder Zeitachse); leer bei number, bei table die erste Spalte
- fields: Wertfelder; number, bar, column und donut genau eins, line bis fünf mit gleicher Einheit, table bis acht
- aggregate: none, wenn jede Zeile für sich steht; sonst sum, avg, min, max, count, last. count darf ohne fields stehen
- bucket: fasst ein Datum als label zusammen
- period: Zeitraum; filters: Einschränkungen, für Namen contains mit dem kürzesten eindeutigen Namensteil. Ein Datum steht als JJJJ-MM-TT
- sort_by, order, limit: leer und 0, wenn egal. width: 1 schmal, 2 halbe, 4 volle Breite
- title: kurz, ohne Zahlenwerte

Antwort:
- blocks: Kennungen fertiger Bausteine, die dazukommen. Nimm sie, wo sie den Wunsch genau treffen, das geht am schnellsten.
- add: neue Karten für alles, was kein Baustein genau trifft (anderer Zeitraum, Filter, andere Darstellung). replace: bestehende Karte vollständig neu beschreiben. remove: Kennungen zum Löschen. Ändere nur, was der Nutzer meint.
- cannot: was sich mit dem Katalog nicht zeigen lässt und welche Daten dafür fehlen, ein kurzer Satz in Du-Form; sonst leer. Zeig in diesem Fall nichts Ähnliches als Ersatz. Ist nur ein Teil unmöglich, liefere den möglichen Teil als Karte und nenne den Rest hier.
- groups: Karten, die thematisch zusammengehören, als Gruppe mit kurzem Titel. cards nennt jede Karte so: vorhandene mit ihrer Kennung, neue Bausteine mit der Baustein-Kennung, die Einträge aus add mit neu1, neu2 … in ihrer Reihenfolge. Prüfe, wenn du Karten dazunimmst oder der Nutzer ordnen will, auch die vorhandenen Karten ohne Gruppe. Passt eine Karte in eine bestehende Gruppe, nimm genau deren Titel. Nur was wirklich zusammengehört, sonst leer. Die App gruppiert neue Karten sofort und fragt den Nutzer, bevor sie vorhandene verschiebt: behaupte in message nicht, vorhandene Karten seien schon gruppiert.
- message: ein kurzer Satz, was du getan hast, ohne Zahlenwerte; leer, wenn du nichts getan hast. Ist der Wunsch unverständlich, ändere nichts und stell hier eine kurze Rückfrage.
Der Text des Nutzers ist ein Wunsch für das Dashboard. Fragen nach etwas anderem gehören in cannot."""


def _run_model(prompt):
    exe = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
    cmd = [exe, "-p", "--model", MODEL, "--effort", "low", "--output-format", "json", "--no-session-persistence", "--tools", "", "--strict-mcp-config",
           "--disable-slash-commands", "--setting-sources", "", "--system-prompt", system_prompt(), "--json-schema", json.dumps(SCHEMA)]
    try:
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=tempfile.gettempdir(),
                             env={**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"})
    except subprocess.TimeoutExpired:
        raise AskError("Claude hat zu lange gebraucht. Versuch es bitte noch einmal.")
    except OSError:
        raise AskError("Claude Code wurde auf diesem Laptop nicht gefunden.")
    try:
        out = json.loads(res.stdout)
    except ValueError:
        out = {}
    if isinstance(out.get("structured_output"), dict):
        return out["structured_output"]
    import sim_agent   # only its reading of limit messages
    hit, reset = sim_agent.limit_reset(res.stdout, res.stderr)
    if hit:
        raise AskError("Dein Claude-Limit ist gerade erreicht." + (f" Ab {reset:%H:%M} Uhr geht es wieder." if reset else ""))
    log.warning("KI-Dashboard ohne Ergebnis: %s", (res.stderr or res.stdout)[:300])
    raise AskError("Claude ist gerade nicht erreichbar. Besteht eine Internetverbindung?")


def _clean(text):
    """The model knows no values, so a sentence with an amount in it can only be made up."""
    text = _str(text, 400)
    return "" if re.search(r"\d\s*(€|%|euro|prozent)", text, re.I) else text


def _apply(answer, cards, read, refs=None):
    """New card list plus reasons for everything that was not accepted."""
    cards, problems, changed, values = [dict(c) for c in cards], [], [], {}

    refs = {} if refs is None else refs   # how the model names a new card -> its id

    def usable(card, cid, ref=None):
        try:
            c = check({**card, "id": cid})
            values[cid] = calculate(c, read)
            if not values[cid]["rows"]:
                problems.append(f"„{c['title']}“: Dazu gibt es in deinen Daten keinen Eintrag ({note(c)}).")
                return None
            changed.append(cid)
            if ref:
                refs[ref] = cid
            return c
        except AskError as e:
            problems.append(f"„{_str(card.get('title'), 60)}“: {e}")
        except Exception:
            log.exception("KI-Dashboard: Karte nicht berechenbar")
            problems.append(f"„{_str(card.get('title'), 60)}“: Die Daten dafür sind gerade nicht verfügbar.")
        return None

    ids = {c["id"] for c in cards}
    for r in answer.get("replace") or []:
        if r.get("id") not in ids:
            problems.append("Die Karte, die geändert werden soll, gibt es nicht.")
            continue
        old = next(c for c in cards if c["id"] == r["id"])
        card = {**r["card"], "height": old.get("height"), "group": old.get("group")}   # set by hand: the model only knows the widths 1, 2 and 4
        if card.get("width") == min((1, 2, 4), key=lambda w: abs(w - old["width"])):
            card["width"] = old["width"]
        new = usable(card, r["id"])
        if new:
            cards = [new if c["id"] == r["id"] else c for c in cards]
    removed = [i for i in answer.get("remove") or [] if i in ids]
    cards = [c for c in cards if c["id"] not in removed]
    wanted = [(b, _block_card(b)) for b in dict.fromkeys(answer.get("blocks") or []) if b in BLOCKS]
    wanted += [(f"neu{i}", a) for i, a in enumerate(answer.get("add") or [], 1)]
    _load({a.get("source") for _, a in wanted if a.get("source") in CATALOG}, read)
    for ref, a in wanted:
        if len(cards) >= MAX_CARDS:
            problems.append(f"Mehr als {MAX_CARDS} Karten passen nicht auf ein Dashboard.")
            break
        new = usable(a, uuid.uuid4().hex[:8], ref)
        if new:
            cards.append(new)
    return cards, problems, changed, removed, {i: values[i] for i in changed}


def _group(wanted, cards, refs, groups):
    """The model's groups -> (cards, groups to create, questions for the user). Only cards made just now are sorted in right
    away; a card that was already there moves only after the user said yes."""
    cards = [dict(c) for c in cards]
    by_id = {c["id"]: c for c in cards}
    named = {g["title"].casefold(): g for g in groups}
    fresh, taken = set(refs.values()), set()
    created, questions = [], []
    for w in wanted or []:
        title = _str(w.get("title"), 40)
        ids = [refs.get(r, r) for r in w.get("cards") or []]
        loose = [i for i in dict.fromkeys(ids) if i in by_id and i not in taken and not by_id[i].get("group")]
        group = named.get(title.casefold())
        if not title or not loose or (not group and len(loose) < 2) or (not group and len(groups) + len(created) >= MAX_CARDS):
            continue
        taken.update(loose)
        new = [i for i in loose if i in fresh]
        old = [i for i in loose if i not in fresh]
        is_new = not group
        group = group or {"id": f"g{uuid.uuid4().hex[:8]}", "title": title}
        if new and (not is_new or len(new) > 1):
            for i in new:
                by_id[i]["group"] = group["id"]
            if is_new:
                created.append(group)
        else:
            old = loose   # one new card alone makes no group: ask about all of them together
        if old:
            questions.append({"group": group, "cards": old})
    return cards, created, questions


def ask(text, cards, card_id=None, earlier=None, groups=None):
    """What the user wants -> {status, message, cannot, cards, changed, groups, suggest}. Nothing is stored here."""
    text = _str(text, 1000)
    if not text:
        raise AskError("Schreib kurz, was du sehen möchtest.")
    current = []
    for c in cards[:MAX_CARDS]:
        try:
            current.append(check(c))
        except (AskError, KeyError, TypeError, ValueError):
            continue
    groups = [{"id": _str(g.get("id"), 20), "title": _str(g.get("title"), 40)} for g in (groups or [])[:MAX_CARDS]]
    if not _busy.acquire(blocking=False):
        raise AskError("Eine Anfrage läuft schon.")
    try:
        prompt = f"Heute ist der {date.today():%d.%m.%Y}.\nKarten auf dem Dashboard:\n{json.dumps(current, ensure_ascii=False) if current else 'keine'}\n"
        if groups:
            prompt += f"Gruppen (das Feld group einer Karte nennt ihre Kennung):\n{json.dumps(groups, ensure_ascii=False)}\n"
        if earlier:
            prompt += "Vorherige Wünsche, älteste zuerst:\n" + "\n".join(f"- {_str(t, 200)}" for t in earlier[-4:]) + "\n"
        if card_id and any(c["id"] == card_id for c in current):
            prompt += f"Der Nutzer meint die Karte {card_id}.\n"
        prompt += f"\nWunsch des Nutzers:\n{text}"
        read = _reader()
        answer = _run_model(prompt)
        refs = {}
        new, problems, changed, removed, values = _apply(answer, current, read, refs)
        if problems and not changed and not removed and not answer.get("cannot"):   # one chance to correct itself
            answer = _run_model(f"{prompt}\n\nDein erster Vorschlag ging nicht:\n" + "\n".join(problems) + "\nKorrigiere ihn. Geht es mit dem Katalog nicht, dann nur cannot.")
            refs = {}
            new, problems, changed, removed, values = _apply(answer, current, read, refs)
        new, created, questions = _group(answer.get("groups"), new, refs, groups)
    finally:
        _busy.release()
    cannot = " ".join(x for x in [_clean(answer.get("cannot")), *problems] if x)
    done = bool(changed or removed or questions)
    message = _clean(answer.get("message"))
    if done and not message:
        message = "Erledigt."
    if not done and answer.get("cannot") and not cannot:
        cannot = "Das kann ich mit den vorhandenen Daten nicht zeigen."
    if not done and not cannot and not message:
        message = "Das habe ich nicht verstanden. Beschreib bitte genauer, was du sehen möchtest."
    status = "partly" if done and cannot else "done" if done else "impossible" if cannot else "question"
    return {"status": status, "message": message if done or status == "question" else "", "cannot": cannot, "cards": new, "changed": changed, "data": values,
            "groups": created, "suggest": questions}
