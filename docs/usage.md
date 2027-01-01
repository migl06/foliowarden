# Using the app

Back to the [overview](../README.md).

## Starting the app

**Set up (one command):**

```bash
./foliowarden.sh install --dry-run   # shows everything, changes nothing
./foliowarden.sh install             # shows, asks and sets up
./foliowarden.sh uninstall           # takes exactly that back, never data
```

`install` creates the Python environment and builds the interface where needed, writes the systemd user services (templates in `systemd/`), the menu entry and the icon. It names missing programs with the command to install them (needed: Python 3.12 or newer, Node 22.13 or newer, `curl`, `xdg-open`, systemd). It enables nothing and backs up existing files first (`~/.local/state/depotlive-install/`). After moving the folder or after an update, run it again.

**Coming from `depotlive`:** script, services, menu entry and icon used to be called `depotlive`. `./foliowarden.sh install` replaces them; `--dry-run` shows every step first. All old timers are switched off before the new ones are switched on, and only those that were on before. While an AI round is running, `install` changes nothing and asks you to come back later; until then the old setup keeps working. Your own additions (`systemctl --user edit`) are carried over. `depotlive.sh` forwards to the new script, and the data folder `~/.local/share/depotlive` and the variables `DEPOTLIVE_*` stay. Old messages are still in `journalctl --user -u 'depotlive*'`. `uninstall` removes both; files that did not come from `install` are back afterwards, but switched off.

**Without a terminal:** click **FolioWarden** in the application menu. The server starts in the background and the app opens at **http://foliowarden.localhost:8642**, in its own window without an address bar if a Chromium-like browser is there, otherwise in the default browser. Once the window or the last tab is closed, the server ends by itself after about 20 seconds (right click → "Beenden" ends it at once).

**Address and window** are set under "Settings → Address and window" or with `./foliowarden.sh address mine.localhost` and `./foliowarden.sh window app|browser`.

* Names ending in `.localhost` point to your own computer without any setup. Any other name first needs the line `127.0.0.1 name` in `/etc/hosts` (administrator rights), otherwise the app does not accept it.
* The port stays in the address; port 80 would need administrator rights.
* The server listens on your own computer only and accepts only `localhost`, `127.0.0.1` and the name you set.
* Opening the page at `localhost` or `127.0.0.1` leads to the name you set. If the view settings have not been copied yet, that happens first.
* The browser stores view settings per address. A copy lies in the data folder (`browser.json`), so they are not lost with a new name or browser. On the first start after the update the default browser opens once at `localhost` for this and then changes to the new address.

On the command line: `./foliowarden.sh [open|start|stop|restart|status]`; for development with auto reload: `./start.sh`.

Or by hand:

```bash
source .venv/bin/activate
cd backend
python3 -m uvicorn main:app --host 127.0.0.1 --port 8642 --reload
```

## Windows (experimental)

