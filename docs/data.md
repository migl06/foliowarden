# Data and data safety

Back to the [overview](../README.md).

## Data folder

Program and data are kept apart. `python backend/paths.py` shows the folder in use. The first match wins:

1. `DEPOTLIVE_HOME` from the environment. It then has to be set for the server **and** all systemd services, otherwise they work on different data.
2. `data/` in the project, if it holds a `depot.db` (or its copy `depot-kopie.db`): older installations keep working unchanged.
3. `~/.local/share/depotlive/`, on Windows `%LOCALAPPDATA%\foliowarden`, created on the first start.

It holds database, backups, round logs, cache and `pdf_uploads/` (in case 2, `pdf_uploads/` stays next to `data/`). Where `data/…` appears below, this folder is meant. New folders, databases and backups can be read by your user only. On Windows an existing folder you choose yourself keeps its rights: if other users get into it, the log and "Settings → Data" say so.

**Moving away from `data/`:**

```bash
./foliowarden.sh stop
.venv/bin/python backend/move_data.py --dry-run     # checks everything, changes nothing
.venv/bin/python backend/move_data.py               # copies, checks the copy, only then switches over
./foliowarden.sh start
```

The script stops while a program still uses the data (also an MCP server in an open AI session). The old state stays as `data-alt-<time>/` and `pdf_uploads-alt-<time>/` in the project. In place of `data/` there is then a small text file, so that nothing creates an empty database there by mistake.
**Back:** stop the server, rename `~/.local/share/depotlive`, delete the text file `data` and rename the two old folders back. What was added since the move is only in the renamed folder.

## Encryption

