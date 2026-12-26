"""
The question panel (only on the PC): the user asks in words, a model answers in words, from all depots.

Unlike the AI dashboard, the model reads values here: it calls read-only tools (kichat_mcp.py, which only forwards to this module)
and gets rows with an id each. The app computes sums and extremes, shows the rows an answer rests on itself (the model only names
their ids) and knows where in the app each row is shown. Nothing here can trade or change anything, and it has nothing to do with
the simulation's agent: other prompt, other tools.
"""
import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date

import ai_cli
import ai_models
import ai_provider
import i18n
import ki_dashboard as ki
import kichat_mcp
from i18n import t

log = logging.getLogger(__name__)

TIMEOUT_S = 150
MAX_ROWS = 100
MAX_EVIDENCE = 8
BACKEND = os.path.dirname(os.path.abspath(__file__))
_busy = threading.Lock()
_sessions = {}   # token -> Session, only while a question is being answered

DEPOTS = {"echtgeld": "Echtgeld-Depot", "ki": "Sim-Depot des KI-Agenten (Spielgeld)",
          "regel": "Regel-Depot, der Algorithmus ohne KI (Spielgeld)", "live": "Echtgeld-Lauf des KI-Agenten"}
# the account picker of the app -> depot here
ACCOUNTS = {"real": "echtgeld", "sim": "ki", "regel": "regel", "live": "live"}
ACCOUNT_OF = {v: k for k, v in ACCOUNTS.items()}

# column: (label, type). "level" = a state, adding it up makes no sense
TABLES = {
    "positionen": {"desc": "offene Positionen, Stand jetzt", "date": None, "level": ("kurs", "kaufkurs", "stueck", "stop", "kursziel", "anteil_pct", "gewinn_pct", "heute_pct", "abstand_stop_pct")},
    "tage": {"desc": "eine Zeile je Tag: Depotwert, Gewinn seit Start und Veränderung an diesem Tag (ohne Ein- und Auszahlungen)", "date": "datum", "level": ("depotwert", "gewinn_gesamt", "tag_pct")},
    "monate": {"desc": "eine Zeile je Kalendermonat", "date": "monat", "level": ("rendite_pct",)},
    "umsaetze": {"desc": "jeder Kauf und Verkauf, in den Sim-Depots mit Begründung", "date": "datum", "level": ("kurs",)},
    "verkaeufe": {"desc": "abgeschlossene Verkäufe mit Gewinn, in den Sim-Depots mit Kauf- und Verkaufsgrund", "date": "verkauf", "level": ("gewinn_pct", "haltedauer_tage")},
    "dividenden": {"desc": "nur echtgeld: geschätzte Dividenden je Aktie für 12 Monate", "date": None, "level": ("rendite_pct",)},
    "watchlist": {"desc": "beobachtete Aktien (gilt für alle Depots)", "date": None, "level": ("kurs", "heute_pct", "seit_aufnahme_pct", "zielkurs")},
    "runden": {"desc": "nur ki, regel, live: was in jeder Runde passiert ist, mit Journal und Abschlussbericht", "date": "datum", "level": ()},
    "protokoll": {"desc": "nur ki, regel, live: unveränderliches Protokoll aller Einträge (Start, Kauf, Verkauf, Stop, Journal, Regeländerung)", "date": "datum", "level": ("kurs", "stop")},
    "prognosen": {"desc": "nur ki, live: Kursprognosen beim Kauf und was daraus wurde", "date": "datum", "level": ("kurs",)},
}

