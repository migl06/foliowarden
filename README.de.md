# FolioWarden

FolioWarden ist ein quelloffener (Open Source) Depot-Tracker für Aktien und ETFs auf deinem eigenen Rechner, für Privatanleger, die KI-Agenten nur in selbst gesetzten Grenzen an ihr Depot lassen wollen. Für Linux und Android.

[English](README.md) · Deutsch · [Datenschutz](#datenschutz-wo-liegen-deine-daten-und-wer-kann-sie-lesen) · [Installieren](#depot-tracker-unter-linux-installieren)

<img src="site/img/de-tour.webp" alt="Kurzfilm von FolioWarden mit erfundenen Daten: das Dashboard, eine Karte wird verschoben, die Positionsliste und die Simulation" width="800">

> [!WARNING]
> **Keine Anlageberatung.** Nichts, was FolioWarden zeigt, ist eine Empfehlung, auf die du dich verlassen solltest. Wer damit mit
> echtem Geld handelt, tut das auf eigenes Risiko. Das Projekt gehört zu keiner Bank und keinem Broker.

> [!NOTE]
> Frühe Software, noch ohne Veröffentlichung.

## Was kann FolioWarden?

**[Dein Depot verfolgen](#wie-verfolge-ich-mein-depot)**: Positionen, Verlauf, Dividenden und Steuern an einem Ort.

<img src="site/img/de-dashboard.png" alt="Depot-Dashboard mit Wert, Gewinn, Verlauf und Vergleich mit einem Index" width="800">

**[Eine KI mit Rechten lesen lassen](#was-darf-eine-ki-sehen)**: Von Haus aus aus, nur lesend, je KI ein Token.

<img src="site/img/de-ai-access.png" alt="Formular, das festlegt, welche Bereiche eine neue KI sehen darf, mit oder ohne Beträge und bis wann" width="520">

**[Einen KI-Agenten mit Spielgeld testen](#kann-eine-ki-für-mich-handeln)**: Nach deinen Regeln, neben einer Vergleichsgruppe ohne KI.

<img src="site/img/de-simulation.png" alt="Simulation, die einen KI-Agenten mit einem Regel-Depot ohne KI, dem eigenen Depot und einem Index-ETF vergleicht" width="650">

**[Deinen Broker anbinden](#welche-broker-und-dokumente-werden-unterstützt)**: Mit Plugins, oder PDF-Abrechnungen hochladen.

<img src="site/img/de-plugins.png" alt="Plugin-Shop mit sechs erfundenen Brokern, als geprüft oder ungeprüft gekennzeichnet" width="800">

Alle Bilder zeigen erfundene Daten, auch die Broker.

## Depot-Tracker unter Linux installieren

Für Linux mit systemd (getestet auf Arch Linux). Nötig: `git`, Python ab 3.12, Node ab 22.13, `curl`, `xdg-open` und ein
entsperrter Schlüsselbund mit Secret-Service-Schnittstelle (GNOME Keyring, KWallet oder KeePassXC), in dem der Schlüssel zu
deinen Daten liegt. Unter Debian und Ubuntu zusätzlich `python3-venv`; ihr eigenes Paket `nodejs` kann älter sein.

```bash
git clone https://github.com/migl06/foliowarden.git
cd foliowarden
./foliowarden.sh install --dry-run   # zeigt alles, ändert nichts
./foliowarden.sh install             # zeigt, fragt und richtet ein
```

`install` legt die Python-Umgebung an, baut die Oberfläche und schreibt Benutzerdienste, Menüeintrag und Symbol. Es schaltet
keinen Zeitplan ein und braucht keine Administratorrechte. Danach **FolioWarden** im Anwendungsmenü öffnen oder `./foliowarden.sh`
ausführen. Die App läuft unter `http://foliowarden.localhost:8642`, mit einem Chromium-artigen Browser in einem eigenen Fenster.
Beim ersten Start zeigt sie einen Wiederherstellungscode: Schreib ihn auf. `./foliowarden.sh uninstall` nimmt die Einrichtung
zurück und fasst deine Daten nie an. Der Datenordner und einige andere technische Namen heißen weiter `depotlive`, wie die App
früher. `install` übernimmt auch eine Einrichtung unter diesem Namen.

**Ausprobieren mit erfundenem Depot** (kein Konto, nichts von dir; nach `install`):

```bash
.venv/bin/python backend/demo.py --home ~/depotlive-demo      # neuer oder leerer Ordner
DEPOTLIVE_HOME=~/depotlive-demo DEPOTLIVE_PORT=8643 ./start.sh
```

Dann <http://localhost:8643> öffnen. Vergleichswerte wie DAX oder MSCI World kommen weiter aus dem Netz. Der Demo-Ordner ist
nicht verschlüsselt.

**Ohne Dienste zu installieren:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # nur für Broker-Plugins am PC
cd frontend && npm ci && npm run build && cd ..
./start.sh                                          # http://localhost:8642
```

### Android-App herunterladen

> [!NOTE]
> **Noch kein Release.** Bisher gibt es nichts herunterzuladen. Bis dahin
> [baust du die App selbst](docs/development.md#building-the-android-app) (Englisch).

Für Android ab Version 8 (auf Android 8 selbst noch nicht ausprobiert); nach dem Installieren [mit dem PC koppeln](docs/phone-sync.md) (Englisch).

Ab dem ersten Release liegen auf der [Release-Seite](https://github.com/migl06/foliowarden/releases) eine signierte
`foliowarden-<version>.apk` und `SHA256SUMS`. Lege beide in einen Ordner und prüfe die Datei mit `sha256sum -c SHA256SUMS`,
bevor du sie installierst. Eine selbst gebaute App hat eine andere Signatur: Speichere darin eine Sicherung und deinstalliere
sie vorher.

## Wie verfolge ich mein Depot?

**Positionen**

<img src="site/img/de-positions.png" alt="Liste der Aktienpositionen mit Stückzahl, Kurs und Gewinn" width="800">

**Verteilung**

<img src="site/img/de-structure.png" alt="Verteilung des Depots nach Branchen mit Prüfung der Streuung" width="800">

**Handy**

<img src="site/img/de-phone.png" alt="Depotübersicht in Handybreite" width="280">

- **Depot:** Positionen, Umsätze, Verlauf, Verteilung, Dividenden, Steuern (deutsches Recht), Watchlisten und Alarme.
- **Dein Dashboard:** Karten wählen, verschieben, in der Größe ändern. Vergleich mit jeder Aktie, jedem ETF, Index oder festem Zins.
- **Benachrichtigungen:** von Haus aus aus; jede Art und ihr Weg einzeln wählbar (App, System, ntfy).
- **Handy:** Die Android-App rechnet selbst und gleicht sich Ende-zu-Ende verschlüsselt mit dem PC ab, ohne offene Ports.
- **Sprachen:** Deutsch, Englisch, Französisch und Spanisch (die letzten beiden maschinell übersetzt), in der App und in den
  Terminal-Meldungen von Installation, Start und Prüfungen.

[Die App bedienen](docs/usage.md) (Englisch)

## Welche Broker und Dokumente werden unterstützt?

Die App enthält selbst keinen Broker. Unter **Sync → Bank oder Broker verbinden** installierst du ein Plugin für deinen, falls es eines
gibt, am PC und am Handy. Die Liste der Plugins kommt von GitHub. Der Shop zeigt, was ein Plugin liest, mit welchen Servern es spricht und ob es jemand geprüft hat. Plugins sind
inoffiziell. Sie laufen offen als Automatisierung, ein Broker kann sie also ablehnen, und sie können ausfallen, wenn er seine
Seiten ändert. [So funktionieren Plugins](docs/plugins.md) (Englisch).

Wertpapierabrechnungen lassen sich auch als PDF einlesen. Vergleiche das Ergebnis mit deinem Broker.

## Was darf eine KI sehen?

- **KI-Zugang über MCP** (Model Context Protocol): von Haus aus aus. Jede KI bekommt ein eigenes Token mit gewählten Bereichen,
  Ablaufdatum und auf Wunsch nur Prozenten. Nur lesen. [Mehr](docs/ai-access.md). Was eine KI so liest, geht an den Anbieter
  dieser KI.
- **Fragen ans Depot** und **KI-Karten im Dashboard** (am PC, mit angemeldetem [Claude Code](https://claude.com/claude-code) oder
  eigenem API-Schlüssel für OpenRouter oder einen anderen Anbieter im OpenAI-Format, oder mit Codex CLI, Gemini CLI oder einem
  eigenen Befehl; diese drei sind ab Werk aus und könnten deine Dateien lesen,
  [mehr](docs/usage.md#other-programs-codex-gemini-own-command)). Bei Fragen gehen die dafür nötigen Werte
  an das Modell. Für die KI-Karten werden keine Werte gesendet, außer du erlaubst es in den
  Einstellungen. Der Schalter nennt den Empfänger und geht aus, wenn du den Anbieter wechselst. Beides lässt sich unter „Einstellungen → KI“ abschalten.

Diese Rechte begrenzen, was eine KI **über MCP** bekommt. Eine KI, die auf deinem Rechner Dateien lesen oder Befehle ausführen
darf, halten sie nicht auf.

## Kann eine KI für mich handeln?

Nur mit Spielgeld. Ein Agent handelt in einem Spielgeld-Depot nach Regeln, die du selbst schreibst, daneben eine Vergleichsgruppe
ohne KI. Strategie, Regeln und Aktienliste sind nicht enthalten, ohne vollständiges Profil wird nicht gehandelt. Er braucht Claude
Code. [Mehr](docs/simulation.md)

**Handelsprofil:** Regeln, Aktienliste und Anweisung an den Agenten gehören dir und liegen im Ordner `profil/` im Datenordner, nie
im Code. Für das erste Profil gibt es in der App ein Formular. [Felder und Timer](docs/simulation.md#trading-profile)

**Echtes Geld** ist heute nicht nutzbar. Die Schutzmechanismen für so einen Lauf sind da (erst Trockenlauf, Limits je Order und
Tag, Not-Aus), aber **ein Broker-Adapter ist nicht enthalten**, und mit einer echten Bank ist nichts getestet.

## Datenschutz: wo liegen deine Daten, und wer kann sie lesen?

Dein Depot liegt auf deinem Rechner und, wenn du es koppelst, auf deinem Handy. Es gibt keinen FolioWarden-Server und kein Konto.
Der Server lauscht nur auf `localhost`. PIN und TAN werden nicht gespeichert.

### Was ist am PC verschlüsselt?

- **Datenbank und Sicherungen:** in einem neuen Datenordner verschlüsselt (SQLCipher, AES-256). Der Schlüssel liegt im
  Schlüsselbund des Systems.
- **Dateien:** Zugangsdaten (Schlüssel für den Handy-Abgleich, dein KI-API-Schlüssel, die Einrichtung für Echtgeld-Orders),
  hochgeladene PDFs und die Protokolle der KI-Runden sind ebenfalls verschlüsselt (AES-256-GCM).
- **Ältere Datenordner** bleiben unverschlüsselt, bis du `./foliowarden.sh encrypt` ausführst. Alte unverschlüsselte Sicherungen
  bleiben, bis du sie mit `./foliowarden.sh encryption delete-plain` löschst.
- **Wiederherstellungscode:** Die App zeigt ihn beim ersten Start. Er öffnet eine zweite Kopie des Schlüssels, für einen neuen
  Rechner oder einen verlorenen Schlüsselbund. Ohne Schlüsselbund und Code sind die Daten nicht lesbar.

### Was ist am Handy und auf dem Weg dorthin verschlüsselt?

- **Handy:** Datenbank der App, ihr Schlüssel für den Abgleich und der Stand des Widgets sind verschlüsselt (AES-256-GCM). Den
  Schlüssel schützt der Android Keystore. Einen Wiederherstellungscode gibt es am Handy nicht: Du koppelst neu mit dem PC.
- **Abgleich zwischen PC und Handy:** Ende-zu-Ende verschlüsselt über [iroh](https://www.iroh.computer). Nur von dir gekoppelte
  Handys werden angenommen. Ein Relay-Server leitet die Daten unter Umständen weiter; er kann sie nicht lesen, sieht aber, dass
  sich deine Geräte verbinden.

### Kann ich die App mit einem Passwort sperren?

Ja, am PC und unabhängig davon am Handy („Einstellungen → Sicherheit“). Das ist freiwillig und von Haus aus aus. Die App sperrt
dann beim Start und nach der gewählten Zeit ohne Bedienung. Am Handy kannst du zusätzlich Fingerabdruck oder Gesicht erlauben (ab Android 10).
Das Passwort hält Leute ab, die vor deinem offenen Rechner oder entsperrten Handy sitzen; es ist keine zweite Verschlüsselung.

### Was ist nicht verschlüsselt?

- Dein Handelsprofil (`profil/`), weil du es von Hand bearbeitest.
- Am PC: Ansichtseinstellungen (darunter Suchverlauf, von Plugins gemerkte Anmeldenamen und der Entwurf des Profil-Formulars),
  gespeicherte Kurse (sie zeigen, welche Aktien du angesehen hast), installierte Plugins, einige Einstellungsdateien und die
  Namen der PDFs.
- Am Handy: Ansichtseinstellungen.
- Jeder Export und jede Datei aus „Sicherung speichern“.
- Das Beispieldepot.

### Wovor schützt die Verschlüsselung nicht?

- **Vor keinem Programm, das unter deinem Benutzer läuft**, auch nicht vor einer KI, die Dateien lesen oder Befehle ausführen
  darf: Es kann den offenen Schlüsselbund oder die laufende App fragen und kommt an alles, mit oder ohne Passwort.
- Ohne Passwort (Standard) antwortet die lokale Adresse der App jedem Programm auf deinem Rechner.
- Ohne bestätigten Wiederherstellungscode setzt `./foliowarden.sh password reset` in einem Terminal das Passwort ohne Nachweis neu.

Verschlüsselung und Sperren sind neu: Sie sind automatisch mit Ersatz für Schlüsselbund und Android Keystore getestet, noch nicht
auf vielen echten Geräten, und niemand Unabhängiges hat sie geprüft.

### Was verlässt meinen Rechner?

Abfragen nach Kursen, Logos und Diagrammen gehen an fremde Dienste; diese sehen, nach welchen Wertpapieren gefragt wird. Plugins
sprechen mit deinem Broker. KI-Funktionen senden dem Modell, was sie brauchen, und Benachrichtigungen gehen nur an ntfy, wenn du
es einschaltest. [SECURITY.md](SECURITY.md#what-goes-out) (Englisch) nennt jedes Ziel.

Sicherheitslücken bitte privat melden, wie in [SECURITY.md](SECURITY.md) beschrieben.

## Fragen

### Mit welchen Brokern funktioniert es?

Mit denen, für die es ein [Plugin](#welche-broker-und-dokumente-werden-unterstützt) gibt. PDF-Abrechnungen kannst du auch
hochladen.

### Handelt die KI mit echtem Geld?

Nein. Der KI-Agent handelt mit Spielgeld. Der KI-Zugang über MCP ist nur lesend. Ein Broker-Adapter für echte Orders ist nicht
enthalten.

### Ist es kostenlos und Open Source?

Ja. Es gibt keine Bezahlversion. Die App ist quelloffen unter der [GNU AGPL 3.0 oder neuer](LICENSE).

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

### Was ist geplant?

Nichts davon ist gebaut:

- Zugriff von außerhalb des Rechners, auch für KI-Dienste: ein eigener Server mit HTTPS und Anmeldung
- Weitere Broker-Plugins
- Freie Wahl des KI-Modells für den Agenten
- Den PC vom Handy aus steuern
- Downloads mit Versionen, auch der Android-App

## Mitmachen

Fehlerberichte und Ideen sind willkommen. Pull Requests von anderen werden noch nicht übernommen:
[CONTRIBUTING.md](CONTRIBUTING.md) ·
[Verhaltensregeln](CODE_OF_CONDUCT.md) · [Änderungen](CHANGELOG.md). **Nie Depot- oder Zugangsdaten posten.**

## Lizenz

Die App steht unter der [GNU AGPL 3.0 oder neuer](LICENSE). Die Lizenzen dessen, woraus sie gebaut ist, stehen in der App unter
„Einstellungen“ → „Lizenzen“.
