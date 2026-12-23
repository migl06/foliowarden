"""The form with which a new user creates the first trading profile (Sim tab).

It only creates: an existing profile is never changed, and nothing is written while a simulation runs. No field has a default
value on purpose, the strategy is the user's own. The instructions of the AI agent start as the neutral text in
example_profile/; the optional sections of rules.json (hints on the real depot) are left to the user's own editor.
"""
import json
import os
import re
import shutil
import tempfile

import paths
import rulebook
import simulation

EXAMPLE_DIR = os.path.join(paths.ROOT, "example_profile")
SETUPS = ["Rücksetzer im Aufwärtstrend", "Am 20-Tage-Hoch (Ausbruch)", "Intakter Aufwärtstrend"]
CURRENCIES = ("EUR", "USD", "CHF", "DKK", "SEK", "NOK")
# US stocks have no suffix; the others are the European exchanges whose hours the simulation can stand in for
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9-]{0,11}(\.(DE|SW|PA|AS|BR|LS|MI|MC|VI|HE|CO|ST|OL))?")


class FormError(Exception):
    """Nothing was written. The (German) message says why."""


def _f(key, label, help_, lo=None, hi=None, kind="number", **extra):
    return {"key": key, "label": label, "help": help_, "type": kind, "min": lo, "max": hi, **extra}


