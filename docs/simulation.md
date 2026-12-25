# Simulation und Echtgeld

Zurück zur [Übersicht](../README.de.md). **Keine Anlageberatung.** Wer mit echtem Geld handelt, tut das auf eigenes Risiko.

## Handelsprofil

Die App bringt keine eigene Handelsstrategie mit. Regeln, Aktienliste und die Anweisung an den KI-Agenten sind privat und liegen im Ordner `profil/` im Datenordner, nie im Code. **Ohne vollständiges Profil wird nicht gehandelt:** Start, Käufe, Verkäufe und alle Sim-Jobs halten an und sagen, was fehlt. Der Rest der App läuft normal weiter, auch frühere Läufe bleiben sichtbar.

| Datei | Inhalt |
|---|---|
| `rules.json` | Regeln eines Laufs (`run`), Rechenwerte der Simulation und Uhrzeit der Runde (`engine`), Regeln der Vergleichsgruppe ohne KI (`control_group`). Freiwillig: Schwellen für Hinweise zum echten Depot (`advisor`, `backtest`, `swing_signal`, `depot_check`) und für die Anzeige (`view`) |
| `universe.json` | erlaubte Aktien, Vergleichs-ETF, ISINs für Kurse von Tradegate |
| `known_stocks.json` | optional: Namensteil → Symbol, ISIN und Name, damit der Abgleich mit musterbroker Aktien schneller erkennt |
| `prompt.md`, `prompts/` | Anweisung an den KI-Agenten, frühere Fassungen |
| `texts.json` | Auftrag je Runde, Vorspann für den Echtgeld-Lauf, Erklärungen im Reiter „KI-Agent“ (`guide`) |

* **In der App anlegen:** Gibt es noch kein Profil, zeigt das Konto „Simulation“ ein Formular: ein Feld je Regel mit erlaubtem Bereich, Aktien über die Suche, keine voreingestellten Werte. Die Anweisung an den KI-Agenten beginnt als neutraler Text aus `example_profile/`. Die App ändert ein vorhandenes Profil nie, spätere Änderungen machst du in den Dateien. Aktien aus dem Formular haben keine Tradegate-ISIN, US-Werte werden deshalb nur zu US-Börsenzeiten gehandelt.
* **Vorlage:** `tests/profil/` ist ein vollständiges, erfundenes Beispiel (keine Empfehlung). Was jedes Feld bedeutet, steht oben in `backend/rulebook.py`.
* **Prüfen:** `.venv/bin/python backend/rulebook.py`
* Läuft eine Simulation und fehlt das Profil, startet `./depotlive.sh restart` nicht neu.
* **Timer der täglichen Runde** (die Uhrzeit kommt aus dem Profil, nach einer Änderung noch einmal ausführen):

```bash
./depotlive.sh install
systemctl --user enable --now depotlive-sim.timer
```

Ein laufender Lauf behält die Regeln, mit denen er gestartet wurde. Neue Werte im Abschnitt `run` gelten ab dem nächsten Lauf. Die Sicherungen der App enthalten nur die Datenbank, sichere den Ordner `profil/` selbst mit.

## KI-Runde, wenn der Laptop schläft

`backend/sim_wake.py` weckt den Laptop zwei Minuten vor der KI-Runde aus dem Schlafmodus, auch zugeklappt, hält ihn wach, bis sie fertig ist, und legt ihn wieder schlafen, außer jemand benutzt ihn inzwischen.

* **Nur wenn nötig:** `depotlive-wake.timer` prüft stündlich, wann die nächste Runde wirklich stattfindet (Simulation läuft, Börse offen), und stellt genau dafür einen Wecker. An Feiertagen wird nicht geweckt.
* **Ist der Laptop schon an**, passiert nichts.
* **Ohne Internet oder bei fast leerem Akku** schläft er gleich wieder. Eine verpasste Runde läuft nach, sobald der Laptop benutzt wird und noch gehandelt wird.
* **Nach einem Claude-Limit** wird er zur Wiederholung noch einmal geweckt.
* **Ganz ausgeschaltet geht es nicht:** Die Festplattenverschlüsselung fragt beim Start nach dem Passwort.

```bash
./depotlive.sh install && systemctl --user enable --now depotlive-wake.timer
systemctl --user list-timers 'depotlive-wake*'   # wann das nächste Mal geweckt wird
journalctl --user -u 'depotlive-wake*'          # was beim Wecken passiert ist
systemctl --user disable --now depotlive-wake.timer && systemctl --user stop 'depotlive-wake-*.timer'    # ausschalten
```

## Echtgeld-Anbindung (vorbereitet, noch ohne Bank)

