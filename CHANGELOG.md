# Changelog

## Unreleased

- Questions and the AI dashboard take any Claude model ID and an effort per task, the effort also with your own API provider
- Questions and the AI dashboard also run with Codex CLI, Gemini CLI or a command of your own instead of Claude Code (not yet tried
  with the real programs)
- New switch "The dashboard AI may read my values", off by default. It names who gets the values and goes off when provider or program
  change
- The AI for questions also reads taxes, costs, purchases still held, comparisons, notes, alarms, checks, radars and market hours, and
  can run read-only queries of its own
- The start script is `foliowarden.sh` and the services are `foliowarden.service` and so on. `./foliowarden.sh install` takes over a
  set-up made as `depotlive`: timers that were on stay on. `depotlive.sh` still works and passes on; data folder and `DEPOTLIVE_*` stay

## 0.1.0

First public state.

- Portfolio tracking with positions, transactions, history, dividends, taxes, watchlists and alarms
- Plugin shop for brokers on PC and phone, import of PDF statements
- Adjustable dashboard and a changeable list of comparisons
- The AI dashboard can write its own read-only queries for cards that nothing ready-made covers
- Broker comparison card: profit per broker since the first deposit, in euros or percent
- Android app with widget that syncs with the PC on its own, end-to-end encrypted
- Read-only AI access over MCP with a token, areas and expiry per AI
- Questions about your portfolio and an AI dashboard (with Claude Code or your own API key)
- AI trading in a paper portfolio under your own rules, with a control group without AI
- Notifications, all off by default; daily banner and saying, each can be turned off
- Interface in English, German, French and Spanish
- One-command set-up on Linux with menu entry and own window
- Encrypted databases, login data, PDFs and AI logs in new data folders, with the key in the system's keyring and a recovery code
- `./foliowarden.sh encrypt` encrypts an existing data folder, `decrypt` undoes it; backups of both kinds can be checked and restored
- Optional password for the app on the PC, off by default, with automatic locking
- The same on the phone, with a password of its own and fingerprint or face if you like
- Encrypted data on the phone, with a key protected by the Android Keystore
- PDFs of statements open from the tab "Sync"
- Demo portfolio with invented data
- Android app ID `io.github.migl06.foliowarden`; a phone with an earlier build pairs again ([steps](docs/phone-sync.md))
