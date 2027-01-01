# Development

Back to the [overview](../README.md).

## Building the Android app

You need JDK 21, Node 24 or newer (the Capacitor CLI asks for it; installing the app on the PC needs only 22.13) and the Android
SDK (platform 37); its path is in `ANDROID_HOME` or `android/local.properties`.

```bash
cd frontend && npm ci && npm run build && cd ..
npm ci
npx cap sync android
cd android && ./gradlew assembleDebug    # app/build/outputs/apk/debug/app-debug.apk
```

### Tests on Windows

The workflow "windows" runs the offline tests on a real Windows and plays through install, start, the import of a PDF statement,
restart, decrypt, encrypt and uninstall. Start it by hand; it also runs when `backend/`, `tests/`, `requirements.txt` or
`foliowarden.ps1` change. It is not part of `all checks passed`.
Tests that cannot work without Linux skip themselves there (`needs_linux` in `tests/__init__.py`).

### The Windows installer

The workflow "windows installer (beta)" builds it with `tools/windows_installer.py` and Inno Setup (`tools/windows_installer.iss`),
installs, updates and uninstalls it, and keeps it as an artifact. It publishes nothing. It runs when somebody starts it by hand, and
for pull requests that change the installer. The content can be put together on Linux too:

```bash
cd frontend && npm ci && npm run build && cd ..
python3 tools/windows_installer.py payload <new folder>
```

After a change of `requirements.txt` run `python3 tools/windows_installer.py lock`; `tests/test_windows_installer.py` says so. Packages
only Windows needs are in `requirements.txt` with `sys_platform == "win32"`: pip on Linux does not name them, `lock` does.
Python and Inno Setup have their version and checksum in the script.

### To try on a real Windows 11

