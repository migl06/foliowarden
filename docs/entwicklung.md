# Entwicklung

Zurück zur [Übersicht](../README.de.md).

## Android-App bauen

Nötig sind JDK 21 und das Android-SDK (Plattform 36); sein Pfad steht in `ANDROID_HOME` oder `android/local.properties`.

```bash
cd frontend && npm ci && npm run build && cd ..
npm ci
npx cap sync android
cd android && ./gradlew assembleDebug    # app/build/outputs/apk/debug/app-debug.apk
```

## Name der App

Der sichtbare Name steht in `frontend/src/appname.json`. Umstellen:

```bash
python3 tools/rename_app.py "Neuer Name"            # Vorschau
python3 tools/rename_app.py "Neuer Name" --apply
```

Das ändert auch Manifeste, Dienst-Beschreibungen, Dokumente und die Projektseite. Technische Kennungen (`foliowarden.sh`, die
Dienste, `depotlive`, Android-`appId`, `DEPOTLIVE_*`) bleiben, sonst gingen Installationen und Handy-Kopplungen verloren. Danach Bilder neu erzeugen,
bauen und testen.

## Tests und Prüfungen

```bash
.venv/bin/python -W ignore -m unittest discover -s tests -t .
cd frontend && npm run build && npx oxlint src && cd ..
python3 tools/privacy_check.py --all
```

Ablauf für Beiträge: [CONTRIBUTING.md](../CONTRIBUTING.md). Texte und Sprachen: [uebersetzen.md](uebersetzen.md).

## Suche nach privaten Daten

`tools/privacy_check.py` sucht nach Schlüsseln, Tokens, IBANs, E-Mail-Adressen, Telefonnummern, Heimordner-Pfaden und, in Commit-Texten, nach KI-Vermerken. Treffer nennen Datei, Zeile und Art, nie den gefundenen Text.

Vor jedem Commit prüfen lassen (einmal je Klon einschalten; derselbe Hook entfernt auch KI-Vermerke aus dem Commit-Text, Regeln dazu in `AGENTS.md`):

```bash
git config core.hooksPath .githooks
```

```bash
python3 tools/privacy_check.py             # vorgemerkte Änderungen
python3 tools/privacy_check.py --all       # alle Dateien
python3 tools/privacy_check.py --history --report funde.txt   # jede alte Version, Commit-Texte, Autoren
```

Eigene Suchwörter (Name, Benutzername, Kontonummern, Depotwerte) kommen in `privat_woerter.txt` im Datenordner, eines je Zeile. Dazu liest die Suche `profil/suchliste.txt`, falls vorhanden. Beide Dateien gehören nie ins Repo; fehlen sie, laufen nur die allgemeinen Muster. `funde.txt` ebenfalls außerhalb des Repos oder im Datenordner ablegen.

Grenzen: Bilder, PDFs und andere Binärdateien werden nicht gelesen. Ein erfundenes Beispiel, das anschlägt, bekommt `privacy-ok` in dieselbe Zeile (gilt nicht für die eigenen Suchwörter). Auf GitHub läuft die Suche bei jeder Änderung mit den allgemeinen Mustern, dazu Tests und Frontend-Bau.

## Projektstruktur

```
foliowarden/
├── backend/
│   ├── main.py          # FastAPI Server & REST-Endpunkte
│   ├── database.py      # SQLite-Verwaltung (Bestände, Buchungen, Logs)
│   ├── dbaccess.py      # Einziger Zugang zur Datenbankdatei, verschlüsselt (SQLCipher) oder nicht
│   ├── datakey.py       # Schlüssel der Datenbanken im Schlüsselbund, Wiederherstellungscode; key_page.py ist die Seite ohne Schlüssel
│   ├── market_data.py   # Live-Kursabfrage (Yahoo Finance / XETRA in EUR)
│   ├── history.py       # Depotverlauf & Handelsstatistik
│   ├── plugins.py       # Plugin-Shop: Liste, Installation, Prüfsumme; plugin_run.py führt die Schritte eines Abrufs aus
│   ├── rulebook.py      # Liest und prüft das private Handelsprofil (Regeln, Aktienliste, Anweisung)
│   ├── profile_form.py  # Formular für das erste Profil eines neuen Nutzers
│   ├── demo.py          # Erfundenes Depot zum Ausprobieren
│   ├── paths.py         # Einzige Stelle für alle Datenpfade; move_data.py zieht data/ um
│   ├── sealed.py        # Verschlüsselte Dateien neben der Datenbank: Zugangsdaten, PDFs, KI-Protokolle
│   ├── encrypt_data.py  # vorhandene Daten verschlüsseln und zurück (foliowarden.sh encrypt|decrypt|encryption)
│   ├── safety.py        # Sicherungen, Datenprüfung, Referenz-Replay (CLI: backup|check|list|restore|golden-update)
│   ├── broker.py        # Ausführung: Durchreich-Broker (Sim) und Echtgeld-Broker mit Schutz; broker_adapters/ für die Bank
│   ├── dashboards.py    # Dashboards je Depot: Format, Grenzen, Umzug vom alten Layout
│   ├── ki_dashboard.py  # KI-Dashboard: Datenkatalog, Prüfung und Berechnung der Karten
│   ├── ai_provider.py   # Eigener KI-Anbieter im OpenAI-Format für Fragen und KI-Dashboard, mit Schlüssel
│   ├── mcp_share.py     # KI-Zugang: MCP-Server für andere KIs; mcp_access.py verwaltet Freigaben, mcp_data.py liefert die Zahlen
│   ├── smoke.py         # Smoke-Test aller GET-Endpunkte des laufenden Servers
│   └── scheduler.py     # Background-Worker für Abruf-Intervalle
├── frontend/
│   ├── src/             # React 19 Frontend mit Tailwind CSS & Lucide Icons
│   ├── dist/            # Produktionsfertiges Web-Bundle
│   └── public/          # PWA Manifest & App-Icons
├── example_profile/     # Neutrale Anweisung für den KI-Agenten eines neuen Profils
├── android/             # Android-App; DataKey.java hält den Schlüssel der Handy-Daten, frontend/src/local/vault.js benutzt ihn; AppLock.java ist das freiwillige Passwort
├── tools/               # Suche nach privaten Daten (privacy_check.py), Schutz gegen KI-Vermerke (ai_notes.py)
├── .githooks/           # Dieselbe Suche vor jedem Commit
├── tests/               # Offline-Tests (unittest) für Sicherungen, Sim-Protokoll, Referenz-Replay
├── data/                # Datenordner älterer Installationen, sonst ~/.local/share/depotlive/
│   ├── depot.db         # Lokale SQLite-Datenbank
│   ├── profil/          # Dein Handelsprofil (privat)
│   ├── backups/         # automatische Sicherungen
│   └── sim_golden.json  # Referenz-Replay des Sim-Protokolls
├── pdf_uploads/postbox/ # Heruntergeladene Postbox-Dokumente
├── systemd/             # Vorlagen der Dienste für ./foliowarden.sh install
├── site/                # Projektseite (GitHub Pages, nur von Hand gestartet); Bilder aus tools/site_images.py
├── foliowarden.sh       # Starten, Stoppen, Prüfen, Einrichten; depotlive.sh leitet nur weiter
├── start.sh             # Schnellstart-Skript
└── requirements.txt     # Python Abhängigkeiten
```
