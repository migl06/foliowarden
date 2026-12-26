# Access for AIs (MCP)

Back to the [overview](../README.md).

## AI access (MCP)

Under "Settings → AI" you let other AIs (Claude Code, Claude Desktop, Codex …) look into your depot. They can only read. **By default no AI has access.**

* **One access per AI** with a name, areas chosen one by one, an expiry date and, if wanted, percentages instead of amounts. The token is shown once and stored as a checksum only (`mcp_access.db` in the data folder). Revoking takes effect at once.
* **Areas:** overview, positions, transactions, history, allocation, dividends, taxes, watchlists, comparisons, plus sim depots and rounds. Watchlists marked private always stay hidden, as do the real-money account of the AI agent and your trading profile.
* **Percentages only** also leaves out quantities, prices, notes and reasons, because amounts could be worked out from them. For taxes only the number of sales remains.
* **Recent requests** shows which AI used which tool when, without contents (at most 90 days).
* **Two ways:** the AI starts `backend/mcp_share.py` itself (stdio, also works without the running app), or it asks `http://127.0.0.1:8642/mcp` (Streamable HTTP, while the app runs). Texts to copy are in the app.

**What this does not protect:** the encryption and the optional password of the app do not stop programs running as your user. An AI that may run commands on the computer or call the address of the running app reaches everything, even without a grant. If it may only read files, the encrypted ones stay hidden from it, your trading profile and some other files do not. The only remedy is to block the data folder and the address for it. The matching rule for Claude Code is on the same page; the app does not enter it. In `~/.claude/settings.json` it also applies to the AI of the simulation.

**Access from outside** (AI services on the internet) does not exist. Missing for it: a sign-in for remote access, authorisation with OAuth 2.1 as the MCP specification provides for HTTP, HTTPS on a server of its own and a limit on requests. Do not open the port to the outside until then.

## Older MCP server (simulation and analysis)

> This server has **no grants**: every AI that has it set up sees everything listed below. It belongs to the simulation and therefore stays unchanged. For other AIs use the AI access above.

`backend/mcp_server.py` offers your depot to an AI as an MCP server, without an API key, over your normal AI subscription.
It runs on the PC and reads the same database as the app (the FolioWarden server does not have to run).

**Already set up for Claude Code** in this folder (`.mcp.json`); approve it once on the first start.

**Other programs** (e.g. Claude Desktop): add it as a stdio server

```json
{ "mcpServers": { "depotlive": { "command": "/path/to/depotlive/.venv/bin/python",
                                 "args": ["/path/to/depotlive/backend/mcp_server.py"] } } }
```

**Ready-made prompts** (German): `depot_check`, `aktie_pruefen`, `ideen_finden`, `watchlist_pruefen`, `verkaufen_oder_halten`
(in Claude Code as `/mcp__depotlive__depot_check` and so on). Or simply ask, e.g. *"Check my depot and look for news on my biggest positions."*

**Tools:** depot and gains (`depot_overview`, `gains_by_stock`, `trading_behaviour`, `transactions`, `depot_history`),
stock analysis (`analyze_stock`, `compare_stocks`, `screen_ideas`, `get_quotes`, `search_stock`, `analyst_radar`, `trade_probabilities`),
evidence (`backtest_evidence`), simulation (`what_if` with tax), watchlists (`list_watchlists`, `watchlist_add`, …),
alarms (`alert_metrics`, `set_alert_rule`, `list_alert_rules`, `delete_alert_rule`) and the tools of the sim agent (`sim_*`).
The AI cannot change positions; it does not see watchlists marked **private**.

**Phone ↔ PC:** watchlists and alarms are synced in both directions; what is deleted on one device disappears on the other too.
