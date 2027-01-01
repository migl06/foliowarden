# Translating

FolioWarden exists in German, English, French and Spanish. French and Spanish are machine translated and marked so in the choice
(`MACHINE` in `Settings.jsx`; whoever has checked a language removes it there). All texts are in one file per language in `frontend/src/locales/`.
Interface, server and phone app read the same files. If a text is missing in a language, English appears, never the key.

Which language applies: the choice under "Settings → Language", otherwise the first language of the browser or device, otherwise English. Every device
has its own choice, it is not synced. Whoever used the app before it had languages keeps German on the first start (`i18n.migrate`).

## Adding a language

1. Copy `frontend/src/locales/en.json` to e.g. `it.json` and translate the values only. Keys, `{placeholders}` and `<b>…</b>` stay.
2. Adjust `_meta` at the top: name and `locale` (`it-IT`), the form numbers and dates have without a region. Add that tag to `TAGS` in
   `tools/regions.mjs` and run it (see "Regions").
3. Enter the language in both places in `frontend/src/locales/index.js`. It then appears in the choice by itself.
4. Plurals: texts with `{"one": …, "other": …}` follow `{n}`. If the language needs further forms (`few`, `many`), add them. The
   interface knows the rules; for the server add them to `_plural` in `backend/i18n.py`.
5. Android, optional: `android/app/src/main/res/values-it/strings.xml` after the pattern of `values-de`. These are only the texts before
   the first start, after that the app sends the widget its own.
6. Check: `.venv/bin/python -W ignore -m unittest tests.test_i18n` and `cd frontend && npm run build`, then all views in the browser (below).

## Regions

Language, region, currency and tax country are four separate choices. The region ("Settings → Language → Region", `setRegion`, `GET/POST
/api/language`) only changes how numbers, amounts, dates and times are written. It belongs to the device like the language. Values:
a country, `auto` (the country of the device, for new installations) or empty: the form the language always had, for everyone who used
the app before there was a choice.

- **The forms** are in `frontend/src/regions.json`, one entry per tag. `node tools/regions.mjs` makes them from CLDR through `Intl`; never
  edit them by hand. A new region is one more tag there. `i18n.js`, `backend/i18n.py` and `Forms.java` (widgets) all write from them, and
  `tests/test_regions.py` compares the three.
- A country without the language (English + Germany) writes as its first tag does (`de-DE`). Names of months and days stay in the language.
- Only Switzerland differs from CLDR 48 on purpose: the group is `’` (U+2019), as older versions and Swiss typesetting have it.
- Large amounts are shortened in the words of the region (`12.3L` in India); the widgets keep thousand and million.
- The server writes ordinary spaces, the interface protected ones.
- **Typed numbers**: `NumberInput` for the field, `numberOf(text)` or `readNumber(text)` to read it, `typedNumber(n)` to put a number into it.
  Never `Number(text.replace(',', '.'))`. PDF statements and broker pages keep their own rules: there the document counts.
- Times: `date(v, 'time')`, as a value `{ date: '14:05', f: 'time' }`. A German time of exchanges or rounds: `germanTime(key, '14:05')`.
- Nothing may read a formatted text again. What is stored or compared (`05.11.2026`, "Kauf", countries) is not formatted by region.
- German texts of the frozen simulation stay as they were written, whatever the region.

What else is made for Germany:

| What | Where | Stays, because / changed |
|---|---|---|
| Home exchange and prices from Tradegate | `market_data.py`, `local/market.js`, `tradingCalendar.js`, widgets | stays: the source of prices in euro while US exchanges are closed; another one is a feature of its own |
| Exchange hours in `Europe/Berlin` | `market_calendar.py`, `trading_calendar.py`, `local/simDay.js`, `WidgetDepot.java` | stays: it is the time of the exchange. Changed: rounds say "(German time)" on a device with another time |
| Chart times of the server | `market_data.py`, `history.py` | stays: the time of the PC, which is the device in nearly every case |
| TradingView chart | `StockProChart.jsx` | stays: the chart shows its time zone itself and lets one change it |
| Holidays | `trading_calendar.py`, `local/tradingCalendar.js` | stays: German, US and Swiss exchanges; they decide about the day change, not the country of the user |
| Comparisons DAX, German house prices | `comparisons.json` | stays: presets that can be removed; any index can be added by search |
| German inflation | `comparisons.json`, `Comparisons.jsx` | changed: 31 countries from the same Eurostat series. That series ends in December 2025 |
| Interest and government bonds | `local/compare.js` | stays: rates of the euro area, there is no second source yet |
| German patterns in statements, `tt.mm.jjjj` | `pdf_parser.py`, `pdfRules.json`, plugins | stays: the document counts, not the region |
| Dates, types and countries in the database | `database.py`, sync | stays: identifiers, translated only when shown |
| Examples in texts | `locales/*.json` | stays: German companies and ISINs are only examples. Changed: the example price in the stock chart |
| Tax | `docs/tax-profiles.md` | has its own choice of country |

