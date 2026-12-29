# Security policy

## Reporting a vulnerability

**Please do not open a public issue.** Report it privately through
[GitHub private vulnerability reporting](https://github.com/migl06/foliowarden/security/advisories/new). Only the maintainer
sees the report. Say what the problem is, how to reproduce it, which commit you used and what impact you expect. Use invented
data only.

Only the latest release and the latest commit on `main` get security fixes.

## In scope

For example: reading or changing data through the local server from a web page or another device; getting more through MCP
than a token allows; login data ending up in logs or files; a document or import that writes outside its folder; an AI run that
gets around the rules or the limits for orders.

## Where data lives

The data folder is `~/.local/share/depotlive` (older set-ups: `data/` in the project; or `DEPOTLIVE_HOME`).
`python3 backend/paths.py` shows the one in use.

| File or folder | Content | Protection |
|---|---|---|
| `depot.db`, `depot-kopie.db`, `backups/` | positions, transactions, settings (among them the ntfy topic), simulation | encrypted in new data folders, in older ones after `./foliowarden.sh encrypt` (backups from before stay unencrypted until you delete them); new files readable by your user only |
| `datakey.json` | names the key in the system's keyring; a copy of the key that only the recovery code opens | the key itself is only in the keyring |
| `profil/` | your trading rules, stock list, agent instructions | **never encrypted**, because you edit these files by hand |
| `pdf_uploads/` (old set-ups: beside `data/`) | uploaded statements and postbox documents | PDFs encrypted (see below); their names stay visible, and PDFs you put there yourself stay as they are until `./foliowarden.sh encrypt` |
| `sim_agent/`, `sim_agent_live/` | logs of AI rounds | logs encrypted (see below); `mcp.json`, the start command for Claude Code, is not |
| `device_sync.json` | the secret key of the PC for the phone sync, paired phones | encrypted (see below) |
| `mcp_access.db` | permissions of AIs and which tool they used when | encrypted like `depot.db`; tokens stored as checksums only |
| `ai_provider.json` | your own AI provider and its API key, only if set up | encrypted (see below); not part of backups made by the app |
| `ai_command.json` | your own AI command, only if you write one | not encrypted, because you write it by hand: put no keys in it. The app refuses it if others may read it |
| `broker_live.json` | set-up of real-money orders, only if set up | encrypted (see below) |
| `broker_orders.db` | log of real-money orders, only if set up | encrypted like `depot.db` |
| `KILL_LIVE` | the emergency stop for real-money orders, an empty file | not encrypted: it works without the key |
| `app.json`, `browser.json` | address and window of the app; view settings, among them the search history, login names a plugin remembers and the draft of the profile form | not encrypted |
| `sim_golden.json`, `backups/*.json`, `cache/`, `plugins/` | reference results of the simulation, row counts of backups, stored prices (they show which stocks were looked at), installed plugins | not encrypted |
| `tp_*`, `ing_*`, `postbox_debug/` | copies of broker pages for troubleshooting, **only with `DEPOTLIVE_DEBUG_PORTAL=1`**; they contain portfolio data | not encrypted, delete them after use |

"Encrypted" means: in new data folders, and in older ones after `./foliowarden.sh encrypt`. The files beside the databases use
AES-256-GCM. Each purpose has its own key, derived from the key of the data folder, and the name of a file is bound to its content:
a renamed or exchanged file does not open. The app shows the PDFs under "Sync"; `./foliowarden.sh encryption show <file>` writes a
file unencrypted to the output. Without the key nothing is written unencrypted instead.

The Android app keeps its own copy of the data on the phone, encrypted with AES-256-GCM: the app's database, its secret key for the
sync and the snapshot of the widget. A random data key does this; it is stored only wrapped by a key in the Android Keystore that
cannot be read out. It works without a fingerprint and with a locked screen, because widget, sync and alarms run in the background.
Data of earlier versions is encrypted when it is next saved. Not encrypted on the phone: view settings such as the search history,
and files you export. If the Keystore loses its key, the data cannot be read; the app says so and you pair the phone again. PINs
and TANs are not stored.

## The optional password on the PC

Off by default, under "Settings → Security". While the app is locked, the server itself answers every request for data with 401, files
included. Only these answer: the empty interface, unlocking (password or recovery code), the language, the sign of life of a tab, and
two entrances with tokens of their own, `/mcp` and the tool call of a running AI question.

- Only an Argon2id hash of the password is stored, in `depot.db`. After three wrong tries each further one has to wait, up to 5 minutes.
- The session is a cookie (HttpOnly, SameSite=Strict); when it ends is decided by the server: after the chosen time without a click, key
  or scrolling, when the last tab is closed, when you lock the app, and when the server restarts. A fetch from a broker keeps it open
  for up to 10 minutes.
- These go on while the app is locked: AI rounds, stops, phone sync, MCP access with its token, and notifications. As long as a
  password is set, notifications outside the app name no amounts.
- View settings stay in the browser's storage, among them the search history and the names and cards of your dashboards.
- Forgotten: set a new one with the recovery code, in the app or with `./foliowarden.sh password reset`. Without a confirmed recovery
  code this command works without any proof.

## The optional password on the phone

Off by default, separate from the PC, never synced and in no backup. The app asks each time it is opened and after the chosen time
without use, also in the background. It covers the screen of the app; it is not the key of the data.

- Only a salted PBKDF2 hash is stored, encrypted with the data key. Wrong tries have to wait as on the PC, also after a restart.
- Fingerprint or face is an extra choice (Android 10 or later). Anyone who has one set up on the phone can then open the app.
- As long as a password is set: the widget shows no amounts and no names, notifications name no amounts, and Android keeps the app out
  of screenshots and out of the preview of recent apps. Sync and alarms go on.
- Forgotten: the only way is to delete all data of the app on the phone and to pair again.

## What goes out

| To | What for | When |
|---|---|---|
| Yahoo Finance, Tradegate | prices and company data of securities | when the app shows or checks them |
| assets.parqet.com | company logos (symbol or ISIN) | when the interface shows them |
| TradingView | the embedded price chart | on the chart of a stock |
| European Central Bank, Eurostat | interest and inflation for comparisons | with such comparisons |
| GitHub | the list of plugins, their logos and the plugin files | when you open the shop or install a plugin |
| the servers a plugin names in the shop | reading your depot | when you fetch with that plugin |
| iroh relay servers | connecting phone and PC; they cannot read the content, but see that the devices connect | only with a paired phone |
| ntfy.sh or your ntfy server | notification texts | only if you turn it on |
| Anthropic, through Claude Code | questions and agent rounds with the data they need, AI dashboard without values unless you allow them (see below) | only if you use these functions |
| the AI provider you enter (e.g. OpenRouter) | questions with the data they need, AI dashboard without values unless you allow them (see below) | instead of Claude Code, only if you set one up |
| the provider behind Codex CLI, Gemini CLI or your own command | the same | instead of Claude Code, only if you switch one on |
| Package sources (PyPI, npm, Playwright, Gradle, Maven) | downloading the parts of the program | when you install or build |

## What the AI dashboard may read

By default a wish for a dashboard sends card types, titles, settings and field names, no values from your depots, and the AI gets no
tools. "Settings → AI → The dashboard AI may read my values" changes that. The server enforces the switch, not only the interface:

- Off: the request holds no tool, and the tool call of the app refuses. If a wish needs values, the app says where to allow it.
- On: the AI sees what the AI for questions sees, all depots included. Nothing of it stands in the request; the AI fetches what the wish
  needs through read-only tools. One of them runs SQL the AI writes, at most 2 seconds, in an empty database in memory that gets only the
  rows of the tables it names. Your databases, settings, logins and keys are never in it.
- The consent holds for the one recipient shown when you switch it on. Another provider, address, maker of the model (the part before
  "/" in the model ID), program or own command switches it off, and going back does not switch it on again.
- Titles, filters and group names the AI chose while it could read values are hidden from it again once the switch is off. Names you
  type yourself, in wishes and titles, are sent as before.

## Known limits

These are by design for now and need no report:

- Data folders from before the encryption stay unencrypted until you run `./foliowarden.sh encrypt`, exports always are, and so are the
  files marked "not encrypted" above, among them your trading profile. Encryption does not protect against a program running as your user: it can ask the unlocked keyring or the running app.
- Without a password (the default) the local address of the app answers any program on your computer, and a page served on
  `localhost:5173` (the development server) may use it too. Do not run other projects there while the app is running.
- The optional password protects against people at your open computer, not against programs that run as your user, and not against
  someone who uses a terminal here: they can read the session of the browser, ask the keyring, or change the data directly.
- An AI that may read files or run commands on your computer can reach all data, whatever you allowed over MCP.
- Codex CLI, Gemini CLI or your own command for questions and the AI dashboard run as your user and could read your files. They are off
  by default. From Codex the app takes away shell and image viewer and lets it read only system files; for Gemini it blocks all built-in
  tools. That follows from the source code of Codex CLI 0.180.0 and Gemini CLI 0.74.1; it was not checked with the running programs, and
  other versions may differ. Your own command is not restricted at all. The command itself is only read from `ai_command.json`, never set over the app's web interface.
- Do not open the port to your network or the internet.

## Secrets in the repository

Every change is searched for keys, tokens and personal data (`tools/privacy_check.py`).