# places the app can show that are not a row of a table: id -> (description, tab, sub view, element key, depots)
ALL, SIMS, KI = tuple(DEPOTS), ("ki", "regel", "live"), ("ki", "live")
PLACES = {
    "kennzahlen": ("Kennzahlen oben im Dashboard (Depotwert, Gewinn, Heute)", "dashboard", "", "widget:kpis", ALL),
    "verlauf": ("Diagramm Depotverlauf", "dashboard", "", "widget:value_chart", ALL),
    "vergleich": ("Vergleich der Depots und MSCI World", "dashboard", "", "widget:depot_compare", ALL),
    "verteilung": ("Verteilung nach Aktie, Branche, Land", "dashboard", "", "widget:allocation", ALL),
    "struktur": ("Reiter Struktur (Branchen, Länder, Konzentration)", "structure", "", "view:structure", ALL),
    "positionen": ("Reiter Positionen", "positions", "", "view:positions", ALL),
    "monatsrenditen": ("Tabelle der Monatsrenditen", "trades", "monthly", "view:trades", ALL),
    "umsaetze": ("Liste aller Umsätze", "trades", "tx", "view:trades", ALL),
    "steuern": ("Steuern und Freibetrag", "trades", "tax", "view:trades", ("echtgeld",)),
    "prognose_check": ("Prognose-Check mit Trefferquote", "trades", "forecast", "view:trades", KI),
    "regeln": ("Reiter KI-Agent: Regeln des Depots, von der App erzwungen", "agent", "data", "rules", KI),
    "anweisungen": ("Reiter KI-Agent: Anweisungen an den KI-Agenten im Wortlaut", "agent", "data", "instructions", KI),
    "statistik": ("Statistik des Laufs (Trefferquote, Profit-Faktor, Haltedauer)", "agent", "data", "stats", SIMS),
    "rundenverlauf": ("Verlauf aller Runden", "agent", "data", "rounds", SIMS),
    "algorithmus": ("So entscheidet der Algorithmus", "agent", "", "bot_rules", ("regel",)),
    "watchlist": ("Reiter Watchlist", "watchlist", "", "view:watchlist", ALL),
}


# ---------------------------------------------------------------- rows

def iso(value):
    """'05.11.2026', '2026-11-05T12:00' -> '2026-11-05'."""
    return ki._iso(value) or ""


def _r(v, digits=2):
    return round(v, digits) if isinstance(v, float) else v


def _day_rows(points):
    """Per day: what that day alone brought. Profit is a running total, the return is chained."""
    out, profit, twr = [], 0.0, 0.0
    for p in points:
        day = str(p.get("date") or "")
        if len(day) != 10 or p.get("profit") is None:
            continue
        now = p.get("twr")
        out.append({"datum": day, "depotwert": p.get("value"), "gewinn_gesamt": p["profit"], "tag_gewinn": p["profit"] - profit,
                    "tag_pct": None if now is None else ((1 + now / 100) / (1 + twr / 100) - 1) * 100})
        profit, twr = p["profit"], twr if now is None else now
    return out


def _target(tab, sub, key):
    return {"tab": tab, "sub": sub, "key": key}


def _position_row(p, depot):
    sim = p.get("sim") or {}
    row = {"name": p.get("name"), "branche": p.get("sector"), "stueck": p.get("shares"), "kaufkurs": p.get("buy_price"), "kurs": p.get("current_price"),
           "wert": p.get("total_value"), "einstand": p.get("total_cost"), "gewinn": p.get("profit_loss_amount"), "gewinn_pct": p.get("profit_loss_percent"),
           "heute": p.get("day_change_total"), "heute_pct": p.get("day_change_percent"), "anteil_pct": p.get("weight"),
           "quartalszahlen": p.get("earnings_date"), "broker": p.get("broker") if depot == "echtgeld" else None}
    if sim:
        row.update(stop=sim.get("stop"), abstand_stop_pct=sim.get("stop_dist_pct"), kursziel=sim.get("target_mid_price"), gekauft_am=sim.get("opened_date"),
                   handelstage=sim.get("trading_days"), kaufgrund=sim.get("reason"), verkaufbar=sim.get("sellable"), verkaufssperre=sim.get("sell_block"))
    return row, _target("positions", "", f"pos:{p.get('name')}")


def _trade_row(t, depot):
    day = iso(t.get("date"))
    row = {"datum": day, "name": t.get("name"), "art": {"BUY": "Kauf", "SELL": "Verkauf"}.get(t.get("type"), t.get("type")), "stueck": t.get("shares"),
           "kurs": t.get("price"), "betrag": abs(t.get("total_amount") or 0), "gebuehren": t.get("fees"), "steuern": t.get("taxes"),
           "broker": t.get("broker") if depot == "echtgeld" else None, "grund": t.get("reason")}
    return row, _target("trades", "tx", f"tx:{day}:{t.get('name')}")


