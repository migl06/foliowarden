# Changelog

## Unreleased

- Adapter for a paper account at Interactive Brokers (play money, US and European shares), through IBKR's gateway program on your computer.
  It has never run against IBKR and stays locked until you have checked it with your own paper account: `tools/ibkr_check.py`, see
  docs/simulation.md. It refuses every account that is not a paper account
- Adapter for a paper account at Alpaca (play money, US shares only), which needs no bank account. It has never run against Alpaca and
  stays locked until you have checked it with your own paper account: `tools/alpaca_check.py`, see docs/simulation.md. It renews stops
  before Alpaca cancels them after 90 days
- **Phone layout:** the dividend shares in Structure are a list instead of a table cut off at the side, and short texts of the app that
  ended in "…" are shown in full
- **Stock splits:** on the day of a split the 1D, 1W and 1M charts no longer mix old and new prices. The daily prices of that share are
  renewed at once, on the phone and on the PC
- **Smaller Android app:** the download shrinks from about 19 MB to 9 MB. Unused code is removed (R8) and the native libraries are
  compressed, which Android unpacks when it installs the app: installed, it takes about 3 MB more than before
- **Region, apart from the language** (Settings → Language): how numbers, amounts, dates and times are written, as the device has it or
  chosen: Germany, Austria, Switzerland, United Kingdom, USA, Ireland, India, Canada, Australia, France, Belgium, Spain, Mexico. Only the
  form changes, never the currency, the tax country or a text; each device has its own. Who already uses the app sees no change
- Typed numbers are read as the region writes them: 1.500 is 1500 in Germany and 1.5 in the USA. The field shows how it read the number
  before it is saved, and refuses what contradicts itself (1.5.0). The limits of the notifications are typed the same way
- Exchange hours and rounds say that they are German time where the device is in another time zone
- Comparisons: inflation of 31 countries, not only of Germany, and with the months after December 2025, where the series used so far ends
- **Another currency than the euro** (Settings → Currency): depot, chart, gains, dividends, watchlists, research, notifications and the
  phone's widgets show it, each amount at the European Central Bank's rate of its day. The simulation, real-money orders and what an AI
  gets stay in euro and say so
- PDF statements and broker plugins in another currency: the booking is converted at the bank's exchange rate if the statement names it,
  otherwise at the European Central Bank's rate of the day. The original amount is kept and shown. What is not clear is refused as before
- Price alarms, price targets and the goal are typed in the chosen currency and keep it: an alarm at 200 USD stays at 200 USD. Those
  you already have stay in euro
- **Tax is calculated in the currency of the tax rules**, whatever currency is shown: allowance and brackets in pounds no longer count as
  euros. Each amount is converted at the European Central Bank's rate of its day; a sale without a rate is named and left out. Own rules
  name their currency, and for older ones outside the euro area the app asks you to check it. Switzerland is calculated in francs
- Real-money connection: every broker adapter now says how it was tested, and the banner, `broker.py setup` and `status` show it. Going live
  and every real order refuse an adapter that never passed at the bank's test system. An own adapter without this entry keeps its dry run
- Adapter for Saxo's simulation (play money only). It has never run against Saxo and stays locked until you have checked it with your own
  simulation account: `tools/saxo_check.py`, see docs/simulation.md
- **Broker window on the phone:** its process has no network of its own any more, only the app's proxy. Names a page wants looked up in
  advance (`dns-prefetch`) no longer leave the phone, also while a VPN is on. Against WebRTC there is only a script, as before:
  docs/plugins.md
- **Windows installer, beta and untested**: needs no Python and no Node, is not signed and in no release yet. An update keeps the data.
  Where to get it and how to check it: docs/usage.md
- The stock chart switches between the home currency of the stock and the chosen one
- Phone: with a large system font, charts make room for their numbers, tiles move below each other instead of running into one
  another, and amounts are never cut, also long ones in francs or yen
- The daily depot check works on the phone again, and the hit rate of the simulation's forecasts opens again
- The Android app is a much smaller download: it no longer carries libraries that only the emulator needs
- Store listing brought up to date and also in German. Preparation for an own F-Droid repository; it is not online yet
- The discontinued Python package `bleach` is replaced by a tiny one of our own that only escapes text. After updating, run
  `./foliowarden.sh install` once (Windows: `foliowarden.ps1 install`); without services: `pip install -r requirements.txt`
