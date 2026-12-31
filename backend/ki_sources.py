"""
The further data of the app for the AI dashboard. The model sees only one line per source (area, name, what is in it) and asks
for the fields of the ones a wish needs (ki_dashboard.ask), so a new source costs hardly any tokens.

To add one: an entry in CATALOG below with its area and, if a period applies, its date field "when"; a reader in readers().
The names need translations (kid.* in the locales). Readers only look: they never book, send or start anything.
"""

_YEAR = ("text", "Jahr")  # i18n-ok
_LEVEL = {"level": True}


def _src(area, label, desc, fields, when=None):
    return {"area": area, "label": label, "desc": desc, "fields": fields, "when": when, "extra": True}


CATALOG = {  # i18n-ok
    "tax_years": _src("Steuern und Kosten", "Steuern je Jahr", "Echtgeld: realisierte Gewinne und Verluste, Verlustvortrag, Freibetrag, geschätzte und gezahlte Steuer",  # i18n-ok
                      {"year": _YEAR, "gains": ("eur", "Gewinne"), "losses": ("eur", "Verluste"), "net": ("eur", "Saldo"),  # i18n-ok
                       "carry_in": ("eur", "Verlustvortrag Anfang", _LEVEL), "carry_out": ("eur", "Verlustvortrag Ende", _LEVEL),  # i18n-ok
                       "allowance": ("eur", "Freibetrag", _LEVEL), "taxable": ("eur", "Steuerpflichtig"), "tax_due": ("eur", "Steuer geschätzt"),  # i18n-ok
                       "tax_paid": ("eur", "Steuer gezahlt")}),  # i18n-ok
    "tax_brokers": _src("Steuern und Kosten", "Verkaufsgewinne je Broker und Jahr", "Echtgeld: Gewinne und Verluste aus Verkäufen, getrennt nach Broker",  # i18n-ok
                        {"year": _YEAR, "broker": ("text", "Broker"), "gains": ("eur", "Gewinne"), "losses": ("eur", "Verluste"), "net": ("eur", "Saldo"), "trades": ("int", "Verkäufe")}),  # i18n-ok
    "tax_now": _src("Steuern und Kosten", "Freibetrag dieses Jahr", "Echtgeld, eine Zeile: Sparerpauschbetrag genutzt und übrig",  # i18n-ok
                    {"allowance": ("eur", "Freibetrag", _LEVEL), "used": ("eur", "Freibetrag genutzt", _LEVEL), "left": ("eur", "Freibetrag übrig", _LEVEL),  # i18n-ok
                     "used_pct": ("pct", "Freibetrag genutzt in %", _LEVEL), "net": ("eur", "Saldo"), "carry_out": ("eur", "Verlustvortrag Ende", _LEVEL)}),  # i18n-ok
    "cost_brokers": _src("Steuern und Kosten", "Kosten je Broker und Jahr", "Echtgeld: Gebühren und Steuern",  # i18n-ok
                         {"year": _YEAR, "broker": ("text", "Broker"), "fees": ("eur", "Gebühren"), "taxes": ("eur", "Steuern")}),  # i18n-ok
    "holding_lots": _src("Steuern und Kosten", "Kaufposten", "Echtgeld: was von jedem Kauf noch gehalten wird, eine Zeile je Kauftag (FIFO). Ohne Kaufdatum: Kauf nicht erfasst",  # i18n-ok
                         {"date": ("date", "Kauf"), "name": ("text", "Aktie"), "broker": ("text", "Broker"), "shares": ("num", "Stück", _LEVEL)}, "date"),  # i18n-ok
    "alerts": _src("Hinweise und Alarme", "Hinweise", "Meldungen zum Depot, auch erledigte. action: Kaufen, Verkaufen, Reduzieren, Hinweis. active: ja oder nein",  # i18n-ok
                   {"date": ("date", "Datum"), "name": ("text", "Aktie"), "action": ("text", "Art"), "title": ("text", "Titel"), "message": ("text", "Text"), "active": ("text", "Aktiv")}, "date"),  # i18n-ok
    "alert_rules": _src("Hinweise und Alarme", "Eigene Alarme", "vom Nutzer angelegte Alarmregeln. active: ja oder nein",  # i18n-ok
                        {"name": ("text", "Aktie"), "metric": ("text", "Messgröße"), "op": ("text", "Bedingung"), "limit": ("num", "Schwelle", _LEVEL), "active": ("text", "Aktiv")}),  # i18n-ok
    "holdings_check": _src("Signale und Prüfungen", "Bestandsprüfung", "Echtgeld: Urteil, Trend und Schwankung je eigener Position. uptrend: ja oder nein",  # i18n-ok
                           {"name": ("text", "Aktie"), "verdict": ("text", "Urteil"), "value": ("eur", "Wert"), "weight": ("pct", "Anteil am Depot"),  # i18n-ok
                            "momentum": ("num", "Momentum-Rang", _LEVEL), "uptrend": ("text", "Aufwärtstrend"), "sma200": ("pct", "Abstand 200-Tage-Linie", _LEVEL),  # i18n-ok
                            "volatility": ("pct", "Schwankung", _LEVEL), "gain": ("eur", "Gewinn"), "tax": ("eur", "Steuer bei Verkauf")}),  # i18n-ok
    "candidates": _src("Signale und Prüfungen", "Kaufkandidaten", "Aktien, die die Regeln der letzten Prüfung erfüllen",  # i18n-ok
                       {"name": ("text", "Aktie"), "sector": ("text", "Branche"), "momentum": ("num", "Momentum-Rang", _LEVEL), "price": ("eur", "Kurs", _LEVEL),  # i18n-ok
                        "sma200": ("pct", "Abstand 200-Tage-Linie", _LEVEL), "volatility": ("pct", "Schwankung", _LEVEL), "rsi": ("num", "RSI", _LEVEL),  # i18n-ok
                        "earnings_date": ("date", "Quartalszahlen")}),  # i18n-ok
    "backtest": _src("Signale und Prüfungen", "Rücktest der Signale", "je Regel: wie die Kurse danach liefen, verglichen mit dem Normalfall",  # i18n-ok
                     {"rule": ("text", "Regel"), "cases": ("int", "Fälle"), "days": ("int", "Tage", _LEVEL), "after": ("pct", "Rendite nach Signal", _LEVEL),  # i18n-ok
                      "normal": ("pct", "Rendite normal", _LEVEL)}),  # i18n-ok
    "analyst_radar": _src("Markt", "Analysten-Radar", "feste Auswahl großer Aktien mit Kurszielen der Analysten",  # i18n-ok
                          {"name": ("text", "Aktie"), "sector": ("text", "Branche"), "price": ("eur", "Kurs", _LEVEL), "day_pct": ("pct", "Heute in %", _LEVEL),  # i18n-ok
                           "upside": ("pct", "Kurspotenzial", _LEVEL), "target": ("eur", "Zielkurs", _LEVEL), "high_target": ("eur", "Höchstes Kursziel", _LEVEL),  # i18n-ok
                           "ratings": ("int", "Bewertungen", _LEVEL), "earnings_date": ("date", "Quartalszahlen")}),  # i18n-ok
    "swing_radar": _src("Markt", "Swing-Radar", "Kaufbereich, Stop und Ziel für bekannte und eigene Aktien",  # i18n-ok
                        {"name": ("text", "Aktie"), "price": ("eur", "Kurs", _LEVEL), "status": ("text", "Status"), "buy_from": ("eur", "Kaufen ab", _LEVEL),  # i18n-ok
                         "buy_to": ("eur", "Kaufen bis", _LEVEL), "stop": ("eur", "Stop-Loss", _LEVEL), "target": ("eur", "Kursziel", _LEVEL),  # i18n-ok
                         "crv": ("num", "Chance-Risiko", _LEVEL), "chance": ("pct", "Trefferchance", _LEVEL), "rsi": ("num", "RSI", _LEVEL)}),  # i18n-ok
    "ki_predictions": _src("Simulation", "Prognosen des KI-Agenten", "je Kauf die Ziele des Agenten und ob sie erreicht wurden. Status: offen, erreicht, verfehlt",  # i18n-ok
                           {"date": ("date", "Kauf"), "name": ("text", "Aktie"), "short_pct": ("pct", "Ziel kurzfristig", _LEVEL), "short_status": ("text", "Stand kurzfristig"),  # i18n-ok
                            "mid_pct": ("pct", "Ziel mittelfristig", _LEVEL), "mid_status": ("text", "Stand mittelfristig")}, "date"),  # i18n-ok
}  # i18n-ok