def _closed_row(c, depot):
    sold = iso(c.get("sell_date"))
    row = {"verkauf": sold, "kauf": iso(c.get("buy_date")), "name": c.get("name"), "einsatz": c.get("cost_basis"), "erloes": c.get("proceeds"),
           "gewinn": c.get("realized_profit"), "gewinn_pct": c.get("realized_profit_percent"), "haltedauer_tage": c.get("holding_days"),
           "verkauft_durch": {"stop": "Stop-Loss", "profit_stop": "Gewinnsicherung"}.get(c.get("trigger"), "Entscheidung") if depot != "echtgeld" else None,
           "kaufgrund": c.get("buy_reason"), "verkaufsgrund": c.get("sell_reason")}
    return row, _target("trades", "trades" if depot == "echtgeld" else "simtrades", f"closed:{sold}:{c.get('name')}")


def _month_row(m, depot):
    row = {"monat": m["month"], "gewinn": m.get("gain"), "rendite_pct": m.get("twr"), "verkaufsgewinn": m.get("realized"), "kaeufe": m.get("bought"),
           "verkaeufe": m.get("sold"), "gebuehren": m.get("fees"), "steuern": m.get("taxes")}
    return row, _target("trades", "monthly", f"month:{m['month']}")


def _round_row(it, depot):
    when = str(it.get("started") or it.get("ts") or "")
    actions = [f"{a['kind']} {a.get('name')}" + (f" (Gewinn {a['profit']} €)" if a.get("profit") is not None else "") + (f": {a['reason']}" if a.get("reason") else "")
               for a in it.get("actions") or []]
    row = {"datum": when[:10], "uhrzeit": when[11:16], "art": {"round": "Runde", "auto": "automatisch durch die App", "start": "Start", "end": "Ende", "rules": "Regeländerung"}.get(it.get("type"), it.get("type")),
           "anlass": it.get("trigger"), "aktionen": actions or None, "journal": it.get("journal"), "bericht": it.get("report"), "fehler": it.get("error"),
           "grund": it.get("reason")}
    return row, _target("agent", "data", f"round:{when[:16]}")


def _ledger_row(e, depot):
    row = {"datum": str(e.get("date") or "")[:10], "art": e.get("kind"), "name": e.get("name"), "stueck": e.get("shares"), "kurs": e.get("price"),
           "stop": e.get("stop"), "ausloeser": e.get("trigger"), "text": e.get("reason")}
    return row, _target("agent", "data", f"ledger:{e.get('id')}")


def _forecast_row(i, depot):
    day = str(i.get("date") or "")[:10]
    row = {"datum": day, "name": i.get("name"), "kurs": i.get("price"), "kurzfristig": i.get("short"), "mittelfristig": i.get("mid"), "ergebnis": i.get("outcome")}
    return row, _target("trades", "forecast", f"forecast:{day}:{i.get('name')}")