**New data folders** are encrypted (SQLCipher, AES-256): `depot.db`, its copy, the backups, `mcp_access.db` and `broker_orders.db`. **Existing unencrypted folders stay as they are**, also after an update, until you convert them yourself (below). Single files beside them are encrypted too (AES-256-GCM): `ai_provider.json`, `device_sync.json`, `broker_live.json`, the PDFs in `pdf_uploads/` and the logs in `sim_agent/` and `sim_agent_live/`. Not encrypted are `profil/` (you edit it by hand), the kill switch file `KILL_LIVE` (it works without a key), `saxo_token` and `alpaca_keys` if you created them (access to Saxo's simulation for one day and to a paper account at Alpaca), `ibkr_gateway.pem` (the certificate of IBKR's gateway on your computer, not a secret), `app.json` and other files, see [SECURITY.md](../SECURITY.md#where-data-lives). A sample depot (`demo.py`) is not encrypted either.

* **Key:** random, one per data folder. It lies in the system's keyring (Secret Service: GNOME Keyring, KWallet, KeePassXC), on Windows in the Credential Manager, for this computer only. `datakey.json` next to the database only names the entry. Each process fetches the key itself.
* **Recovery code:** the app shows it once after the first start. It opens a second, encrypted copy of the key in `datakey.json`, for example on a new computer. Until you have confirmed it, the app offers a new one at every opening; the previous one then no longer counts. You make a new code under "Settings → Data" or with `./foliowarden.sh encryption new-code`; the old one counts until the new one is confirmed. Older copies of `datakey.json` are still opened by the old one.
* **To another computer:** copy the whole data folder, start the app, enter the code. Or only a backup: copy the folder `backups/` (it holds `datakey.json`, without it the code is no help), run `safety.py restore <file>` there and enter the code. The data gets the key of the new folder, and the app offers a new code for it.
* **No key** (keyring locked, not reachable, entry gone): the app says what to do and creates nothing unencrypted. Background runs end with the reason in the log and open no window.
* **What this does not protect:** a program running as your user can ask the open keyring and the running app.
* **Restoring and checking** work with both kinds (`safety.py restore|check <file>`). The database keeps its kind and key. If the encrypted `depot.db` is damaged, `safety.py restore` puts it aside as `depot.db.defekt-<time>`.
* **Looking at PDFs and logs:** you open PDFs in the app under "Sync → Documents", the logs are with the rounds. Other programs cannot read the files. `./foliowarden.sh encryption show <file> > plain.pdf` writes an unencrypted copy. Do not rename or move the files, or they can no longer be opened (the old name helps). PDFs that you put into the folder yourself stay unencrypted until you run `encrypt` again.
* **Export** (`/api/backup/export` and "Save backup" on the phone): always unencrypted, and the file or app says so.

### Password for the app on the PC

Optional and off by default: "Settings → Security → Ask for a password". The app then asks at every start and after the chosen time without a click, key or scroll (1, 5, 15, 30 or 60 minutes, or only at the start). Automatic refreshing does not count. "Lock now" locks all open windows.

* **What it protects against:** people at your open computer. Not against programs running as your user, and not against someone who uses a terminal here.
* **What keeps running:** AI rounds, stops, phone sync, notifications and AI access with its own token. While a password is set, notifications outside the app name no amounts.
* **Broker sync:** it keeps the app open for up to 10 minutes, because that long you are in the broker's window or at the TAN.
* **Wrong attempts:** after the third one the waiting time grows, up to 5 minutes.
* **Forgotten:** "Forgot your password?" and enter the recovery code, or `./foliowarden.sh password reset`. Without a confirmed code the command sets a new password without proof. `./foliowarden.sh password` shows whether one is set, `password off` switches it off with the password.
* **Backups** hold the state of their time, including the password or that none was set.

### On the phone

The Android app encrypts its database, its sync key and the state of the widget (AES-256-GCM). The data key is protected by a non-extractable key in the Android Keystore. There is no recovery code there, because the PC has the data.

* **Data of earlier versions** stays readable and is encrypted at the next save, value by value.
* **Locked screen:** widget, sync and alarms keep working.
* **Key gone:** the app says so when opened and deletes nothing by itself. Restart the phone first. If that does not help, choose "Start over" and pair again. What was only on the phone is lost.
* **Not encrypted** are view settings such as the search history, and saved exports.

### Password for the app on the phone

Optional and off by default, with the same choices as on the PC: "Settings → Security → Ask for a password". It applies to this phone only, is not synced and is in no backup. From Android 10 you can also allow fingerprint or face; the password still works.

* **When it locks:** at every opening of the app and after the chosen time without use. The time also runs in the background and with the screen off. A broker sync keeps the app open for up to 10 minutes.
* **While a password is set,** the widget shows "Locked", notifications name no amounts, and screenshots and the preview in recent apps are off.
* **What keeps running:** sync, alarms and notifications.
* **What it protects against:** people holding your unlocked phone. Whoever can set up their fingerprint on the phone also gets into the app with it, if you allowed it.
* **Forgotten:** "Forgot your password?" deletes all data of the app on the phone, then you pair again. What was only on the phone is gone.

### Encrypting existing data

```bash
./foliowarden.sh install                    # once after the update, gets missing packages
./foliowarden.sh encrypt                    # converts
./foliowarden.sh encryption                 # shows the state and old unencrypted copies
./foliowarden.sh encryption delete-plain    # deletes these copies, asks first
./foliowarden.sh decrypt                    # undoes the encryption
```

Have pen and paper ready and close AI sessions with MCP access first. `encrypt` stops the app and its timers and starts them again afterwards. While an AI round is running, it aborts.

1. A new backup, also of `mcp_access.db` and `broker_orders.db`, and a check.
2. New files in the folder `umstellung/`. Every table is compared row by row with the original, plus the checksum chain of the simulation.
3. The recovery code appears, you type it from your note.
4. Only now the new files take the place of the old ones, `depot.db` first.
5. Then the single files, one by one: write anew, read back from disk, compare, replace. No unencrypted copy of them remains. On the way back, a damaged file stops everything before anything changes.

Up to step 4 an abort changes nothing, not even a power failure. After that each file is replaced in one step. If it breaks off in between, some files are encrypted and others not yet. The app keeps working with that, and the same command does the rest.

**What remains unencrypted:** the old backups stay, rotation does not delete them either. Deleting works only with a confirmed code and an encrypted backup that reads without errors. Folders `data-alt-<time>/` from a move are only listed. Other copies are unknown to the app: snapshots or backups of your home folder, cloud folders, USB sticks. On SSDs deleted data can stay readable for a while.

After `decrypt` new backups are unencrypted. The encrypted ones stay readable, their key stays in the keyring and `datakey.json` in `backups/`.

## Dashboards

The setting `dashboards` in the database holds a list per depot in display order:

```json
{"version": 1, "updated_at": "…", "depots": {"real": [
  {"id": "overview", "name": "Overview", "groups": [{"id": "g1", "title": "Trading", "color": "sky"}],
   "cards": [{"id": "a", "type": "kpis", "span": 4, "opts": {}},
             {"id": "b", "type": "ki", "span": 1.5, "height": 240, "group": "g1", "ki": {"kind": "bar", "source": "positions"}}]}],
  "sim": [], "regel": [], "live": []}}
```

* `span` is the width in quarters of the window (normal cards 1 to 4, AI cards also values in between), `height` the minimum height in pixels (0 or missing = by content; normal cards carry the field only when set). The order of the cards is the display order. `color` is optional.
* `type` is a card from `frontend/src/dashboards.json` or `ki`; under `ki` is the description that `backend/ki_dashboard.py` checks when saving.
* `opts` are the settings of the card. What it offers is a list in it (`lines`, `ranges`, `modes`, `tabs`, `columns`, `figures`); if one is missing, the card's default applies (`frontend/src/cardChoices.js`).
* `seen` in `ki` marks a card made while the AI could read values; an id starting with `gv` marks such a group. Their texts are hidden from the AI once it may no longer read values.
* The "Dashboard" tab shows all dashboards of the depot as tabs, both kinds of cards in one grid. The phone shows them too, AI cards with the values of the last sync: `backend/ki_phone.py` calculates them on the PC (at most 10 seconds and 8 MB for all, 1 MB per card), the phone keeps them encrypted under `ki_values`. They are in no backup.
* A depot without a usable entry shows its default (`dashboards.json`); reading never writes. An unreadable state moves to `dashboards_broken` before anything new takes its place.
* Interface: `GET /api/dashboards`; `POST /api/dashboards` with `depot` and `dashboards` (the whole list of the depot). An already saved AI card that no longer passes the check is kept.

The earlier settings `ui_config` and `ki_dashboards` were taken over once on the first start and stay unchanged as a backup.

## Data safety and changes without risk

**What happens automatically**

* **Backups** (`data/backups/`, each with a file of key figures): at server start, hourly by `sim_watch`, before every broker sync, before sim start, end and rule change and before every AI round. All of the last 24 hours are kept, after that one per day (30 days) and one per month. Of several backups of one day the fullest wins; one that holds clearly less than an earlier one is marked "suspicious" and never preferred.
* **Second database** (`data/depot-kopie.db`): brought up to date with every backup, unless the backup is suspicious. If `depot.db` is broken or gone: `./foliowarden.sh stop`, then `.venv/bin/python backend/safety.py restore <data folder>/depot-kopie.db`.
* **Broker sync is atomic** (`database.replace_positions`): either the whole new list of positions or no change at all. An empty answer of the broker deletes nothing. `clear_all_positions` demands `confirm=True`.
* **Check** (`/api/health`, red banner in the app, `./foliowarden.sh check`): SQLite integrity, checksum chain of the sim ledger, every earlier backup must still be part of the ledger (so a truncated ledger shows too), positions and transactions not suddenly gone, and the **reference replay** (below). On a finding the automatic sim jobs (`sim_watch`, AI round) are paused instead of acting on a wrong state; a message can be sent too (see "Notifications").
* **What the AI sees is recorded** (`data/ai_surface.json`): instructions, tool descriptions, hard rules and stock list as a fingerprint. If one of them changes, the data check and a test fail and the sim jobs stop until you confirm it with `.venv/bin/python backend/safety.py surface-update` (e.g. for a new prompt version). The simulation is the basis of its evaluation and must never change by the way, also not through the real-money account.
* **How the sim AI is called is recorded too** (`tests/sim_call_hashes.json`, checksums only): start command, input, environment, MCP tools and the fields of `sim_status`/`sim_candidates`. Check: `.venv/bin/python -W ignore -m unittest tests.test_sim_call tests.test_real_history`. This test needs your trading profile. The readable version for comparison is in `data/sim_aufruf_referenz.json`. Only after a wanted change of the agent: `.venv/bin/python -m tests.sim_call write`.
* **An invalid number no longer breaks a page:** NaN/Infinity from data sources become `null` in the API, the answer carries the header `X-Depotlive-Sanitized` (the smoke test reports it as a note).
* **Phone:** an import from the PC is aborted if it holds clearly less data than the phone; the previous version is kept for one generation (`/api/backup/restore-previous`).

**Changing the algorithm or the simulation**

1. First `./foliowarden.sh check` (tests, data check, smoke test of the running server).
2. Change. Rules of a running run only with `simulation.change_rules(...)`, never through a new run.
3. `./foliowarden.sh restart`: first checks syntax, trading profile, import and all tests and does **not** restart if something fails. Then backup, restart and smoke test over all GET endpoints.
4. The **reference replay** (`data/sim_golden.json`) records how the code evaluates every sim entry so far. If a code change alters an old result, `tests/test_real_history.py` fails and the sim jobs stop. Wanted? Then `.venv/bin/python backend/safety.py golden-update`, otherwise take the change back. While everything agrees, the reference grows with the ledger automatically.

**If something goes wrong after all**

"Settings → Data" on the PC lists the backups. "Check" reads one completely, "Restore" puts it back after a question that names the bookings now and then:

* Meanwhile the server answers nothing else, and background jobs and the phone sync rest. During a round of the simulation it refuses.
* Today's state is saved first as `vor-restore`. The backup is then written in one transaction and compared row by row. Whatever stops it, the state from before is still there or is put back.
* With an app password it asks for it again. The password stays today's, also if the backup is older.
* If the simulation has more entries now than in the backup, the data check reports the missing ones and the simulation stays paused. Restoring the `vor-restore` backup takes that back.

If the app does not start any more, in the terminal:

```bash
.venv/bin/python backend/safety.py list                 # backups with positions/transactions
./foliowarden.sh stop
.venv/bin/python backend/safety.py restore depot-<timestamp>-<reason>.db   # saves the current state first as vor-restore
./foliowarden.sh start
```

Backups and second database lie on the same disk as the original. Against a disk failure helps only a copy somewhere else:

**Second place** ("Settings → Data"): a folder on another disk or a network drive. After every backup a process of its own (`backend/backup_place.py`) copies it there, writes it under another name first, renames it and reads it again. The app does not wait for it.

* It needs an encrypted data folder and a confirmed recovery code. The key file goes along as `datakey-<id>.json`; it opens nothing without the code.
* The last 30 copies stay, and of backups marked "suspicious" 30 more. Deleted are only files with the app's own name and the id of this data folder (`depot-<time>-<reason>.<id>.db`). Everything else in the folder stays.
* If the place is not reachable or full, the page says so and the copies are made up for after the next backup. It also warns if the folder is on the same disk, and if the last copy is older than 7 days. On Windows two partitions of one disk count as two disks.
* The folder is in `backup_place.json` in the data folder, in no backup.
* On another computer: start the app there, then `safety.py restore <copy>` and enter the recovery code.

Tests: `.venv/bin/python -m unittest discover -s tests -t .` (offline, on a throwaway database; only the reference replay reads the real sim data, read only). They use the invented profile in `tests/profil/`; tests that need your real profile skip themselves without it.
