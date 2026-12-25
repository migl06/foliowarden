# Übersetzen

FolioWarden gibt es auf Deutsch, Englisch, Französisch und Spanisch. Französisch und Spanisch sind maschinell übersetzt und in der Auswahl so gekennzeichnet
(`MACHINE` in `Sync.jsx`; wer eine Sprache geprüft hat, nimmt sie dort heraus). Alle Texte stehen in einer Datei pro Sprache in `frontend/src/locales/`.
Oberfläche, Server und Handy-App lesen dieselben Dateien. Fehlt ein Text in einer Sprache, erscheint Englisch, nie der Schlüssel.

Welche Sprache gilt: die Wahl unter „Einstellungen → Sprache“, sonst die erste Sprache des Browsers bzw. Geräts, sonst Englisch. Jedes Gerät hat seine eigene
Wahl, sie wird nicht abgeglichen. Wer die App vor den Sprachen schon benutzt hat, behält beim ersten Start Deutsch (`i18n.migrate`).

## Eine Sprache ergänzen

1. `frontend/src/locales/en.json` als z. B. `it.json` kopieren und nur die Werte übersetzen. Schlüssel, `{Platzhalter}` und `<b>…</b>` bleiben.
2. `_meta` oben anpassen: Name, `locale` (`it-IT`) und die Schreibweise von Zahlen, Datum, Prozent und Euro, so wie der Browser sie
   schreibt (geschützte Leerzeichen als normale). Der Test vergleicht beide.
3. In `frontend/src/locales/index.js` die Sprache an beiden Stellen eintragen. In der Auswahl erscheint sie dann von selbst.
4. Mehrzahl: Texte mit `{"one": …, "other": …}` richten sich nach `{n}`. Braucht die Sprache weitere Formen (`few`, `many`), kommen sie dazu. Die
   Oberfläche kennt die Regeln, für den Server ergänzt man sie in `_plural` in `backend/i18n.py`.
5. Android, freiwillig: `android/app/src/main/res/values-it/strings.xml` nach dem Muster von `values-de`. Das sind nur die Texte vor dem ersten Start,
   danach schickt die App dem Widget ihre eigenen.
6. Prüfen: `.venv/bin/python -W ignore -m unittest tests.test_i18n` und `cd frontend && npm run build`, danach alle Ansichten im Browser (unten).

## Texte im Code

**Oberfläche** (`i18n.js`, `lang.jsx`):

| Zweck | So |
|---|---|
| Text | `t('targets.title')` |
| mit Werten | `t('targets.of_ten', { n: 7 })`, im Text `{n} von 10` |
| mit Fettdruck oder Link im Satz | `<Rich k="x.y" vars={{ … }} link={(s) => <a …>{s}</a>} />`, im Text `<b>…</b>` oder `<link>…</link>` |
| Text, der gespeichert oder erst später gezeigt wird | `msg('x.y', { … })`, beim Anzeigen `tx(…)` |
| Euro, Zahl, Prozent, Datum | `eur`, `signedEur`, `num`, `pct`, `share` aus `utils.js`; `date(wert, 'short')`, `fmtDate(wert, optionen)`, `locale()` aus `i18n.js` |
| deutscher Name, der eine Kennung ist | `term('sector', name)`, ebenso `country`, `region` |
| gespeicherter Vorgabe-Name, den der Nutzer ändern darf | `preset('schlüssel', name)` |
| fertiger Text der eingefrorenen Simulation | `frozen(text)` aus `frozen.js` |
| deutscher Text der Aktienanalyse (den auch die KI liest) | `marketText(text)` aus `market_texts.js` |

Werte dürfen einen Typ haben und werden dann erst beim Anzeigen geschrieben: `{ eur: 12.5 }`, `{ pct: 3.1, s: true }` (mit Vorzeichen), `{ n: 1200, d: 0 }`,
`{ date: '2026-11-05' }`, `{ term: ['sector', 'Energie'] }` oder ein weiteres `msg(…)`.

**Server** (`backend/i18n.py`) hat dieselben Namen:

- `t("err.x", n=3)` für alles, was sofort als Antwort hinausgeht (Fehler, Hinweise).
- `msg("sync.x", n=3)` für alles, was im Speicher bleibt (Zustand eines Abrufs, zwischengespeicherte Analysen). Es liest sich wie ein normaler Text, und
  `fresh(daten)` schreibt es bei der Ausgabe in der heutigen Sprache neu. `main.py` tut das bereits für die Antworten. Achtung: `msg(…) + "…"`,
  f-Strings, `.strip()` und JSON machen daraus einen gewöhnlichen Text. Also als Wert in ein größeres `msg` stecken.
- Was in die Datenbank kommt, bekommt den lesbaren Text und daneben `as_data(…)`, wie bei den Meldungen (`data.i18n`, gelesen von `localized`).
- `euro`, `percent`, `number`, `day`, `term` wie in der Oberfläche. `for_model(…)` hängt an Anfragen von Fragen-Chat und KI-Dashboard die Antwortsprache an.

**Regeln**

- Den Namen der App nie ausschreiben: `{app}` setzt ihn ein (`APP` in `i18n.js`, `appinfo.NAME` im Server).
- Schlüssel: `bereich.kurz_auf_englisch`, der Bereich ist meist die Datei (`tax.`, `chart.`). Für Wörter wie „Speichern“ zuerst in `common.*` nachsehen.
- Ganze Sätze übersetzen, nie aus Stücken zusammensetzen. Einzahl und Mehrzahl über `one`/`other`, nicht über `n === 1 ? …`.
- Nie auf einen angezeigten Text vergleichen. Entweder auf eine Kennung oder, wenn der Server nur Text schickt, auf `t('derselbe.schluessel')`.
- `t()` nie beim Laden einer Datei aufrufen (`const X = [t('…')]`), sonst bleibt die Sprache vom Start stehen. Stattdessen Funktion oder Getter
  (`get label() { return t('…'); }`). In `useMemo` und `useEffect` mit fertigen Texten gehört `getLang()` zu den Abhängigkeiten.
