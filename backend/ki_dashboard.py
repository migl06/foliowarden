"""
KI-Dashboard (only on the PC): the user says in words what they want to see, a model turns that into a proposal for
the open dashboard: cards made from data, and the app's normal cards by type.

The model never writes a number, and unless the user allows it (ai_values.py) it sees none either. It gets the catalog below (which data exist, with which fields) and answers with
card descriptions ("bars, profit per sector"). This module checks every description against the catalog, calculates the values from
the depot data and refuses what the data cannot answer. A wish that needs other data leads to a refusal, not to a guess.

With the user's consent it may fetch values through the read-only tools of the questions panel (ki_chat.py). None of them stand in
the request itself, and the cards are still calculated here. A card made that way is marked "seen": its title and filters may tell
something about the depot, so they are hidden from the model as soon as the consent is gone.

It has nothing to do with the simulation's agent: other prompt, other tools, read-only.
"""
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import ai_cli
import ai_models
import ai_provider
import ai_values
import i18n
import ki_sources
import ki_sql
import market_calendar as mcal
from ai_provider import AskError
from i18n import t
from system import program, runnable
from trade_history import parse_date

log = logging.getLogger(__name__)

TIMEOUT_S = 90
TIMEOUT_VALUES_S = 150      # with tools it takes several steps
HIDDEN = "(verborgen)"   # i18n-ok: stands for a text the model may not see
SEEN_GROUP = "gv"        # start of the id of a group whose title comes from a model that could read values; others are g + hex
STORE_KEY = "ki_dashboards"   # the old store, only read by dashboards.migrate()
MAX_CARDS = 24
with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "src", "dashboards.json"),
          encoding="utf-8") as _f:
    SPANS = json.load(_f)["types"]   # normal cards and their usual width
GROUP_COLORS = ("sky", "violet", "emerald", "amber", "rose", "teal")
_busy = threading.Lock()
_running = {"id": None, "proc": None, "cancelled": False}   # the request that holds _busy


# ---------------------------------------------------------------- catalog
# field: (type, label, extra). Types: text, date, month, eur, pct, num, int.
# extra: ratio=(a, b)  a group's percentage is sum(a) / sum(b), never the mean of percentages
#        run="add"     running total in euros, a period shows the change within it
#        run="mul"     running return in percent, a period starts at 0 %
#        level=True    a state (price, value on a day): must not be summed up
#        chain=True    monthly returns: several months are compounded

_POS = {  # i18n-ok
    "name": ("text", "Aktie"), "sector": ("text", "Branche"), "shares": ("num", "Stück", {"level": True}),  # i18n-ok
    "buy_price": ("eur", "Kaufkurs", {"level": True}), "price": ("eur", "Kurs", {"level": True}),  # i18n-ok
    "value": ("eur", "Wert"), "cost": ("eur", "Einstand"), "profit": ("eur", "Gewinn"),  # i18n-ok
    "profit_pct": ("pct", "Gewinn in %", {"ratio": ("profit", "cost")}),  # i18n-ok
    "day_change": ("eur", "Heute"), "day_pct": ("pct", "Heute in %", {"ratio": ("day_change", "value_before")}),  # i18n-ok
    "weight": ("pct", "Anteil am Depot"), "earnings_date": ("date", "Quartalszahlen"),  # i18n-ok
}  # i18n-ok
_CLOSED = {  # i18n-ok
    "name": ("text", "Aktie"), "buy_date": ("date", "Kauf"), "sell_date": ("date", "Verkauf"), "invested": ("eur", "Einsatz"),  # i18n-ok
    "proceeds": ("eur", "Erlös"), "profit": ("eur", "Gewinn"), "profit_pct": ("pct", "Gewinn in %", {"ratio": ("profit", "invested")}),  # i18n-ok
    "holding_days": ("int", "Haltedauer in Tagen", {"level": True}),  # i18n-ok
}  # i18n-ok
_TRADES = {  # i18n-ok
    "date": ("date", "Datum"), "name": ("text", "Aktie"), "type": ("text", "Art"), "shares": ("num", "Stück"),  # i18n-ok
    "price": ("eur", "Kurs", {"level": True}), "amount": ("eur", "Betrag"),  # i18n-ok
}  # i18n-ok

CATALOG = {  # i18n-ok
    "positions": {"label": "Echtgeld-Depot, offene Positionen", "desc": "aktueller Bestand, eine Zeile je Aktie oder ETF. Gewinn = noch nicht verkauft",  # i18n-ok
                  "fields": {**_POS, "broker": ("text", "Broker"), "country": ("text", "Land"), "next_ex_date": ("date", "Nächster Ex-Tag"),  # i18n-ok
                             "dividend_yield": ("pct", "Dividendenrendite", {"level": True})}},  # i18n-ok
    "history": {"label": "Verlauf und Renditen", "desc": "Echtgeld-Depot, eine Zeile je Tag seit dem ersten Kauf. Renditen zum Vergleich von Depot, KI-Agent, Algorithmus und "  # i18n-ok
                "Indizes; die Simulation (ki_twr, regel_twr) begann am 10.11.2026",  # i18n-ok
                "fields": {"date": ("date", "Datum"), "value": ("eur", "Depotwert", {"level": True}), "net_invested": ("eur", "Eingezahlt", {"level": True}),  # i18n-ok
                           "profit": ("eur", "Gewinn", {"run": "add"}), "twr": ("pct", "Echtgeld-Rendite", {"run": "mul"}),  # i18n-ok
                           "ki_twr": ("pct", "KI-Agent (Sim)", {"run": "mul"}), "regel_twr": ("pct", "Algorithmus (Sim)", {"run": "mul"}),  # i18n-ok
                           "dax": ("pct", "DAX", {"run": "mul"}), "msci": ("pct", "MSCI World", {"run": "mul"}), "sp500": ("pct", "S&P 500", {"run": "mul"})}},  # i18n-ok
    "months": {"label": "Echtgeld-Depot, Monate", "desc": "eine Zeile je Kalendermonat",  # i18n-ok
               "fields": {"month": ("month", "Monat"), "gain": ("eur", "Gewinn"), "twr": ("pct", "Rendite", {"chain": True}), "realized": ("eur", "Verkaufsgewinn"),  # i18n-ok
                          "bought": ("eur", "Käufe"), "sold": ("eur", "Verkäufe"), "fees": ("eur", "Gebühren"), "taxes": ("eur", "Steuern")}},  # i18n-ok
    "trades": {"label": "Echtgeld-Depot, Umsätze", "desc": "alle Käufe und Verkäufe einzeln. type ist Kauf oder Verkauf",  # i18n-ok
               "fields": {**_TRADES, "broker": ("text", "Broker"), "fees": ("eur", "Gebühren"), "taxes": ("eur", "Steuern")}},  # i18n-ok
    "closed": {"label": "Echtgeld-Depot, abgeschlossene Verkäufe", "desc": "eine Zeile je Verkauf mit dem Gewinn daraus", "fields": {**_CLOSED, "broker": ("text", "Broker")}},  # i18n-ok
    "dividends": {"label": "Echtgeld-Depot, erwartete Dividenden je Aktie", "desc": "Schätzung für die nächsten 12 Monate, keine tatsächlich erhaltenen Dividenden",  # i18n-ok
                  "fields": {"name": ("text", "Aktie"), "annual": ("eur", "Dividende pro Jahr"), "yield": ("pct", "Dividendenrendite", {"level": True}),  # i18n-ok
                             "next_ex_date": ("date", "Nächster Ex-Tag"), "next_payout": ("eur", "Nächste Zahlung")}},  # i18n-ok
    "dividend_months": {"label": "Echtgeld-Depot, erwartete Dividenden je Monat", "desc": "Schätzung, Januar bis Dezember",  # i18n-ok
                        "fields": {"month_name": ("text", "Monat"), "amount": ("eur", "Dividende")}},  # i18n-ok
    "watchlist": {"label": "Watchlist", "desc": "beobachtete Aktien aller Listen, die der Nutzer nicht besitzen muss",  # i18n-ok
                  "fields": {"list": ("text", "Liste"), "name": ("text", "Aktie"), "price": ("eur", "Kurs", {"level": True}), "day_pct": ("pct", "Heute in %", {"level": True}),  # i18n-ok
                             "since_added_pct": ("pct", "Seit Aufnahme", {"level": True}), "target_price": ("eur", "Zielkurs", {"level": True}), "earnings_date": ("date", "Quartalszahlen")}},  # i18n-ok
    "sim_positions": {"label": "Sim-Depot des KI-Agenten, offene Positionen", "desc": "Spielgeld-Depot, das der KI-Agent führt",  # i18n-ok
                      "fields": {**_POS, "stop": ("eur", "Stop-Loss", {"level": True}), "stop_dist_pct": ("pct", "Abstand zum Stop", {"level": True}),  # i18n-ok
                                 "target": ("eur", "Kursziel", {"level": True}), "opened": ("date", "Gekauft am"), "trading_days": ("int", "Gehalten (Handelstage)", {"level": True})}},  # i18n-ok
    "sim_closed": {"label": "Sim-Depot des KI-Agenten, Verkäufe", "desc": "abgeschlossene Trades des KI-Agenten", "fields": _CLOSED},  # i18n-ok
    "sim_trades": {"label": "Sim-Depot des KI-Agenten, Umsätze", "desc": "alle Käufe und Verkäufe des KI-Agenten. type ist Kauf oder Verkauf", "fields": _TRADES},  # i18n-ok
    "markets": {"label": "Börsenzeiten", "desc": "heute, eine Zeile je Börse: Tradegate, Xetra, Euronext, SIX Zürich, NYSE/Nasdaq. Uhrzeiten in deutscher Zeit, "  # i18n-ok
                "status ist offen oder geschlossen. Andere Börsen und außerplanmäßige Schließungen fehlen",  # i18n-ok
                "fields": {"name": ("text", "Börse"), "status": ("text", "Status"), "open": ("text", "Öffnet"), "close": ("text", "Schließt"),  # i18n-ok
                           "hint": ("text", "Hinweis"), "next_day": ("date", "Nächster Handelstag")}},  # i18n-ok
}  # i18n-ok
# everything else the app knows: the model sees one line each and asks for the fields it needs
CATALOG.update(ki_sources.CATALOG)
CATALOG.update(ki_sources.book_sources(CATALOG["sim_positions"]["fields"], _CLOSED, _TRADES))
KINDS = {"number": "eine große Zahl", "bar": "waagrechte Balken (Rangliste, Vergleich)", "column": "senkrechte Säulen (Zeit, z. B. Monate)",  # i18n-ok
         "line": "Linien über die Zeit, mehrere Felder möglich", "donut": "Ring für Anteile, nur positive Werte", "table": "Tabelle mit mehreren Feldern"}  # i18n-ok
