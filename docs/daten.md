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
./foliowarden.sh stop
.venv/bin/python backend/move_data.py --dry-run     # prüft alles, ändert nichts
.venv/bin/python backend/move_data.py               # kopiert, prüft die Kopie, schaltet erst dann um
./foliowarden.sh start
```
Das Skript bricht ab, solange noch ein Programm die Daten benutzt (auch ein MCP-Server in einer offenen KI-Sitzung). Der alte Stand bleibt als `data-alt-<Zeit>/` und `pdf_uploads-alt-<Zeit>/` im Projekt. An der Stelle von `data/` liegt danach eine kleine Textdatei, damit nichts aus Versehen dort eine leere Datenbank anlegt.
**Zurück:** Server stoppen, `~/.local/share/depotlive` umbenennen, die Textdatei `data` löschen und die beiden alten Ordner zurückbenennen. Was seit dem Umzug dazukam, liegt dann nur im umbenannten Ordner.

## Verschlüsselung

**Neue Datenordner** sind verschlüsselt (SQLCipher, AES-256): `depot.db`, ihre Kopie, die Sicherungen, `mcp_access.db` und `broker_orders.db`. **Vorhandene unverschlüsselte Ordner bleiben, wie sie sind**, auch nach einem Update, bis du sie selbst umstellst (unten). Dazu kommen einzelne Dateien daneben (AES-256-GCM): `ai_provider.json`, `device_sync.json`, `broker_live.json`, die PDFs in `pdf_uploads/` und die Protokolle in `sim_agent/` und `sim_agent_live/`. Unverschlüsselt bleiben `profil/` (du bearbeitest es von Hand), die Not-Aus-Datei `KILL_LIVE` (sie wirkt ohne Schlüssel), `app.json` und weitere Dateien, siehe [SECURITY.md](../SECURITY.md#where-data-lives). Ein Beispieldepot (`demo.py`) ist es auch nicht.

* **Schlüssel:** zufällig, je Datenordner ein eigener. Er liegt im Schlüsselbund des Systems (Secret Service: GNOME-Schlüsselbund, KWallet, KeePassXC). `datakey.json` neben der Datenbank nennt nur den Eintrag. Jeder Prozess holt den Schlüssel selbst.
* **Wiederherstellungscode:** Die App zeigt ihn nach dem ersten Start einmal. Er öffnet eine zweite, verschlüsselte Kopie des Schlüssels in `datakey.json`, zum Beispiel auf einem neuen Rechner. Solange du ihn nicht bestätigt hast, bietet die App bei jedem Öffnen einen neuen an; der vorige gilt dann nicht mehr. Einen neuen Code machst du unter „Einstellungen → Verschlüsselung“ oder mit `./foliowarden.sh encryption new-code`; der bisherige gilt, bis der neue bestätigt ist. Ältere Kopien von `datakey.json` öffnet weiter der alte.
* **Auf einen anderen Rechner:** den ganzen Datenordner kopieren, App starten, Code eingeben. Oder nur eine Sicherung: den Ordner `backups/` kopieren (darin liegt `datakey.json`, ohne sie hilft der Code nicht), dort `safety.py restore <Datei>` ausführen und den Code eingeben. Die Daten bekommen dabei den Schlüssel des neuen Ordners, und die App bietet dafür einen neuen Code an.
* **Kein Schlüssel** (Schlüsselbund gesperrt, nicht erreichbar, Eintrag weg): Die App sagt, was zu tun ist, und legt nichts unverschlüsselt an. Hintergrund-Läufe enden mit dem Grund im Protokoll und öffnen kein Fenster.
* **Was das nicht schützt:** Ein Programm unter deinem Benutzer kann den offenen Schlüsselbund und die laufende App fragen.
* **Zurückspielen und Prüfen** gehen mit beiden Arten (`safety.py restore|check <Datei>`). Die Datenbank behält dabei ihre Art und ihren Schlüssel. Ist die verschlüsselte `depot.db` beschädigt, legt `safety.py restore` sie als `depot.db.defekt-<Zeit>` beiseite.
* **PDFs und Protokolle ansehen:** PDFs öffnest du in der App unter „Sync → Dokumente“, die Protokolle stehen bei den Runden. Andere Programme können die Dateien nicht lesen. `./foliowarden.sh encryption show <Datei> > klartext.pdf` schreibt eine unverschlüsselte Kopie. Benenne die Dateien nicht um und verschiebe sie nicht, sonst lassen sie sich nicht mehr öffnen (der alte Name hilft). PDFs, die du selbst in den Ordner legst, bleiben unverschlüsselt, bis du `encrypt` noch einmal ausführst.
* **Export** (`/api/backup/export` und „Sicherung speichern“ am Handy): immer unverschlüsselt, die Datei bzw. die App sagt das dazu.

### Passwort für die App am PC

Freiwillig und von Haus aus aus: „Einstellungen → Sicherheit → Passwort verlangen“. Die App fragt dann bei jedem Start danach und nach der gewählten Zeit ohne Klick, Taste oder Scrollen (1, 5, 15, 30 oder 60 Minuten, oder nur beim Start). Das automatische Aktualisieren zählt nicht. „Jetzt sperren“ sperrt alle offenen Fenster.

* **Was es schützt:** vor Leuten an deinem offenen Rechner. Nicht vor Programmen unter deinem Benutzer und nicht vor jemandem, der hier ein Terminal bedient.
* **Was weiterläuft:** KI-Runden, Stops, Abgleich mit dem Handy, Benachrichtigungen und der KI-Zugang mit eigenem Token. Solange ein Passwort eingerichtet ist, nennen Benachrichtigungen außerhalb der App keine Beträge.
* **Abruf beim Broker:** Er hält die App bis zu 10 Minuten offen, denn so lange bist du im Fenster des Brokers oder bei der TAN.
* **Falsche Versuche:** Nach dem dritten wächst die Wartezeit, bis zu 5 Minuten.
* **Vergessen:** „Passwort vergessen?“ und den Wiederherstellungscode eingeben, oder `./foliowarden.sh password reset`. Ohne bestätigten Code setzt der Befehl das Passwort ohne Nachweis neu. `./foliowarden.sh password` zeigt, ob eines eingerichtet ist, `password off` schaltet es mit dem Passwort aus.
* **Sicherungen** enthalten den Stand von damals, auch das Passwort oder dass keines eingerichtet war.

### Am Handy

Die Android-App verschlüsselt ihre Datenbank, ihren Schlüssel für den Abgleich und den Stand des Widgets (AES-256-GCM). Den Datenschlüssel schützt ein nicht auslesbarer Schlüssel im Android Keystore. Einen Wiederherstellungscode gibt es dort nicht, denn der PC hat die Daten.

* **Daten früherer Versionen** bleiben lesbar und werden beim nächsten Speichern verschlüsselt, jeder Wert für sich.
* **Gesperrter Bildschirm:** Widget, Abgleich und Alarme laufen weiter.
* **Schlüssel weg:** Die App sagt es beim Öffnen und löscht von sich aus nichts. Erst das Handy neu starten. Hilft das nicht, „Neu anfangen“ wählen und neu koppeln. Verloren ist, was nur auf dem Handy war.
* **Unverschlüsselt** bleiben Ansichtseinstellungen wie der Suchverlauf und gespeicherte Exporte.

### Passwort für die App am Handy

Freiwillig und von Haus aus aus, mit derselben Auswahl wie am PC: „Einstellungen → Sicherheit → Passwort verlangen“. Es gilt nur auf diesem Handy, wird nicht abgeglichen und steht in keiner Sicherung. Ab Android 10 kannst du dazu Fingerabdruck oder Gesicht erlauben, das Passwort gilt weiterhin.

* **Wann gesperrt wird:** bei jedem Öffnen der App und nach der gewählten Zeit ohne Bedienung. Sie läuft auch im Hintergrund und bei ausgeschaltetem Bildschirm. Ein Abruf beim Broker hält die App bis zu 10 Minuten offen.
* **Solange ein Passwort eingerichtet ist,** zeigt das Widget „Gesperrt“, Benachrichtigungen nennen keine Beträge, und Bildschirmfotos und die Vorschau in den zuletzt benutzten Apps sind aus.
* **Was weiterläuft:** Abgleich, Alarme und Benachrichtigungen.
* **Was es schützt:** vor Leuten, die dein entsperrtes Handy in der Hand haben. Wer seinen Fingerabdruck auf dem Handy einrichten kann, kommt damit auch in die App, wenn du das erlaubt hast.
* **Vergessen:** „Passwort vergessen?“ löscht alle Daten der App auf dem Handy, dann koppelst du neu. Was nur auf dem Handy war, ist weg.

### Vorhandene Daten verschlüsseln

```bash
./foliowarden.sh install                    # einmal nach dem Update, holt fehlende Pakete
./foliowarden.sh encrypt                    # stellt um
./foliowarden.sh encryption                 # zeigt den Stand und alte unverschlüsselte Kopien
./foliowarden.sh encryption delete-plain    # löscht diese Kopien, fragt vorher
./foliowarden.sh decrypt                    # macht die Verschlüsselung rückgängig
```

Vorher Stift und Papier bereitlegen und KI-Sitzungen mit MCP-Zugang schließen. `encrypt` hält die App und ihre Zeitpläne an und startet sie danach wieder. Läuft gerade eine KI-Runde, bricht es ab.

1. Neue Sicherung, auch von `mcp_access.db` und `broker_orders.db`, und Prüfung.
2. Neue Dateien im Ordner `umstellung/`. Jede Tabelle wird Zeile für Zeile mit dem Original verglichen, dazu die Prüfsummen-Kette der Simulation.
3. Der Wiederherstellungscode erscheint, du tippst ihn von deiner Notiz ab.
4. Erst jetzt nehmen die neuen Dateien den Platz der alten ein, `depot.db` zuerst.
5. Danach die einzelnen Dateien, eine nach der anderen: neu schreiben, von der Platte zurücklesen, vergleichen, ersetzen. Von ihnen bleibt keine unverschlüsselte Kopie liegen. Beim Rückweg stoppt eine beschädigte Datei alles, bevor sich etwas ändert.

Bis Schritt 4 ändert ein Abbruch nichts, auch kein Stromausfall. Danach wird jede Datei in einem Schritt ersetzt. Bricht es dazwischen ab, sind manche Dateien verschlüsselt und andere noch nicht. Die App arbeitet damit weiter, und derselbe Befehl macht den Rest.

**Was unverschlüsselt übrig bleibt:** Die alten Sicherungen bleiben liegen, auch die Rotation löscht sie nicht. Löschen geht erst mit bestätigtem Code und einer fehlerfrei lesbaren verschlüsselten Sicherung. Ordner `data-alt-<Zeit>/` von einem Umzug zeigt die App nur an. Andere Kopien kennt sie nicht: Snapshots oder Sicherungen des Home-Ordners, Cloud-Ordner, USB-Sticks. Auf SSDs können gelöschte Daten noch eine Weile lesbar sein.

Nach `decrypt` sind neue Sicherungen unverschlüsselt. Die verschlüsselten bleiben lesbar, ihr Schlüssel bleibt im Schlüsselbund und `datakey.json` in `backups/`.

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
* **Zweite Datenbank** (`data/depot-kopie.db`): wird mit jeder Sicherung auf den neuesten Stand gebracht, außer die Sicherung ist „verdächtig“. Ist `depot.db` kaputt oder weg: `./foliowarden.sh stop`, dann `python backend/safety.py restore <Datenordner>/depot-kopie.db`.
* **Broker-Abgleich ist atomar** (`database.replace_positions`): entweder die ganze neue Positionsliste oder gar keine Änderung. Eine leere Antwort des Brokers löscht nichts. `clear_all_positions` verlangt `confirm=True`.
* **Prüfung** (`/api/health`, rotes Banner in der App, `./foliowarden.sh check`): SQLite-Integrität, Prüfsummen-Kette des Sim-Protokolls, jede frühere Sicherung muss noch Teil des Protokolls sein (so fällt auch ein abgeschnittenes Protokoll auf), Positionen/Umsätze nicht plötzlich weg, und der **Referenz-Replay** (siehe unten). Bei Befund sind die automatischen Sim-Jobs (`sim_watch`, KI-Runde) angehalten, statt auf falschem Stand zu handeln; auf Wunsch kommt zusätzlich eine Meldung (siehe „Benachrichtigungen“).
* **Was die KI sieht, ist festgehalten** (`data/ai_surface.json`): Anweisungen, Werkzeug-Beschreibungen, harte Regeln und Aktienliste als Fingerabdruck. Ändert sich eines davon, schlagen Datenprüfung und Test an und die Sim-Jobs halten an, bis du es bewusst mit `python backend/safety.py surface-update` bestätigst (z. B. bei einer neuen Prompt-Version). Die Simulation ist die Bewertungsgrundlage und soll sich nie nebenbei ändern, auch nicht durch das Echtgeld-Depot.
* **Wie die Sim-KI aufgerufen wird, ist auch festgehalten** (`tests/sim_call_hashes.json`, nur Prüfsummen): Startbefehl, Eingabe, Umgebung, MCP-Werkzeuge und die Felder von `sim_status`/`sim_candidates`. Prüfen: `.venv/bin/python -W ignore -m unittest tests.test_sim_call tests.test_real_history`. Dieser Test braucht dein Handelsprofil. Die lesbare Fassung für den Vergleich liegt in `data/sim_aufruf_referenz.json`. Nur nach einer gewollten Änderung am Agenten: `.venv/bin/python -m tests.sim_call write`.
* **Eine ungültige Zahl legt keine Seite mehr lahm:** NaN/Infinity aus Datenquellen werden in der API zu `null`, die Antwort trägt den Header `X-Depotlive-Sanitized` (der Smoke-Test meldet es als Hinweis).
* **Handy:** ein Import vom PC wird abgebrochen, wenn er deutlich weniger Daten enthält als auf dem Handy; die vorige Fassung bleibt eine Generation lang erhalten (`/api/backup/restore-previous`).

**Algorithmus oder Simulation ändern**
1. Vorher `./foliowarden.sh check` (Tests, Datenprüfung, Smoke-Test des laufenden Servers).
2. Ändern. Regeln im laufenden Lauf nur mit `simulation.change_rules(...)`, nie über einen neuen Lauf.
3. `./foliowarden.sh restart`: prüft zuerst Syntax, Handelsprofil, Import und alle Tests und startet **nicht** neu, wenn etwas fehlschlägt. Danach Sicherung, Neustart und Smoke-Test über alle GET-Endpunkte.
4. Der **Referenz-Replay** (`data/sim_golden.json`) hält fest, wie der Code jeden bisherigen Sim-Eintrag auswertet. Ändert eine Code-Änderung ein altes Ergebnis, schlägt `tests/test_real_history.py` fehl und die Sim-Jobs halten an. Gewollt? Dann `.venv/bin/python backend/safety.py golden-update`, sonst die Änderung zurücknehmen. Solange alles übereinstimmt, wächst der Referenzstand mit dem Protokoll automatisch mit.

**Wenn doch etwas schiefgeht**
```bash
.venv/bin/python backend/safety.py list                 # Sicherungen mit Positionen/Umsätzen
./foliowarden.sh stop
.venv/bin/python backend/safety.py restore depot-<Zeitstempel>-<Grund>.db   # sichert den aktuellen Stand vorher als vor-restore
./foliowarden.sh start
```
Die Sicherungen und die zweite Datenbank liegen auf derselben Platte wie das Original. Gegen einen Plattenausfall hilft nur eine Kopie von `data/backups/` an einen anderen Ort.

Tests: `.venv/bin/python -m unittest discover -s tests -t .` (offline, arbeiten auf einer Wegwerf-Datenbank; nur der Referenz-Replay liest die echten Sim-Daten, lesend). Sie benutzen das erfundene Profil in `tests/profil/`; Tests, die dein echtes Profil brauchen, überspringen sich ohne es.
