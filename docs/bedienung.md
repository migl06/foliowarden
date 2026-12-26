# Bedienung

Zurück zur [Übersicht](../README.de.md).

## App starten

**Einrichten (ein Befehl):**

```bash
./foliowarden.sh install --dry-run   # zeigt alles, ändert nichts
./foliowarden.sh install             # zeigt, fragt und richtet ein
./foliowarden.sh uninstall           # nimmt genau das wieder zurück, nie Daten
```

`install` legt bei Bedarf die Python-Umgebung an und baut die Oberfläche, schreibt die systemd-Benutzerdienste (Vorlagen in `systemd/`), den Menüeintrag und das Symbol. Fehlende Programme nennt es mit dem Installationsbefehl (nötig: Python ab 3.12, Node ab 22, `curl`, `xdg-open`, systemd). Eingeschaltet wird nichts, Vorhandenes wird vorher gesichert (`~/.local/state/depotlive-install/`). Nach dem Verschieben des Ordners oder einem Update einfach noch einmal ausführen.

**Umstieg von `depotlive`:** Skript, Dienste, Menüeintrag und Symbol hießen früher `depotlive`. `./foliowarden.sh install` löst sie ab, `--dry-run` zeigt vorher jeden Schritt. Erst gehen alle alten Zeitpläne aus, dann die neuen an, und nur die, die vorher an waren. Läuft gerade eine KI-Runde, ändert `install` nichts und bittet dich, später wiederzukommen. Bis dahin arbeitet die alte Einrichtung weiter. Eigene Ergänzungen (`systemctl --user edit`) kommen mit. `depotlive.sh` leitet weiter, der Datenordner `~/.local/share/depotlive` und die Variablen `DEPOTLIVE_*` bleiben. Alte Meldungen findest du weiter mit `journalctl --user -u 'depotlive*'`. `uninstall` entfernt beides; Dateien, die nicht von `install` stammten, liegen danach wieder da, aber ausgeschaltet.

**Ohne Terminal:** Im Anwendungsmenü auf **FolioWarden** klicken. Der Server startet im Hintergrund und die App öffnet sich unter **http://foliowarden.localhost:8642**, in einem eigenen Fenster ohne Adressleiste, wenn ein Chromium-artiger Browser da ist, sonst im Standardbrowser. Ist das Fenster bzw. der letzte Tab zu, beendet sich der Server nach ca. 20 Sekunden von selbst (Rechtsklick → „Beenden“ geht sofort).

**Adresse und Fenster** stellst du unter „Einstellungen → Adresse und Fenster“ ein oder mit `./foliowarden.sh address meins.localhost` und `./foliowarden.sh window app|browser`.

* Namen auf `.localhost` zeigen ohne Einrichtung auf den eigenen Rechner. Jeder andere Name braucht zuerst die Zeile `127.0.0.1 name` in `/etc/hosts` (Administratorrechte), sonst nimmt die App ihn nicht an.
* Der Port bleibt in der Adresse; Port 80 gäbe es nur mit Administratorrechten.
* Der Server lauscht nur auf dem eigenen Rechner und nimmt nur `localhost`, `127.0.0.1` und den eingestellten Namen an.
* Wer die Seite unter `localhost` oder `127.0.0.1` öffnet, landet beim eingestellten Namen. Wurden die Ansichten noch nicht kopiert, geschieht das vorher.
* Der Browser speichert Ansichten je Adresse. Eine Kopie davon liegt im Datenordner (`browser.json`), darum gehen sie bei neuem Namen oder Browser nicht verloren. Beim ersten Start nach dem Update öffnet sich dafür einmal der Standardbrowser unter `localhost` und wechselt dann zur neuen Adresse.

Per Kommandozeile: `./foliowarden.sh [open|start|stop|restart|status]`, zum Entwickeln mit Auto-Reload: `./start.sh`.

Alternativ manuell:
```bash
source .venv/bin/activate
cd backend
python3 -m uvicorn main:app --host 127.0.0.1 --port 8642 --reload
```

## Zwischen den Depots wechseln

Oben links wählst du das Depot. Jedes öffnet beim ersten Besuch das Dashboard ganz oben; kehrst du zurück, bist du wieder beim Reiter und an der Stelle, an der du zuletzt warst. Das gilt, bis du die App neu lädst.

