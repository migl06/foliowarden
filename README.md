# FolioWarden

FolioWarden is a portfolio tracker for stocks and ETFs that is open source and runs on your own computer. It is for
private investors who want their portfolio in one place and want AI agents to help without giving them free rein: an AI reads
your portfolio over MCP (Model Context Protocol) only as far as you allow, or trades a paper portfolio under rules you write,
next to a control group without AI. Linux and Android.

English · [Deutsch](README.de.md)

> [!WARNING]
> **Not investment advice.** Nothing FolioWarden shows is a recommendation to rely on. If you use it with real money, you do so
> at your own risk. It is not affiliated with any bank or broker.

> [!NOTE]
> Early software, not released yet. The terminal output and most of the detailed guides are in German.

![Portfolio dashboard with value, gain, history chart and comparison with indices, using an invented portfolio](site/img/en-dashboard.png)

| Positions | Allocation | Phone |
|---|---|---|
| ![List of stock positions with quantity, price and gain](site/img/en-positions.png) | ![Allocation of the portfolio by sector with a diversification check](site/img/en-structure.png) | <img src="site/img/en-phone.png" alt="Portfolio overview on a phone-sized screen" width="200"> |

All pictures show the invented demo portfolio.

## Install the portfolio tracker on Linux

For Linux with systemd (tested on Arch Linux). Needed: `git`, Python 3.12 or newer, Node 22 or newer, `curl`, `xdg-open`.
On Debian and Ubuntu also `python3-venv`.

```bash
git clone https://github.com/migl06/foliowarden.git
cd foliowarden
./foliowarden.sh install --dry-run   # shows everything, changes nothing
./foliowarden.sh install             # shows, asks, sets up
```

`install` creates a Python environment, builds the interface and writes user services, a menu entry and an icon. It enables no
timer and needs no administrator rights. Then open **FolioWarden** from your application menu, or run `./foliowarden.sh`. The app
runs at `http://foliowarden.localhost:8642`, in its own window if a Chromium-like browser is installed.
`./foliowarden.sh uninstall` takes it back and never touches your data. The data folder and some other
technical names still say `depotlive`, the app's former name. `install` also takes over a set-up made under that name.

**Try it with an invented portfolio** (no account, nothing of yours):

```bash
.venv/bin/python backend/demo.py --home ~/depotlive-demo      # a new or empty folder
DEPOTLIVE_HOME=~/depotlive-demo DEPOTLIVE_PORT=8643 ./start.sh
```

Then open <http://localhost:8643>. Comparison values such as DAX or MSCI World still come from the internet.

**Without installing services:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # only for broker plugins on the PC
cd frontend && npm ci && npm run build && cd ..
./start.sh                                          # http://localhost:8642
```

**Android:** there is no download yet. [Build the app yourself](docs/entwicklung.md#android-app-bauen) (German), then pair it
with your PC ([how](HANDY-SYNC.md), German).

## Features: stocks, ETFs, dividends and AI agents

- **Portfolio:** positions, transactions, history, allocation, dividends, taxes (German rules), watchlists and alarms.
- **Your dashboard:** choose, move and resize cards. Compare your portfolio with any stock, ETF, index or a fixed rate.
- **Notifications:** all off by default; choose each kind and how it reaches you (in the app, system, ntfy).
- **Phone:** the Android app computes on the phone and syncs with your PC, end-to-end encrypted, without open ports.
- **AI access over MCP:** off by default. Each AI gets its own token, with areas you pick, an expiry date and, if you want,
  percentages only. Read only. [Details](docs/ki-zugang.md) (German).
- **Ask your portfolio** and **AI cards on the dashboard** (PC, with [Claude Code](https://claude.com/claude-code) signed in, or with
  your own API key for OpenRouter or another provider in the OpenAI format). For a question, the values it needs are sent to
  the model.
- **AI trading in a paper portfolio:** an agent trades play money under rules you write yourself, next to a control group
  without AI. No strategy, rules or stock list are included. Without a complete profile nothing is traded.
  [Details](docs/simulation.md) (German).
- **Languages:** English, German, French and Spanish (the last two translated automatically).

## Supported brokers: plugins and PDF statements

The app contains no broker itself. Under **Sync → Connect a bank or broker** you install the plugin for yours, on the PC and on the phone.
The shop shows what a plugin reads, which servers it talks to and whether somebody checked it. Plugins are unofficial and can
break when a broker changes its pages. [How plugins work and how to write one](docs/plugins.md).

Security statements can also be read as PDF. The text is recognised by German wording; compare the result with your broker.

## Privacy and security: your data stays on your computer

- Your portfolio is stored on your computer (and your phone). There is no FolioWarden server and no account.
- The server listens on `localhost` only. PINs and TANs are not stored.
- In a new data folder the databases, login data, PDFs and AI logs are encrypted, with the key in your system's keyring (Secret
  Service). An older data folder stays as it is until you run `./foliowarden.sh encrypt`. Your trading profile is not encrypted.
- The phone app encrypts its data with a key protected by the Android Keystore.
- A password for the app on the PC is optional and off by default ("Settings → Security"). It protects against people at your open
  computer, not against programs: **any program running as your user**, including an AI that may read files or run commands, can
  reach everything, whatever you allowed over MCP.
- The phone app has such an optional password too, separate from the PC and with fingerprint or face if you like.
- Prices, logos and charts come from outside services, which see which securities are asked for.
  [SECURITY.md](SECURITY.md) lists where data lives and what goes out.

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Real money (“Echtgeld-Anbindung”)

Not usable today. The safeguards for an AI run with real money exist (dry run first, limits per order and day, kill switch),
but **no broker adapter is included**, and nothing has been tested with a real bank. [Details](docs/simulation.md) (German).

## Trading profile (“Handelsprofil”)

Rules, stock list and agent instructions are yours and live in the folder `profil/` of your data folder, never in the code.
The app offers a form for the first profile. [Fields and timer](docs/simulation.md#handelsprofil) (German).

## Quick answers

### Which brokers does it work with?

Every broker with a [plugin](#supported-brokers-plugins-and-pdf-statements), and PDF statements can be uploaded.

### Where is my data?

In a folder on your computer (and, if you pair it, on your phone). There is no FolioWarden server and no account. A new
data folder is encrypted, except for your trading profile and some settings. Some things do leave the computer: requests for
prices and logos, and, if you use the AI features, the values they need.

### Does the AI trade with real money?

No. The AI agent trades play money in a paper portfolio. AI access over MCP is read only. No broker adapter for real orders is
included.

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
without AI, and a separate token for each AI that can show percentages only. It has no releases yet.

## Roadmap

None of this is built yet:

- Login
- Own server with HTTPS, and AI access from outside your computer
- More broker plugins
- Free choice of the AI model for the agent
- Controlling the PC from the phone
- Downloads of releases, including the Android app

## Contributing

Bug reports and ideas are welcome. Pull requests from others are not accepted yet:
[CONTRIBUTING.md](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md).
**Never post portfolio or login data.**

## License

The app is licensed under the [GNU AGPL 3.0 or later](LICENSE).