## Texts in the code

**Terminal** (`install.py`, `safety.py`, `demo.py`, the scripts): the same `t()`. Before the app has opened the database it only reads the
language setting. The shell scripts ask with `say <key> [name=value …]`; what must be said without Python stays English.

**Interface** (`i18n.js`, `lang.jsx`):

| Purpose | Like this |
|---|---|
| text | `t('targets.title')` |
| with values | `t('targets.of_ten', { n: 7 })`, in the text `{n} of 10` |
| with bold or a link in the sentence | `<Rich k="x.y" vars={{ … }} link={(s) => <a …>{s}</a>} />`, in the text `<b>…</b>` or `<link>…</link>` |
| text that is stored or shown only later | `msg('x.y', { … })`, `tx(…)` when showing |
| euro, number, percent, date | `eur`, `signedEur`, `num`, `pct`, `share` from `utils.js`; `date(value, 'short')` for figures, `fmtDate(value, options)` with names of months, `locale()` from `i18n.js` |
| amount in the chosen currency, already converted | `money(value, ccy)`, `signedMoney`, `compactMoney` from `utils.js`; without `ccy` it is euro |
| German name that is an identifier | `term('sector', name)`, also `country`, `region` |
| stored default name the user may change | `preset('key', name)` |
| finished text of the frozen simulation | `frozen(text)` from `frozen.js` |
| German text of the stock analysis (the AI reads it too) | `marketText(text)` from `market_texts.js`, with amounts `marketText(text, row)` |

Values may have a type and are then written only when shown: `{ eur: 12.5 }`, `{ n: 12.5, c: 'CHF', d: 2 }` (an amount that keeps its currency), `{ pct: 3.1, s: true }` (with sign), `{ n: 1200, d: 0 }`,
`{ date: '2026-11-05' }`, `{ term: ['sector', 'Energie'] }` or another `msg(…)`.

**Server** (`backend/i18n.py`) has the same names:

- `t("err.x", n=3)` for everything that goes out at once as an answer (errors, notes).
- `msg("sync.x", n=3)` for everything that stays in memory (state of a sync, cached analyses). It reads like a normal text, and
  `fresh(data)` writes it again in today's language on output. `main.py` already does that for the answers. Careful: `msg(…) + "…"`,
  f-strings, `.strip()` and JSON turn it into an ordinary text. So put it as a value into a bigger `msg`.
- What goes into the database gets the readable text and beside it `as_data(…)`, as with notifications (`data.i18n`, read by `localized`).
- `euro`, `money(value, ccy)`, `percent`, `number`, `day`, `term` as in the interface. `for_model(…)` adds the answer language to requests of the question chat and AI dashboard.

**Euro or the chosen currency.** `eur` and `euro` are for what really is in euro: the simulation, real orders, everything an AI gets, and
what the user types until that is converted too. Everything else is stored in euro, converted for display and written with `money`:

- `fx.rates(ccy)` (`backend/fx.py`, `local/fx.js`) has the daily rates of the ECB: `convert(amount, day)` for a past amount, `now(amount)`
  for one of today. Convert the amounts first and calculate gain and return from them, never convert a finished gain.
- `None`/`null` means there is no rate: show the amount in euro and say so, or "–". Never use 1 or another rate instead.
- The views of the depot get their rates from `converted.depot()` (`backend/converted.py`, `local/converted.js`) and pass them on as
  `table`/`fx`; without one a function calculates in euro as before. Never pass one to the simulation, real orders or an AI.
- An answer names its currency (`currency`; nothing for euro). Write its amounts with that one, `money(x, summary.currency)`, never with
  the chosen one: the rate may be missing. `currencySign(ccy)` is the sign alone, for a placeholder `{sign}` in headings and switches.
- Tax has a currency of its own, that of its rules (`tax_settings.rates`, `local/tax.js`): its answers name it in `currency` too.
- `CurrencyNotes.jsx` has the notes: `<EuroNote />` where amounts stay in euro, `<MissingRate />`, `<CostDay of={position} />`.
- `tests/test_currency.py` lists every place that may write a fixed "€", with its reason.
- Digits count as for euro. A currency without cents (yen) shows two less, so `money(x, ccy, 2)` fits every currency.
- A new currency: `frontend/src/currencies.json`, if the ECB has a daily reference rate for it.

**Rules**

- Never write out the name of the app: `{app}` inserts it (`APP` in `i18n.js`, `appinfo.NAME` in the server).
- Keys: `area.short_in_english`, the area is usually the file (`tax.`, `chart.`). For words like "Save" look in `common.*` first.
- A text that would be wrong on Windows (keyring, `./foliowarden.sh`) gets a second one, `<key>.windows`. `t()` chooses, no other code asks.
- Translate whole sentences, never assemble them from pieces. Singular and plural through `one`/`other`, not through `n === 1 ? …`.
- Never compare with a shown text. Compare with an identifier or, if the server sends text only, with `t('the.same.key')`.
- Never call `t()` while a file loads (`const X = [t('…')]`), otherwise the language of the start stays. Use a function or getter
  (`get label() { return t('…'); }`). In `useMemo` and `useEffect` with finished texts, `getLang()` belongs to the dependencies.