## Dashboards je Depot

Jedes Depot hat im Reiter „Dashboard“ eigene Dashboards, oben als Reihe von Tabs. „+“ legt ein neues an (leer, vom Standard oder als Kopie). Das Menü am offenen Tab (oder ein Rechtsklick auf einen Tab) benennt um, dupliziert, verschiebt nach links oder rechts und löscht; eines bleibt immer. Welcher Tab offen ist, merkt sich die App je Depot.

Normale Karten und KI-Karten stehen im selben Raster, auch gemeinsam in Gruppen. Im Normalbetrieb ist jede Zeile gefüllt, ihre Karten sind gleich hoch, und nichts lässt sich verschieben. Die letzten Schritte nimmt der Pfeil oben rechts zurück.

### Bearbeiten

Der **Stift** am Ende der Tab-Reihe öffnet das Bearbeiten:

* **Verschieben:** Karte ziehen (mit dem Finger an der Überschrift), Gruppen an ihrer Überschrift. Ein gestrichelter Platz zeigt, wo sie landet.
* **Größe:** an der Ecke unten rechts ziehen. Die Breite rastet in Vierteln ein, die Höhe in Schritten von 40 Pixeln; sie ist die Mindesthöhe. Doppelklick: Höhe wieder nach Inhalt.
* **✕** entfernt die Karte, das **Zahnrad** (nur bei Karten mit Einstellungen) ändert ihre Darstellung.
* **Leiste unten:** „+ Karte“ (alle Karten und fertigen KI-Bausteine nach Themen, mit Suche), „Gruppe“, „Rückgängig“, „Standard wiederherstellen“ (nur das offene Dashboard, mit Rückfrage), „Abbrechen“ (Stand von vor dem Bearbeiten) und „Fertig“.
* **Tastatur:** Auf dem Griff links neben der Überschrift verschieben die Pfeiltasten, auf der Ecke ändern sie die Größe.

Gespeichert wird bei „Fertig“. Wer währenddessen das Depot oder den Reiter wechselt oder die Seite schließt, speichert damit ebenfalls. Nach „Fertig“ nimmt ein Schritt zurück das ganze Bearbeiten zurück. Am Handy ist es eine Liste: Reihenfolge, Einstellungen, Entfernen, Hinzufügen.

Echtgeld behält das bisherige Layout; die früheren KI-Dashboards sind dort weitere Tabs. Die anderen Depots beginnen mit ihrem eigenen Standard. Am Handy zeigt das erste Dashboard die gewohnte Startseite, weitere wählst du oben; KI-Karten gibt es nur am PC. Nach einem Abgleich gilt am Handy der Stand vom PC.

## Vergleiche

Womit das Depot verglichen wird, ist eine Liste, die du in der App unter „Vergleich hinzufügen“ änderst: Aktie, ETF oder Index über die Suche, ein fester Zinssatz oder eine Vorlage (Tagesgeld, Inflation, Immobilien, Gold …). Umbenennen, sortieren, ausblenden, entfernen. PC und Handy gleichen die Liste ab.

Neu beginnt man mit MSCI World und Tagesgeld. Wer schon vorher Umsätze oder eine Simulation hatte, behält alle bisherigen Vergleiche und Karten. Die Vorlagen stehen in `frontend/src/comparisons.json`. Der Vergleichsindex einer laufenden Simulation gehört zu ihren Regeln und ändert sich nicht.

## Depots vergleichen

Die Karte zeigt jedes Depot, das Daten hat (Echtgeld, KI-Agent, Algorithmus, das Echtgeld-Depot des KI-Agenten), dazu den Vergleichsindex der Simulation. „Gemeinsamer Zeitraum“ beginnt an dem Tag, ab dem alle gezeigten Depots Daten haben, also mit dem jüngsten.

Jedes Depot trägt in der Karte und in der Depot-Auswahl ein Schild „Simulation“ oder „Echt“, änderbar unter **Einstellungen → Depot-Schilder**. Es ist reine Anzeige: Keine Order, Sperre oder Warnung hängt daran (die Echtgeld-Hinweise bleiben immer sichtbar), und keine KI erfährt davon. PC und Handy gleichen die Wahl ab.

