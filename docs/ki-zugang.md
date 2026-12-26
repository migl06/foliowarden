# Zugang für KIs (MCP)

Zurück zur [Übersicht](../README.de.md).

## KI-Zugang (MCP)

Unter „Einstellungen → KI“ gibst du anderen KIs (Claude Code, Claude Desktop, Codex …) Einblick in dein Depot. Sie können nur lesen. **Von Haus aus hat keine KI Zugang.**

* **Je KI ein Zugang** mit Namen, einzeln wählbaren Bereichen, Ablaufdatum und auf Wunsch nur mit Prozenten statt Beträgen. Das Token wird einmal gezeigt und nur als Prüfsumme gespeichert (`mcp_access.db` im Datenordner). Widerrufen wirkt sofort.
* **Bereiche:** Überblick, Positionen, Umsätze, Verlauf, Verteilung, Dividenden, Steuern, Watchlisten, Vergleiche, dazu Sim-Depots und Runden. Als privat markierte Watchlisten bleiben immer verborgen, ebenso das Echtgeld-Konto des KI-Agenten und dein Handelsprofil.
* **Nur Prozente** lässt auch Stückzahlen, Kurse, Notizen und Begründungen weg, denn daraus ließen sich Beträge ausrechnen. Bei Steuern bleibt nur die Zahl der Verkäufe.
* **Letzte Abfragen** zeigt, welche KI wann welches Werkzeug benutzt hat, ohne Inhalte (höchstens 90 Tage).
* **Zwei Wege:** Die KI startet `backend/mcp_share.py` selbst (stdio, geht auch ohne laufende App), oder sie fragt `http://127.0.0.1:8642/mcp` (Streamable HTTP, solange die App läuft). Fertige Texte zum Kopieren stehen in der App.

**Was das nicht schützt:** Die Verschlüsselung und das freiwillige Passwort der App halten Programme unter deinem Benutzer nicht auf. Eine KI, die auf dem Rechner Befehle ausführen oder die Adresse der laufenden App aufrufen darf, kommt auch ohne Freigabe an alles heran. Darf sie nur Dateien lesen, bleiben ihr die verschlüsselten verborgen, dein Handelsprofil und einige andere Dateien nicht. Dagegen hilft nur, ihr den Datenordner und die Adresse zu sperren. Die passende Regel für Claude Code steht auf derselben Seite; die App trägt sie nicht ein. In `~/.claude/settings.json` gilt sie auch für die KI der Simulation.

**Zugriff von außen** (KI-Dienste im Internet) gibt es nicht. Dafür fehlen: Anmeldung in der App, eine Freigabe nach OAuth 2.1, wie sie die MCP-Spezifikation für HTTP vorsieht, HTTPS auf einem eigenen Server und eine Begrenzung der Anfragen. Öffne den Port bis dahin nicht nach außen.

## Älterer MCP-Server (Simulation und Analyse)

> Dieser Server kennt **keine Freigaben**: Jede KI, die ihn eingetragen hat, sieht alles, was unten steht. Er gehört zur Simulation und bleibt deshalb unverändert. Für andere KIs nimm den KI-Zugang oben.

`backend/mcp_server.py` stellt dein Depot einer KI als MCP-Server zur Verfügung – ohne API-Key, über dein normales KI-Abo.
Es läuft auf dem PC und liest dieselbe Datenbank wie die App (der FolioWarden-Server muss dafür nicht laufen).

**Eingerichtet ist es schon für:**
* **Claude Code** in diesem Ordner (`.mcp.json`) – beim ersten Start einmal freigeben.
* **Antigravity CLI** (`agy`): `agy mcp list` zeigt `depotlive`.

**Andere Programme** (z. B. Claude Desktop): als stdio-Server eintragen
```json
{ "mcpServers": { "depotlive": { "command": "/pfad/zu/depotlive/.venv/bin/python",
                                 "args": ["/pfad/zu/depotlive/backend/mcp_server.py"] } } }
```

**Fertige Anleitungen (Prompts):** `depot_check`, `aktie_pruefen`, `ideen_finden`, `watchlist_pruefen`, `verkaufen_oder_halten`
(in Claude Code als `/mcp__depotlive__depot_check` usw.). Oder einfach fragen, z. B. *„Mach einen Depot-Check und such News zu meinen größten Positionen.“*

**Werkzeuge:** Depot & Gewinne (`depot_overview`, `gains_by_stock`, `trading_behaviour`, `transactions`, `depot_history`),
Aktienanalyse (`analyze_stock`, `compare_stocks`, `screen_ideas`, `get_quotes`, `search_stock`, `analyst_radar`),
Belege (`backtest_evidence`), Simulation (`what_if` mit Steuer), Watchlisten (`list_watchlists`, `watchlist_add`, …)
und Alarme (`alert_metrics`, `set_alert_rule`, `list_alert_rules`, `delete_alert_rule`).
Positionen kann die KI nicht ändern; als **privat** markierte Watchlisten sieht sie nicht.

**Handy ↔ PC:** Watchlisten und Alarme werden beim Sync in beide Richtungen abgeglichen – was auf einem Gerät gelöscht wurde, verschwindet auch auf dem anderen.
