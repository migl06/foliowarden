# Development

Back to the [overview](../README.md).

## Building the Android app

You need JDK 21 and the Android SDK (platform 36); its path is in `ANDROID_HOME` or `android/local.properties`.

```bash
cd frontend && npm ci && npm run build && cd ..
npm ci
npx cap sync android
cd android && ./gradlew assembleDebug    # app/build/outputs/apk/debug/app-debug.apk
```

Preparation for F-Droid: [fdroid.md](fdroid.md).

## Name of the app

The visible name is in `frontend/src/appname.json`. To change it:

```bash
python3 tools/rename_app.py "New name"            # preview
python3 tools/rename_app.py "New name" --apply
```

This also changes manifests, service descriptions, documents and the project page. Technical identifiers (`foliowarden.sh`, the
services, `depotlive`, the Android `appId`, `DEPOTLIVE_*`) stay, otherwise installations and phone pairings would be lost. Then make the
pictures again, build and test.

## Tests and checks

```bash
.venv/bin/python -W ignore -m unittest discover -s tests -t .
cd frontend && npm run build && npx oxlint src && cd ..
python3 tools/privacy_check.py --all
```

How to contribute: [CONTRIBUTING.md](../CONTRIBUTING.md). Texts and languages: [translating.md](translating.md).

## Search for private data

`tools/privacy_check.py` looks for keys, tokens, IBANs, e-mail addresses, phone numbers, home folder paths and, in commit messages, AI attribution. A hit names file, line and kind, never the text found.

Have it checked before every commit (switch on once per clone; the same hooks remove AI attribution from the commit message, rules in `AGENTS.md`):

```bash
git config core.hooksPath .githooks
```

```bash
python3 tools/privacy_check.py             # staged changes
python3 tools/privacy_check.py --all       # all files
python3 tools/privacy_check.py --history --report findings.txt   # every old version, commit messages, authors
```

Your own search words (name, user name, account numbers, depot values) go into `privat_woerter.txt` in the data folder, one per line. The search also reads `profil/suchliste.txt` if it exists. Neither file belongs in the repository; without them only the general patterns run. Keep `findings.txt` outside the repository or in the data folder.

Limits: pictures, PDFs and other binary files are not read. An invented example that is reported gets `privacy-ok` in the same line (not valid for your own search words). On GitHub the search runs with the general patterns for every change, along with tests and the frontend build.

## Project structure

The most important files:

```
foliowarden/
├── backend/
│   ├── main.py          # FastAPI server and REST endpoints
│   ├── database.py      # SQLite handling (positions, transactions, logs)
│   ├── dbaccess.py      # the only access to the database file, encrypted (SQLCipher) or not
│   ├── datakey.py       # database keys in the keyring, recovery code; key_page.py is the page without a key
│   ├── market_data.py   # live prices (Yahoo Finance / XETRA in EUR)
│   ├── history.py       # depot history and trading statistics
│   ├── plugins.py       # plugin shop: list, installation, checksum; plugin_run.py runs the steps of a sync, plugin_net.py limits its hosts
│   ├── device_sync.py   # phone pairing and sync over iroh
│   ├── rulebook.py      # reads and checks the private trading profile (rules, stock list, instructions)
│   ├── profile_form.py  # form for the first profile of a new user
│   ├── demo.py          # invented depot to try out
│   ├── paths.py         # the only place for all data paths; move_data.py moves data/
│   ├── sealed.py        # encrypted files beside the database: login data, PDFs, AI logs
│   ├── encrypt_data.py  # encrypt existing data and back (foliowarden.sh encrypt|decrypt|encryption)
│   ├── applock.py       # optional password for the app on the PC
│   ├── safety.py        # backups, data check, reference replay (CLI: backup|check|list|restore|golden-update)
│   ├── broker.py        # execution: pass-through broker (sim) and real-money broker with guards; broker_adapters/ for the bank
│   ├── dashboards.py    # dashboards per depot: format, limits, move from the old layout
│   ├── ki_dashboard.py  # AI dashboard: data catalogue, check and computation of the cards
│   ├── ai_provider.py   # own AI provider in OpenAI format for questions and AI dashboard, with key
│   ├── ai_cli.py        # Codex CLI, Gemini CLI or an own command for the same two tasks
│   ├── mcp_share.py     # AI access: MCP server for other AIs; mcp_access.py manages grants, mcp_data.py delivers the numbers
│   ├── smoke.py         # smoke test of all GET endpoints of the running server
│   └── scheduler.py     # background worker for price intervals
├── frontend/
│   ├── src/             # React 19 frontend with Tailwind CSS and Lucide icons; local/ is the logic on the phone
│   ├── dist/            # production web bundle
│   └── public/          # PWA manifest and app icons
├── example_profile/     # neutral instructions for the AI agent of a new profile
├── android/             # Android app; DataKey.java holds the key of the phone data, frontend/src/local/vault.js uses it; AppLock.java is the optional password
├── tools/               # search for private data (privacy_check.py), guard against AI attribution (ai_notes.py)
├── .githooks/           # the same search before every commit
├── tests/               # offline tests (unittest)
├── data/                # data folder of older installations, otherwise ~/.local/share/depotlive/
│   ├── depot.db         # local SQLite database
│   ├── profil/          # your trading profile (private)
│   ├── backups/         # automatic backups
│   └── sim_golden.json  # reference replay of the sim ledger
├── pdf_uploads/postbox/ # downloaded postbox documents
├── systemd/             # templates of the services for ./foliowarden.sh install
├── site/                # project page (GitHub Pages, started by hand only); pictures from tools/site_images.py
├── foliowarden.sh       # start, stop, check, set up; depotlive.sh only forwards
├── start.sh             # quick start script
└── requirements.txt     # Python dependencies
```
