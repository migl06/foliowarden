# FolioWarden

FolioWarden ist ein Depot-Tracker (Portfolio-Tracker) für Aktien und ETFs, der auf deinem eigenen Rechner läuft, mit
öffentlichem Quellcode. Er ist für Privatanleger, die ihr Depot an einem Ort sehen wollen und KI-Agenten helfen lassen, ohne
ihnen freie Hand zu geben: Eine KI liest dein Depot über MCP (Model Context Protocol) nur so weit, wie du es erlaubst, oder
handelt in einem Spielgeld-Depot nach Regeln, die du schreibst, neben einer Vergleichsgruppe ohne KI. Für Linux und Android.

[English](README.md) · Deutsch

> [!WARNING]
> **Keine Anlageberatung.** Nichts, was FolioWarden zeigt, ist eine Empfehlung, auf die du dich verlassen solltest. Wer damit mit
> echtem Geld handelt, tut das auf eigenes Risiko. Das Projekt gehört zu keiner Bank und keinem Broker.

> [!NOTE]
> Frühe Software, noch ohne Veröffentlichung.

![Depot-Dashboard mit Wert, Gewinn, Verlauf und Vergleich mit Indizes, erfundenes Depot](site/img/de-dashboard.png)

| Positionen | Verteilung | Handy |
|---|---|---|
| ![Liste der Aktienpositionen mit Stückzahl, Kurs und Gewinn](site/img/de-positions.png) | ![Verteilung des Depots nach Branchen mit Prüfung der Streuung](site/img/de-structure.png) | <img src="site/img/de-phone.png" alt="Depotübersicht in Handybreite" width="200"> |

Alle Bilder zeigen das erfundene Beispieldepot.

## Depot-Tracker unter Linux installieren

Für Linux mit systemd (getestet auf Arch Linux). Nötig: `git`, Python ab 3.12, Node ab 22, `curl`, `xdg-open`.
Unter Debian und Ubuntu zusätzlich `python3-venv`.

```bash
git clone https://github.com/migl06/foliowarden.git
cd foliowarden
./depotlive.sh install --dry-run   # zeigt alles, ändert nichts
./depotlive.sh install             # zeigt, fragt und richtet ein
```

`install` legt die Python-Umgebung an, baut die Oberfläche und schreibt Benutzerdienste, Menüeintrag und Symbol. Es schaltet
keinen Zeitplan ein und braucht keine Administratorrechte. Danach **FolioWarden** im Anwendungsmenü öffnen oder `./depotlive.sh`
ausführen. Die App läuft unter `http://foliowarden.localhost:8642`, mit einem Chromium-artigen Browser in einem eigenen Fenster.
`./depotlive.sh uninstall` nimmt alles zurück und fasst deine Daten nie an. Technische Namen (das Skript `depotlive.sh`,
Datenordner, Dienste) heißen `depotlive`.

**Ausprobieren mit erfundenem Depot** (kein Konto, nichts von dir):

```bash
.venv/bin/python backend/demo.py --home ~/depotlive-demo      # neuer oder leerer Ordner
DEPOTLIVE_HOME=~/depotlive-demo DEPOTLIVE_PORT=8643 ./start.sh
```

Dann <http://localhost:8643> öffnen. Vergleichswerte wie DAX oder MSCI World kommen weiter aus dem Netz.