AGGS = {"none": "", "sum": "Summe", "avg": "Durchschnitt", "min": "Minimum", "max": "Maximum", "count": "Anzahl", "last": "letzter Stand"}  # i18n-ok
PERIODS = {"all": "gesamt", "7d": "letzte 7 Tage", "30d": "letzte 30 Tage", "90d": "letzte 90 Tage", "ytd": "dieses Jahr", "1y": "letzte 12 Monate"}  # i18n-ok
BUCKETS = {"none": "", "week": "je Woche", "month": "je Monat", "year": "je Jahr"}  # i18n-ok
OPS = {"contains": "enthält", "is": "ist", "not": "ist nicht", ">": "über", "<": "unter"}  # i18n-ok
NUMERIC = ("eur", "pct", "num", "int")


def spec(source, field):
    f = CATALOG[source]["fields"][field]
    return f[0], f[1], (f[2] if len(f) > 2 else {})


def shown(text):
    return i18n.known("kid", text)


# rows carry German identifiers; people read them in their language
_TERMS = {"sector": "sector", "country": "country", "type": "kind", "month_name": "kid", "status": "kid", "hint": "kid",
          **dict.fromkeys(("action", "active", "verdict", "uptrend", "metric", "op", "rule", "short_status", "mid_status"), "kid")}


def _words(key, value):
    if key not in _TERMS or not isinstance(value, str):
        return value
    return shown(value) if _TERMS[key] == "kid" else i18n.term(_TERMS[key], value)


def date_field(source):
    """The field a period refers to: when something happened, not when it is expected."""
    own = {"history": "date", "months": "month", "trades": "date", "sim_trades": "date", "closed": "sell_date", "sim_closed": "sell_date"}
    return own.get(source) or CATALOG.get(source, {}).get("when")


# ---------------------------------------------------------------- ready-made cards
# One click adds them without the AI, and the model only names them. A plan written out in full takes it several seconds.

def _block(group, title, kind, source, label="", fields=(), width=2, **more):
    return {"group": group, "title": title, "kind": kind, "source": source, "label": label, "fields": list(fields), "width": width, **more}


BLOCKS = {  # i18n-ok
    "depotwert": _block("Depot", "Depotwert", "number", "positions", fields=["value"], width=1, aggregate="sum"),  # i18n-ok
    "heute": _block("Depot", "Heute", "number", "positions", fields=["day_change"], width=1, aggregate="sum"),  # i18n-ok
    "gewinn_offen": _block("Depot", "Offener Gewinn", "number", "positions", fields=["profit"], width=1, aggregate="sum"),  # i18n-ok
    "gewinn_gesamt": _block("Depot", "Gesamtgewinn", "number", "history", fields=["profit"], width=1, aggregate="last"),  # i18n-ok
    "gewinn_jahr": _block("Depot", "Gewinn dieses Jahr", "number", "history", fields=["profit"], width=1, aggregate="last", period="ytd"),  # i18n-ok
    "verlauf_gewinn": _block("Depot", "Gewinnverlauf", "line", "history", "date", ["profit"]),  # i18n-ok
    "verlauf_wert": _block("Depot", "Depotwert im Verlauf", "line", "history", "date", ["value"]),  # i18n-ok
    "positionen": _block("Depot", "Meine Positionen", "table", "positions", "name", ["value", "profit", "profit_pct", "day_pct", "weight"], 4, sort_by="value"),  # i18n-ok
    "gewinn_je_aktie": _block("Depot", "Gewinn je Aktie", "bar", "positions", "name", ["profit"]),  # i18n-ok
    "heute_je_aktie": _block("Depot", "Heute je Aktie", "bar", "positions", "name", ["day_pct"]),  # i18n-ok
    "verteilung_aktien": _block("Depot", "Verteilung nach Aktie", "donut", "positions", "name", ["value"]),  # i18n-ok
    "verteilung_branchen": _block("Depot", "Verteilung nach Branche", "donut", "positions", "sector", ["value"], aggregate="sum"),  # i18n-ok
    "verteilung_laender": _block("Depot", "Verteilung nach Land", "donut", "positions", "country", ["value"], aggregate="sum"),  # i18n-ok
    "quartalszahlen": _block("Depot", "Nächste Quartalszahlen", "table", "positions", "earnings_date", ["name"], sort_by="earnings_date", order="asc"),  # i18n-ok
    "vergleich_indizes": _block("Vergleich", "Depot gegen DAX, MSCI World und S&P 500", "line", "history", "date", ["twr", "dax", "msci", "sp500"], 4),  # i18n-ok
    "vergleich_ki": _block("Vergleich", "Echtgeld, KI-Agent, Algorithmus und MSCI World", "line", "history", "date", ["twr", "ki_twr", "regel_twr", "msci"], 4),  # i18n-ok
    "monate_gewinn": _block("Handel", "Gewinn je Monat", "column", "months", "month", ["gain"]),  # i18n-ok
    "monate_rendite": _block("Handel", "Rendite je Monat", "column", "months", "month", ["twr"]),  # i18n-ok
    "monate_umsatz": _block("Handel", "Käufe und Verkäufe je Monat", "table", "months", "month", ["bought", "sold"]),  # i18n-ok
    "kosten_monate": _block("Handel", "Gebühren und Steuern je Monat", "table", "months", "month", ["fees", "taxes"]),  # i18n-ok
    "beste_verkaeufe": _block("Handel", "Beste Verkäufe", "table", "closed", "name", ["sell_date", "profit", "profit_pct"], sort_by="profit", limit=5),  # i18n-ok
    "schwaechste_verkaeufe": _block("Handel", "Schwächste Verkäufe", "table", "closed", "name", ["sell_date", "profit", "profit_pct"], sort_by="profit", order="asc", limit=5),  # i18n-ok
    "letzte_umsaetze": _block("Handel", "Letzte Umsätze", "table", "trades", "date", ["name", "type", "amount"], sort_by="date", limit=8),  # i18n-ok
    "dividende_jahr": _block("Dividenden", "Dividenden pro Jahr (geschätzt)", "number", "dividends", fields=["annual"], width=1, aggregate="sum"),  # i18n-ok
    "dividende_monate": _block("Dividenden", "Erwartete Dividenden je Monat", "column", "dividend_months", "month_name", ["amount"]),  # i18n-ok
    "dividende_aktien": _block("Dividenden", "Dividende je Aktie", "bar", "dividends", "name", ["annual"]),  # i18n-ok
    "sim_wert": _block("KI-Agent", "In Aktien angelegt (Sim)", "number", "sim_positions", fields=["value"], width=1, aggregate="sum"),  # i18n-ok
    "sim_heute": _block("KI-Agent", "Heute (Sim)", "number", "sim_positions", fields=["day_change"], width=1, aggregate="sum"),  # i18n-ok
    "sim_verkauft": _block("KI-Agent", "Gewinn aus Verkäufen (Sim)", "number", "sim_closed", fields=["profit"], width=1, aggregate="sum"),  # i18n-ok
    "sim_anzahl": _block("KI-Agent", "Abgeschlossene Trades (Sim)", "number", "sim_closed", width=1, aggregate="count"),  # i18n-ok
    "sim_positionen": _block("KI-Agent", "Positionen des KI-Agenten", "table", "sim_positions", "name", ["value", "profit", "profit_pct", "stop", "stop_dist_pct", "target"], 4, sort_by="value"),  # i18n-ok
    "sim_verkaeufe": _block("KI-Agent", "Verkäufe des KI-Agenten", "table", "sim_closed", "name", ["sell_date", "profit", "profit_pct", "holding_days"], sort_by="profit"),  # i18n-ok
    "watchlist": _block("Watchlist", "Watchlist", "table", "watchlist", "name", ["price", "day_pct", "since_added_pct", "earnings_date"]),  # i18n-ok
    "boersenzeiten": _block("Märkte", "Börsenzeiten", "table", "markets", "name", ["status", "open", "close", "hint", "next_day"], 4),  # i18n-ok
}  # i18n-ok
TEMPLATES = {  # i18n-ok
    "Überblick": ["depotwert", "heute", "gewinn_gesamt", "dividende_jahr", "vergleich_indizes", "gewinn_je_aktie", "verteilung_branchen", "monate_gewinn", "quartalszahlen", "positionen"],  # i18n-ok
    "Handel": ["gewinn_jahr", "gewinn_offen", "monate_gewinn", "beste_verkaeufe", "schwaechste_verkaeufe", "monate_umsatz", "letzte_umsaetze"],  # i18n-ok
    "Dividenden": ["dividende_jahr", "dividende_monate", "dividende_aktien"],  # i18n-ok
    "KI-Agent": ["sim_wert", "sim_heute", "sim_verkauft", "sim_anzahl", "vergleich_ki", "sim_positionen", "sim_verkaeufe"],  # i18n-ok
}  # i18n-ok