# the books of the simulation: what every one of them has
_BOOKS = {"ki": "KI-Agent", "regel": "Algorithmus", "live": "Live-Depot"}  # i18n-ok
for _book, _who in _BOOKS.items():
    CATALOG[f"{_book}_account"] = _src("Simulation", f"Kontostand: {_who}", "eine Zeile: Startkapital, Bargeld, Wert, Rendite, Trefferquote",  # i18n-ok
                                       {"start": ("eur", "Startkapital", _LEVEL), "cash": ("eur", "Bargeld", _LEVEL), "total": ("eur", "Gesamtwert", _LEVEL),  # i18n-ok
                                        "profit": ("eur", "Gewinn"), "return_pct": ("pct", "Rendite", _LEVEL), "win_rate": ("pct", "Trefferquote", _LEVEL),  # i18n-ok
                                        "avg_days": ("num", "Haltedauer in Tagen", _LEVEL), "dividends": ("eur", "Dividende")})  # i18n-ok
    CATALOG[f"{_book}_journal"] = _src("Simulation", f"Journal: {_who}", "Käufe, Verkäufe und Stops mit Begründung. action: Kauf, Verkauf, Stop",  # i18n-ok
                                       {"date": ("date", "Datum"), "action": ("text", "Art"), "name": ("text", "Aktie"), "reason": ("text", "Begründung"),  # i18n-ok
                                        "profit": ("eur", "Gewinn")}, "date")  # i18n-ok