class Session:
    """One question: the data are loaded once, every row handed out gets an id the answer can point at."""

    def __init__(self):
        self.rows = {}      # id -> {depot, table, row, target}
        self._data = {}
        self._lock = threading.RLock()   # loading a table may load the depot first

    def _cached(self, key, load):
        with self._lock:
            if key not in self._data:
                self._data[key] = load()
            return self._data[key]

    def _sim(self, depot, run=None):
        acc = self._cached(("sim", depot, run), lambda: ki.LOADERS["sim"]("ki" if depot == "ki" else depot, run))
        if not acc.get("portfolio"):
            raise ki.AskError(f"„{DEPOTS[depot]}“ hat keinen Lauf.")
        return acc

    def _source(self, depot, table, run):
        """[(row, target)] of one table."""
        if table == "watchlist":
            return [({"liste": w["list"], "name": w["name"], "kurs": w["price"], "heute_pct": w["day_pct"], "seit_aufnahme_pct": w["since_added_pct"],
                      "zielkurs": w["target_price"], "quartalszahlen": w["earnings_date"]}, _target("watchlist", "", "view:watchlist")) for w in ki._read("watchlist")]
        if depot == "echtgeld":
            if table == "positionen":
                return [_position_row(p, depot) for p in ki.LOADERS["portfolio"]()["positions"]]
            if table == "tage":
                return [(r, _target("dashboard", "", f"day:{r['datum']}")) for r in _day_rows(ki.LOADERS["history"]()["points"])]
            if table == "monate":
                return [_month_row(m, depot) for m in ki._read("months")]
            if table == "umsaetze":
                return [_trade_row(t, depot) for t in ki.LOADERS["trades"]()]
            if table == "verkaeufe":
                return [_closed_row(c, depot) for c in ki.LOADERS["closed"]()["closed_trades"]]
            if table == "dividenden":
                return [({"name": d["name"], "pro_jahr": d["annual"], "rendite_pct": d["yield"], "naechster_ex_tag": d["next_ex_date"], "naechste_zahlung": d["next_payout"]},
                         _target("dashboard", "", "widget:dividends")) for d in ki._read("dividends")]
            raise ki.AskError(f"„{table}“ gibt es im Echtgeld-Depot nicht.")
        acc = self._sim(depot, run)
        if table == "positionen":
            return [_position_row(p, depot) for p in acc["portfolio"]["positions"]]
        if table == "tage":
            return [(r, _target("dashboard", "", f"day:{r['datum']}")) for r in _day_rows(acc["history"]["points"])]
        if table == "monate":
            return [_month_row(m, depot) for m in acc["stats"]["months"]]
        if table == "umsaetze":
            return [_trade_row(t, depot) for t in acc["transactions"]]
        if table == "verkaeufe":
            return [_closed_row(c, depot) for c in acc["closed_trades"]["closed_trades"]]
        if table == "runden":
            return [_round_row(it, depot) for it in acc["sim"].get("rounds") or []]
        if table == "protokoll":
            return [_ledger_row(e, depot) for e in acc["sim"].get("ledger") or []]
        if table == "prognosen":
            return [_forecast_row(i, depot) for i in (acc["sim"].get("predictions") or {}).get("items", [])]
        raise ki.AskError(f"„{table}“ gibt es in „{DEPOTS[depot]}“ nicht.")

    # ---- the tools

    def query(self, depot, tabelle, von="", bis="", suche="", sortiere="", absteigend=True, limit=20, gruppiere="", lauf=0):
        if depot not in DEPOTS or tabelle not in TABLES:
            raise ki.AskError(f"Depot: {', '.join(DEPOTS)}. Tabelle: {', '.join(TABLES)}.")
        items = self._cached((depot, tabelle, lauf), lambda: self._source(depot, tabelle, lauf or None))
        when = TABLES[tabelle]["date"]
        if when:
            items = sorted(items, key=lambda x: (x[0].get(when) or "", x[0].get("uhrzeit") or ""), reverse=True)
            if von:
                items = [x for x in items if (x[0].get(when) or "") >= von[:len(x[0].get(when) or von)]]
            if bis:
                items = [x for x in items if (x[0].get(when) or "")[:len(bis)] <= bis]
        if suche:
            needle = suche.casefold()
            items = [x for x in items if needle in " ".join(str(v) for v in x[0].values() if v is not None).casefold()]
        columns = list(dict.fromkeys(k for r, _ in items for k, v in r.items() if v is not None))
        if sortiere:
            if items and sortiere not in columns:
                raise ki.AskError(f"Spalten in {tabelle}: {', '.join(columns)}")
            have = [x for x in items if x[0].get(sortiere) is not None]
            have.sort(key=lambda x: x[0][sortiere], reverse=bool(absteigend))
            items = have + [x for x in items if x[0].get(sortiere) is None]
        out = {"depot": DEPOTS[depot], "tabelle": tabelle, "treffer": len(items), "summen": self._totals(tabelle, [r for r, _ in items])}
        if gruppiere:
            out["gruppen"] = self._groups(tabelle, [r for r, _ in items], gruppiere)
            return out
        shown = []
        for row, target in items[:min(max(int(limit), 1), MAX_ROWS)]:
            row = {k: _r(v) for k, v in row.items() if v is not None and v != ""}
            with self._lock:   # the model may call tools side by side
                rid = f"z{len(self.rows) + 1}"
                self.rows[rid] = {"depot": depot, "table": tabelle, "row": row, "target": {**target, "account": ACCOUNT_OF[depot], "run": lauf or None}}
            shown.append({"id": rid, **row})
        out["zeilen"] = shown
        return out

    @staticmethod
    def _totals(table, rows):
        out = {}
        for col in dict.fromkeys(k for r in rows for k in r):
            vals = [r[col] for r in rows if isinstance(r.get(col), (int, float)) and not isinstance(r.get(col), bool)]
            if not vals:
                continue
            out[col] = {"min": _r(min(vals)), "max": _r(max(vals)), "schnitt": _r(sum(vals) / len(vals)), "positiv": sum(v > 0 for v in vals), "negativ": sum(v < 0 for v in vals)}
            if col not in TABLES[table]["level"]:
                out[col]["summe"] = _r(float(sum(vals)))
        return out

    def _groups(self, table, rows, by):
        when = TABLES[table]["date"]
        groups = {}
        for r in rows:
            key = (r.get(when) or "")[:7 if by == "monat" else 4] if by in ("monat", "jahr") and when else r.get(by)
            groups.setdefault(str(key), []).append(r)
        return [{by: k, "anzahl": len(g), "summen": {c: v["summe"] for c, v in self._totals(table, g).items() if "summe" in v}} for k, g in list(groups.items())[:MAX_ROWS]]

    def overview(self, depot, lauf=0):
        if depot not in DEPOTS:
            raise ki.AskError(f"Depot: {', '.join(DEPOTS)}.")
        if depot == "echtgeld":
            return {"depot": DEPOTS[depot], "zusammenfassung": ki.LOADERS["portfolio"]()["summary"]}
        acc = self._sim(depot, lauf or None)
        sim = acc["sim"]
        out = {"depot": DEPOTS[depot], "zusammenfassung": acc["portfolio"]["summary"], "statistik": sim.get("summary"), "lauf": sim.get("run", {}).get("run_id"),
               "regeln": sim.get("run", {}).get("rules_text"), "laeufe": sim.get("runs"), "naechste_runde": sim.get("next_round"), "letzte_runde": sim.get("agent"),
               "vergleich_seit_start": acc.get("compare"), "branchen": sim.get("sectors")}
        if sim.get("predictions"):
            out["prognose_trefferquote"] = {k: sim["predictions"].get(k) for k in ("short", "mid", "windows")}
        if sim.get("bot_rules"):
            out["entscheidungsregeln_algorithmus"] = sim["bot_rules"]
        return out

    def instructions(self):
        return self._sim("ki")["sim"].get("instructions") or {}