## Einstellungen

Sie liegen hinter dem Zahnrad oben rechts, am Handy unter „Mehr“, und sind aus jedem Depot erreichbar: Benachrichtigungen, Überraschungen, Depot-Schilder, Sprache, am PC auch KI sowie Adresse und Fenster. Unter „Sync“ bleiben Broker, Handy-Abgleich bzw. Sicherung und der Kursabruf.

## Benachrichtigungen

Von Haus aus ist alles aus. Unter **Einstellungen → Benachrichtigungen** lässt sich jede Art einzeln einschalten (Kaufsignale, Gewichtung, Quartalszahlen, Tagesbewegung, Marktumfeld, Broker-Abruf, eigene Alarme, KI-Runde fertig oder fehlgeschlagen, Datensicherheit), je mit eigenem Weg: in der App (Glocke), System oder Handy über ntfy. Ist alles aus, gibt es keine Glocke und keine Analyse im Hintergrund. Die Warnungen zur Datensicherheit in der App lassen sich nicht abschalten.

Beim ersten Start nach der Umstellung werden die früheren Einstellungen gemerkt (`notify_before`) und alles ausgeschaltet. Eigene Alarme bleiben erhalten; ein Tipp auf ihre Glocke schaltet sie wieder an. PC und Handy gleichen die Wahl ab, die neuere gewinnt.

## Sprache

Deutsch, Englisch, Französisch und Spanisch (die letzten beiden maschinell übersetzt), nach der Sprache des Browsers oder umstellbar unter **Einstellungen → Sprache**. Eine Sprache ergänzen oder Texte umstellen: [docs/uebersetzen.md](uebersetzen.md).

## Kleine Überraschungen

Beim ersten Öffnen am Tag zeigt jedes Depot (echtes Depot, die beiden Simulationen und das Echtgeld-Depot des Agenten) mit seinem eigenen Verlauf, was am letzten abgeschlossenen Handelstag passiert ist: eine Animation über den ganzen Bildschirm, die nach ein paar Sekunden von selbst verschwindet (Antippen oder Esc beendet sie sofort), und danach ein Banner. Treffen mehrere Ereignisse zu, gehört die Animation dem größten, das Banner nennt bis zu zwei weitere.

- Gewinne: bester Tag überhaupt, im Monat oder in der Woche; neuer Höchststand oder runde Marke beim Gewinn; zurück auf dem Höchststand nach mindestens 20 Handelstagen darunter; stärkste 5 Tage; Rebound (ein Tag holt eine deutliche Verlustserie wieder auf); Gewinnserie ab 5 Tagen; bester Monat.
- Verluste: größter Tagesverlust, schwächster Tag im Monat oder in der Woche; größter Verlust in 5 Tagen; tiefster Rückgang vom Höchststand; Verlustserie ab 5 Tagen.

Solange die App offen ist, sieht sie alle fünf Minuten nach, ob **heute** schon etwas passiert ist: bester oder schwächster Tag bisher, neuer Höchststand, runde Marke, Rebound, Wende ins Plus oder Minus und die größte Schwankung zwischen Tief und Hoch seit etwa einem Monat (aus stündlichen Kursen). Das ist der Stand im Moment, der Tag kann noch anders enden. Jedes Ereignis erscheint je Depot nur einmal, egal ob am PC oder am Handy. Die Einstellungen gelten für alle Depots; eine beendete Simulation meldet nichts. Bei geschlossener App kommt keine Push-Nachricht.

Ein- und Auszahlungen zählen nicht. „Überhaupt“ gibt es erst ab 20 Handelstagen. Jedes Ereignis lässt sich einzeln unter „Einstellungen → Überraschungen“ abschalten und dort mit erfundenen Zahlen ausprobieren. Wer im System weniger Bewegung eingestellt hat, sieht nur die Karte ohne Animation.