- The large widgets on the phone can be dragged down to about two cells wide
- Tax: only your own rules are offered. Name your country and Claude Code looks them up, or copy a prompt for any AI; a country chosen before stays
- Own tax rules: write them or load a text, Markdown or PDF file, the chosen AI makes a draft, and it counts after you confirmed it
- **No tax country is chosen at first any more.** Without a choice no tax is calculated; it can also stay off. Saved answers are kept
- Tax follows the rules of a country, Germany first: separate loss pots for shares and other income, partial exemption of funds (for
  losses too), dividends, church tax by state, the allowance of each year, pots per bank, oldest shares sold first. The overview, the
  yearly view and the sale calculator calculate alike, on the PC and the phone, and say what is missing. It stays an estimate
- "Trades → Tax & allowance → Tax details": country, allowance, church tax and the kind of each security, synced with the phone. The app
  suggests the kind from the name; where it is unclear, it calculates without exemption and says so. An allowance already set stays
- Tax rules for Austria, France, Spain and Switzerland, each value from an official source: average purchase price, rates that rise with
  the amount, losses that expire. No person has checked any tax profile yet, and the app says so
- "Tax details → Search for new profiles": loads newer tax rules from this repository, only on request. They are checked strictly and
  shown value by value before they count
- Tax views show gains before tax: the tax a bank kept from a sale no longer looks like a loss
- "Settings → Data" on the PC (before: "Encryption"): all backups with date, reason, size and bookings. Back up now, check a backup
  and restore it without a terminal. Today's state is saved first; if anything fails, the data stays as it was
- A second place for backups, for example a USB drive or a network drive: after every backup an encrypted copy goes there, the last
  30 stay. Needs encrypted data and a confirmed recovery code
- "Settings → App", also on the phone: the installed version and "Check now". Optionally a check once a week, off by default. It
  asks GitHub; a newer version shows as a short note and a dot at the settings. Nothing is downloaded or installed
- Windows (experimental, tried by nobody yet): `foliowarden.ps1` sets the app up without administrator rights, starts and stops it
  and takes the set-up back; entry in the Start menu, window of Edge or Chrome, notifications, encrypting and decrypting
  existing data. Timed rounds of the simulation are not there yet
- README, project page, store listing and the invented demo portfolio are English only. The app keeps its four languages
- Three small Android widgets: a bar (4x1), a mini one (2x1) and a narrow column (1x2). The two existing ones are lighter. At every
  size a widget leaves out the least important first and never cuts off a number; data of an earlier day show that day
- Each widget can show another depot and other figures: asked when it is added, changed later by touching and holding it (Android 12
  or later) or under "Settings → Widgets" in the phone app. Widgets already placed stay as they are
- Two more widgets: an overview of all depots, and one with four views to page through (depot, positions, gainers and losers, all
  depots). Before Android 12 their lists show as many rows as fit instead of scrolling
- "Today" of the real depot in a widget is the same as in the app, also for shares bought today and on days without trading
- Phone layout: buttons large enough for a finger, no text under 11 px, fewer overlapping or cut off texts; the PC looks as before
- PDF statements: amounts from 1,000 up are read correctly, taxes are added up, and purchase, sale or dividend comes from the title.
  Without a clear kind, a date or a clear amount a statement is refused with the reason. Reading the same file again corrects a
  booking that was stored wrongly; another statement with the same file name is a booking of its own. Tax the bank paid back counts
  as negative tax
- Gains, tax, costs and history now use every booking, not only the newest ones. The list of bookings says how many there are
  and loads more on request
- Uploaded PDF statements no longer replace another one with the same name: the second is kept as "Name (2).pdf", the same content
  only once. The app stays usable while it reads them. At most 20 MB per file and 100 files at once
- The tax overview and the sale calculator count losses of earlier years, like the yearly view
- Phone: an import, a sync with the PC and going back to the earlier version are saved completely or not at all, also when Android
  ends the app in between. What is changed on the phone during a sync stays