def tool(token, name, args):
    """Called by the MCP proxy while a question runs."""
    session = _sessions.get(token)
    if not session:
        raise ki.AskError("Keine laufende Frage.")
    calls = {"daten": session.query, "ueberblick": session.overview, "anweisungen": session.instructions}
    if name not in calls:
        raise ki.AskError("Unbekanntes Werkzeug.")
    try:
        return calls[name](**args)
    except ki.AskError as e:
        return {"fehler": str(e)}
    except Exception as e:
        log.exception("Fragen-Leiste: %s %s", name, args)
        return {"fehler": f"Die Daten sind gerade nicht verfügbar ({type(e).__name__})."}


# ---------------------------------------------------------------- asking the model

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["antwort", "belege", "zeig", "hin"],
          "properties": {"antwort": {"type": "string"}, "belege": {"type": "array", "items": {"type": "string"}},
                         "zeig": {"type": "string"}, "hin": {"type": "boolean"}}}


def system_prompt():
    return f"""Du beantwortest Fragen in einer Depot-App. Der Nutzer schreibt Deutsch, oft knapp und mit Tippfehlern. Du liest die Daten nur, du kannst nichts ändern und nicht handeln.

Depots: {'; '.join(f'{k} = {v}' for k, v in DEPOTS.items())}. Ohne Angabe ist das Depot gemeint, in dem der Nutzer gerade ist.

Werkzeuge: daten (Tabellen mit Zeilen und vom Programm berechneten Summen), ueberblick (Kennzahlen, Regeln, Läufe), anweisungen (Anweisungen an den KI-Agenten im Wortlaut).
Tabellen: {'; '.join(f'{k} = {v["desc"]}' for k, v in TABLES.items())}.
Rechne nicht selbst zusammen: nimm summen, sortiere und gruppiere. "schlechtester Tag" heißt nach tag_gewinn (Euro) aufsteigend; weicht der schlechteste Tag in Prozent (tag_pct) ab, nenne beide. Veränderungen an Wochenenden oder am ersten Tag nenne nur, wenn sie wirklich die Antwort sind.

Antwort:
- antwort: kurz, meist ein bis drei Sätze, in Du-Form, ohne Markdown. Zahlen deutsch (1.234,56 €, 3,4 %, 05.11.2026). Nur, was die Werkzeuge geliefert haben. Steht etwas nicht in den Daten, sag genau das und rate nicht. Bei Warum-Fragen nimm die gespeicherten Begründungen und sag, wenn es keine gibt. Keine Anlageempfehlung als Tatsache.
- belege: ids (z1, z2 …) der höchstens {MAX_EVIDENCE} Zeilen, auf denen die Antwort beruht; die App zeigt sie darunter. Sonst leer.
- zeig: wo in der App die Antwort steht: die id der wichtigsten Zeile, oder eine Stelle aus dieser Liste, sonst leer (z. B. bei selbst verglichenen oder gruppierten Zahlen ohne passende Stelle). Stellen:
{chr(10).join(f'  {k} = {v[0]}' + ('' if v[4] == ALL else f' (nur {", ".join(v[4])})') for k, v in PLACES.items())}
  Eine Stelle gilt für das Depot der Frage; soll es ein anderes sein, hänge es mit @ an, z. B. regeln@ki.
- hin: true nur, wenn der Nutzer fragt, wo etwas steht, oder es gezeigt haben will. Dann sag in antwort in normalen Worten, wo es steht (Reiter und Abschnitt), ohne die Kennungen der Liste.{i18n.for_model("antwort")}"""


