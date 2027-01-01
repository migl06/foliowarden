# FolioWarden

FolioWarden is an open-source portfolio tracker for stocks and ETFs on your own computer, for private investors who want AI agents to help with their portfolio only within limits they set. Linux and Android.

[Privacy](#privacy-where-is-your-data-and-who-can-read-it) · [Install](#install-the-portfolio-tracker-on-linux) · [Android](#install-on-android)

<img src="site/img/en-tour.webp" alt="Short film of FolioWarden with invented data: the dashboard, a card being moved, the list of positions and the simulation" width="800">

> [!WARNING]
> **Not investment advice.** Nothing FolioWarden shows is a recommendation to rely on. If you use it with real money, you do so
> at your own risk. It is not affiliated with any bank or broker.

> [!NOTE]
> Early software, tried on few devices so far.

## What can FolioWarden do?

**[Track your portfolio](#how-do-i-track-my-portfolio)**: Positions, history, dividends and taxes in one place.

<img src="site/img/en-dashboard.png" alt="Portfolio dashboard with value, gain, history chart and comparison with an index" width="800">

**[Let an AI read it, with rights](#what-may-an-ai-see)**: Off by default, read only, one token per AI.

<img src="site/img/en-ai-access.png" alt="Form that sets which areas a new AI may see, with or without amounts, and until when" width="520">

**[Test an AI agent with play money](#can-an-ai-trade-for-me)**: Under your rules, next to a control group without AI.

<img src="site/img/en-simulation.png" alt="Simulation comparing an AI agent with a rule depot without AI, your own depot and an index fund" width="650">

**[Connect your broker](#which-brokers-and-documents-are-supported)**: With plugins, or upload PDF statements.

<img src="site/img/en-plugins.png" alt="Plugin shop with six invented brokers, marked verified or not verified" width="800">

All pictures show invented data, including the brokers.

## Install the portfolio tracker on Linux

For Linux with systemd (tested on Arch Linux). Needed: `git`, Python 3.12 or newer, Node 22.13 or newer, `curl`, `xdg-open` and an
unlocked keyring with the Secret Service interface (GNOME Keyring, KWallet or KeePassXC), where the key of your data is kept.
On Debian and Ubuntu also `python3-venv`; their own `nodejs` package can be older than that.

```bash
git clone https://github.com/migl06/foliowarden.git
cd foliowarden
./foliowarden.sh install --dry-run   # shows everything, changes nothing
./foliowarden.sh install             # shows, asks, sets up
```

`install` creates a Python environment, builds the interface and writes user services, a menu entry and an icon. It enables no
timer and needs no administrator rights. Then open **FolioWarden** from your application menu, or run `./foliowarden.sh`. The app
runs at `http://foliowarden.localhost:8642`, in its own window if a Chromium-like browser is installed. At the first start it shows
a recovery code: write it down. `./foliowarden.sh uninstall` takes the set-up back and never touches your data. The data folder and
some other technical names still say `depotlive`, the app's former name. `install` also takes over a set-up made under that name.

**Try it with an invented portfolio** (no account, nothing of yours; after `install`):

```bash
.venv/bin/python backend/demo.py --home ~/depotlive-demo      # a new or empty folder
DEPOTLIVE_HOME=~/depotlive-demo DEPOTLIVE_PORT=8643 ./start.sh
```

Then open <http://localhost:8643>. Comparison values such as DAX or MSCI World still come from the internet. The demo folder is
not encrypted.

**Without installing services:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt     # from this folder, also after every update
.venv/bin/python -m playwright install chromium     # only for broker plugins on the PC
cd frontend && npm ci && npm run build && cd ..
./start.sh                                          # http://localhost:8642
```

### Windows (experimental)

**Nobody has tried this on Windows yet.** It is written from the documentation and tested on Linux with stand-ins, so expect
errors and keep your recovery code. Needed: `git`, Python 3.12 or newer from python.org (not the one from the Microsoft Store),
Node 22.13 or newer. No administrator rights.

```powershell
git clone https://github.com/migl06/foliowarden.git
cd foliowarden
powershell -ExecutionPolicy Bypass -File foliowarden.ps1 install --dry-run   # shows everything, changes nothing
powershell -ExecutionPolicy Bypass -File foliowarden.ps1 install             # shows, asks, sets up
```

Then open **FolioWarden** from the Start menu. [What differs from Linux](docs/usage.md#windows-experimental).

**Installer (beta, untested):** it brings Python and the built interface, so nothing else is needed. Nobody has tried it on a real PC
yet, it is not signed, and it is in no release. [Download, check and install it](docs/usage.md#windows-installer-beta-untested).

### Install on Android

For Android 8 or later (not yet tried on Android 8 itself); after installing, pair it with your PC ([how](docs/phone-sync.md)).

- **F-Droid, Droid-ify, Neo Store:** add our repository. The [project page](https://migl06.github.io/foliowarden/#android) has the
  link and the QR code as soon as the repository is online.
- **Obtainium:** add `https://github.com/migl06/foliowarden`, or use the link on the
  [project page](https://migl06.github.io/foliowarden/#android).
- **APK:** the [releases page](https://github.com/migl06/foliowarden/releases) has a signed `foliowarden-<version>.apk` and
  `SHA256SUMS`. Put both into one folder and check the file with `sha256sum -c SHA256SUMS` before you install it.

All of them give you the same file with the same signature, so you can change between them. An app you built yourself and debug
builds have another signature: save a backup in the app and uninstall it first.

## How do I track my portfolio?

**Positions**

<img src="site/img/en-positions.png" alt="List of stock positions with quantity, price and gain" width="800">

**Allocation**

<img src="site/img/en-structure.png" alt="Allocation of the portfolio by sector with a diversification check" width="800">

**Phone**

<img src="site/img/en-phone.png" alt="Portfolio overview on a phone-sized screen" width="280">

- **Portfolio:** positions, transactions, history, allocation, dividends, taxes (German rules), watchlists and alarms.
- **Your dashboard:** choose, move and resize cards. Compare your portfolio with any stock, ETF, index or a fixed rate.
- **Notifications:** all off by default; choose each kind and how it reaches you (in the app, system, ntfy).
- **Phone:** the Android app computes on the phone and syncs with your PC, end-to-end encrypted, without open ports. Its
  [home-screen widgets](docs/usage.md#widgets-on-the-phone) show the depot and the figures you choose.
- **Languages:** English, German, French and Spanish (the last two translated automatically), in the app and in the terminal
  messages of install, start and checks.

[Using the app](docs/usage.md)

## Which brokers and documents are supported?

The app contains no broker itself. Under **Sync → Connect a bank or broker** you install a plugin for yours, if there is one, on the PC
and on the phone. The list of plugins comes from GitHub. The shop shows what a plugin reads, which servers it talks to and whether somebody checked it. Plugins are unofficial. They
run openly as automation, so a broker may refuse them, and they can break when a broker changes its pages.
[How plugins work and how to write one](docs/plugins.md).

Security statements can also be read as PDF. The text is recognised by German wording; compare the result with your broker.
A statement that is not clear (kind, date, amount in euros) is refused with the reason.

## What may an AI see?

- **AI access over MCP** (Model Context Protocol): off by default. Each AI gets its own token, with areas you pick, an expiry date
  and, if you want, percentages only. Read only. [Details](docs/ai-access.md). What an AI reads this way goes to the provider of
  that AI.
- **Ask your portfolio** and **AI cards on the dashboard** (PC, with [Claude Code](https://claude.com/claude-code) signed in, or with
  your own API key for OpenRouter or another provider in the OpenAI format, or with Codex CLI, Gemini CLI or a command of your own;
  these three are off by default and could read your files, [details](docs/usage.md#other-programs-codex-gemini-own-command)). For a question, the values it needs are sent to
  the model. For the AI cards, no values are sent unless you allow it in the settings; the switch
  names who gets them and goes off when you change the provider. You can switch both off under "Settings → AI".

These grants limit what an AI gets **through MCP**. They do not stop an AI that may read your files or run commands on your
computer.

## Can an AI trade for me?

Only with play money. An agent trades a paper portfolio under rules you write yourself, next to a control group without AI. No
strategy, rules or stock list are included, and without a complete profile nothing is traded. It needs Claude Code.
[Details](docs/simulation.md).

**Trading profile:** rules, stock list and agent instructions are yours and live in the folder `profil/` of your data folder, never
in the code. The app offers a form for the first profile. [Fields and timer](docs/simulation.md#trading-profile).

**Real money** is not usable today. The safeguards for such a run exist (dry run first, limits per order and day, kill switch), but
**no broker adapter for real money is included**, and nothing has been tested with a real bank. Three for play money are there
to be tried out: [Saxo's simulation](docs/simulation.md#saxos-simulation), [Alpaca's paper account](docs/simulation.md#alpacas-paper-account)
and [Interactive Brokers' paper account](docs/simulation.md#interactive-brokers-paper-account).

## Privacy: where is your data, and who can read it?

Your portfolio is stored on your computer, and on your phone if you pair it. There is no FolioWarden server and no account. The
server listens on `localhost` only. PINs and TANs are not stored.

### What is encrypted on the PC?

- **Database and backups:** in a new data folder they are encrypted (SQLCipher, AES-256). The key lies in your system's keyring.
- **Files:** login data (the phone sync key, your AI API key, the set-up for real-money orders), uploaded PDFs and the logs of AI
  rounds are encrypted too (AES-256-GCM).
- **Older data folders** stay unencrypted until you run `./foliowarden.sh encrypt`. Old unencrypted backups stay until you delete
  them with `./foliowarden.sh encryption delete-plain`.
- **Recovery code:** the app shows it at the first start. It opens a second copy of the key, for a new computer or a lost keyring.
  Without keyring and code the data cannot be read.

### What is encrypted on the phone and on the way there?

- **Phone:** the app's database, its sync key and the state of the widget are encrypted (AES-256-GCM). The key is protected by the
  Android Keystore. There is no recovery code on the phone: pair it again with the PC.
- **Sync between PC and phone:** end-to-end encrypted over [iroh](https://www.iroh.computer). Only phones you paired are accepted.
  A relay server may pass the data on; it cannot read it, but sees that your devices connect.

### Can I lock the app with a password?

Yes, on the PC and, separately, on the phone ("Settings → Security"). It is optional and off by default. The app then locks at
start and after the time you choose without use. On the phone you can also allow fingerprint or face (Android 10 or later). It keeps people away who
have your open computer or unlocked phone; it is not a second encryption.

### What is not encrypted?

- Your trading profile (`profil/`), because you edit it by hand.
- On the PC: view settings (among them search history, login names a plugin remembers and the draft of the profile form), stored
  prices (they show which stocks you looked at), installed plugins, a few settings files and the names of the PDFs. On Windows also
  `server.log`, the messages of the server.
- On the phone: view settings.
- Every export and "Save backup" file.
- The demo portfolio.

### What does the encryption not protect against?

- **Any program running as your user**, including an AI that may read files or run commands: it can ask the unlocked keyring or
  the running app and reach everything, with or without a password.
- Without a password (the default), the local address of the app answers any program on your computer.
- Without a confirmed recovery code, `./foliowarden.sh password reset` in a terminal sets a new password without proof.

Encryption and locks are new: they are tested automatically with stand-ins for the keyring and the Android Keystore, not yet on a
range of real devices, and nobody independent has audited them.

### What leaves my computer?

Requests for prices, logos and charts go to outside services, which see which securities are asked for. Plugins talk to your
broker. AI features send what they need to the model, and notifications go to ntfy only if you turn it on.
[SECURITY.md](SECURITY.md#what-goes-out) lists every destination.

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Questions

### Which brokers does it work with?

Those with a [plugin](#which-brokers-and-documents-are-supported). PDF statements can be uploaded as well.

### Does the AI trade with real money?

No. The AI agent trades play money in a paper portfolio. AI access over MCP is read only. No broker adapter for real orders is
included.

### Is it free and open source?

Yes. There is no paid version. The app is open source under the [GNU AGPL 3.0 or later](LICENSE).

### How is it different from other portfolio trackers?

Good open-source trackers exist, and they are older and more complete in many ways. As stated in their READMEs on
24 December 2026:

- [Ghostfolio](https://github.com/ghostfolio/ghostfolio) (AGPL-3.0) is a self-hosted web app that runs with PostgreSQL and
  Redis. It has an experimental MCP server, off by default.
- [Wealthfolio](https://github.com/afadil/wealthfolio) (AGPL-3.0) keeps data locally, runs on Windows, macOS, Linux, iOS,
  Android and Docker, can encrypt its database and has an MCP endpoint, off by default.
- [Portfolio Performance](https://github.com/portfolio-performance/portfolio) (EPL) tracks and evaluates the performance of a
  portfolio; its README mentions no AI features.

FolioWarden's focus is the limit on AI agents: a paper-trading agent bound by your rules and measured against a control group
without AI, and a separate token for each AI that can show percentages only.

### What is planned?

None of this is built yet:

- **Windows:** an installer that is tried on real PCs and part of the releases; so far there is an untested beta ([#30](https://github.com/migl06/foliowarden/issues/30), [#29](https://github.com/migl06/foliowarden/issues/29))
- **Taxes:** complete German tax rules, later other countries ([#38](https://github.com/migl06/foliowarden/issues/38), [#39](https://github.com/migl06/foliowarden/issues/39))
- **Backups:** back up and restore from within the app ([#31](https://github.com/migl06/foliowarden/issues/31))
- **Updates:** a notice when a new version is available ([#32](https://github.com/migl06/foliowarden/issues/32))
- **Brokers:** plugins for more banks and brokers
- **AI agent:** choose which AI trades the paper portfolio, not only Claude
- **Phone:** use the features of your PC from the phone app, such as asking questions or running the agent
- **Own server:** run FolioWarden without your PC, reachable over HTTPS with a sign-in, also for AI services

## Contributing

Bug reports and ideas are welcome. Pull requests from others are not accepted yet:
[CONTRIBUTING.md](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md).
**Never post portfolio or login data.**

## License

The app is licensed under the [GNU AGPL 3.0 or later](LICENSE). The licences of what it is built from are in the app under
Settings, "Licences".