- A card or tab that fails to show no longer empties the whole app: the rest stays usable, with "Try again" and copyable
  technical details (error text and component names, no amounts). Nothing is sent
- A change that could not be saved no longer goes unnoticed: dashboards are sent again until they arrive, settings jump back
  to the stored value, and the app says what went wrong
- Zooming with two fingers is possible, also in the Android app. Input fields on phones have larger text, so that tapping one
  does not zoom in by itself
- The app on the PC sends security headers with every answer: other websites cannot show it inside theirs, and the page only
  loads from and connects to the few addresses it needs
- Preparation for Windows, not usable there yet: the key goes into the Windows Credential Manager, the data into
  `%LOCALAPPDATA%\foliowarden`, and the texts name what exists there. Nothing changes on Linux

## 0.1.0

First public state. Early software: the automatic tests use invented data and stand-ins; much has not been tried on real devices.

### On the PC and the phone

- Portfolio tracking with positions, transactions, history, dividends, taxes, watchlists and alarms
- The phone also has the most traded shares, the full stock view (candles, own currency), intraday comparison lines and
  the CSV export
- Plugin shop for brokers, reading `migl06/foliowarden-plugins`: it marks plugins that are not verified and says when the shop or
  a plugin file cannot be loaded. Import of PDF statements
- Charts and key figures show the last stored market data at once after a start; newer data follows by itself
- Prices are fetched once on opening the app and on coming back to it, also with automatic refresh off; a small note says from
  when older figures are
- On a small screen every dashboard shows all its cards open, in the order and groups of the PC, below a chart with the
  comparisons, all periods and the lead over each comparison in euros and percent; groups can be edited there too
- The phone shows the AI cards made on the PC, with the values of the last sync and their date
- Adjustable dashboard and a changeable list of comparisons; a broker comparison card with the profit per broker
- Notifications, all off by default; daily banner and saying, each can be turned off. PC and phone each show an
  event once, on the same day
- Page "Licences" in the settings, also without a network
- Interface in English, German, French and Spanish (the last two translated automatically)

### On the PC

- One-command set-up on Linux with menu entry and own window; it needs Python 3.12 and Node 22.13 or newer and names a too old
  Node before it changes anything
- Installing, starting, checking, encrypting and the demo answer in the terminal in the same four languages
- Encrypted databases, login data, PDFs and AI logs in new data folders, with the key in the system's keyring and a recovery
  code. `./foliowarden.sh encrypt` encrypts an existing data folder, `decrypt` undoes it
- Optional password for the app, off by default, with automatic locking
- Demo portfolio with invented data

### AI

- Read-only AI access over MCP with a token, areas and expiry per AI
- Questions about your portfolio and an AI dashboard, with Claude Code or your own API key; any model ID and an effort per task
- The same with Codex CLI, Gemini CLI or a command of your own, off by default: they could read your files. Not yet tried with
  the real programs
- The dashboard AI gets no values unless you switch that on; it can write read-only queries for cards that nothing ready-made
  covers. Such queries run in a short-lived process with little memory
- AI trading in a paper portfolio under your own rules, with a control group without AI

### Android app

- For Android 8 or later (not yet tried on Android 8), built with Capacitor 9; building it needs Node 24
- Widget, and sync with the PC on its own, end-to-end encrypted
- Encrypted data, with a key protected by the Android Keystore; optional password of its own, fingerprint or face from Android 10
- The window of a broker plugin keeps the plugin to the servers it names, also after redirects and for WebSockets: it runs in a
  process of its own behind a small proxy, and does not open without it. Gaps are listed in `docs/plugins.md`. Tested in an
  emulator, not yet on a real phone

### If you used an earlier build

- The start script is `foliowarden.sh` and the services are `foliowarden.service` and so on. `./foliowarden.sh install` takes over
  a set-up made as `depotlive`: timers that were on stay on. `depotlive.sh` still passes on; data folder and `DEPOTLIVE_*` stay
- The Android app ID is `io.github.migl06.foliowarden`; a phone with an earlier build pairs again ([steps](docs/phone-sync.md))
- Android 7 is no longer supported