GitHub's Windows has nobody looking at its screen, no phone and no reboot. This list is for a person. Use a PC without a depot of
FolioWarden, and invented data only. Install as in the [README](../README.md#windows-experimental); run the commands in the folder
of the app. The texts below are the English ones.

1. **Start menu:** press the Windows key, type `FolioWarden`, open it. Expected: an entry with the app's icon, a notification
   "FolioWarden is starting …" from FolioWarden (see also Win+N), then the app.
2. **Window:** expected: a window of its own (Edge or Chrome) without address bar, and no console window. Close it, wait a minute
   and run `powershell -ExecutionPolicy Bypass -File foliowarden.ps1 status`: "FolioWarden is not running."
3. **PDF:** this makes the text of an invented statement; in Notepad, print it with "Microsoft Print to PDF" and save the file.

   ```powershell
   (Get-Content tests\pdf_statements.json -Raw -Encoding utf8 | ConvertFrom-Json).statements[0].text | Set-Content $env:TEMP\statement.txt -Encoding utf8
   notepad $env:TEMP\statement.txt
   ```

   In the app: **Trades → Import PDF statements**. Expected: a buy of 10 "Beispiel AG" for 12,351.50 EUR.
4. **Restart of the app:** `powershell -ExecutionPolicy Bypass -File foliowarden.ps1 restart` (takes long, it runs the tests first).
   Expected: a notification "FolioWarden has been restarted.", and after opening the app again the booking is still there.
5. **Phone:** pair it as in [phone-sync.md](phone-sync.md). Note whether Windows Firewall asks, for which program, whether you need
   an administrator to allow it, and whether the phone also syncs after "Cancel". Expected: the booking is on the phone. Then switch
   on **Sync → Keep running in the background**, close the window and press **Sync now** on the phone: it still reaches the PC.
   This lists the firewall rules for Python:

   ```powershell
   Get-NetFirewallApplicationFilter -All | Where-Object Program -like '*python*' | Get-NetFirewallRule | Format-Table DisplayName, Direction, Action
   ```

6. **Reboot:** restart the PC. Nothing starts by itself. Open FolioWarden from the Start menu. Expected: the booking is there, and
   **Sync now** on the phone works without pairing again.
7. **Uninstall:** `powershell -ExecutionPolicy Bypass -File foliowarden.ps1 uninstall`. Expected: "Removed.", no entry in the Start
   menu, and `dir $env:LOCALAPPDATA\foliowarden` still shows `depot.db` and `datakey.json`. Install again: the booking and the
   paired phone are still there.
8. **[Installer](usage.md#windows-installer-beta-untested)**, best on a PC without Python and Node: note what SmartScreen and the virus
   scanner say. Expected: "Beta, untested" in the file name, the dialog, the Start menu and the list of installed apps; steps 1, 2 and
   6 as above. Run the same installer again while the app is open: it ends the app, and afterwards the data is still there. Then
   uninstall it in Windows Settings → Apps: the data stays.

### Tests in an emulator

`./gradlew testDebugUnitTest` runs on the computer. The tests in `android/app/src/androidTest` need Android itself: start of the app,
encryption with the real Android Keystore over a restart, password, widget, the window for the broker, and iroh. They use invented data.
They run on Android 14 (WebView 113) and Android 15 (WebView 124).

On GitHub, start the workflow "android emulator" by hand; it also runs when something in `android/` changes. It is not part of
`all checks passed`.

On your computer, after the four commands above (from `android/`, on Linux with access to `/dev/kvm`):

```bash
./gradlew api34DebugAndroidTest    # or api35DebugAndroidTest
./gradlew api34ShrunkAndroidTest -PtestBuildType=shrunk    # the same tests against the app as R8 shrinks it
```

If Gradle says that a license is missing, accept it once in Android Studio or with `sdkmanager --licenses` (SDK command-line tools).
Gradle downloads the image of the emulator (some gigabytes), starts it without a window, installs the app there and closes it again.
The release is shrunk by R8 (`proguard-rules.pro`). The build type `shrunk` uses the same rules, adds x86_64, the debug signature
and the test certificate, and is never handed out. `proguard-shrunk.pro` keeps what only the tests call: a `NoClassDefFoundError`
or `NoSuchMethodError` in this run means a line is missing there. Whatever the app itself needs goes into `proguard-rules.pro`.
GitHub runs both builds, but this check is not a required one: look at it before merging a change of the Android app.

Without a graphics card add `-Pandroid.testoptions.manageddevices.emulator.gpu=swiftshader_indirect`. The report is under
`app/build/reports/androidTests/`. Two versions of Android with two versions of WebView.

`-Pandroid.testInstrumentationRunnerArguments.class=io.github.migl06.foliowarden.BrokerWindowTest` runs only one class. The https
servers for the broker's window run in the test itself. The debug build trusts their certificate, for the names `broker.example`,
`static.example` and `foreign.example` and for the phone itself; Gradle makes it anew, and the release build does not contain it.
`BrokerTestVpn.java`, also in the debug build only, is a VPN that notes every name the app looks up and answers nothing.

`Test instrumentation process crashed` means that Android ended the process in the middle of the test. Look for `TestPhone` in the
logcat files under `app/build/outputs/androidTest-results/`: the next test notes there how the processes before it ended
(`ended earlier`), and a main thread that does not answer for 2 seconds is listed with what it is doing. After 5 seconds Android ends the
test.

The tests switch off two things in the emulator. The Google Play services restart themselves while they are new, and Android then also
ends every app that is fetching a font from them, which each WebView does when it starts. Without a network, no page waits for prices
from foreign servers.

**Do not use `connectedDebugAndroidTest` while your phone is connected.** Gradle installs the app on every connected device and
removes it afterwards, with all its data. The tests refuse to run on a real phone, but that does not stop Gradle from removing the app.

F-Droid and Obtainium: [fdroid.md](fdroid.md).

## Phone layout

Below 768 px (`useNarrow`, Tailwind's `md`) the rules at the end of `frontend/src/index.css` apply: what is tapped is at least
44 px high, icon buttons also 44 px wide, and no text is under 11 px. Text may end with "…", a number never. Check with
`tools/ui_check.py`; `LayoutTest` looks at the same in the real app.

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

## Licences of what the app is built from

`frontend/src/licenses.json` is what the app shows under Settings, "Licences". It is generated; after any change of a
dependency (also a version update) run this and commit the result:

```bash
npm ci && npm ci --prefix frontend      # .venv with requirements.txt, and one Android build for Gradle's cache
ANDROID_HOME=<sdk> python3 tools/licenses.py
```

`requirements.txt` names `./third_party/bleach` by its path, so run pip from the main folder of the repository. After a change in
that folder give it a new version, still ending in `+foliowarden`; why it exists is at the top of its `bleach.py`.

`tests/test_licenses.py` fails when an npm, Python or declared Android package is missing, `LicensesTest` (part of
`./gradlew testDebugUnitTest`) when any module of the release APK is. Licence texts for packages that bring none are in
`tools/license_texts/`, those of packages only Windows installs too (`OTHER_SYSTEMS` in the tool).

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
│   ├── system.py        # the only place for what depends on the operating system (locks, child processes, private files)
│   ├── install.py       # set up on Linux; windows.py on Windows (also start and stop there), setup_common.py is what both do
│   ├── sealed.py        # encrypted files beside the database: login data, PDFs, AI logs
│   ├── uploads.py       # uploaded PDF statements: limits while reading, then archive and import
│   ├── encrypt_data.py  # encrypt existing data and back (foliowarden.sh encrypt|decrypt|encryption)
│   ├── applock.py       # optional password for the app on the PC
│   ├── web_headers.py   # security headers of every answer, content policy of the page (a new outside address goes in here)
│   ├── safety.py        # backups, data check, reference replay (CLI: backup|check|list|restore|golden-update)
│   ├── backups.py       # backups in the settings, restoring in the running server; quiet.py stops everything else meanwhile
│   ├── backup_place.py  # copies of the backups in a second place
│   ├── broker.py        # execution: pass-through broker (sim) and real-money broker with guards; broker_adapters/ for the bank (saxo.py: simulation only, alpaca.py and ibkr.py: paper account only, common.py: what they share)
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
├── tools/               # search for private data (privacy_check.py), guard against AI attribution (ai_notes.py), windows_installer.py
├── .githooks/           # the same search before every commit
├── third_party/bleach/  # small stand-in for a discontinued package that fints imports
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
├── foliowarden.ps1      # the same on Windows (experimental): finds Python and calls backend/windows.py
├── start.sh             # quick start script
└── requirements.txt     # Python dependencies
```