SECTIONS = [
    {"id": "run", "title": "Regeln des Sim-Depots", "note": "Sie gelten für KI-Agent und Regel-Depot und werden beim Start eines Laufs festgeschrieben.", "fields": [
        _f("start_capital_eur", "Startkapital (€)", "Spielgeld, mit dem ein Lauf beginnt.", 100, 10_000_000),
        _f("min_order_eur", "Kleinste Order (€)", "Jeder Kauf und Verkauf muss mindestens so groß sein.", 1, 1_000_000),
        _f("max_position_pct", "Höchstanteil je Aktie (%)", "So viel des Depots darf beim Kauf in einer Aktie stecken.", 1, 100),
        _f("max_sector_pct", "Höchstanteil je Branche (%)", "Dasselbe für alle Aktien einer Branche zusammen.", 1, 100),
        _f("stop_min_pct", "Stop-Loss: kleinster Abstand (%)", "Jeder Kauf braucht einen Stop mindestens so weit unter dem Kaufkurs.", 0.5, 90),
        _f("stop_max_pct", "Stop-Loss: größter Abstand (%)", "Weiter darf der Stop nicht unter dem Kaufkurs liegen.", 0.5, 90),
        _f("max_volatility_pct", "Höchste Jahresschwankung (%)", "Aktien, die stärker schwanken, werden nicht gekauft.", 1, 500),
        _f("spread_pct", "Spread (%)", "Aufschlag beim Kauf und Abschlag beim Verkauf, wie bei einem Broker.", 0, 5),
        _f("fee_eur", "Gebühr je Order (€)", "0, wenn dein Broker nichts verlangt.", 0, 100),
        _f("take_profit_review_pct", "Zielzone ab Gewinn (%)", "Ab hier prüft der KI-Agent die Position in einer Extra-Runde.", 0.5, 200),
        _f("quick_win_days", "Schnellgewinn (Handelstage)", "Wird die Zielzone so schnell erreicht, wird das markiert.", 1, 250, "int"),
        _f("trailing_from_pct", "Gewinnsicherung ab Gewinn (%)", "Ab hier läuft der Stop unter dem Höchstkurs mit. Leer: aus.", 0.5, 200, optional=True),
        _f("trailing_atr_mult", "Abstand der Gewinnsicherung (Tagesschwankungen)", "So viele normale Tagesschwankungen bleibt der Stop unter dem Höchstkurs.", 0.5, 10),
        _f("trailing_min_pct", "Abstand der Gewinnsicherung mindestens (%)", "Enger wird der mitlaufende Stop nie.", 0.5, 50),
        _f("breakeven_stop_at_pct", "Stop auf Einstand ab Gewinn (%)", "Nur ohne Gewinnsicherung wirksam. Eines der beiden Felder muss ausgefüllt sein.", 0.5, 200, optional=True),
        _f("credit_dividends", "Dividenden gutschreiben", "Wie bei einem echten Depot, am Ex-Tag.", kind="bool"),
    ]},
    {"id": "engine", "title": "Ablauf und Rangliste", "note": "Wann gehandelt wird und wie die Aktien verglichen werden.", "fields": [
        _f("round_time", "Uhrzeit der täglichen Runde", "Deutsche Zeit, Montag bis Freitag.", kind="time"),
        _f("review_step_pct", "Erneute Prüfung nach (Prozentpunkte)", "Eine gehaltene Position in der Zielzone wird wieder geprüft, wenn sie so weit steigt oder fällt.", 0.1, 100),
        _f("stop_gap_pct", "Nachziehen: Abstand zum Kurs (%)", "Ein angehobener Stop bleibt mindestens so weit unter dem Kurs.", 0.1, 50),
        _f("stop_near_pct", "Warnung „Stop nah“ unter (%)", "Ist der Kurs so nah am Stop, wird die Position markiert.", 0, 50),
        _f("payoff_win_pct", "Beispielgewinn (%)", "Zweites Beispiel in der Rechnung Gewinn gegen Verlust.", 0.5, 200),
        _f("crash_example_pct", "Kurssturz im Regeltext (%)", "Wird nur im Satz zur Schwankung genannt. 0: Satzteil weglassen.", 0, 100),
        _f("forecast_short_days", "Kurze Prognose (Handelstage)", "Frist, nach der die kurzfristige Schätzung bewertet wird.", 1, 60, "int"),
        _f("forecast_mid_days", "Mittlere Prognose (Handelstage)", "Frist der mittelfristigen Schätzung.", 1, 250, "int"),
        _f("score_6m", "Gewicht Rendite 6 Monate", "Anteil in der Rangliste, zum Beispiel als Bruchteil von 1.", 0, 1),
        _f("score_3m", "Gewicht Rendite 3 Monate", "Anteil in der Rangliste.", 0, 1),
        _f("score_1m", "Gewicht Rendite 1 Monat", "Anteil in der Rangliste.", 0, 1),
        _f("overbought_rsi", "Überkauft ab RSI", "Der RSI misst, wie stark ein Kurs zuletzt gestiegen ist.", 0, 100),
        _f("dip_return_pct", "Rücksetzer: 5-Tage-Rendite unter (%)", "Negativer Wert: so weit muss der Kurs zuletzt gefallen sein.", -50, 0),
        _f("dip_rsi", "Rücksetzer: RSI unter", "Zweite Bedingung für einen Rücksetzer.", 0, 100),
        _f("breakout_dist_pct", "Ausbruch: Abstand zum 20-Tage-Hoch (%)", "0 oder negativ: so nah am Hoch zählt als Ausbruch.", -50, 0),
        _f("weak_rank_share", "Schwach ab Platz (Anteil der Liste)", "Wer hinter diesem Anteil der Rangliste steht, gilt als schwach.", 0, 1),
        _f("good_setups", "Gute Einstiegslagen", "Nur daraus werden Tausch- und Kaufvorschläge gemacht.", kind="setups", options=SETUPS),
    ]},
    {"id": "control_group", "title": "Regel-Depot ohne KI", "note": "Der Vergleich handelt stur nach diesen Zahlen. So siehst du, ob der KI-Agent besser ist.", "fields": [
        _f("target_positions", "Angestrebte Positionen", "Das Geld wird auf so viele Aktien verteilt.", 1, 50, "int"),
        _f("max_positions", "Höchstens Positionen", "Mehr werden nie gehalten.", 1, 50, "int"),
        _f("keep_top", "Kaufen aus den besten (Plätze)", "Kandidaten aus den vorderen Plätzen der Rangliste.", 1, 500, "int"),
        _f("hold_top", "In der Zielzone halten bis Platz", "Fällt die Aktie weiter zurück, wird verkauft.", 1, 500, "int"),
        _f("swap_top", "Tauschen in die besten (Plätze)", "Eine schwache Position wird nur für einen so guten Kandidaten verkauft.", 1, 500, "int"),
        _f("rsi_max", "Verkaufen ab RSI", "In der Zielzone wird eine überkaufte Aktie verkauft.", 0, 100),
        _f("stop_pct", "Stop-Loss (%)", "Abstand bei jedem Kauf, zwischen kleinstem und größtem Abstand.", 0.5, 90),
        _f("earnings_days", "Kein Kauf vor Quartalszahlen (Handelstage)", "So viele Tage davor wird nicht gekauft.", 0, 60, "int"),
    ]},
]