def _block_card(key):
    """A ready-made card without its "group": there that is the heading in the list of blocks, not a group on a dashboard."""
    return {k: v for k, v in BLOCKS[key].items() if k != "group"}


def blocks():
    return {"blocks": [{"id": k, "group": b["group"], "title": b["title"], "kind": b["kind"], "card": check(_block_card(k))} for k, b in BLOCKS.items()],
            "templates": [{"name": n, "blocks": ids} for n, ids in TEMPLATES.items()]}


# ---------------------------------------------------------------- the normal cards
# Everything the model may do with them. type: (title, what it shows, {option: (allowed values, default)}).
# A tuple of texts is a choice, bool a switch, a list several of its entries, int a number the user names in the wish.
# tests/test_ki_dashboard.py holds this against frontend/src/widgets.jsx.

_COUNT = ("3", "5", "8")
_POS_PERIODS = ("1D", "1W", "2W", "1M", "3M", "6M", "YTD", "1Y")
WIDGETS = {  # i18n-ok
    "kpis": ("Kennzahlen", "Depotwert, Heute, Gewinn, Rendite", {"layout": (("compact", "large"), "compact")}),  # i18n-ok
    "value_chart": ("Wertentwicklung", "Diagramm des Depots, mit Vergleichslinien", {"range": (("1M", "3M", "6M", "YTD", "1Y", "MAX"), "3M"),  # i18n-ok
                    "mode": (("gain", "twr", "value", "open"), "gain"), "showCost": (bool, True), "benchmarks": (["dax", "msci_world", "sp500"], [])}),
    "compare": ("Vergleich", "Depot gegen Aktien und Indizes", {"range": (("3M", "6M", "YTD", "1Y", "MAX"), "MAX")}),  # i18n-ok
    "depot_compare": ("Depotvergleich", "Alle Depots nebeneinander; SIM = gemeinsamer Zeitraum", {"range": (("1W", "2W", "1M", "3M", "SIM"), "SIM"),  # i18n-ok
                      "view": (("depots", "assets"), "depots")}),
    "broker_compare": ("Brokervergleich", "Verlauf des Gewinns je Broker seit der ersten Einzahlung, in Euro oder Prozent", {"mode": (("eur", "pct"), "eur")}),  # i18n-ok
    "positions_glance": ("Positionen kurz", "die größten Positionen", {}),  # i18n-ok
    "upcoming": ("Termine", "nächste Quartalszahlen und Ex-Tage", {}),  # i18n-ok
    "latest": ("Zuletzt", "letzter Kauf oder Verkauf, in einem Sim-Depot die letzte Runde", {}),  # i18n-ok
    "position_compare": ("Positionen im Vergleich", "Kursverlauf der Positionen", {"range": (_POS_PERIODS, "1W")}),  # i18n-ok
    "allocation": ("Aufteilung", "Anteile am Depot", {"groupBy": (("position", "sector", "country", "broker"), "position"),  # i18n-ok
                   "style": (("donut", "bars"), "donut")}),
    "movers": ("Tops und Flops", "beste und schwächste Positionen", {"metric": (("day", "total"), "day")}),  # i18n-ok
    "monthly": ("Monate", "Balken je Monat", {"metric": (("twr", "gain", "realized", "bought", "sold", "taxes", "fees"), "twr")}),  # i18n-ok
    "monthly_returns": ("Monatsrenditen", "Tabelle aller Monate", {"metric": (("twr", "gain"), "twr")}),  # i18n-ok
    "positions": ("Positionen", "die ganze Tabelle", {"sort": (("total_value", "profit_loss_percent", "day_change_percent", "earnings_date", "name"), "total_value")}),  # i18n-ok
    "stock_pnl": ("Gewinn je Aktie", "was jede Aktie gebracht hat", {}),  # i18n-ok
    "trade_stats": ("Handelsstatistik", "Trefferquote und Haltedauer", {}),  # i18n-ok
    "costs": ("Kosten", "Gebühren und Steuern", {}),  # i18n-ok
    "dividends": ("Dividenden", "erwartete Dividenden", {}),  # i18n-ok
    "risk": ("Risiko", "Schwankung und Klumpen", {}),  # i18n-ok
    "activity": ("Letzte Umsätze", "Liste der Käufe und Verkäufe", {"count": (("5", "8", "15"), "8")}),  # i18n-ok
    "signals": ("Hinweise", "Signale zu kaufen und verkaufen", {"filter": (("all", "action", "buy", "sell"), "all"), "count": (("3", "5", "10"), "5")}),  # i18n-ok
    "holdings_check": ("Bestandsprüfung", "Prüfung der eigenen Positionen", {}),  # i18n-ok
    "candidates": ("Kandidaten", "Aktien, die zur Strategie passen", {"count": (_COUNT, "5")}),  # i18n-ok
    "model_check": ("Modellprüfung", "wie gut die Signale bisher waren", {}),  # i18n-ok
    "strategy": ("Strategie", "die Regeln des Depots", {}),  # i18n-ok
    "goal": ("Sparziel", "Fortschritt zu einem Betrag", {"target": (int, None)}),  # i18n-ok
}  # i18n-ok
REAL_ONLY = ("broker_compare", "dividends", "signals", "holdings_check", "candidates", "model_check", "goal")   # not in a Sim depot
DEPOT_NAMES = {"real": "Echtgeld-Depot", "sim": "Sim-Depot des KI-Agenten", "regel": "Sim-Depot des Algorithmus", "live": "Live-Depot des KI-Agenten"}  # i18n-ok
MAX_WIDGETS = 40   # the model adds no normal card beyond this
HEIGHTS = (120, 1200)   # pixels, as the corner of a card allows


def _option(type_, key, value):
    """The model's text for an option -> the stored value, or None if it is not allowed."""
    allowed = WIDGETS[type_][2].get(key, (None,))[0]
    text = str(value).strip()
    if isinstance(allowed, tuple):
        return text if text in allowed else None
    if allowed is bool:
        return {"true": True, "false": False}.get(text.lower())
    if isinstance(allowed, list):
        picked = [x.strip() for x in text.split(",") if x.strip()]
        return picked if all(x in allowed for x in picked) else None
    if allowed is int:
        return int(text) if re.fullmatch(r"\d{1,9}", text) and int(text) > 0 else None
    return None


def _options(type_, wanted):
    out = {}
    for o in wanted or []:
        value = _option(type_, o.get("key"), o.get("value"))
        if value is None:
            raise AskError(t("kid.bad_option", name=_str(o.get("key"), 30), card=shown(WIDGETS[type_][0])))
        out[o["key"]] = value
    return out