def _resolve(zeig, depot, rows):
    """What the model wants to show -> target for the app, or None if there is no such place."""
    if zeig in rows:
        return rows[zeig]["target"]
    name, _, other = str(zeig or "").partition("@")
    depot = other or depot
    if name not in PLACES or depot not in PLACES[name][4]:
        return None
    _, tab, sub, key, _ = PLACES[name]
    return {"account": ACCOUNT_OF[depot], "tab": tab, "sub": sub, "key": key, "run": None}


def _tools():
    """The tools of kichat_mcp.py as an OpenAI-style provider wants them described."""
    return [{"name": f.name, "description": f.description, "parameters": f.input_schema} for f in asyncio.run(kichat_mcp.mcp.list_tools())]


def _server(token, port):
    return {"command": sys.executable, "args": [os.path.join(BACKEND, "kichat_mcp.py")],
            "env": {"KICHAT_URL": f"http://127.0.0.1:{port}/api/ki/chat/tool", "KICHAT_TOKEN": token}}


def _run_model(prompt, token, port):
    if ai_cli.active():
        return ai_cli.complete("chat", system_prompt(), prompt, SCHEMA, TIMEOUT_S, _server(token, port))
    if ai_provider.active():
        return ai_provider.complete("chat", system_prompt(), prompt, SCHEMA, TIMEOUT_S, _tools(), lambda name, args: tool(token, name, args))
    exe = shutil.which("claude") or os.path.expanduser("~/.local/bin/claude")
    server = _server(token, port)
    cmd = [exe, "-p", *ai_models.claude_args("chat"), "--output-format", "json", "--no-session-persistence", "--tools", "",
           "--mcp-config", json.dumps({"mcpServers": {"depot": server}}), "--strict-mcp-config",
           "--allowedTools", "mcp__depot__daten,mcp__depot__ueberblick,mcp__depot__anweisungen",
           "--disable-slash-commands", "--setting-sources", "", "--system-prompt", system_prompt(), "--json-schema", json.dumps(SCHEMA)]
    try:
        res = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=tempfile.gettempdir(),
                             timeout=TIMEOUT_S * ai_models.patience(ai_models.effort("chat")),
                             env={**os.environ, "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"})
    except subprocess.TimeoutExpired:
        raise ki.AskError(t("ai.answer_timeout"))
    except OSError:
        raise ki.AskError(t("ai.no_claude"))
    try:
        out = json.loads(res.stdout)
    except ValueError:
        out = {}
    if isinstance(out.get("structured_output"), dict):
        return out["structured_output"]
    import sim_agent   # only its reading of limit messages
    hit, reset = sim_agent.limit_reset(res.stdout, res.stderr)
    if hit:
        raise ki.AskError(t("ai.limit_until", time=f"{reset:%H:%M}") if reset else t("ai.limit"))
    log.warning("Fragen-Leiste ohne Ergebnis: %s", (res.stderr or res.stdout)[:300])
    raise ki.no_answer("chat")


