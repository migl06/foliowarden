# Changelog

## 0.1.0

First public state. Early software: the automatic tests use invented data and stand-ins; much has not been tried on real devices.

### On the PC and the phone

- Portfolio tracking with positions, transactions, history, dividends, taxes, watchlists and alarms
- Plugin shop for brokers, reading `migl06/foliowarden-plugins`: it marks plugins that are not verified and says when the shop or
  a plugin file cannot be loaded. Import of PDF statements
- Adjustable dashboard and a changeable list of comparisons; a broker comparison card with the profit per broker
- Notifications, all off by default; daily banner and saying, each can be turned off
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
- The window of a broker plugin keeps the plugin to the servers it names, with gaps listed in `docs/plugins.md`. The guard
  against redirects and WebSockets has been tested in a desktop browser only

### If you used an earlier build

- The start script is `foliowarden.sh` and the services are `foliowarden.service` and so on. `./foliowarden.sh install` takes over
  a set-up made as `depotlive`: timers that were on stay on. `depotlive.sh` still passes on; data folder and `DEPOTLIVE_*` stay
- The Android app ID is `io.github.migl06.foliowarden`; a phone with an earlier build pairs again ([steps](docs/phone-sync.md))
- Android 7 is no longer supported