Ganz unten im Dashboard steht jeden Tag ein Spruch rund ums Geld (`frontend/src/sprueche.json`). Die Sprüche sind Zitate bekannter Leute (Buffett, Kostolany, Franklin, Mark Twain …), jedes mit Quelle. Englische Sprüche gibt es auch auf Deutsch, Französisch und Spanisch, als „übersetzt“ gekennzeichnet. Darunter steht, von wem er ist. Die Sprüche lassen sich dort ebenfalls abschalten und um eigene ergänzen.

## KI: Fragen (nur am PC)

Unten in der Mitte schwebt der Knopf **KI** (mit dem Pfeil daneben zu einem runden Knopf wegklappbar). Er wächst zu einem Fenster über dem Inhalt mit zwei Arten: **Fragen** (rund) und **Dashboard ändern** (eckig, siehe unten). Bei „Fragen“ fragst du in Worten („Wann war mein schlechtester Tag?“, „Warum wurde X verkauft?“). Das Fenster bleibt beim Wechsel der Seite offen, lässt sich in der Größe ändern und rechts anheften; beides merkt sich der Browser. Rechts angeheftet rückt die Seite zur Seite. Enter sendet, Umschalt+Enter macht eine neue Zeile.

Auf und zu geht es nur durch dich: Ein Klick auf den Knopf oder Strg+K öffnet, Strg+K oder Esc schließt. Wird eine Antwort fertig, während es zu ist, zeigt der Knopf das nur an. Das Gespräch bleibt bis zum Neuladen der Seite.

Die Antwort weiß, in welchem Depot und Reiter du bist, liest aber alle Depots samt Regeln und Runden. Darunter stehen die Zeilen, auf denen sie beruht; „Zeig mir“ springt an die Stelle und rahmt sie ein, das Fenster schrumpft solange zu einem kleinen Feld mit „Zurück zur Antwort“.