**Nobody has tried this on Windows yet.** Set up as in the [README](../README.md#windows-experimental). Commands, in the folder of
the app:

```powershell
powershell -ExecutionPolicy Bypass -File foliowarden.ps1 [open|start|stop|restart|status|check|backup|encrypt|decrypt|encryption|password|address|window]
powershell -ExecutionPolicy Bypass -File foliowarden.ps1 uninstall   # takes the set-up back, never data
```

* `install` creates `.venv`, builds the interface, writes an entry in the Start menu and registers the name of the app's
  notifications for your user. No service and no autostart.
* The server runs without a window and ends with the last tab. It writes `server.log` (at most about 2 MB with the one before) into
  the data folder `%LOCALAPPDATA%\foliowarden`.
* The app opens in a window of Edge or Chrome, otherwise in the default browser.
* Not there yet: timed rounds of the simulation (you start each round yourself, and nothing is checked every 15 minutes).
* Programs for the AI features are found as `.exe` or `.cmd`. A `.cmd` that npm did not write is only started if its arguments are
  harmless to `cmd.exe`, which is usually not the case: install the program as `.exe`.

### Windows installer (beta, untested)

**Nobody has tried this installer on a real PC yet.** GitHub builds it and installs, updates and uninstalls it on a Windows of its own,
that is all. For Windows 10 (1809 or newer) and 11 with an x64 processor; Python, Node and administrator rights are not needed.

1. **Download:** sign in to GitHub, open the
   [workflow "windows installer (beta)"](https://github.com/migl06/foliowarden/actions/workflows/windows-installer.yml), choose the
   newest run with a green tick and, at the bottom under "Artifacts", `FolioWarden-windows-beta-untested`. GitHub keeps it for 30
   days. It is in no release.
2. **Check:** unpack the ZIP file, open PowerShell in that folder and compare the two lines. The checksum shows that the file arrived
   whole, not who made it.

   ```powershell
   (Get-FileHash *.exe).Hash.ToLower()
   Get-Content SHA256SUMS
   ```

3. **Install:** open the `.exe`. It is not signed, so Windows SmartScreen says "Windows protected your PC": **More info → Run anyway**,
   but only for a file you downloaded from there yourself. If Smart App Control blocks it, there is no such button; leave that
   protection on and wait for a signed version.
4. Open **FolioWarden (Beta, untested)** from the Start menu and write down the recovery code.

* **Update:** run the newer installer. It ends the running app, replaces the program and keeps the data. Never go back to an older one.
* **Uninstall:** Windows Settings → Apps → Installed apps. The data in `%LOCALAPPDATA%\foliowarden` and its key in the Credential
  Manager stay.
* The program is in `%LOCALAPPDATA%\Programs\FolioWarden`; the commands above work there, except `install` and `uninstall`.
* Broker plugins that open a browser need one more download: tick it in the installer, also later by running it again.
* An installation made with `foliowarden.ps1` uses the same data. Uninstall that one first, or you have two entries in the Start menu.

## Switching between depots

You choose the depot at the top left. Each one opens at the top of its dashboard on the first visit; when you come back, you are on the tab and at the place you left. This lasts until you reload the app.

## Dashboards per depot

In the "Dashboard" tab every depot has its own dashboards, shown as a row of tabs at the top. "+" creates a new one (empty, from the default or as a copy). The menu on the open tab (or a right click on a tab) renames, duplicates, moves left or right and deletes; one always remains. The app remembers the open tab per depot.

Normal cards and AI cards share one grid, also inside groups. In normal use every row is filled, its cards are equally high and nothing can be moved. The arrow at the top right takes back the last steps.

### Editing

The **pencil** at the end of the tab row opens editing:

* **Move:** drag a card (with a finger: by its heading), groups by their heading. A dashed space shows where it will land.
* **Size:** drag the bottom right corner. The width snaps to quarters, the height to steps of 40 pixels; it is the minimum height. Double click: height follows the content again.
* **✕** removes the card, the **gear** (only on cards with settings) changes how it looks.
* **Bar at the bottom:** "Add card" (all cards and ready-made AI building blocks by topic, with search), "Group", "Undo", "Restore default" (the open dashboard only, after a question), "Cancel" (the state before editing) and "Done".
* **Keyboard:** on the handle left of the heading the arrow keys move the card, on the corner they change its size.

"Done" saves. Changing the depot or tab, or closing the page, saves too. After "Done", one step back undoes the whole editing. On the phone it is a list: order, settings, remove, add; groups can be made, renamed, moved and dissolved there too, and the arrows move cards into and out of them.

The real-money account of the AI agent keeps the earlier layout; the former AI dashboards are further tabs there. The other depots start with their own default. On the phone every dashboard starts with the depot value, today and the total gain. The first value chart and key figures card of the dashboard are part of that top (the first dashboard always has a chart there): switch between gain, return and value, the period and the comparisons, with the difference to each comparison in euros and percent below. The choice is stored in the card, so PC and phone share it. The other cards follow in the order and groups of the PC; they load shortly before they come into view, and long lists show five rows until you tap "Show all". You choose other dashboards at the top. AI cards show the values the PC calculated for the last sync, with date and time and in the PC's language; the phone calculates nothing for them and asks no AI. While nothing else changes, the automatic sync renews these values every 30 minutes at most, large ones once a day; "Sync now" always does. After a sync the phone has the state of the PC.

## Comparisons

What the depot is compared with is a list that you change in the app under "Add comparison": a share, ETF or index from the search, a fixed interest rate or a template (instant access savings, inflation, property, gold …). Rename, sort, hide, remove. PC and phone sync the list.

A new setup starts with MSCI World and instant access savings. Whoever already had transactions or a simulation keeps all earlier comparisons and cards. The templates are in `frontend/src/comparisons.json`. The benchmark of a running simulation belongs to its rules and does not change.

## Comparing depots

The card shows every depot that has data (your real depot, AI agent, algorithm, the real-money account of the AI agent), plus the benchmark of the simulation. "Common period" starts on the day from which all depots shown have data, that is with the youngest.

Each depot carries a sign "Simulation" or "Real" in the card and in the depot menu, changeable under **Settings → Depot signs**. It is display only: no order, lock or warning depends on it (the real-money notes always stay visible), and no AI learns about it. PC and phone sync the choice.

## Widgets on the phone

The Android app has seven widgets: four small ones for a single depot (compact, bar, mini, column), a large one with its positions, an overview of all depots, and one with four views to page through with its arrows (depot, positions, gainers and losers of the day, all depots).

When you add one, it asks which depot it shows and which figures: value, today, total, and the positions in the large one. Only what fits is offered, and "Cancel" adds no widget. To change it later, touch and hold the widget (Android 12 or later) or open **Settings → Widgets** in the app. A widget with a simulation says so.

The real depot refreshes its prices while the screen is on and the exchange is open. Its total is the gain of the shares held now ("Open positions" in the app); that of the other depots is the gain since their start. The other depots are copies of the last sync and show its time, or its day if that was not today. Lists scroll from Android 12 on; before that they show as many rows as fit. If the chosen depot has no data any more, the widget says so. While the app has a password, no widget and no widget setting shows an amount or a name.

## Taxes

"Trades → Taxes & allowance" estimates the tax on your sales and dividends by the rules of your country: Germany, Austria, Switzerland, France or Spain.
Choose the country under "Tax details" there, answer what it asks for (in Germany allowance, church tax and state), and check the kind of each security: the app only suggests it from the name. It matters: in Germany, for
example, part of a fund's gain is free, and losses on shares count against gains on shares only. The answers are synced with the phone.

"Search for new profiles" in the same place looks for newer tax rules on GitHub, only when you press it. It shows every value that would
change, and nothing counts before you agree.

It is an estimate, not tax advice, and no person has checked the rules yet. Under every result the app says what is not included, such as the advance lump sum of funds. Where the
rules come from and how to add a country: [Tax profiles](tax-profiles.md).

## Settings

They are behind the gear at the top right, on the phone under "More", and can be reached from every depot: notifications, surprises, depot signs, language and security; on the phone also widgets; on the PC also AI, data (encryption, backups and a second place for them) and address and window. Broker, phone sync or backup and price updates stay under "Sync".

## Notifications

Everything is off at first. Under **Settings → Notifications** each kind is switched on separately (buy signals, sell signals, weight, quarterly results, daily move, market environment, broker sync, your own alarms, AI round finished or failed, data safety), each with its own way: in the app (bell), system, or phone via ntfy. With everything off there is no bell and no analysis in the background. The data safety warnings inside the app cannot be switched off.

On the first start after this change the earlier settings were noted (`notify_before`) and everything was switched off. Your own alarms are kept; a tap on their bell switches them on again. PC and phone sync the choice, the newer one wins.

## Language

German, English, French and Spanish (the last two machine translated), following the browser or set under **Settings → Language**. To add a language or change texts: [translating.md](translating.md).

**Region**, right below, sets how numbers, amounts, dates and times are written and read when you type: as the device has it, or a country. It changes
neither the currency nor the tax country nor any text. Each device has its own.

## Currency

**Settings → Currency** sets the currency amounts are shown in, on the PC and the phone alike. It starts with the euro. What is stored stays in euro, so you can change it at any time.

- **Rates:** the daily reference rates of the European Central Bank, no key needed. With the euro none are loaded. A weekend has the rate of the last working day.
- **Each amount at the rate of its day:** what you paid at the rate of the purchase, each day of the chart at its own, a dividend at the day it was paid, today's values and what is expected at the newest one, yesterday's price at yesterday's. Gain and return follow from these amounts, so they differ from those in euro: a share that did not move gains when the euro rises.
- **Research:** prices, targets, the 52-week range and what has no day of its own are at the newest rate, the points of a chart at theirs. A share traded in the chosen currency shows its own prices. The stock chart switches between that currency and yours.
- **Purchase day unknown:** some plugins deliver holdings without bookings. Their cost is then taken at the rate of the day the app first saw them, and the position says "Purchase day missing". Add the bookings to get it exact.
- **A rate is missing:** if there is none for the day of a booking (before 1999, or a currency that was not quoted then), the whole depot stays in euro and says why. No sum ever mixes two currencies.
- **Comparisons:** funds, gold and Bitcoin are converted day by day. Indices are points, and interest, inflation and government bonds are those of the euro area; neither is converted, and the latter say so.
- **Tax** is calculated in the currency of your tax rules, whatever you choose here, and the tax pages say so. [How it converts](tax-profiles.md#the-currency).
- **Always in euro:** the simulation and its comparison with your depot, real-money orders, and everything an AI gets or answers.
- **What you type** is in the chosen currency, which stands beside the field: price targets of the watchlist, limits of alarms, the target of the goal card. Each keeps the currency it was typed in. An alarm at 200 USD stays at 200 USD and is checked in dollars, whatever is shown later. Older entries are in euro. Without a rate of its currency an alarm is not checked that time, and again later.
- **Statements and brokers in another currency:** the booking is stored in euro, with the amount, currency and rate of the broker beside it. If the statement names an exchange rate or the euro amount, the bank's counts; otherwise the European Central Bank's rate of the day. If you look at the depot in that very currency, you see the amounts as the broker wrote them. A statement that is not clear is refused with the reason: a "$" without a country, two currencies without a rate, no rate for the day.
- **Why percentages differ:** 100 € invested at 1.00 USD and worth 100 € at 1.10 USD are 0 % in euro and +10 % in dollars. Both are right: the second includes that the euro rose.
- **Widgets on the phone** show the currency too. They fetch prices themselves and use the rate the app sent last; if that is older than a week, they show its date.

## Small surprises

On the first opening of a day every depot (your real depot, the two simulations and the real-money account of the agent) shows with its own history what happened on the last completed trading day: a full-screen animation that disappears by itself after a few seconds (a tap or Esc ends it at once), then a banner. If several events apply, the animation belongs to the biggest one and the banner names up to two more.

- Gains: best day ever, of the month or of the week; new high or a round figure of profit; back at the high after at least 20 trading days below it; strongest 5 days; rebound (one day makes up for a clear losing streak); winning streak of 5 days or more; best month.
- Losses: biggest daily loss, weakest day of the month or week; biggest loss over 5 days; deepest fall from the high; losing streak of 5 days or more.

While the app is open, it checks after every price update (at the latest every five minutes) whether something happened **today**: best or weakest day so far, new high, round figure, rebound, turn into plus or minus, and the widest swing between low and high in about a month (from hourly prices, fetched at most every five minutes, and the current price). This is the state of the moment, the day can still end differently. The PC and the phone each show an event once per depot; on the PC all windows count as one. What one of them shows goes to the other with the next sync and appears there on the same day, even if the prices have moved on. What was not seen that day does not come later. The settings apply to all depots; a finished simulation reports nothing. No push message comes while the app is closed.

Deposits and withdrawals do not count. "Ever" needs at least 20 trading days. Each event can be switched off under "Settings → Surprises" and tried there with invented numbers. With reduced motion set in the system, you see only the card without animation.

At the bottom of the dashboard there is a saying about money every day (`frontend/src/sprueche.json`). The sayings are quotes of known people (Buffett, Kostolany, Franklin, Mark Twain …), each with its source. English sayings also exist in German, French and Spanish, marked as translated. Below is who said it. The sayings can be switched off there too and extended with your own.

## AI: asking questions (PC only)

At the bottom centre floats the **AI** button (the arrow beside it folds it into a round button). It grows into a window over the content with two modes: **Ask** (round) and **Change dashboard** (square, see below). With "Ask" you ask in words ("When was my worst day?", "Why was X sold?"). The window stays open when you change pages, can be resized and docked to the right; the browser remembers both. Docked, it pushes the page aside. Enter sends, Shift+Enter makes a new line.

Only you open and close it: a click on the button or Ctrl+K opens, Ctrl+K or Esc closes. If an answer arrives while it is closed, the button only shows that. The conversation lasts until the page is reloaded.

The answer knows which depot and tab you are on, but reads all depots including rules and rounds. Below it are the lines it rests on; "Show me" jumps there and frames the place, and the window shrinks meanwhile to a small box with "Back to the answer".

* **The model gets values here** (only those it fetches for the question). The AI dashboard gets them only [if you allow it](#may-the-dashboard-ai-read-values).
* It can read what the app shows: besides positions, transactions, history, watchlist and sim depots also taxes, costs, purchases still held, your comparisons, notes and alarms, the check of holdings, buy candidates, backtest, radars and market hours. For special questions it writes its own read-only query (`backend/ki_sql.py`). Such a query runs in a process of its own with at most 2 seconds and 64 MB on top of the rows it reads.
* If you want no AI in the app, switch it off under "Settings → AI": button, Ctrl+K and dashboard wishes disappear. It is on by default.
* It only reads (`backend/ki_chat.py`, `backend/kichat_mcp.py`) and has nothing to do with the agent of the simulation.
* With Claude Code every question counts against the same Claude limit as its trading rounds.
* Which model answers is set under "Settings → AI" (see [Choosing model and provider](#choosing-model-and-provider-pc-only)).
* "Cancel" only hides the question: it runs to the end in the background and still counts.

## Changing a dashboard with words, AI cards (PC only)

On a dashboard, choose **Change dashboard** in the AI window and say what should change on the open dashboard ("Remove the dates and show profits by sector at the top"). While this mode is open, a beam of light runs around the cards. Each dashboard remembers its own wishes; on other pages the mode is greyed out. An empty dashboard offers examples and building blocks on the page; "+" → "From a wish (AI)" starts a new one. The AI can add, remove, move, resize and set up the normal cards and put together own cards from your data. For this it gets only card types, titles, available settings and field names, and values from the depot only [if you allow it](#may-the-dashboard-ai-read-values); the server rejects everything that is not on its list.

If no ready-made card is enough, the AI writes a query of its own (SQL) over your depot data, also with switches such as euros and percent. The query may only read, in a copy in memory without logins or settings. The model sees no values through it.

* **Preview first:** new, changed and moved cards are marked, removed ones are faded with a note. Below are "Apply", "Adjust further" (another wish based on the preview) and "Discard". Only "Apply" saves; after that the arrow at the top right takes it back.
* **Nothing is lost silently:** the preview stays when you change tab, depot or page (a blue dot on the tab reminds you), and the browser asks before the page is closed. While the AI works, "Cancel" aborts the request.
* **Groups** put cards in a frame that can be moved as a whole while editing, and dissolved again. An AI card says itself where its numbers come from (real depot, simulation …); if it reads another depot than the open one, it also carries the sign "Real" or "Simulation".
* **All data:** besides depot, history and watchlist the AI can also put taxes and costs, notes and alarms, the check of holdings, buy candidates, backtest, analyst and swing radar and all sim depots on cards. It asks for their fields only when needed, so the answer takes a little longer.
* **Fast:** ready-made building blocks and templates appear at once without AI. The AI only names the fitting block or describes a new card instead of programming something.
* **Nothing invented:** the AI writes no amounts. `backend/ki_dashboard.py` checks every card against the data catalogue and computes the values itself. If data for a wish is missing, the AI window says so.
* **Needs:** Claude Code signed in on the PC, your own provider or another program. The AI cards have nothing to do with the simulation, they only read.

### May the dashboard AI read values?

**Settings → AI → The dashboard AI may read my values**, off by default. Many wishes work without it, because the app sorts, filters and computes ("my five biggest losses"). A wish such as "show what is going badly" needs a look at the values; with the switch off the app then says that you can allow it.

* **On:** the AI fetches what the wish needs, with the same read-only tools as for questions. The app still computes the figures on the cards.
* **Who gets the values** is shown at the switch and asked before switching on. If you change the provider, its address, the maker of the model (the part before "/" in the ID) or the program, the switch goes off. The own command needs `{mcp_config}` for it.
* Details: [SECURITY.md](../SECURITY.md#what-the-ai-dashboard-may-read).

## Choosing model and provider (PC only)

**Settings → AI → Model per task** sets who answers questions and changes dashboards:

* **Claude Code:** with a Claude model per task. "Other model ID …" takes any ID Claude Code knows (letters, digits and `. : / @ + ~ _ -`, no hyphen at the start). If no answer comes with such an ID, the error message names it.
* **Own API key:** any provider with the OpenAI format. OpenRouter is filled in; OpenAI (`https://api.openai.com/v1`), Gemini (`https://generativelanguage.googleapis.com/v1beta/openai`) or a local model with Ollama (`http://localhost:11434/v1`, no key) work too. For each task you enter the model ID as the provider writes it.
* **Codex CLI, Gemini CLI, Own command:** another program on this PC, see [below](#other-programs-codex-gemini-own-command).

**Effort** sets per task how thoroughly the model thinks. More effort takes longer and uses more of your limit or credit; from `high` on the app also waits longer for the answer.

* **Claude Code:** `low` (default), `medium`, `high`, `xhigh` or `max`.
* **Own API key:** "Not set" by default, then nothing is sent and the provider decides. Otherwise the level is sent as `reasoning_effort`. Not every model knows every level; if the provider refuses it, the error message says so. Some providers may ignore it silently.
* **Codex CLI:** the program's default, `low`, `medium`, `high` or `xhigh`. **Gemini CLI** has no such option. **Own command:** if it contains `{effort}`.

**Test** checks address, key and both models with invented data. For questions the model must be able to use tools, for both tasks it must keep a fixed answer format; not every model can.

With questions, depot values go to the chosen provider, with dashboard wishes only [if you allow it](#may-the-dashboard-ai-read-values). The key lies in `ai_provider.json` in the data folder, readable by your user only and [encrypted if the folder is](data.md#encryption). It is not part of the app's backups and does not reach the phone. If you change the address to another server, you have to enter it again. The simulation always stays with Claude and its fixed model; nothing here changes it.

### Other programs: Codex, Gemini, own command

The program must be installed and signed in on the PC. The app starts it once per request, without a shell and in a new folder that holds nothing but, for Gemini, the settings of this call. The whole request goes in on stdin, the answer is the JSON object on stdout. For questions the program gets the app's read-only MCP server, for the AI dashboard only if it may read values. Leave the model empty to use the program's default. "Test" runs both tasks with invented data.

**Off by default, and not tried with the real programs.** All of this was only tested with imitated programs. How they are called follows from the documentation and the source code of Codex CLI 0.180.0 and Gemini CLI 0.74.1. Never checked with the running programs: whether sign-in, model, effort, answer format and the MCP connection work, and whether the limits below really hold. Other versions may differ.

**What the program may do on your PC.** All three run as your user and could read your files:

* **Codex CLI:** the app takes away shell and image viewer, turns off web search, apps and plugins and ignores your `config.toml`. Codex' sandbox mode `read-only` would allow reading the whole disk, so the app uses a permission profile that lets sandboxed tools read only system files and write nothing. Your global `AGENTS.md` for Codex still goes along with the request.
* **Gemini CLI:** the app blocks all built-in tools twice, by an empty list of allowed tools and by a policy that denies everything but the app's own server. It turns off extensions, hooks, skills and your other MCP servers. It adds a space after every `@` in the request, because Gemini would otherwise insert the file named after it.
* **Own command:** the app cannot restrict it. Turn off shell and file access in the command itself.

If that is too uncertain for you, stay with Claude Code or an own API key.

**Own command:** write it into `ai_command.json` in the [data folder](data.md) (the settings show the full path) and run `chmod 600` on it; the app refuses a file others can read. It can only be set in this file, never in the app, because otherwise anyone who reaches the app could start programs. Put no keys in it.

```json
{"command": ["my-ai", "--model", "{model}", "--effort", "{effort}", "--mcp-config", "{mcp_config}"]}
```

Each part is one argument, the first is the program (name or full path). These placeholders are filled in, all are optional:

| Placeholder | Meaning |
|---|---|
| `{model}`, `{effort}` | what you pick in the settings for the task |
| `{mcp_config}` | path of a JSON file with `mcpServers`; needed for questions; empty for the AI dashboard unless it may read values |
| `{schema}` | path of the JSON schema of the answer |

## Syncing with a phone (Android)

The phone app ([download](https://github.com/migl06/foliowarden/releases) or [build it yourself](development.md#building-the-android-app)) calculates on the phone and needs the PC only for syncing.
The tab **Real money · AI agent** is on the phone too, as a view only: once a broker is connected on the PC, the run comes along with the sync. Starting, ending and rounds work on the PC only.

**How to pair and sync: [phone-sync.md](phone-sync.md)**

Technology: the server listens **on `localhost` only**. Syncing runs apart from it over [iroh](https://www.iroh.computer)
(`backend/device_sync.py`, counterpart `IrohSync.kt`): end-to-end encrypted QUIC, addressed by public key, without port forwarding.
Only paired phones are accepted. While none is paired, iroh does not start.

### What the phone has and what stays on the PC

The phone builds what it shows from its own data and public prices. It asks for them when the page is opened.

| Function | On the phone | Note |
|---|---|---|
| Depot, dashboards, trades, taxes, costs, watchlists, alarms, signals, comparisons, broker plugins, PDF import | yes | |
| Research: search, stock view, analyst radar, swing trades, most traded | yes | |
| Intraday comparison lines (1 day, 1 week, 1 month) in the value chart | yes | |
| Table export as CSV | yes | saved to the downloads folder |
| Sim-Depot and real money · AI agent | view only | the current run; earlier runs, start, end, rounds and the trading profile on the PC |
| Orders with real money | no | PC only |
| AI cards | view only | values of the last sync; made and changed on the PC |
| AI questions, AI dashboard, AI models, access for other programs | no | they run on the PC |
| Encryption and address of the PC, stored PDF documents, pairing | no | they belong to the PC |
