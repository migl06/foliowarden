# Daten und Datensicherheit

Zurück zur [Übersicht](../README.de.md).

## Datenordner

Programm und Daten liegen getrennt. `python backend/paths.py` zeigt den benutzten Ordner. Es gilt der erste Treffer:
1. `DEPOTLIVE_HOME` aus der Umgebung. Dann muss es für den Server **und** alle systemd-Dienste gesetzt sein, sonst arbeiten sie auf verschiedenen Daten.
2. `data/` im Projekt, falls dort eine `depot.db` (oder ihre Kopie `depot-kopie.db`) liegt: ältere Installationen laufen unverändert weiter.
3. `~/.local/share/depotlive/`, wird beim ersten Start angelegt.

Darin liegen Datenbank, Sicherungen, Rundenprotokolle, Zwischenspeicher und `pdf_uploads/` (bei Fall 2 liegt `pdf_uploads/` weiter neben `data/`). Wo unten `data/…` steht, ist dieser Ordner gemeint. Neue Ordner, Datenbanken und Sicherungen kann nur dein Benutzer lesen.

**Von `data/` umziehen:**
```bash
./depotlive.sh stop
.venv/bin/python backend/move_data.py --dry-run     # prüft alles, ändert nichts
.venv/bin/python backend/move_data.py               # kopiert, prüft die Kopie, schaltet erst dann um
./depotlive.sh start
```
Das Skript bricht ab, solange noch ein Programm die Daten benutzt (auch ein MCP-Server in einer offenen KI-Sitzung). Der alte Stand bleibt als `data-alt-<Zeit>/` und `pdf_uploads-alt-<Zeit>/` im Projekt. An der Stelle von `data/` liegt danach eine kleine Textdatei, damit nichts aus Versehen dort eine leere Datenbank anlegt.
**Zurück:** Server stoppen, `~/.local/share/depotlive` umbenennen, die Textdatei `data` löschen und die beiden alten Ordner zurückbenennen. Was seit dem Umzug dazukam, liegt dann nur im umbenannten Ordner.

## Verschlüsselung

**Neue Datenordner** sind verschlüsselt (SQLCipher, AES-256): `depot.db`, ihre Kopie, die Sicherungen, `mcp_access.db` und `broker_orders.db`. **Vorhandene unverschlüsselte Ordner bleiben, wie sie sind**, auch nach einem Update. Die übrigen Dateien im Datenordner sind nicht verschlüsselt. Ein Beispieldepot (`demo.py`) ist es auch nicht.

* **Schlüssel:** zufällig, je Datenordner ein eigener. Er liegt im Schlüsselbund des Systems (Secret Service: GNOME-Schlüsselbund, KWallet, KeePassXC). `datakey.json` neben der Datenbank nennt nur den Eintrag. Jeder Prozess holt den Schlüssel selbst.
* **Wiederherstellungscode:** Die App zeigt ihn nach dem ersten Start einmal. Er öffnet eine zweite, verschlüsselte Kopie des Schlüssels in `datakey.json`, zum Beispiel auf einem neuen Rechner. Solange du ihn nicht bestätigt hast, bietet die App bei jedem Öffnen einen neuen an; der vorige gilt dann nicht mehr.
* **Auf einen anderen Rechner:** den ganzen Datenordner kopieren, App starten, Code eingeben. Zu einer Sicherung gehört `datakey.json`; eine Kopie liegt in `backups/`.
* **Kein Schlüssel** (Schlüsselbund gesperrt, nicht erreichbar, Eintrag weg): Die App sagt, was zu tun ist, und legt nichts unverschlüsselt an. Hintergrund-Läufe enden mit dem Grund im Protokoll und öffnen kein Fenster.
* **Was das nicht schützt:** Ein Programm unter deinem Benutzer kann den offenen Schlüsselbund und die laufende App fragen.
* **Zurückspielen** geht nur zwischen Dateien derselben Art. Ist die verschlüsselte `depot.db` beschädigt, legt `safety.py restore` sie als `depot.db.defekt-<Zeit>` beiseite.