**Ohne Dienste zu installieren:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # nur für die Anmeldung bei musterbroker
cd frontend && npm ci && npm run build && cd ..
./start.sh                                          # http://localhost:8642
```

**Android:** Noch gibt es keinen Download. [Die App selbst bauen](docs/entwicklung.md#android-app-bauen) und dann
[mit dem PC koppeln](HANDY-SYNC.md).

## Funktionen: Aktien, ETFs, Dividenden und KI-Agenten

- **Depot:** Positionen, Umsätze, Verlauf, Verteilung, Dividenden, Steuern (deutsches Recht), Watchlisten und Alarme.
- **Dein Dashboard:** Karten wählen, verschieben, in der Größe ändern. Vergleich mit jeder Aktie, jedem ETF, Index oder festem Zins.
- **Benachrichtigungen:** von Haus aus aus; jede Art und ihr Weg einzeln wählbar (App, System, ntfy).
- **Handy:** Die Android-App rechnet selbst und gleicht sich Ende-zu-Ende verschlüsselt mit dem PC ab, ohne offene Ports.
- **KI-Zugang über MCP:** von Haus aus aus. Jede KI bekommt ein eigenes Token mit gewählten Bereichen, Ablaufdatum und auf
  Wunsch nur Prozenten. Nur lesen. [Mehr](docs/ki-zugang.md)
- **Fragen ans Depot** und **KI-Karten im Dashboard** (am PC, mit angemeldetem [Claude Code](https://claude.com/claude-code) oder
  eigenem API-Schlüssel für OpenRouter oder einen anderen Anbieter im OpenAI-Format). Bei Fragen gehen die dafür nötigen Werte
  an das Modell.
- **KI-Handel im Spielgeld-Depot:** Ein Agent handelt nach Regeln, die du selbst schreibst, daneben eine Vergleichsgruppe ohne KI.
  Strategie, Regeln und Aktienliste sind nicht enthalten. Ohne vollständiges Profil wird nicht gehandelt. [Mehr](docs/simulation.md)
- **Sprachen:** Deutsch, Englisch, Französisch und Spanisch (die letzten beiden maschinell übersetzt).

## Unterstützte Broker: Beispielbank, musterbroker, PDF-Abrechnungen

Nur lesend: Die Broker-Anbindungen geben keine Orders auf. Sie sind inoffiziell und können brechen, wenn eine Bank ihre Seiten ändert.

| Broker | Gelesen wird | Weg | Wie gut geprüft |
|---|---|---|---|
| musterbroker | Positionen, Umsätze, Postbox-Dokumente | Mobilnummer, PIN, SMS-TAN; PC: unsichtbarer Browser, Android: Browser in der App | Anmeldung am PC nur an einem nachgebauten Portal getestet; Ergebnis mit dem Broker vergleichen |
| Beispielbank | Positionen | PC: FinTS mit Freigabe in der Beispielbank-App; Android: Browser in der App | kein automatischer Test gegen die Beispielbank |
| PDF-Abrechnungen | Umsätze | Datei hochladen | für Beispielbank geschrieben; Belege von Baader Bank, Trade Republic und comdirect werden erkannt, sind aber ungetestet |

Deiner fehlt? Ein Issue „Broker request“ anlegen, ohne Kontodaten.

## Datenschutz und Sicherheit: deine Daten bleiben bei dir

- Dein Depot liegt auf deinem Rechner (und Handy). Es gibt keinen FolioWarden-Server und kein Konto.
- Der Server lauscht nur auf `localhost`. PIN und TAN werden nicht gespeichert.
- **Die Datenbank ist noch nicht verschlüsselt, und die App hat keine Anmeldung.** Jedes Programm unter deinem Benutzer, auch eine
  KI, die Dateien lesen oder Befehle ausführen darf, kommt an alles, egal was über MCP freigegeben ist.
- Kurse, Logos und Diagramme kommen von fremden Diensten; diese sehen, nach welchen Wertpapieren gefragt wird.
  [SECURITY.md](SECURITY.md) nennt, wo Daten liegen und was nach außen geht.

Sicherheitslücken bitte privat melden, wie in [SECURITY.md](SECURITY.md) beschrieben.

## Echtgeld-Anbindung

Heute nicht nutzbar. Die Schutzmechanismen für einen KI-Lauf mit echtem Geld sind da (erst Trockenlauf, Limits je Order und Tag,
Not-Aus), aber **ein Broker-Adapter ist nicht enthalten**, und mit einer echten Bank ist nichts getestet. [Mehr](docs/simulation.md)

## Handelsprofil

Regeln, Aktienliste und Anweisung an den Agenten gehören dir und liegen im Ordner `profil/` im Datenordner, nie im Code. Für das
erste Profil gibt es in der App ein Formular. [Felder und Timer](docs/simulation.md#handelsprofil)

## Kurze Antworten

### Mit welchen Brokern funktioniert es?

Beispielbank und musterbroker werden direkt gelesen, PDF-Abrechnungen kannst du hochladen. Wie gut jeder Weg geprüft ist, steht in der
Tabelle [oben](#unterstützte-broker-bank-musterbroker-pdf-abrechnungen).

### Wo liegen meine Daten?

In einem Ordner auf deinem Rechner (und nach dem Koppeln auf deinem Handy). Es gibt keinen FolioWarden-Server und kein Konto.
Verschlüsselt ist noch nichts, und manches verlässt den Rechner: Abfragen nach Kursen und Logos und, wenn du die KI-Funktionen
nutzt, die dafür nötigen Werte.

### Handelt die KI mit echtem Geld?

Nein. Der KI-Agent handelt mit Spielgeld. Der KI-Zugang über MCP ist nur lesend. Ein Broker-Adapter für echte Orders ist nicht
enthalten.

### Was ist anders als bei anderen Trackern?

Es gibt gute quelloffene Tracker, die älter und in vielem weiter sind. Laut ihren READMEs am 24.12.2026:

- [Ghostfolio](https://github.com/ghostfolio/ghostfolio) (AGPL-3.0) ist eine selbst gehostete Web-App mit PostgreSQL und
  Redis. Der MCP-Server ist experimentell und von Haus aus aus.
- [Wealthfolio](https://github.com/afadil/wealthfolio) (AGPL-3.0) speichert lokal, läuft unter Windows, macOS, Linux, iOS,
  Android und Docker, kann die Datenbank verschlüsseln und hat einen MCP-Zugang, von Haus aus aus.
- [Portfolio Performance](https://github.com/portfolio-performance/portfolio) (EPL) verfolgt und bewertet die Wertentwicklung
  eines Depots; das README nennt keine KI-Funktionen.

Bei FolioWarden geht es um die Grenzen für KI-Agenten: ein Spielgeld-Agent, der an deine Regeln gebunden ist und gegen eine
Gruppe ohne KI gemessen wird, und je KI ein eigenes Token, das auch nur Prozente zeigen kann. Versionen gibt es
noch nicht.

## Roadmap

Nichts davon ist gebaut:

- Verschlüsselung der Datenbank und der Geheimnisse, Anmeldung
- Eigener Server mit HTTPS und KI-Zugang von außerhalb des Rechners
- Erweiterungen (Broker-Anbindungen, fremde Agenten), Liste in [community/](community/README.md)
- Freie Wahl des KI-Modells für den Agenten
- Den PC vom Handy aus steuern
- Downloads mit Versionen, auch der Android-App

## Mitmachen

Fehlerberichte, Ideen und Pull Requests sind willkommen: [CONTRIBUTING.md](CONTRIBUTING.md) ·
[Verhaltensregeln](CODE_OF_CONDUCT.md) · [Änderungen](CHANGELOG.md). **Nie Depot- oder Zugangsdaten posten.**

## Lizenz

Die App steht unter der [GNU AGPL 3.0 oder neuer](LICENSE), der Baukasten für Erweiterungen in [community/](community/)
unter der [MIT-Lizenz](community/LICENSE).