**Ein eigener Lauf des KI-Agenten mit echtem Geld, gleiche Regeln, nichts am Sim-Lauf geändert.** Das Echtgeld-Depot ist ein drittes Buch `live` (eigene Tabelle, eigene Prüfsummen-Kette, eigene Läufe, eigenes Geld) und hat mit der Simulation nichts zu tun außer den Regeln. Der KI-Agent läuft dort ein zweites Mal, mit denselben Werkzeugen, derselben Anweisung und denselben harten Regeln, trifft aber seine eigenen Entscheidungen. Beide Depots sind unabhängig voneinander; jedes hat seinen eigenen Einsatz.

* **Was der Agent liest:** für die Simulation exakt `prompt.md` aus deinem Handelsprofil, nichts hinzugefügt (ein Test prüft das Byte für Byte). Für den Echtgeld-Lauf dieselbe Datei, mit einem einzigen vorangestellten Absatz (`live_preamble` in `texts.json` des Profils), der sagt, was wahr ist: dieser Lauf handelt mit echtem Geld, „Sim-Depot“ und „Spielgeld“ im folgenden Text meinen hier das Echtgeld-Depot. Dem Agenten zu sagen, echtes Geld sei Spielgeld, baue ich nicht ein. Wer den Absatz ändern will, ändert nur diesen Text, der Rest der Anweisung bleibt für beide Läufe derselbe.
* **Ablauf:** `sim_watch.py` startet die tägliche Runde des Echtgeld-Laufs ab der Uhrzeit aus dem Profil (ein Versuch pro Tag), wiederholt sie nach einem Claude-Limit und startet Extra-Runden für Positionen in der Zielzone, jeweils losgelöst von den Runden der Simulation. Eigene Statuswerte (`…_live`), eigene Logs (`data/sim_agent_live/`). Die MCP-Werkzeuge des Laufs arbeiten über `DEPOTLIVE_SIM_BOOK=live` auf dem Echtgeld-Buch. Von Hand: `python backend/sim_agent.py --book live --manual` oder „Runde jetzt starten“ im Echtgeld-Konto.
* **Beschriftung:** in der App steht für dieses Konto überall Echtgeld (Konto-Menü „Echtgeld · KI-Agent“, Kopfzeile rot, Regeln, Banner). Der Tab existiert schon vor der Bankanbindung und zeigt dann eine Leer-Ansicht.
* **Schutz:** Einrichten und Freigeben nur von Hand in der Shell, Start immer im **Trockenlauf** (Orders werden protokolliert, nichts gesendet), Limits pro Order / pro Tag / Orders pro Tag, Not-Aus-Datei `data/KILL_LIVE`, Write-ahead-Log aller Orders in `data/broker_orders.db`. Jede gesendete Order muss einen Protokolleintrag haben und das Broker-Konto zum Protokoll passen, sonst schlägt die Datenprüfung an und die Sim-Jobs halten an. Beim Start eines Echtgeld-Laufs gibst du den Einsatz an; er wird gegen das freie Guthaben beim Broker geprüft. Die Echtgeld-Ansicht wird nie automatisch wiederhergestellt.
* **Stops liegen beim Broker:** ein Kauf schickt den Schutz-Stop gleich mit, ausgelöste Stops kommen als Ausführung zurück und werden als Verkauf gebucht.
* **Gleiche Regeln heißt auch gleiche Zahlen:** Mindestorder, Höchstanteil pro Aktie usw. gelten unabhängig vom Einsatz. Bei einem kleinen Einsatz passen dadurch nur wenige Positionen hinein.

```bash
python backend/broker.py setup --adapter <name> --max-order <€> --max-daily <€> --max-orders <Anzahl>   # Trockenlauf
./depotlive.sh restart                       # Konto „Echtgeld · KI-Agent“ zeigt dann „Echtgeld-Lauf starten“
python backend/broker.py go-live             # erst nach erfolgreichem Trockenlauf; verlangt eine Bestätigungsphrase
python backend/broker.py kill | resume | status | orders | back-to-dry | remove
```

**Was noch fehlt (bewusst, weil es von der Bank abhängt):** ein **Adapter** für deinen Broker, `backend/broker_adapters/<name>.py` (Vertrag in `broker_adapters/__init__.py`: `place_order`, `set_stop`, `poll_fills`, `account`). Erst gegen ein Demo- oder Paper-Konto des Brokers testen. Im Projekt wird Beispielbank per FinTS bisher nur zum Lesen der Bestände benutzt. Getestet ist alles mit einem Fake-Adapter (`tests/test_broker.py`, `tests/test_live_agent.py`), nicht mit einer echten Bank und nicht mit einem echten `claude`-Aufruf für den Echtgeld-Lauf.