## Dashboards

Die Einstellung `dashboards` in der Datenbank hält je Depot eine Liste in Anzeigereihenfolge:

```json
{"version": 1, "updated_at": "…", "depots": {"real": [
  {"id": "overview", "name": "Überblick", "groups": [{"id": "g1", "title": "Handel", "color": "sky"}],
   "cards": [{"id": "a", "type": "kpis", "span": 4, "opts": {}},
             {"id": "b", "type": "ki", "span": 1.5, "height": 240, "group": "g1", "ki": {"kind": "bar", "source": "positions"}}]}],
  "sim": [], "regel": [], "live": []}}
```

* `span` ist die Breite in Vierteln des Fensters (normale Karten 1 bis 4, KI-Karten auch Zwischenwerte), `height` die Mindesthöhe in Pixeln (0 oder fehlend = nach Inhalt; normale Karten tragen das Feld nur, wenn es gesetzt ist). Die Reihenfolge der Karten ist die Anzeigereihenfolge. `color` ist freiwillig.
* `type` ist eine Karte aus `frontend/src/dashboards.json` oder `ki`; unter `ki` steht die Beschreibung, die `backend/ki_dashboard.py` beim Speichern prüft.
* `opts` sind die Einstellungen der Karte. Was sie anbietet, steht als Liste darin (`lines`, `ranges`, `modes`, `tabs`, `columns`, `figures`); fehlt eine, gilt die Vorgabe der Karte (`frontend/src/cardChoices.js`).
* Der Reiter „Dashboard“ zeigt alle Dashboards des Depots als Tabs, beide Kartenarten in einem Raster. Das Handy zeigt am ersten seine eigene Startseite und keine KI-Karten.
* Ein Depot ohne brauchbaren Eintrag zeigt seinen Standard (`dashboards.json`), Lesen schreibt nie. Ein unlesbarer Stand wandert nach `dashboards_broken`, bevor etwas Neues seinen Platz nimmt.
* Schnittstelle: `GET /api/dashboards`; `POST /api/dashboards` mit `depot` und `dashboards` (ganze Liste des Depots). Eine schon gespeicherte KI-Karte, die die Prüfung nicht mehr besteht, bleibt dabei erhalten.

Die früheren Einstellungen `ui_config` und `ki_dashboards` wurden beim ersten Start einmal übernommen und bleiben als Sicherung unverändert.

## Datensicherheit und Änderungen ohne Risiko