# ---------------------------------------------------------------- may a profile be created?

def _running():
    simulation.refresh_books()
    simulation.init_sim_tables()
    for book in list(simulation.BOOKS):
        with simulation.use_book(book):
            conn = simulation._conn()
            try:
                rows = simulation._load(conn)
            finally:
                conn.close()
            if simulation._active_state(rows, required=False):
                return True
    return False


def why_not():
    """None if the form may create a profile, otherwise the reason in German."""
    folder = paths.profile_dir()
    if os.path.exists(folder) and (not os.path.isdir(folder) or os.listdir(folder)):
        return f"Es gibt schon Dateien in {folder}. Die App ändert ein vorhandenes Profil nicht, bearbeite die Dateien selbst."
    if _running():
        return "Es läuft noch eine Simulation. Sie braucht ihr bisheriges Profil: stelle den Ordner profil/ wieder her (README, „Handelsprofil“)."
    return None


def form():
    reason = why_not()
    return {"allowed": reason is None, "reason": reason, "sections": SECTIONS}


# ---------------------------------------------------------------- stocks

def stock(symbol):
    """Name, currency and sector of a stock picked in the search, checked for whether the simulation can trade it."""
    import analytics
    import market_data
    sym = str(symbol or "").strip().upper()
    if not SYMBOL.fullmatch(sym):
        raise FormError(f"{sym or 'Leer'}: Diese Börse kann die Simulation nicht. Nimm eine US-Aktie oder die Notierung an einer "
                        "europäischen Börse, zum Beispiel mit der Endung .DE.")
    q = market_data.yahoo_quote(sym)
    if not q:
        raise FormError(f"{sym}: Gerade kein Kurs abrufbar. Bitte später noch einmal versuchen.")
    if q.get("currency") not in CURRENCIES:
        raise FormError(f"{sym}: Die Währung {q.get('currency') or '?'} kann die Simulation nicht.")
    sector = analytics.fetch_live_stock_metadata("", sym).get("sector")
    return {"symbol": sym, "name": q.get("name") or sym, "ccy": q["currency"], "sector": sector or "Sonstige"}


# ---------------------------------------------------------------- checking and writing

def _value(field, raw, problems):
    label, kind = field["label"], field["type"]
    if raw is None or raw == "" or raw == []:
        if not field.get("optional"):
            problems.append(f"{label}: fehlt")
        return None
    if kind == "bool":
        if not isinstance(raw, bool):
            problems.append(f"{label}: Ja oder Nein wählen")
        return raw
    if kind == "time":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(raw)):
            problems.append(f"{label}: Uhrzeit als HH:MM angeben")
        return raw
    if kind == "setups":
        if not isinstance(raw, list) or any(s not in field["options"] for s in raw):
            problems.append(f"{label}: unbekannte Auswahl")
        return raw
    try:
        v = float(str(raw).strip().replace(",", "."))
    except ValueError:
        problems.append(f"{label}: keine Zahl")
        return None
    if not field["min"] <= v <= field["max"]:     # NaN fails this too
        problems.append(f"{label}: erlaubt ist {field['min']:g} bis {field['max']:g}")
    elif kind == "int" and v != int(v):
        problems.append(f"{label}: muss eine ganze Zahl sein")
    return int(v) if v.is_integer() else v


def _stock(s):
    if not isinstance(s, dict):
        return None
    out = {k: str(s.get(k) or "").strip()[:80] for k in ("symbol", "name", "sector", "ccy")}
    return out if all(out.values()) and SYMBOL.fullmatch(out["symbol"]) and out["ccy"] in CURRENCIES else None