- Rename local variables called `t` first, they hide the function.
- `backend/*` and `frontend/src/local/*` compute the same. Both sides take the same keys and are changed together.
- English: short and simple, headings in sentence case ("Cash account").

## What stays German

- Everything the sim AI reads or writes, and the ledger: `simulation.py`, `sim_agent.py`, `sim_bot.py`, `sim_watch.py`, `sim_wake.py`, `rulebook.py`,
  `market_calendar.py`, `universe.py`, `mcp_server.py`. Not one character changes there. Texts from `alert_rules.describe()` and the order errors in
  `broker.py` also reach an AI. For people only the display translates: `frozen()` in the interface (whole sentences with gaps are in `SENTENCES` in `frozen.js`), `_round_text` in `notifications.py`.
- **Identifiers:** sectors ("Sonstige"), countries, regions, sources ("… Direkt-Depot"), types ("Kauf" in transactions), "Nie" as last sync and dates
  such as `05.11.2026 14:30`. They are in the database, in the sync between PC and phone and in comparisons in the code. Only what appears is translated.
- Search patterns for German statements and broker pages, texts in `sync_logs`, the output of the rarely used tools (`move_data.py`, `profile_from_history.py`, `broker.py`).

## Converting a file

```bash
node tools/ui_texts.mjs list frontend/src/Targets.jsx > /tmp/t.txt      # numbered fixed texts
node tools/ui_texts.mjs apply frontend/src/Targets.jsx /tmp/spec.txt    # insert, also writes de.json and en.json
node tools/ui_texts.mjs format                                          # write the language files uniformly
```

In the list, `=` follows the number if the text is the same in every language (nothing to do), and the line is in brackets, with `M` if the text is
outside a function (becomes a getter).
The file with the replacements has one line per number:

```
1 targets.rare = rarely (fewer than 1 in 10)      new key, German comes from the code, English from here
2 common.save =                                   existing key
3 -                                               stays as it is
4 ! signedEur(x)                                  replace with this code
+ targets.cases = {n} Fall // {n} Fälle | {n} case // {n} cases      extra key: German | English, singular // plural
```

Then:

1. Turn sentences made of several JSX pieces into one key with `<Rich>` by hand. The tool sees each piece on its own.
2. Replace `toLocaleString('de-DE')`, `toFixed(…) %`, `localeCompare(…, 'de')` and hand-written number formats.
3. Exempt identifiers that the tool reports wrongly with `// i18n-ok` at the end of the line.
4. `npm run build`, `npx oxlint src`, `tests.test_i18n`. Then `.venv/bin/python -m tests.test_i18n lower`: it lowers the allowed number of fixed texts in
   `tests/i18n_baseline.json`. It must never rise, or the test fails.
5. Look at it: all languages, on the PC and on a phone screen (`tools/ui_check.py`). German must look as before.

For the server `.venv/bin/python tools/backend_texts.py list backend/analytics.py` shows the places; you replace them by hand.

Finished examples: `Dashboard.jsx` and `Glance.jsx` (view), `Sync.jsx` and `Notifications.jsx` (settings), `Comparisons.jsx` (default names),
`SimOverview.jsx` (texts of the simulation), `backend/advisor.py` with `local/advisor.js` (analysis on both sides), `backend/safety.py` (state with `msg`).

## Checking all views

```bash
cd frontend && npm run build && cd ..
.venv/bin/python tools/ui_check.py /tmp/pictures                  # folder for screenshots, optional
.venv/bin/python tools/ui_check.py --phone --lang de              # only the phone sizes, only one language
.venv/bin/python tools/ui_check.py --size 360@130 --currency CHF --region CH   # long amounts in large text
.venv/bin/python tools/ui_check.py --lang fr --view 'real/trades' # only some views: a name, its beginning or a pattern with *
```

Starts the app with the invented depot and an invented simulation (without internet, without AI) and opens the views, dialogs and menus in every
language: at 1280 px, and as on a phone at 360 and 412 px and at 360 px with the text at 130 % (as Android's WebView enlarges it), there also the app's
own phone mode (`?local=1`), empty and with the depot. It reports German texts in the other languages and everything that sticks out over the edge,
and on the phone also overlapping or cut off text, shortened numbers, text under the fixed bars, buttons under 40 px and text under 11 px. Each
finding is listed once, with languages, sizes and views. Up to four browsers run at the same time; everything takes about 20 minutes. Needs
Playwright with Chromium. What the invented data does not show, it does not see: above all the analysis of a real share, sync flows with a broker,
answers of the AI and a real phone.

## What is still German

The output of the tools named above, everything from your own trading profile. The sayings in `sprueche.json` have a
field `sprache`; translations name the English text in the field `original`. Everyone sees each saying once, in their language if there is a translation.