- Lokale Variablen namens `t` vorher umbenennen, sie verdecken die Funktion.
- `backend/*` und `frontend/src/local/*` rechnen dasselbe. Beide Seiten nehmen dieselben Schlüssel und werden zusammen umgestellt.
- Englisch: kurz und einfach, Überschriften klein („Cash account“).

## Was deutsch bleibt

- Alles, was die Sim-KI liest oder schreibt, und das Protokoll: `simulation.py`, `sim_agent.py`, `sim_bot.py`, `sim_watch.py`, `sim_wake.py`, `rulebook.py`,
  `market_calendar.py`, `universe.py`, `mcp_server.py`. Dort ändert sich kein Zeichen. Auch Texte aus `alert_rules.describe()` und die Auftragsfehler in
  `broker.py` landen bei einer KI. Für Menschen übersetzt erst die Anzeige: `frozen()` in der Oberfläche (ganze Sätze mit Lücken stehen in `SENTENCES` in `frozen.js`), `_round_text` in `notifications.py`.
- **Kennungen:** Branchen („Sonstige“), Länder, Regionen, Quellen („Beispielbank Direkt-Depot“), Typen („Kauf“ in Buchungen), „Nie“ als letzter Abruf und Datumsangaben
  wie `05.11.2026 14:30`. Sie stehen in der Datenbank, im Abgleich zwischen PC und Handy und in Vergleichen im Code. Übersetzt wird nur, was erscheint.
- Suchmuster für deutsche Abrechnungen und Broker-Seiten, Texte in `sync_logs`, Ausgaben im Terminal (`install.py`, `move_data.py`).

## Eine Datei umstellen

```bash
node tools/ui_texts.mjs list frontend/src/Targets.jsx > /tmp/t.txt      # nummerierte feste Texte
node tools/ui_texts.mjs apply frontend/src/Targets.jsx /tmp/spec.txt    # einsetzen, schreibt auch de.json und en.json
node tools/ui_texts.mjs format                                          # Sprachdateien einheitlich schreiben
```

In der Liste steht hinter der Nummer `=` (in jeder Sprache gleich, nichts zu tun) und in der Klammer die Zeile, mit `M`, wenn der Text außerhalb einer
Funktion steht (wird zum Getter).
Die Datei mit den Ersetzungen hat eine Zeile je Nummer:

```
1 targets.rare = rarely (fewer than 1 in 10)      neuer Schlüssel, Deutsch kommt aus dem Code, Englisch von hier
2 common.save =                                   vorhandener Schlüssel
3 -                                               bleibt, wie es ist
4 ! signedEur(x)                                  durch diesen Code ersetzen
+ targets.cases = {n} Fall // {n} Fälle | {n} case // {n} cases      zusätzlicher Schlüssel: deutsch | englisch, Einzahl // Mehrzahl
```

Danach:

1. Sätze aus mehreren JSX-Stücken von Hand zu einem Schlüssel mit `<Rich>` machen. Das Werkzeug sieht jedes Stück einzeln.
2. `toLocaleString('de-DE')`, `toFixed(…) %`, `localeCompare(…, 'de')` und selbst geschriebene Zahlenformate ersetzen.
3. Kennungen, die das Werkzeug fälschlich nennt, mit `// i18n-ok` am Zeilenende ausnehmen.
4. `npm run build`, `npx oxlint src`, `tests.test_i18n`. Danach `.venv/bin/python -m tests.test_i18n lower`: Es senkt die erlaubte Zahl fester Texte in
   `tests/i18n_baseline.json`. Sie darf nie steigen, der Test schlägt sonst an.
5. Ansehen: alle Sprachen, am PC und in 390 px Breite. Deutsch muss aussehen wie vorher.

Im Server zeigt `.venv/bin/python tools/backend_texts.py list backend/analytics.py` die Stellen, ersetzt wird von Hand.

Fertige Muster: `Dashboard.jsx` und `Glance.jsx` (Ansicht), `Sync.jsx` und `Notifications.jsx` (Einstellungen), `Comparisons.jsx` (Vorgabe-Namen),
`SimOverview.jsx` (Texte der Simulation), `backend/advisor.py` mit `local/advisor.js` (Analyse auf beiden Seiten), `backend/safety.py` (Zustand mit `msg`).

## Alle Ansichten prüfen

```bash
cd frontend && npm run build && cd ..
DEPOTLIVE_PORT=8650 .venv/bin/python tools/ui_check.py /tmp/bilder      # Ordner für Bildschirmfotos, freiwillig
```

Startet die App mit dem erfundenen Depot und einer erfundenen Simulation (ohne Internet, ohne KI), öffnet die Ansichten in jeder Sprache bei 1280
und 390 px und meldet deutsche Texte in den anderen Sprachen sowie alles, was über den Rand reicht. Braucht Playwright mit Chromium. Was die
erfundenen Daten nicht zeigen, sieht es nicht: vor allem die Analyse einer echten Aktie, Sync-Abläufe mit Broker, Antworten der KI und das Handy.

## Was noch deutsch ist

README und Anleitungen, Ausgaben im Terminal, alles aus dem eigenen Handelsprofil. Die Sprüche in `sprueche.json` haben ein Feld `sprache`; Übersetzungen nennen
im Feld `original` den englischen Text. Jeder sieht jeden Spruch einmal, in seiner Sprache, wenn es eine Übersetzung gibt.