def _yes(value):
    return None if value is None else "ja" if value else "nein"  # i18n-ok


def readers(kd):
    """source -> rows. kd is ki_dashboard: its LOADERS and the helpers for positions and trades."""
    load = kd.LOADERS

    def backtest():
        stats = load["backtest"]()
        rules = (("momentum", "Momentum", "samples", "top_third_return_pct", "universe_return_pct"),  # i18n-ok
                 ("trend_break", "Trendbruch", "events", "after_signal_return_pct", "normal_return_pct"),  # i18n-ok
                 ("rsi_oversold", "RSI überverkauft", "events", "after_oversold_return_pct", "normal_return_pct"))  # i18n-ok
        return [{"rule": name, "cases": r.get(n), "days": r.get("horizon_days"), "after": r.get(a), "normal": r.get(b)}
                for key, name, n, a, b in rules if (r := stats.get(key))]

    def radar():
        return [{"name": r["name"], "sector": r.get("sector"), "price": r.get("price"), "day_pct": r.get("day_change_percent"), "upside": r.get("upside_percent"),
                 "target": r.get("mean_target"), "high_target": r.get("high_target"), "ratings": r.get("total_ratings"), "earnings_date": kd._iso(r.get("earnings_date"))}
                for r in load["radar"]()]

    def swings():
        return [{"name": r["name"], "price": r.get("price"), "status": s.get("status_label"), "buy_from": s.get("buy_range_min"), "buy_to": s.get("buy_range_max"),
                 "stop": s.get("stop_loss"), "target": s.get("target_1"), "crv": s.get("crv"), "chance": s.get("win_probability_percent"), "rsi": s.get("rsi")}
                for r in load["swings"]() for s in [r.get("swing") or {}]]

    def predictions():
        items = ((load["book"]("ki").get("sim") or {}).get("predictions") or {}).get("items", [])
        return [{"date": kd._iso(i["date"]), "name": i["name"], **{f"{k}_{f}": (i.get(k) or {}).get(src) for k in ("short", "mid")
                                                                 for f, src in (("pct", "target_pct"), ("status", "status"))}} for i in items]

    def tax_years():
        """Everything here is in euro. The tax of a country with another currency is not, and a finished gain is never converted."""
        tax = load["tax"]()
        return [] if "currency" in tax else tax["years"]

    out = {
        "tax_years": lambda: tax_years(),
        "tax_brokers": lambda: [{"year": y["year"], "broker": b, **v} for y in tax_years() for b, v in y["brokers"].items()],
        "tax_now": lambda: [{"allowance": s["allowance_total"], "used": s["allowance_used"], "left": s["allowance_remaining"], "used_pct": s["allowance_percent"],
                             "net": s["net_realized_ytd"], "carry_out": s["loss_carryforward"]} for s in [load["tax_now"]()] if not s.get("off") and "currency" not in s],
        "cost_brokers": lambda: [{"year": y["year"], "broker": b, **v} for y in load["costs"]()["years"] for b, v in y["by_broker"].items()],
        "holding_lots": lambda: [{"date": kd._iso(lot["date"]), "name": p["name"], "broker": p["broker"], "shares": lot["shares"]} for p in load["lots"]()["positions"]
                                 for lot in [*p["lots"], *([{"date": None, "shares": p["unknown"]}] if p["unknown"] else [])]],
        "alerts": lambda: [{"date": kd._iso(a.get("updated_at")), "name": a.get("name"), "action": {"BUY": "Kaufen", "SELL": "Verkaufen", "REDUCE": "Reduzieren"}.get(a.get("action"), "Hinweis"),  # i18n-ok
                            "title": str(a.get("title") or ""), "message": str(a.get("message") or ""), "active": _yes(a.get("active"))} for a in load["alerts"]()],
        "alert_rules": lambda: [{"name": r.get("name") or r.get("symbol"), "metric": load["metric"](r.get("metric")), "op": {"above": "über", "below": "unter"}.get(r.get("op")),  # i18n-ok
                                 "limit": r.get("value"), "active": _yes(r.get("enabled", True))} for r in load["alert_rules"]()],
        "holdings_check": lambda: [{"name": i["name"], "verdict": i.get("verdict_badge"), "value": i.get("total_value"), "weight": i.get("weight"),
                                    "momentum": i.get("momentum_rank_pct"), "uptrend": _yes(i.get("uptrend")), "sma200": i.get("dist_sma200_pct"),
                                    "volatility": i.get("volatility_pct"), "gain": i.get("unrealized_gain"), "tax": i.get("tax_if_sold")} for i in load["health"]()["items"]],
        "candidates": lambda: [{"name": c["name"], "sector": c.get("sector"), "momentum": c.get("momentum_rank_pct"), "price": c.get("price_eur"),
                                "sma200": f.get("dist_sma200_pct"), "volatility": f.get("vol_annual_pct"), "rsi": f.get("rsi"), "earnings_date": kd._iso(c.get("earnings_date"))}
                               for c in load["health"]()["candidates"] for f in [c.get("features") or {}]],
        "backtest": backtest, "analyst_radar": radar, "swing_radar": swings, "ki_predictions": predictions,
    }

    def account(book):
        s = (load["book"](book).get("sim") or {}).get("summary")
        return [{"start": s["start_capital"], "cash": s["cash"], "total": s["total_value"], "profit": s["return_eur"], "return_pct": s["return_pct"],
                 "win_rate": s["win_rate"], "avg_days": s["avg_days"], "dividends": s["dividends"]}] if s else []

    def journal(book):
        rounds = (load["book"](book).get("sim") or {}).get("rounds") or []
        return [{"date": kd._iso(a["ts"]), "action": {"BUY": "Kauf", "SELL": "Verkauf", "STOP": "Stop"}[a["kind"]], "name": a.get("name"),  # i18n-ok
                 "reason": a.get("reason"), "profit": a.get("profit")} for it in rounds for a in it.get("actions", []) if a["kind"] in ("BUY", "SELL", "STOP")]

    for book in _BOOKS:
        out[f"{book}_account"] = lambda b=book: account(b)
        out[f"{book}_journal"] = lambda b=book: journal(b)
    # positions and trades of the books that have no source in ki_dashboard itself
    for book in ("regel", "live"):
        out[f"{book}_positions"] = lambda b=book: kd._book_positions(load["book"](b))
        out[f"{book}_closed"] = lambda b=book: [kd._closed(c) for c in (load["book"](b).get("closed_trades") or {}).get("closed_trades", [])]
        out[f"{book}_trades"] = lambda b=book: [kd._trade(t) for t in load["book"](b).get("transactions") or []]
    return out


def book_sources(positions_fields, closed_fields, trade_fields):
    """Positions, sales and trades of the books ki_dashboard does not list itself, with the same fields as the AI agent's."""
    out = {}
    for book in ("regel", "live"):
        who = _BOOKS[book]
        out[f"{book}_positions"] = _src("Simulation", f"Positionen: {who}", "offene Positionen", positions_fields)  # i18n-ok
        out[f"{book}_closed"] = _src("Simulation", f"Verkäufe: {who}", "abgeschlossene Trades", closed_fields, "sell_date")  # i18n-ok
        out[f"{book}_trades"] = _src("Simulation", f"Umsätze: {who}", "alle Käufe und Verkäufe. type ist Kauf oder Verkauf", trade_fields, "date")  # i18n-ok
    return out