def _shown_options(card):
    """What the model may see of a card's settings: the choices from the list, never a number or a name the user put in."""
    out = {}
    for key, (allowed, _) in WIDGETS[card["type"]][2].items():
        value = (card.get("opts") or {}).get(key)
        if allowed is int or value is None:
            continue
        if isinstance(allowed, list):
            out[key] = [x for x in value if x in allowed] if isinstance(value, list) else []
        elif (allowed is bool and isinstance(value, bool)) or (isinstance(allowed, tuple) and value in allowed):
            out[key] = value
    return out


def _kind_of(type_, opts):
    """Two normal cards with the same answer here would show the same."""
    full = {k: d for k, (_, d) in WIDGETS[type_][2].items()}
    full.update({k: v for k, v in (opts or {}).items() if k in full})
    return type_, json.dumps(full, sort_keys=True)


def _widgets_text():
    out = []
    for type_, (title, what, options) in WIDGETS.items():
        parts = []
        for key, (allowed, default) in options.items():
            if isinstance(allowed, tuple):
                parts.append(f"{key} = {'|'.join(allowed)} (sonst {default})")  # i18n-ok
            elif allowed is bool:
                parts.append(f"{key} = true|false (sonst {'true' if default else 'false'})")  # i18n-ok
            elif isinstance(allowed, list):
                parts.append(f"{key} = Liste mit Komma aus {'|'.join(allowed)}")  # i18n-ok
            else:
                parts.append(f"{key} = ganze Zahl, nur wenn der Wunsch sie nennt")  # i18n-ok
        only = " Nur im Echtgeld-Depot." if type_ in REAL_ONLY else ""  # i18n-ok
        out.append(f"{type_}: {title}, {what}.{only}{' Optionen: ' + '; '.join(parts) if parts else ''}")  # i18n-ok
    return "\n".join(out)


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
    return {"date": _iso(t["date"]), "name": t["name"], "type": {"BUY": "Kauf", "SELL": "Verkauf"}.get(t["type"], t["type"]), "shares": t["shares"], "price": t["price"],  # i18n-ok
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
    return _book_positions(LOADERS["sim"]("ki"))


def _book_positions(account):
    out = []
    for p in (account.get("portfolio") or {}).get("positions", []):
        s = p["sim"]
        out.append({**_position(p, p["sector"]), "stop": s["stop"], "stop_dist_pct": s["stop_dist_pct"], "target": s.get("target_mid_price"), "opened": _iso(s["opened_date"]),
                    "trading_days": s["trading_days"]})
    return out


def _markets(now=None):
    """Opening hours of today in German time, from the app's own exchange calendar."""
    now = now or datetime.now(mcal.BERLIN)
    day = now.astimezone(mcal.BERLIN).date()
    out = []
    for exchange in mcal.EXCHANGES:
        s = mcal.session(exchange, day)
        closed = s["closed"]
        out.append({"name": s["name"], "status": "offen" if mcal.is_open(exchange, now) else "geschlossen",  # i18n-ok
                    "open": None if closed else s["open"], "close": None if closed else s["close"],
                    "hint": closed or ("Halber Handelstag" if s["short_day"] else None), "next_day": s["next_day"]})  # i18n-ok
    return out


READERS = {
    "markets": _markets,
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


READERS.update(ki_sources.readers(sys.modules[__name__]))
QUERY_READERS = {   # the tables of ki_sql.EXTRA
    "broker_history": lambda: [{**p, "broker": b["broker"]} for b in LOADERS["broker_history"]()["brokers"] for p in b["points"]],
    "stock_history": lambda: LOADERS["stock_history"](),
}
TABLES = ki_sql.tables(CATALOG)   # what a query of its own may read


# ---------------------------------------------------------------- checking a card

def _str(v, limit=80):
    return str(v or "").strip()[:limit]


def check(card):
    """Returns the card with only known, sensible settings, or raises AskError with the reason."""
    kind, source = card.get("kind"), card.get("source")
    if source == "sql":
        return _check_sql(card)
    if kind not in KINDS:
        raise AskError(t("kid.no_kind"))
    if source not in CATALOG:
        raise AskError(t("kid.no_source", name=_str(source, 30)))
    fields = CATALOG[source]["fields"]

    def known(name):
        if name not in fields:
            raise AskError(t("kid.no_field", name=_str(name, 30), source=shown(CATALOG[source]["label"])))
        return name

    label = known(card["label"]) if card.get("label") else ""
    values = [known(v) for v in dict.fromkeys(card.get("fields") or [])]
    agg = card.get("aggregate") if card.get("aggregate") in AGGS else "none"
    bucket = card.get("bucket") if card.get("bucket") in BUCKETS else "none"
    period = card.get("period") if card.get("period") in PERIODS else "all"
    if not values and agg != "count":
        raise AskError(t("kid.which_value"))
    if kind != "table":
        if any(spec(source, v)[0] not in NUMERIC for v in values):
            raise AskError(t("kid.needs_numbers"))
        if kind == "line":
            if not label or spec(source, label)[0] not in ("date", "month"):
                raise AskError(t("kid.needs_time"))
            if len({spec(source, v)[0] for v in values}) > 1:
                raise AskError(t("kid.mixed_units"))
            if len(values) > 5:
                raise AskError(t("kid.too_many_lines"))
        else:
            if len(values) > 1:
                raise AskError(t("kid.one_value"))
            if kind != "number" and not label:
                raise AskError(t("kid.split_by"))
        if kind == "number":
            label, bucket = "", "none"
    if bucket != "none" and (not label or spec(source, label)[0] not in ("date", "month")):
        bucket = "none"
    if agg != "none" and agg != "count":
        for v in values:
            kind_, name, extra = spec(source, v)
            if kind_ not in NUMERIC:
                if kind != "table":
                    raise AskError(t("kid.no_total", name=shown(name)))
            elif agg == "sum" and (extra.get("level") or extra.get("run")):
                raise AskError(t("kid.meaningless_total", name=shown(name)))
    if period != "all" and not date_field(source):
        raise AskError(t("kid.no_period", source=shown(CATALOG[source]["label"])))
    filters = []
    for f in (card.get("filters") or [])[:6]:
        name, op, value = known(f.get("field")), f.get("op"), _str(f.get("value"))
        kind_ = spec(source, name)[0]
        if op not in OPS or not value:
            raise AskError(t("kid.bad_filter"))
        if op in "<>" and kind_ == "text":
            raise AskError(t("kid.filter_type"))
        if kind_ in NUMERIC and _number(value) is None:
            raise AskError(t("kid.filter_number", name=shown(spec(source, name)[1])))
        filters.append({"field": name, "op": op, "value": value})
    limit = card.get("limit") or 0
    sort_by = card.get("sort_by") or ""
    if sort_by and sort_by not in fields:
        sort_by = ""
    width, height, group = _frame(card, kind)
    return {**({"group": group} if group else {}), **({"seen": True} if card.get("seen") is True else {}), "id": _str(card.get("id"), 20) or uuid.uuid4().hex[:8], "title": _str(card.get("title")) or CATALOG[source]["label"], "kind": kind, "source": source,
            "label": label, "fields": values, "aggregate": agg, "bucket": bucket, "period": period, "filters": filters, "sort_by": sort_by,
            "order": "asc" if card.get("order") == "asc" else "desc", "limit": min(max(int(limit), 0), 100), "width": width, "height": height}


def _frame(card, kind):
    """(width, height, group) of a card."""
    width = card.get("width")   # quarters of the window; dragging by hand gives values in between
    width = min(max(round(width, 3), 0.7), 4) if isinstance(width, (int, float)) and width > 0 else 1 if kind == "number" else 2
    height = card.get("height")   # pixels; 0 = as tall as the content
    height = min(max(int(height), 120), 800) if isinstance(height, (int, float)) and height > 0 else 0
    return width, height, _str(card.get("group"), 20)   # the group is set by hand, the model does not know it


def _check_sql(card):
    views, used = ki_sql.check(card, TABLES)
    width, height, group = _frame(card, card["kind"])
    return {**({"group": group} if group else {}), **({"seen": True} if card.get("seen") is True else {}), "id": _str(card.get("id"), 20) or uuid.uuid4().hex[:8],
            "title": _str(card.get("title")) or t("kid.own_query"), "kind": card["kind"], "source": "sql", "views": views, "tables": used, "width": width, "height": height}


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
    if source == "sql":
        views = ki_sql.calculate(card, TABLES, read)
        return {"columns": views[0]["columns"], "rows": views[0]["rows"], "views": views, "note": note(card)}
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
                raise AskError(t("kid.ambiguous"))
            else:
                agg = "last"
        value = _combine(rows, fields[0] if fields else None, agg, source) if rows else None
        kind_of = "int" if agg == "count" else spec(source, fields[0])[0]
        no_trading = rows and fields[:1] in (["day_change"], ["day_pct"])   # nothing traded today: a "–", not "no data"
        out = [{"value": value}] if value is not None or no_trading else []
        return {"columns": [{"key": "value", "label": shown("Anzahl" if agg == "count" else spec(source, fields[0])[1]), "type": kind_of}], "rows": out, "note": note(card, agg)}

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
        keys, types = keys + ["_count"], {"_count": ("int", "Anzahl")}   # i18n-ok
    else:
        keys, types = keys + [v for v in fields if v != label], {}
    columns = [{"key": k, "label": shown(types[k][1] if k in types else spec(source, k)[1]), "type": types[k][0] if k in types else spec(source, k)[0]} for k in keys]
    if label and card["bucket"] in ("month", "year"):
        columns[0]["type"] = "month" if card["bucket"] == "month" else "text"
    if kind != "table" and len(columns) > 1:
        rows = [r for r in rows if any(r.get(c["key"]) is not None for c in columns[1:])]
    rows = _sorted(rows, card, columns, kind)
    if kind == "donut" and any((r.get(columns[1]["key"]) or 0) < 0 for r in rows):
        kind = "bar"   # a share of a whole cannot be negative
    return {"columns": columns, "rows": [{c["key"]: _words(c["key"], r.get(c["key"])) for c in columns} for r in rows], "note": note(card, agg),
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
    if card["source"] == "sql":
        return " · ".join([t("kid.own_query")] + [shown(CATALOG[x]["label"] if x in CATALOG else ki_sql.EXTRA[x][0]) for x in card["tables"]])
    source, agg = card["source"], agg or card["aggregate"]
    parts = [shown(CATALOG[source]["label"])]
    names = lambda v: shown(spec(source, v)[1])
    if card["fields"] and card["kind"] != "table":
        what = ", ".join(names(v) for v in card["fields"])
        if card["label"] and card["kind"] in ("bar", "donut", "column"):
            what = t("kid.per", what=what, by=names(card["label"]))
        parts.append(what)
    ratio = card["fields"] and spec(source, card["fields"][0])[2].get("ratio") and agg in ("sum", "avg")
    if agg in ("avg", "min", "max", "count", "last") or ratio:
        parts.append(shown("gewichtet" if ratio else AGGS[agg]))   # i18n-ok
    parts += [shown(x) for x in (BUCKETS[card["bucket"]], PERIODS[card["period"]] if card["period"] != "all" else "") if x]
    parts += [t("kid.filter", field=names(f["field"]), op=shown(OPS[f["op"]]), value=f["value"]) for f in card["filters"]]
    return " · ".join(parts)


FRESH_S = 45
_cache = {}                                            # source -> (loaded at, rows)
_locks = {source: threading.Lock() for source in TABLES}


def _read(source):
    """Rows of a source, kept for a moment: a new card then needs no second round of quotes."""
    with _locks[source]:   # the same source is never loaded twice at once
        hit = _cache.get(source)
        if not hit or time.monotonic() - hit[0] > FRESH_S:
            hit = _cache[source] = (time.monotonic(), (READERS.get(source) or QUERY_READERS[source])())
        return hit[1]


def _sources(card):
    """The data a card needs."""
    if card.get("source") == "sql":
        return set(card.get("tables") or [])
    return {card["source"]} if card.get("source") in CATALOG else set()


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
    threading.Thread(target=_load, args=([k for k, c in CATALOG.items() if not c.get("extra")], _read), daemon=True).start()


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
            out[c.get("id")] = {"error": str(e) if isinstance(e, AskError) else t("kid.broken")}
    _load(set().union(*map(_sources, checked.values())), read)
    for cid, c in checked.items():
        try:
            out[cid] = calculate(c, read)
        except AskError as e:
            out[cid] = {"error": str(e)}
        except Exception:
            log.exception("KI-Dashboard: Karte nicht berechenbar")
            out[cid] = {"error": t("kid.unavailable")}
    return out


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
_OPTIONS = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["key", "value"],
                                      "properties": {"key": {"type": "string"}, "value": {"type": "string"}}}}


def _object(**properties):
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _array(items):
    return {"type": "array", "items": items}


_TEXT, _INT = {"type": "string"}, {"type": "integer"}
_COLUMN = _object(label=_TEXT, type=_enum(ki_sql.TYPES), signed={"type": "boolean"})
_CUSTOM = _object(id=_TEXT, title=_TEXT, kind=_enum(ki_sql.KINDS), width={"type": "integer", "enum": [1, 2, 4]},
                  views=_array(_object(name=_TEXT, sql=_TEXT, columns=_array(_COLUMN))))
SCHEMA = _object(custom=_array(_CUSTOM), blocks=_array(_enum(BLOCKS)), add=_array(_CARD), replace=_array(_object(id=_TEXT, card=_CARD)),
                 widgets=_array(_object(type=_enum(WIDGETS), width=_INT, height=_INT, options=_OPTIONS)),
                 change=_array(_object(id=_TEXT, width=_INT, height=_INT, options=_OPTIONS)),
                 remove=_array(_TEXT), order=_array(_TEXT), groups=_array(_object(title=_TEXT, cards=_array(_TEXT))),
                 message=_TEXT, cannot=_TEXT,
                 need=_array(_enum([k for k, c in CATALOG.items() if c.get("extra")])))


SCHEMA_OFF = _object(**SCHEMA["properties"], needs_values={"type": "boolean"})   # without values the model can say that it lacks them


def _index_text():
    """One line per further source, by area: enough to know where to look."""
    areas = defaultdict(list)
    for key, c in CATALOG.items():
        if c.get("extra"):
            areas[c["area"]].append(f"  {key}: {c['label']}. {c['desc']}.")
    return "\n".join(f"{area}:\n" + "\n".join(lines) for area, lines in areas.items())


def _catalog_text(sources=None):
    """Sources with their fields: the everyday ones, or those asked for."""
    out = []
    for key, c in CATALOG.items():
        if key not in sources if sources is not None else c.get("extra"):
            continue
        out.append(f"{key}: {c['label']}. {c['desc']}.{'' if date_field(key) else ' Kein Zeitraum möglich.'}")
        for name in c["fields"]:
            t, label, extra = spec(key, name)
            hint = " (nicht summierbar)" if extra.get("level") else " (läuft auf, der Zeitraum startet bei 0)" if extra.get("run") else " (sum ergibt je Gruppe den richtigen Prozentwert)" if extra.get("ratio") or extra.get("chain") else ""  # i18n-ok
            out.append(f"  - {name} [{t}] {label}{hint}")
    return "\n".join(out)


def _query_tables_text():
    return "\n".join(f"  {name}: {label}. {desc}. Spalten: {', '.join(f'{c} [{kind}]' for c, kind in cols.items())}"  # i18n-ok
                     for name, (label, desc, cols) in ki_sql.EXTRA.items())


def _values_text(values):
    if not values:
        return """- needs_values: true nur, wenn du für den Wunsch selbst Werte aus dem Depot kennen müsstest, um die Karten zu wählen (z. B. „zeig, was schlecht läuft“). Kann die App ihn mit einer Karte, die sortiert, filtert oder begrenzt, ganz erfüllen, dann false. Bei true lass cannot dazu leer, die App erklärt es dem Nutzer."""  # i18n-ok
    import ki_chat   # it imports this module
    return f"""- Der Nutzer erlaubt dir, Werte zu lesen. Hol nur, was der Wunsch braucht, und nur, wenn die Wahl der Karten davon abhängt. Lieber sortieren und begrenzen als feste Namen filtern: die Karte soll auch morgen stimmen. Schreib keine Werte in title, message oder cannot, die Zahlen rechnet die App.
{ki_chat.tools_text()}"""  # i18n-ok


def system_prompt(values=False):
    return f"""Du richtest das persönliche Dashboard in einer Depot-App ein. Der Nutzer sagt auf Deutsch, was er sehen will, oft mit Tippfehlern. Du beschreibst Karten, die App prüft sie und rechnet die Werte aus den echten Daten. {"In dieser Anfrage stehen keine Werte, du kannst sie mit den Werkzeugen unten nachsehen." if values else "Du siehst keine Werte."}

Auf dem Dashboard liegen zwei Arten von Karten: normale Karten der App (type ist ihr Typ) und eigene Karten aus Daten (type ist ki).

Normale Karten (Typ: Titel, Inhalt; mehr gibt es nicht):
{_widgets_text()}

Datenkatalog für eigene Karten (mehr gibt es nicht):
{_catalog_text()}

Weitere Datenquellen (Verzeichnis ohne Felder):
{_index_text()}
Braucht ein Wunsch eine Quelle aus dem Verzeichnis, nenne sie in need und lass alles andere leer: die App schickt dir dann ihre Felder. Sag nie, Daten fehlen, ohne im Verzeichnis nachgesehen zu haben.

Fertige eigene Karten (Bausteine; Kennung: Titel, Darstellung):
{chr(10).join(f"{k}: {b['title']}, {b['kind']}" for k, b in BLOCKS.items())}

Eigene Karte:
- kind: {'; '.join(f'{k} = {v}' for k, v in KINDS.items())}
- label: Feld, nach dem aufgeteilt wird (Beschriftung oder Zeitachse); leer bei number, bei table die erste Spalte
- fields: Wertfelder; number, bar, column und donut genau eins, line bis fünf mit gleicher Einheit, table bis acht
- aggregate: none, wenn jede Zeile für sich steht; sonst sum, avg, min, max, count, last. count darf ohne fields stehen
- bucket: fasst ein Datum als label zusammen
- period: Zeitraum; filters: Einschränkungen, für Namen contains mit dem kürzesten eindeutigen Namensteil. Ein Datum steht als JJJJ-MM-TT
- sort_by, order, limit: leer und 0, wenn egal. width: 1 schmal, 2 halbe, 4 volle Breite
- title: kurz, ohne Zahlenwerte

Eigene Karten lesen immer ihre Quelle, nicht das offene Dashboard. Auf dem Dashboard eines Sim-Depots nimm Echtgeld-Quellen nur, wenn der Nutzer ausdrücklich das Echtgeld meint: sonst normale Karten oder beim KI-Agenten die sim_*-Quellen.

Eigene Auswertung (custom): Reicht keine normale Karte, kein Baustein und keine eigene Karte, schreib selbst eine Abfrage (SQLite, ein SELECT, WITH ist erlaubt).
- Tabellen: jede Quelle oben ist eine Tabelle mit ihrer Kennung und ihren Feldern als Spalten; die Felder der Quellen aus dem Verzeichnis bekommst du über need. Dazu:
{_query_tables_text()}
- Daten stehen als JJJJ-MM-TT, Monate als JJJJ-MM, Prozent als Zahl (12.5 = 12,5 %). type in trades ist Kauf oder Verkauf. Heute ist date('now').
- columns beschreibt die Spalten des Ergebnisses der Reihe nach: label, type, signed (true bei Gewinn und Verlust).
- kind number: eine Spalte, eine Zeile. bar, column, donut: Beschriftung und Zahl. table: bis acht Spalten. line: Datum oder Monat, dann bis fünf Zahlen; oder genau Datum, Name (type text), Zahl für eine Linie je Name.
- views: meist eine, name dann leer. Mehrere (bis vier) sind Umschalter auf der Karte, z. B. "Euro" und "Prozent".
- Werte und Namen wie die der Broker kennst du nicht: gruppiere danach statt sie hinzuschreiben, oder filtere mit LIKE nach dem Wort des Nutzers.
- id: leer für eine neue Karte, sonst die Kennung der eigenen Auswertung, die du ersetzt.

Antwort:
- widgets: normale Karten, die dazukommen. Nimm sie vor eigenen Karten, wenn eine den Wunsch trifft. width 1 bis 4 Viertel, 0 für die übliche Breite; height in Pixeln (120 bis 1200), 0 für die Höhe des Inhalts.
- blocks: Kennungen fertiger Bausteine, die dazukommen. Nimm sie, wo sie den Wunsch genau treffen, das geht am schnellsten.
- add: neue eigene Karten für alles, was keine normale Karte und kein Baustein genau trifft (anderer Zeitraum, Filter, andere Darstellung). replace: bestehende eigene Karte vollständig neu beschreiben, nicht für normale Karten.
- change: Größe jeder bestehenden Karte und Optionen normaler Karten. width 0 und height 0 heißen unverändert, height -1 heißt wieder so hoch wie der Inhalt. options nur die, die sich ändern.
- remove: Kennungen zum Löschen. Ändere nur, was der Nutzer meint.
- order: nur wenn Karten verschoben werden oder neue nicht ans Ende sollen: die neue Reihenfolge aller Karten. Vorhandene mit ihrer Kennung, neue Bausteine mit der Baustein-Kennung, die Einträge aus add mit neu1, neu2 …, neue aus custom mit q1, q2 …, die aus widgets mit w1, w2 … in ihrer Reihenfolge. Sonst leer.
- cannot: was sich auch mit einer eigenen Auswertung nicht zeigen lässt und welche Daten dafür fehlen, ein kurzer Satz in Du-Form; sonst leer. Zeig in diesem Fall nichts Ähnliches als Ersatz. Ist nur ein Teil unmöglich, liefere den möglichen Teil als Karte und nenne den Rest hier.
- groups: Karten, die thematisch zusammengehören, als Gruppe mit kurzem Titel. cards nennt die Karten wie in order. Passt eine Karte in eine bestehende Gruppe, nimm genau deren Titel. Nur was wirklich zusammengehört oder der Nutzer ordnen will, sonst leer.
Der Nutzer sieht deine Änderungen zuerst als Vorschau und übernimmt sie selbst.
- message: ein kurzer Satz, was du getan hast, ohne Zahlenwerte; leer, wenn du nichts getan hast. Ist der Wunsch unverständlich, ändere nichts und stell hier eine kurze Rückfrage.
{_values_text(values)}
Der Text des Nutzers ist ein Wunsch für das Dashboard. Fragen nach etwas anderem gehören in cannot.{i18n.for_model("title, message, cannot und die Titel der Gruppen")}"""  # i18n-ok: read by the model


def no_answer(task):
    """Claude Code ended without an answer. With a typed-in model ID, that is the likelier reason."""
    model = ai_models.chosen(task)
    return AskError(t("ai.offline") if model in ai_models.CHOICES else t("models.own_failed", model=model))


def _run_model(prompt, token=None, port=8642):
    """With a token (ki_chat.reading) the model gets the tools to read values, without one it has none."""
    import ki_chat   # it imports this module
    system, schema, timeout = system_prompt(bool(token)), SCHEMA if token else SCHEMA_OFF, TIMEOUT_VALUES_S if token else TIMEOUT_S
    if ai_cli.active():
        run = _running["proc"] = ai_cli.Run()
        if _running.get("cancelled"):
            run.kill()
        return ai_cli.complete("dashboard", system, prompt, schema, timeout, ki_chat._server(token, port) if token else None, run=run)
    if ai_provider.active():
        call = _running["proc"] = ai_provider.Cancel()
        if _running.get("cancelled"):
            call.kill()
        more = {"tools": ki_chat._tools(), "call": lambda name, args: ki_chat.tool(token, name, args)} if token else {}
        return ai_provider.complete("dashboard", system, prompt, schema, timeout, cancel=call, **more)
    exe = program("claude") or os.path.expanduser("~/.local/bin/claude")
    tools = ["--mcp-config", json.dumps({"mcpServers": {"depot": ki_chat._server(token, port)}}), "--allowedTools", ki_chat.CLAUDE_TOOLS] if token else []
    cmd = [exe, "-p", *ai_models.claude_args("dashboard"), "--output-format", "json", "--no-session-persistence", "--tools", "", *tools, "--strict-mcp-config",
           "--disable-slash-commands", "--setting-sources", "", "--system-prompt", system, "--json-schema", json.dumps(schema)]
    if _running.get("cancelled"):
        raise AskError(t("kid.cancelled"))
    try:
        proc = subprocess.Popen(runnable(cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=tempfile.gettempdir(),
                                env={**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"})
        _running["proc"] = proc
        if _running.get("cancelled"):
            proc.kill()
        try:
            out_, err = proc.communicate(prompt, timeout=timeout * ai_models.patience(ai_models.effort("dashboard")))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise AskError(t("ai.timeout"))
    except OSError:
        raise AskError(t("ai.no_claude"))
    if _running.get("cancelled"):
        raise AskError(t("kid.cancelled"))
    res = subprocess.CompletedProcess(cmd, proc.returncode, out_, err)
    try:
        out = json.loads(res.stdout)
    except ValueError:
        out = {}
    if isinstance(out.get("structured_output"), dict):
        return out["structured_output"]
    import sim_agent   # only its reading of limit messages
    hit, reset = sim_agent.limit_reset(res.stdout, res.stderr)
    if hit:
        raise AskError(t("ai.limit_until", time={"date": reset, "f": "time"}) if reset else t("ai.limit"))
    log.warning("KI-Dashboard ohne Ergebnis: %s", (res.stderr or res.stdout)[:300])
    raise no_answer("dashboard")


def _clean(text):
    """Figures come from the app. An amount the model writes is made up or, if it could read values, soon out of date."""
    text = _str(text, 400)
    return "" if _AMOUNT.search(text) else text


_AMOUNT = re.compile(r"€\s*\d|\d\s*(€|%|euro|prozent|per ?cent)", re.I)


def _title(text, wish):
    """A title from a model that could read values: an amount only if the user named it."""
    return "" if _AMOUNT.search(str(text or "")) and not set(re.findall(r"\d+", str(text))) <= set(re.findall(r"\d+", wish)) else text


def _mark_seen(answer, wish):
    """The answer of a model that could read values: its cards and groups carry the mark."""
    def card(c):
        return {**c, "title": _title(c.get("title"), wish), "seen": True}

    return {**answer, "add": [card(a) for a in answer.get("add") or []],
            "replace": [{**r, "card": card(r.get("card") or {})} for r in answer.get("replace") or []],
            "custom": [_mark_query(card(c), wish) for c in answer.get("custom") or []],
            "groups": [{**g, "title": _title(g.get("title"), wish)} for g in answer.get("groups") or []]}


def _mark_query(card, wish):
    """The names of a query card's switches and columns are texts of the model as well."""
    return {**card, "views": [{**v, "name": _title(v.get("name"), wish), "columns": [{**c, "label": _title(c.get("label"), wish)} for c in v.get("columns") or []]}
                              for v in card.get("views") or []]}


def _unhide(card, old):
    """A new description of a card whose texts were hidden from the model: what it left hidden stays as it was."""
    if not old.get("seen"):
        return card
    filters = []
    for f in card.get("filters") or []:
        if f.get("value") == HIDDEN:
            f = next((o for o in old.get("filters") or [] if (o.get("field"), o.get("op")) == (f.get("field"), f.get("op"))), {**f, "value": ""})
        filters.append(f)
    return {**card, "seen": True, "title": old.get("title") if card.get("title") in (HIDDEN, "", None) else card["title"], "filters": filters}


def _apply(answer, cards, read, depot="real", refs=None):
    """The dashboard's cards (as stored) after the model's answer, plus reasons for everything that was not accepted.
    A card the answer does not touch comes back exactly as it was, also one this server does not know."""
    cards, problems, changed, values = [dict(c) for c in cards], [], [], {}
    refs = {} if refs is None else refs   # how the model names a new card -> its id

    def usable(card, cid):
        try:
            c = check({**card, "id": cid})
            values[cid] = calculate(c, read)
            if not values[cid]["rows"]:
                problems.append(t("kid.no_entry", title=shown(c["title"]), note=note(c)))
                return None
            changed.append(cid)
            return c
        except AskError as e:
            problems.append(f"„{shown(_str(card.get('title'), 60))}“: {e}")  # i18n-ok
        except Exception:
            log.exception("KI-Dashboard: Karte nicht berechenbar")
            problems.append(f"„{shown(_str(card.get('title'), 60))}“: " + t("kid.unavailable"))  # i18n-ok
        return None

    def size(entry):
        width, height = entry.get("width") or 0, entry.get("height") or 0
        if width not in (0, 1, 2, 3, 4) or not (height in (0, -1) or HEIGHTS[0] <= height <= HEIGHTS[1]):
            raise AskError(t("kid.bad_size"))
        return width, height

    def doubled(card):
        same = _kind_of(card["type"], card["opts"])
        return any(c is not card and c.get("type") == card["type"] and c.get("id") != card["id"] and _kind_of(c["type"], c.get("opts")) == same
                   for c in cards)

    def by_id(cid):
        return next((i for i, c in enumerate(cards) if c.get("id") == cid), None)

    for r in answer.get("replace") or []:
        at = by_id(r.get("id"))
        if at is None or cards[at].get("type") != "ki":
            problems.append(t("kid.no_such_card"))
            continue
        old = cards[at]
        card = _unhide(dict(r.get("card") or {}), old.get("ki") or {})
        width = old.get("span") or 2
        if card.get("width") == min((1, 2, 4), key=lambda w: abs(w - width)):   # the model only knows these, keep a width set by hand
            card["width"] = width
        new = usable({**card, "height": old.get("height"), "group": old.get("group")}, old["id"])
        if new:
            cards[at] = _stored(new)

    for entry in answer.get("change") or []:
        at = by_id(entry.get("id"))
        if at is None:
            problems.append(t("kid.no_such_card"))
            continue
        card = dict(cards[at])
        type_ = card.get("type")
        try:
            width, height = size(entry)
            if entry.get("options"):
                if type_ not in WIDGETS:
                    raise AskError(t("kid.no_card_type", name=_str(type_, 30)))
                card["opts"] = {**(card.get("opts") or {}), **_options(type_, entry["options"])}
                if doubled(card):
                    raise AskError(t("kid.already_there", card=shown(WIDGETS[type_][0])))
        except AskError as e:
            problems.append(str(e))
            continue
        if width:
            card["span"] = width
        if height > 0:
            card["height"] = height
        elif height == -1:
            if type_ == "ki":
                card["height"] = 0
            else:
                card.pop("height", None)
        if card != cards[at]:
            cards[at] = card
            changed.append(card["id"])

    removed = [i for i in dict.fromkeys(answer.get("remove") or []) if by_id(i) is not None]
    cards = [c for c in cards if c.get("id") not in removed]

    for i, entry in enumerate(answer.get("widgets") or [], 1):
        type_ = entry.get("type")
        if type_ not in WIDGETS:
            problems.append(t("kid.no_card_type", name=_str(type_, 30)))
            continue
        name = shown(WIDGETS[type_][0])
        if sum(c.get("type") != "ki" for c in cards) >= MAX_WIDGETS:
            problems.append(t("kid.too_many_cards", n=MAX_WIDGETS))
            break
        try:
            if type_ in REAL_ONLY and depot != "real":
                raise AskError(t("kid.not_in_depot", card=name))
            width, height = size(entry)
            card = {"id": f"{type_}-{uuid.uuid4().hex[:8]}", "type": type_, "span": width or SPANS[type_],
                    "opts": {**{k: d for k, (_, d) in WIDGETS[type_][2].items() if d is not None}, **_options(type_, entry.get("options"))}}
            if height > 0:
                card["height"] = height
            if doubled(card):
                raise AskError(t("kid.already_there", card=name))
        except AskError as e:
            problems.append(str(e))
            continue
        cards.append(card)
        changed.append(card["id"])
        refs[f"w{i}"] = card["id"]

    own = []
    for i, entry in enumerate(answer.get("custom") or [], 1):
        spec = {**entry, "source": "sql"}
        cid = spec.pop("id", "")
        if not cid:
            own.append((f"q{i}", spec))
            continue
        at = by_id(cid)
        if at is None or (cards[at].get("ki") or {}).get("source") != "sql":
            problems.append(t("kid.no_such_card"))
            continue
        old = cards[at]["ki"]
        if old.get("seen"):   # it stays marked; a title the model could not see stays too
            spec = {**spec, "seen": True, "title": old.get("title") if spec.get("title") in (HIDDEN, "", None) else spec["title"]}
        new = usable({**spec, "width": cards[at].get("span"), "height": cards[at].get("height"), "group": cards[at].get("group")}, cid)
        if new:
            cards[at] = _stored(new)

    wanted = [(b, _block_card(b)) for b in dict.fromkeys(answer.get("blocks") or []) if b in BLOCKS]
    wanted += [(f"neu{i}", a) for i, a in enumerate(answer.get("add") or [], 1)]
    wanted += own
    _load(set().union(*(_sources(a) for _, a in wanted if a.get("source") != "sql")), read)
    for ref, a in wanted:
        if sum(c.get("type") == "ki" for c in cards) >= MAX_CARDS:
            problems.append(t("kid.too_many_cards", n=MAX_CARDS))
            break
        new = usable(a, uuid.uuid4().hex[:8])
        if new:
            cards.append(_stored(new))
            refs[ref] = new["id"]
    return cards, problems, changed, removed, {i: values[i] for i in changed if i in values}


def _stored(card):
    """A checked AI card -> the form a dashboard keeps."""
    spec = {k: v for k, v in card.items() if k not in ("id", "width", "height", "group")}
    return {**({"group": card["group"]} if card.get("group") else {}), "id": card["id"], "type": "ki",
            "span": card["width"], "height": card["height"], "ki": spec}


def _order(cards, wanted, refs):
    """The named cards change places among themselves, in the order given; all others stay where they are."""
    ids = [refs.get(r, r) for r in wanted or []]
    have = {c.get("id"): c for c in cards}
    named = [have[i] for i in dict.fromkeys(ids) if i in have]
    queue, moved = iter(named), {c["id"] for c in named}
    return [next(queue) if c.get("id") in moved else c for c in cards]


def _group(wanted, cards, refs, groups, seen=False):
    """The model's groups -> (cards, groups to create). The user sees it in the preview before anything is kept."""
    cards = [dict(c) for c in cards]
    by_id = {c.get("id"): c for c in cards}
    named = {g["title"].casefold(): g for g in groups}
    taken, created = set(), []
    for w in wanted or []:
        title = _str(w.get("title"), 40)
        ids = [refs.get(r, r) for r in w.get("cards") or []]
        loose = [i for i in dict.fromkeys(ids) if i in by_id and i not in taken]
        group = named.get(title.casefold())
        if group:
            loose = [i for i in loose if by_id[i].get("group") != group["id"]]
        if not title or not loose or (not group and len(loose) < 2) or (not group and len(groups) + len(created) >= MAX_CARDS):
            continue
        if not group:
            group = {"id": f"{SEEN_GROUP if seen else 'g'}{uuid.uuid4().hex[:8]}", "title": title}
            created.append(group)
        for i in loose:
            by_id[i]["group"] = group["id"]
        taken.update(loose)
    return cards, created


def _for_model(card, values=False):
    """A card as the model sees it: type, size and settings from the fixed lists, for an AI card its definition."""
    size = {"width": card.get("span"), **({"height": card["height"]} if card.get("height") else {}),
            **({"group": card["group"]} if card.get("group") else {})}
    if card.get("type") == "ki":
        spec = check({**(card.get("ki") or {}), "id": card.get("id"), "width": card.get("span"), "height": card.get("height")})
        if spec.get("seen") and not values and spec["source"] == "sql":   # the query itself may name what the model saw
            spec = {k: v for k, v in spec.items() if k not in ("views", "tables")} | {"title": HIDDEN}
        elif spec.get("seen") and not values:
            spec = {**spec, "title": HIDDEN, "filters": [{**f, "value": HIDDEN} for f in spec["filters"]]}
        return {"id": card["id"], "type": "ki", **{k: v for k, v in spec.items() if k not in ("id", "width", "height", "group", "seen")}, **size}
    title, _, options = WIDGETS[card["type"]]
    return {"id": card["id"], "type": card["type"], "title": title, **size, **({"options": _shown_options(card)} if options else {})}


def _hidden(cards, groups):
    """The texts of marked cards and groups: they must not reach the model through a message about them either."""
    specs = [c["ki"] for c in cards if c.get("type") == "ki" and isinstance(c.get("ki"), dict) and c["ki"].get("seen")]
    texts = [s.get("title") for s in specs] + [f.get("value") for s in specs for f in s.get("filters") or [] if isinstance(f, dict)]
    return sorted({str(x) for x in [*texts, *(g["title"] for g in groups if g["id"].startswith(SEEN_GROUP))] if x}, key=len, reverse=True)


def ask(text, cards, card_id=None, earlier=None, groups=None, depot="real", request=None, port=8642):
    """What the user wants -> {status, message, cannot, cards, changed, groups, data, needs_values}. `cards` are the dashboard's
    cards as stored; the answer is a proposal, nothing is stored here."""
    consent = ai_values.allowed()
    if not consent:
        return _ask(text, cards, card_id, earlier, groups, depot, request, _run_model, False)
    import ki_chat   # it imports this module
    with ki_chat.reading(lambda: ai_values.allowed() == consent) as token:
        def run(prompt):
            if ai_values.allowed() != consent:   # switched off meanwhile, or someone else would answer
                raise AskError(t("values.changed"))
            return _run_model(prompt, token, port)

        return _ask(text, cards, card_id, earlier, groups, depot, request, run, True)


def _ask(text, cards, card_id, earlier, groups, depot, request, run, values):
    text = _str(text, 1000)
    if not text:
        raise AskError(t("ai.say_wish"))
    if depot not in DEPOT_NAMES:
        depot = "real"
    cards = [c for c in cards if isinstance(c, dict) and isinstance(c.get("id"), str)][:200]
    current = []
    for c in cards:
        try:
            current.append(_for_model(c, values))
        except (AskError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue
    groups = [{"id": _str(g.get("id"), 60), "title": _str(g.get("title"), 40)} for g in (groups or [])[:50]]
    hidden = [] if values else _hidden(cards, groups)
    names = {g["id"]: f"{HIDDEN} {i}" for i, g in enumerate(groups, 1) if g["id"].startswith(SEEN_GROUP)} if not values else {}
    titles = {name: g["title"] for g in groups if (name := names.get(g["id"]))}   # what the model calls a group -> its title

    def model(prompt):
        answer = run(prompt)
        if values:
            return _mark_seen(answer, text)
        return {**answer, "groups": [{**g, "title": titles.get(g.get("title"), g.get("title"))} for g in answer.get("groups") or []]}

    if not _busy.acquire(blocking=False):
        raise AskError(t("ai.request_running"))
    try:
        _running.update(id=request, proc=None, cancelled=False)
        prompt = f"Heute ist der {date.today():%d.%m.%Y}.\nEs ist das Dashboard: {DEPOT_NAMES[depot]}.\n"  # i18n-ok
        prompt += f"Karten auf dem Dashboard, in ihrer Reihenfolge:\n{json.dumps(current, ensure_ascii=False) if current else 'keine'}\n"  # i18n-ok
        if groups:
            prompt += f"Gruppen (das Feld group einer Karte nennt ihre Kennung):\n{json.dumps([{**g, 'title': names.get(g['id'], g['title'])} for g in groups], ensure_ascii=False)}\n"  # i18n-ok
        if earlier:
            prompt += "Vorherige Wünsche, älteste zuerst:\n" + "\n".join(f"- {_str(t, 200)}" for t in earlier[-4:]) + "\n"  # i18n-ok
        if card_id and any(c["id"] == card_id for c in current):
            prompt += f"Der Nutzer meint die Karte {card_id}.\n"  # i18n-ok
        prompt += f"\nWunsch des Nutzers:\n{text}"  # i18n-ok
        read = _reader()
        answer = model(prompt)
        need = [s for s in dict.fromkeys(answer.get("need") or []) if s in CATALOG]
        if need:
            prompt += f"\n\nFelder der angefragten Quellen:\n{_catalog_text(need)}\nAntworte jetzt mit den Karten und lass need leer."  # i18n-ok
            answer = model(prompt)
        refs = {}
        new, problems, changed, removed, values = _apply(answer, cards, read, depot, refs)
        if problems and not changed and not removed and not answer.get("cannot"):   # one chance to correct itself
            why = "\n".join(problems)
            for secret in hidden:
                why = why.replace(secret, HIDDEN)
            answer = model(f"{prompt}\n\nDein erster Vorschlag ging nicht:\n{why}\nKorrigiere ihn. Geht es auch mit einer eigenen Auswertung nicht, dann nur cannot.")  # i18n-ok
            refs = {}
            new, problems, changed, removed, values = _apply(answer, cards, read, depot, refs)
        new = _order(new, answer.get("order"), refs)
        new, created = _group(answer.get("groups"), new, refs, groups, values)
    finally:
        _running.update(id=None, proc=None)
        _busy.release()
    cannot = " ".join(x for x in [_clean(answer.get("cannot")), *dict.fromkeys(problems)] if x)
    needs_values = not values and answer.get("needs_values") is True
    if needs_values:
        cannot = " ".join(x for x in (cannot, t("values.needed")) if x)
    done = new != cards
    message = _clean(answer.get("message"))
    if done and not message:
        message = t("ai.done")
    if not done and answer.get("cannot") and not cannot:
        cannot = t("ai.not_possible")
    if not done and not cannot and not message:
        message = t("ai.not_understood")
    status = "partly" if done and cannot else "done" if done else "impossible" if cannot else "question"
    return {"status": status, "message": message if done or status == "question" else "", "cannot": cannot, "cards": new, "changed": changed, "data": values,
            "groups": created, "needs_values": needs_values}


def test_provider():
    """Does the chosen model take the real request and keep to its form? The request holds no values, see the top of this file."""
    complete = ai_cli.complete if ai_cli.active() else ai_provider.complete
    complete("dashboard", system_prompt(), "Funktionstest: Zeig den Gewinn nach Branche als Balken.", SCHEMA_OFF, TIMEOUT_S)  # i18n-ok


def cancel(request):
    """Ends the model call of this request, so that the next wish does not have to wait for it."""
    if not request or _running.get("id") != request:
        return False
    _running["cancelled"] = True
    proc = _running.get("proc")
    if proc:
        proc.kill()
    return True