def _check_together(run, engine, control, problems):
    """What a single range cannot see."""
    def need(ok, text):
        if not ok:
            problems.append(text)
    need(run["stop_min_pct"] <= run["stop_max_pct"], "Stop-Loss: Der kleinste Abstand ist größer als der größte")
    need(run["stop_min_pct"] <= control["stop_pct"] <= run["stop_max_pct"], "Regel-Depot: Der Stop-Loss liegt nicht zwischen kleinstem und größtem Abstand")
    need(run["trailing_from_pct"] or run["breakeven_stop_at_pct"], "Gewinnsicherung oder „Stop auf Einstand“: eines von beiden muss ausgefüllt sein")
    need(run["min_order_eur"] <= run["start_capital_eur"] * run["max_position_pct"] / 100,
         "Die kleinste Order ist größer als der Höchstanteil je Aktie erlaubt, so wäre kein Kauf möglich")
    need(control["target_positions"] <= control["max_positions"], "Regel-Depot: Angestrebte Positionen sind mehr als die Höchstzahl")
    need(engine["forecast_short_days"] <= engine["forecast_mid_days"], "Die kurze Prognose ist länger als die mittlere")
    need(engine["score_6m"] + engine["score_3m"] + engine["score_1m"] > 0, "Mindestens ein Gewicht der Rangliste muss größer als 0 sein")


def build(values, stocks, benchmark):
    """The contents of rules.json and universe.json from what the form sends. Raises FormError with every problem."""
    problems, rules = [], {}
    values = values if isinstance(values, dict) else {}
    for section in SECTIONS:
        given = values.get(section["id"]) if isinstance(values.get(section["id"]), dict) else {}
        rules[section["id"]] = {f["key"]: _value(f, given.get(f["key"]), problems) for f in section["fields"]}
    picked = [_stock(s) for s in stocks] if isinstance(stocks, list) else []
    bench = _stock({"sector": "-", **benchmark}) if isinstance(benchmark, dict) else None
    if not picked:
        problems.append("Aktienliste: mindestens eine Aktie hinzufügen")
    elif not all(picked):
        problems.append("Aktienliste: Ein Eintrag ist unvollständig (Branche ausfüllen)")
    elif len({s["symbol"] for s in picked}) != len(picked):
        problems.append("Aktienliste: Eine Aktie steht doppelt in der Liste")
    if not bench:
        problems.append("Vergleichs-ETF: fehlt")
    if not problems:
        _check_together(rules["run"], rules["engine"], rules["control_group"], problems)
    if problems:
        raise FormError("\n".join(problems))
    # the app sells whole positions only and the agent's tools say "only in profit": not a choice here
    rules["run"] = {"version": 1, **rules["run"], "sell_only_in_profit": True, "partial_sells": False}
    bench = {k: bench[k] for k in ("symbol", "name", "ccy")}
    return rules, {"stocks": picked, "benchmark": bench, "tradegate_isin": {}, "europe_isin": {}}


def create(values, stocks, benchmark):
    """Writes the profile in one step: complete or not at all."""
    reason = why_not()
    if reason:
        raise FormError(reason)
    rules, universe = build(values, stocks, benchmark)
    folder = paths.profile_dir()
    paths.ensure_dir(os.path.dirname(folder))
    tmp = tempfile.mkdtemp(prefix=".profil-", dir=os.path.dirname(folder))      # mode 700
    try:
        for name, data in (("rules.json", rules), ("universe.json", universe)):
            with open(paths.ensure_private_file(os.path.join(tmp, name)), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        for name in ("texts.json", "prompt.md"):
            shutil.copyfile(os.path.join(EXAMPLE_DIR, name), paths.ensure_private_file(os.path.join(tmp, name)))
        _, problems = rulebook._read(tmp)
        if problems:
            raise FormError("\n".join(problems))
        try:
            os.rename(tmp, folder)      # fails if someone else has put files there in the meantime
        except OSError:
            raise FormError(why_not() or f"{folder} lässt sich nicht anlegen.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"message": "Gespeichert. Du kannst die Simulation jetzt starten."}