**Was automatisch passiert**
* **Sicherungen** (`data/backups/`, je mit Kennzahlen-Datei): beim Serverstart, stündlich durch `sim_watch`, vor jedem Broker-Abgleich, vor Sim-Start/-Ende/Regeländerung und vor jeder KI-Runde. Aufbewahrt werden alle der letzten 24 h, danach eine pro Tag (30 Tage) und eine pro Monat. Von mehreren Sicherungen eines Tages gewinnt die vollste; eine, die deutlich weniger enthält als eine frühere, wird als „verdächtig“ markiert und nie bevorzugt.
* **Zweite Datenbank** (`data/depot-kopie.db`): wird mit jeder Sicherung auf den neuesten Stand gebracht, außer die Sicherung ist „verdächtig“. Ist `depot.db` kaputt oder weg: `./depotlive.sh stop`, dann `python backend/safety.py restore <Datenordner>/depot-kopie.db`.
* **Broker-Abgleich ist atomar** (`database.replace_positions`): entweder die ganze neue Positionsliste oder gar keine Änderung. Eine leere Antwort des Brokers löscht nichts. `clear_all_positions` verlangt `confirm=True`.
* **Prüfung** (`/api/health`, rotes Banner in der App, `./depotlive.sh check`): SQLite-Integrität, Prüfsummen-Kette des Sim-Protokolls, jede frühere Sicherung muss noch Teil des Protokolls sein (so fällt auch ein abgeschnittenes Protokoll auf), Positionen/Umsätze nicht plötzlich weg, und der **Referenz-Replay** (siehe unten). Bei Befund sind die automatischen Sim-Jobs (`sim_watch`, KI-Runde) angehalten, statt auf falschem Stand zu handeln; auf Wunsch kommt zusätzlich eine Meldung (siehe „Benachrichtigungen“).
* **Was die KI sieht, ist festgehalten** (`data/ai_surface.json`): Anweisungen, Werkzeug-Beschreibungen, harte Regeln und Aktienliste als Fingerabdruck. Ändert sich eines davon, schlagen Datenprüfung und Test an und die Sim-Jobs halten an, bis du es bewusst mit `python backend/safety.py surface-update` bestätigst (z. B. bei einer neuen Prompt-Version). Die Simulation ist die Bewertungsgrundlage und soll sich nie nebenbei ändern, auch nicht durch das Echtgeld-Depot.
* **Wie die Sim-KI aufgerufen wird, ist auch festgehalten** (`tests/sim_call_hashes.json`, nur Prüfsummen): Startbefehl, Eingabe, Umgebung, MCP-Werkzeuge und die Felder von `sim_status`/`sim_candidates`. Prüfen: `.venv/bin/python -W ignore -m unittest tests.test_sim_call tests.test_real_history`. Dieser Test braucht dein Handelsprofil. Die lesbare Fassung für den Vergleich liegt in `data/sim_aufruf_referenz.json`. Nur nach einer gewollten Änderung am Agenten: `.venv/bin/python -m tests.sim_call write`.
* **Eine ungültige Zahl legt keine Seite mehr lahm:** NaN/Infinity aus Datenquellen werden in der API zu `null`, die Antwort trägt den Header `X-Depotlive-Sanitized` (der Smoke-Test meldet es als Hinweis).
* **Handy:** ein Import vom PC wird abgebrochen, wenn er deutlich weniger Daten enthält als auf dem Handy; die vorige Fassung bleibt eine Generation lang erhalten (`/api/backup/restore-previous`).

**Algorithmus oder Simulation ändern**
1. Vorher `./depotlive.sh check` (Tests, Datenprüfung, Smoke-Test des laufenden Servers).
2. Ändern. Regeln im laufenden Lauf nur mit `simulation.change_rules(...)`, nie über einen neuen Lauf.
3. `./depotlive.sh restart`: prüft zuerst Syntax, Handelsprofil, Import und alle Tests und startet **nicht** neu, wenn etwas fehlschlägt. Danach Sicherung, Neustart und Smoke-Test über alle GET-Endpunkte.
4. Der **Referenz-Replay** (`data/sim_golden.json`) hält fest, wie der Code jeden bisherigen Sim-Eintrag auswertet. Ändert eine Code-Änderung ein altes Ergebnis, schlägt `tests/test_real_history.py` fehl und die Sim-Jobs halten an. Gewollt? Dann `.venv/bin/python backend/safety.py golden-update`, sonst die Änderung zurücknehmen. Solange alles übereinstimmt, wächst der Referenzstand mit dem Protokoll automatisch mit.

**Wenn doch etwas schiefgeht**
```bash
.venv/bin/python backend/safety.py list                 # Sicherungen mit Positionen/Umsätzen
./depotlive.sh stop
.venv/bin/python backend/safety.py restore depot-<Zeitstempel>-<Grund>.db   # sichert den aktuellen Stand vorher als vor-restore
./depotlive.sh start
```
Die Sicherungen und die zweite Datenbank liegen auf derselben Platte wie das Original. Gegen einen Plattenausfall hilft nur eine Kopie von `data/backups/` an einen anderen Ort.

Tests: `.venv/bin/python -m unittest discover -s tests -t .` (offline, arbeiten auf einer Wegwerf-Datenbank; nur der Referenz-Replay liest die echten Sim-Daten, lesend). Sie benutzen das erfundene Profil in `tests/profil/`; Tests, die dein echtes Profil brauchen, überspringen sich ohne es.