def test_provider():
    """Can the chosen model use tools and keep to the form? With an invented value, no depot data."""
    number, used = secrets.randbelow(9000) + 1000, []

    def call(name, args):
        used.append(name)
        return {"wert": number}

    tools = [{"name": "testwert", "description": "Liefert den Testwert.", "parameters": {"type": "object", "properties": {}}}]  # i18n-ok
    answer = ai_provider.complete("chat", "Das ist ein Funktionstest.", "Rufe das Werkzeug testwert auf. Schreib seinen Wert als Ziffern ohne Trennzeichen in antwort. "  # i18n-ok
                                  "belege und zeig bleiben leer, hin ist false.", SCHEMA, 60, tools, call)  # i18n-ok
    if not used or str(number) not in answer["antwort"]:
        raise ki.AskError(t("provider.no_tools"))


class _Probe:
    """Stands in for the depots during a test: every tool gives the same invented number."""

    def __init__(self, number):
        self.number, self.used = number, False

    def query(self, **_):
        self.used = True
        return {"wert": self.number}

    overview = instructions = query


def test_program(port):
    """As test_provider, for a program: does it reach the tools through the MCP server?"""
    probe, token = _Probe(secrets.randbelow(9000) + 1000), secrets.token_urlsafe(24)
    _sessions[token] = probe
    try:
        answer = ai_cli.complete("chat", "Das ist ein Funktionstest.", "Rufe das Werkzeug ueberblick mit depot \"echtgeld\" auf. Schreib seinen Wert als Ziffern ohne "  # i18n-ok
                                 "Trennzeichen in antwort. belege und zeig bleiben leer, hin ist false.", SCHEMA, 60, _server(token, port))  # i18n-ok
    finally:
        _sessions.pop(token, None)
    if not probe.used or str(probe.number) not in answer["antwort"]:
        raise ki.AskError(t("cli.no_tools"))


def ask(text, account="real", tab="", earlier=None, port=8642):
    """A question -> {answer, evidence: [{depot, table, row, target}], target, go}."""
    text = re.sub(r"\s+\n", "\n", str(text or "")).strip()[:1000]
    if not text:
        raise ki.AskError(t("ai.ask_something"))
    depot = ACCOUNTS.get(account, "echtgeld")
    if not _busy.acquire(blocking=False):
        raise ki.AskError(t("ai.question_running"))
    token = secrets.token_urlsafe(24)
    try:
        session = _sessions[token] = Session()
        prompt = f"Heute ist der {date.today():%d.%m.%Y}. Der Nutzer ist im Depot „{depot}“, Reiter „{str(tab)[:20]}“.\n"
        if earlier:
            prompt += "Bisheriges Gespräch, ältestes zuerst:\n" + "".join(
                f"Frage: {str(e.get('question', ''))[:300]}\nAntwort: {str(e.get('answer', ''))[:600]}\n" for e in earlier[-4:])
        answer = _run_model(f"{prompt}\nFrage des Nutzers:\n{text}", token, port)
        ids = [i for i in dict.fromkeys(answer.get("belege") or []) if i in session.rows][:MAX_EVIDENCE]
        target = _resolve(answer.get("zeig"), depot, session.rows)
        return {"answer": str(answer.get("antwort") or "").strip() or t("ai.no_answer"),
                "evidence": [session.rows[i] for i in ids], "target": target, "go": bool(answer.get("hin")) and target is not None}
    finally:
        _sessions.pop(token, None)
        _busy.release()