* Anders als beim KI-Dashboard **bekommt das Modell hier Werte** (nur die, die es für die Frage abruft).
* Wer keine KI in der App will, schaltet sie unter „Einstellungen → KI“ ab: Knopf, Strg+K und Dashboard-Wünsche verschwinden. Von Haus aus ist sie an.
* Es liest nur (`backend/ki_chat.py`, `backend/kichat_mcp.py`) und hat nichts mit dem Agenten der Simulation zu tun.
* Mit Claude Code zählt jede Frage auf dasselbe Claude-Limit wie dessen Handelsrunden.
* Welches Modell antwortet, steht unter „Einstellungen → KI“ (siehe [Modell und Anbieter](#modell-und-anbieter-wählen-nur-am-pc)).
* „Abbrechen“ blendet die Frage nur aus: Sie läuft im Hintergrund zu Ende und zählt trotzdem.

## Dashboard mit Worten ändern, KI-Karten (nur am PC)

Auf einem Dashboard wählst du im KI-Fenster **Dashboard ändern** und sagst in Worten, was sich am offenen Dashboard ändern soll („Nimm die Termine weg und zeig oben die Gewinne nach Branche“). Solange diese Art offen ist, läuft ein Lichtstrahl um die Karten. Jedes Dashboard merkt sich seine eigenen Wünsche, beim Wechsel wechselt der Inhalt mit; auf anderen Seiten ist die Art ausgegraut. Ein leeres Dashboard bietet Beispiele und Bausteine gleich auf der Seite an; über „+“ → „Mit einem Wunsch (KI)“ beginnst du ein neues. Die KI kann die normalen Karten der App hinzufügen, entfernen, verschieben, in der Größe ändern und einstellen und eigene Karten aus deinen Daten zusammenstellen. Dabei bekommt sie nur Kartentypen, Titel, Einstellungen zur Auswahl und Feldnamen, nie Werte aus dem Depot; der Server lehnt alles ab, was nicht auf seiner Liste steht.

* **Erst die Vorschau:** Neue, geänderte und verschobene Karten sind markiert, entfernte blass mit Hinweis. Unten stehen „Übernehmen“, „Weiter anpassen“ (ein weiterer Wunsch auf Basis der Vorschau) und „Verwerfen“. Gespeichert wird nur bei „Übernehmen“; danach nimmt der Pfeil oben rechts es zurück.
* **Nichts geht still verloren:** Die Vorschau bleibt beim Wechsel von Tab, Depot oder Reiter stehen (ein blauer Punkt am Tab erinnert daran), und vor dem Schließen der Seite fragt der Browser. Während die KI arbeitet, bricht „Abbrechen“ die Anfrage ab.
* **Gruppen** fassen Karten in einem Rahmen zusammen, der sich beim Bearbeiten als Ganzes verschieben und wieder auflösen lässt. Woher eine KI-Karte ihre Zahlen nimmt (Echtgeld, Sim …), steht in ihr selbst, egal in welchem Depot sie liegt; liest sie ein anderes Depot als das offene, trägt sie zusätzlich das Schild „Echt“ oder „Simulation“.

* **Alle Daten:** Außer Depot, Verlauf und Watchlist kann die KI auch Steuern und Kosten, Hinweise und Alarme, Bestandsprüfung, Kaufkandidaten, Rücktest, Analysten- und Swing-Radar und alle Sim-Depots auf Karten bringen. Deren Felder fragt sie erst bei Bedarf ab; dann dauert die Antwort etwas länger.
* **Schnell:** Fertige Bausteine und Vorlagen kommen ohne KI sofort. Die KI nennt nur den passenden Baustein oder beschreibt eine neue Karte, statt etwas zu programmieren.
* **Nichts Erfundenes:** Die KI sieht keine Beträge und schreibt keine. `backend/ki_dashboard.py` prüft jede Karte gegen den Datenkatalog und rechnet die Werte selbst aus. Fehlen Daten für einen Wunsch, steht das im KI-Fenster.
* **Voraussetzung:** Claude Code ist auf dem PC angemeldet, oder ein eigener Anbieter ist eingetragen. Mit der Simulation haben die KI-Karten nichts zu tun, sie lesen nur.

## Modell und Anbieter wählen (nur am PC)

Unter **Einstellungen → KI → Modell je Aufgabe** steht, wer Fragen beantwortet und Dashboards ändert:

* **Claude Code:** wie bisher, mit einem Claude-Modell je Aufgabe.
* **Eigener API-Schlüssel:** jeder Anbieter im OpenAI-Format. OpenRouter ist vorausgefüllt; es gehen auch OpenAI (`https://api.openai.com/v1`), Gemini (`https://generativelanguage.googleapis.com/v1beta/openai`) oder ein lokales Modell mit Ollama (`http://localhost:11434/v1`, ohne Schlüssel). Je Aufgabe trägst du die Kennung des Modells ein, so wie sie beim Anbieter steht.

**Testen** prüft Adresse, Schlüssel und beide Modelle mit erfundenen Angaben. Für Fragen muss das Modell Werkzeuge benutzen können, für beide Aufgaben ein festes Antwortformat einhalten; nicht jedes kann das.

Bei Fragen gehen Depotwerte an den gewählten Anbieter. Der Schlüssel liegt in `ai_provider.json` im Datenordner, nur für deinen Benutzer lesbar und [verschlüsselt, wenn der Ordner es ist](daten.md#verschlüsselung). Er kommt weder in die Sicherungen der App noch aufs Handy. Wechselst du die Adresse zu einem anderen Server, musst du ihn neu eingeben. Die Simulation bleibt immer bei Claude.

## Mit dem Smartphone synchronisieren (Android)

Die Handy-App (noch [selbst zu bauen](entwicklung.md#android-app-bauen)) rechnet selbstständig auf dem Handy und braucht den PC nur zum Abgleich.
Der Tab **Echtgeld · KI-Agent** ist auch auf dem Handy da, aber nur als Ansicht: Sobald am PC ein Broker angebunden ist, kommt der Lauf beim Abgleich mit. Starten, Beenden und Runden gehen nur am PC.

**Anleitung zum Koppeln und Abgleichen: [HANDY-SYNC.md](../HANDY-SYNC.md)**

Technik: Der Server lauscht **nur auf `localhost`**. Der Abgleich läuft getrennt davon über [iroh](https://www.iroh.computer)
(`backend/device_sync.py`, Gegenstück `IrohSync.kt`): Ende-zu-Ende verschlüsseltes QUIC, adressiert über den öffentlichen
Schlüssel, ohne Portfreigabe. Angenommen werden nur gekoppelte Handys. Solange keines gekoppelt ist, startet iroh nicht.
