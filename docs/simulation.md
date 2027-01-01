# Simulation and real money

Back to the [overview](../README.md). **No investment advice.** Whoever trades with real money does so at their own risk.

## Trading profile

The app brings no trading strategy of its own. Rules, stock list and the instructions to the AI agent are private and lie in the folder `profil/` in the data folder, never in the code. **Without a complete profile nothing is traded:** start, buys, sells and all sim jobs stop and say what is missing. The rest of the app runs as usual, and earlier runs stay visible.

| File | Content |
|---|---|
| `rules.json` | rules of a run (`run`), figures of the simulation and time of the round (`engine`), rules of the comparison group without AI (`control_group`). Optional: thresholds for notes on the real depot (`advisor`, `backtest`, `swing_signal`, `depot_check`) and for the display (`view`) |
| `universe.json` | allowed shares, benchmark ETF, ISINs for prices from Tradegate |
| `known_stocks.json` | optional: part of a name → symbol, ISIN and name, so that a sync recognises shares faster |
| `prompt.md`, `prompts/` | instructions to the AI agent, earlier versions |
| `texts.json` | task per round, preamble for the real-money run, explanations in the tab "AI agent" (`guide`) |

* **Creating it in the app:** while there is no profile, the account "Simulation" shows a form: one field per rule with its allowed range, shares from the search, no preset values. The instructions to the AI agent start as a neutral text from `example_profile/`. The app never changes an existing profile; later changes you make in the files. Shares from the form have no Tradegate ISIN, so US stocks are traded during US exchange hours only.
* **Template:** `tests/profil/` is a complete, invented example (not a recommendation). What each field means is at the top of `backend/rulebook.py`.
* **Check:** `.venv/bin/python backend/rulebook.py`
* While a simulation runs and the profile is missing, `./foliowarden.sh restart` does not restart.
* **Timer of the daily round** (the time comes from the profile; run again after a change):

```bash
./foliowarden.sh install
systemctl --user enable --now foliowarden-sim.timer
```

A running run keeps the rules it was started with. New values in the section `run` apply from the next run. The app's backups hold the database only, back up the folder `profil/` yourself.

On [Windows (experimental)](usage.md#windows-experimental) there are no timers yet: you start every round yourself.

## AI round while the laptop sleeps

`backend/sim_wake.py` wakes the laptop from sleep two minutes before the AI round, also with the lid closed, keeps it awake until the round is done, and puts it to sleep again unless someone is using it by then.

* **Only when needed:** `foliowarden-wake.timer` checks hourly when the next round really takes place (simulation running, exchange open) and sets an alarm for exactly that. No waking on holidays.
* **If the laptop is already on,** nothing happens.
* **Without internet or with an almost empty battery** it goes back to sleep at once. A missed round is made up as soon as the laptop is used and there is still trading.
* **After a Claude limit** it is woken again for the retry.
* **Switched off completely it does not work:** disk encryption asks for the password at start.

```bash
./foliowarden.sh install && systemctl --user enable --now foliowarden-wake.timer
systemctl --user list-timers 'foliowarden-wake*'   # when it is woken next
journalctl --user -u 'foliowarden-wake*'          # what happened at waking
systemctl --user disable --now foliowarden-wake.timer && systemctl --user stop 'foliowarden-wake-*.timer'    # switch off
```

## Real-money connection (prepared, no real bank yet)

**A separate run of the AI agent with real money, same rules, nothing changed in the sim run.** The real-money account is a third book `live` (own table, own checksum chain, own runs, own money) and shares nothing with the simulation but the rules. The AI agent runs there a second time, with the same tools, the same instructions and the same hard rules, but makes its own decisions. The two accounts are independent; each has its own stake.

* **What the agent reads:** for the simulation exactly `prompt.md` from your trading profile, nothing added (a test checks this byte for byte). For the real-money run the same file with a single paragraph in front (`live_preamble` in `texts.json` of the profile) that says what is true: this run trades with real money, and "Sim-Depot" and "Spielgeld" in the following text mean the real-money account here. Telling the agent that real money is play money is not something I build in. To change the paragraph you change only this text; the rest stays the same for both runs.
* **Flow:** `sim_watch.py` starts the daily round of the real-money run from the time in the profile (one attempt per day), repeats it after a Claude limit and starts extra rounds for positions in the target zone, each apart from the rounds of the simulation. Own state values (`…_live`), own logs (`data/sim_agent_live/`). The MCP tools of the run work on the real-money book through `DEPOTLIVE_SIM_BOOK=live`. By hand: `python backend/sim_agent.py --book live --manual` or "Start a round now" in the real-money account.
* **Labelling:** the app says real money everywhere for this account (depot menu "Real money · AI agent", red header, rules, banner). The tab exists before a bank is connected and then shows an empty view.
* **Guards:** setting up and releasing only by hand in the shell, always starting as a **dry run** (orders are logged, nothing sent), limits per order / per day / orders per day, kill switch file `data/KILL_LIVE`, write-ahead log of all orders in `data/broker_orders.db`. Every sent order needs a ledger entry and the broker account has to match the ledger, otherwise the data check fails and the sim jobs stop. When starting a real-money run you enter the stake; it is checked against the free cash at the broker. The real-money view is never restored automatically.
* **Only tested adapters may send:** every adapter names in `TESTED` how it was tested: `fake` (imitated answers only), `simulation` (passed against the bank's test system) or `real` (has carried out real orders). `setup`, `status` and the banner in the app show it. `go-live` and every single order refuse an adapter that is `fake` or names nothing. The dry run works with all of them.
* **Stops lie at the broker:** a buy sends the protective stop along, triggered stops come back as fills and are booked as sales.
* **Same rules also means same numbers:** minimum order, maximum share per stock and so on apply whatever the stake. With a small stake only few positions fit.

```bash
python backend/broker.py setup --adapter <name> --max-order <€> --max-daily <€> --max-orders <number>   # dry run
./foliowarden.sh restart                       # the account "Real money · AI agent" then shows "Start real-money run"
python backend/broker.py go-live             # only after a successful dry run and with a tested adapter; asks for a confirmation phrase
python backend/broker.py kill | resume | status | orders | back-to-dry | remove
```

**What is still missing (on purpose, because it depends on the bank):** an **adapter** for your broker, `backend/broker_adapters/<name>.py` (contract in `broker_adapters/__init__.py`: `place_order`, `set_stop`, `poll_fills`, `account`). Test against a demo or paper account of the broker first. The only adapters included are those for Saxo's simulation and for the paper accounts of Alpaca and Interactive Brokers (below); there is none for real money. Everything is tested with a fake adapter and imitated servers (`tests/test_broker.py`, `tests/test_live_agent.py`, `tests/test_saxo.py`, `tests/test_alpaca.py`, `tests/test_ibkr.py`), not with a real bank and not with a real `claude` call for the real-money run.

### Saxo's simulation

`backend/broker_adapters/saxo.py` connects to the test system of Saxo Bank: play money, no real orders. Its address is fixed in the code and it refuses any other. It was written from Saxo's [public documentation](https://www.developer.saxo/openapi/learn) and has **never run against Saxo**, so it is marked `fake` and cannot be released. You can change that with an account of your own:

1. **Account:** sign up at [developer.saxo](https://www.developer.saxo/). This gives you a simulation account with play money. The adapter needs an account in euro. With several, name one: `export FOLIOWARDEN_SAXO_ACCOUNT=<account id>`.
2. **Prices:** without a linked live account Saxo's simulation has prices for its own instruments only, such as currency pairs ([Saxo's help](https://openapi.help.saxo/hc/en-us/articles/4416934146449-How-do-I-connect-a-Live-account-to-a-SIM-Demo-account)). The check then ends before the first order and says so.
3. **Token:** choose "Get 24 Hour Token" on developer.saxo. It is valid for the simulation only, for one day. Treat it like a password.
4. **Check,** while the exchange of the share is open:

   ```bash
   .venv/bin/python tools/saxo_check.py --symbol SAP.DE
   ```

   It says what it will do, asks for your yes and then for the token (hidden, not stored). It buys the smallest amount, moves the stop, sells, buys once more, waits for a stop to sell, and cleans up. At the end it says "ok" or what is missing for each of the four functions.
5. **If all four are ok:** set `TESTED = "simulation"` in `backend/broker_adapters/saxo.py` and restart. If not, leave it and report the output in an issue, without account data.

After that the whole way can be tried with play money: `broker.py setup --adapter saxo`, then `go-live`. The app still says "real money" for this account, but the orders go to Saxo's simulation. The token for it comes from `FOLIOWARDEN_SAXO_TOKEN` or from the file `saxo_token` in the data folder, which only you may be able to read (`chmod 600`). The app never writes this file and does not encrypt it, and you need a new token every day.

What the adapter does not do: buy more of a share you already hold, trade in London (prices in pence), or keep a purchase without a stop. A purchase costs at most 1 % more than planned, otherwise it is cancelled. If it cannot tell whether an order was carried out, it sends nothing again and the sim jobs stop until you have looked at the account. Other currencies than the euro are not part of the check.

### Alpaca's paper account

`backend/broker_adapters/alpaca.py` connects to a paper account at Alpaca: play money, US shares only. The address is fixed in the code. It was written from Alpaca's [public documentation](https://docs.alpaca.markets/us/docs/orders-at-alpaca) and has **never run against Alpaca**, so it is marked `fake` and cannot be released. You can change that with an account of your own:

1. **Account:** sign up at [Alpaca](https://app.alpaca.markets/signup). For a paper account an email address is enough, [wherever you live](https://docs.alpaca.markets/us/docs/paper-trading).
2. **Keys:** open the dashboard and switch to the paper account (its number is at the top left). In the section "API Keys" on the right, choose "Generate New Keys". You get a key and a secret; the secret is shown only once. Treat both like a password. Keys of a live account do not work here.
3. **Check,** while the US exchange is open (9:30 to 16:00 in New York, usually 15:30 to 22:00 in Germany):

   ```bash
   .venv/bin/python tools/alpaca_check.py --symbol KO
   ```

   It says what it will do, asks for your yes and then for key and secret (hidden, not stored). It buys one share, moves the stop, sells, buys once more, waits for a stop to sell, and cleans up. At the end it says "ok" or what is missing for each of the four functions. If the exchange is closed, it says so and when it opens, and orders nothing.
4. **If all four are ok:** set `TESTED = "simulation"` in `backend/broker_adapters/alpaca.py` and restart. If not, leave it and report the output in an issue, without account data.

After that the whole way can be tried with play money: `broker.py setup --adapter alpaca`, then `go-live`. The app still says "real money" for this account. The keys come from `FOLIOWARDEN_ALPACA_KEY` and `FOLIOWARDEN_ALPACA_SECRET`, or from the file `alpaca_keys` in the data folder: key in the first line, secret in the second, readable by you only (`chmod 600`). The app never writes this file and does not encrypt it. Unlike Saxo's token these keys stay valid until you replace them.

* **Dollars:** the account is in dollars, the books are in euro. Prices, cash and sales are converted at the app's current rate; what a bank would charge for the exchange is missing. A paper account has no fees and pays no dividends.
* **Purchases:** the stop goes along with the order, but at Alpaca it only works after the last share is bought. If only a part is bought, the rest is cancelled after about five seconds and that part gets its own stop. In these seconds it has none. If Alpaca refuses the stop, the shares are sold again.
* **Moving a stop:** Alpaca's documentation contradicts itself on whether the stop of a purchase can be changed. If it refuses, the stop is cancelled and placed anew at once, or at the old level if the new one is not taken. In between, for a moment, there is none. The check says which of the two happened.
* **90 days:** Alpaca cancels every order after 90 days. From 30 days before, the app renews the stop: by replacing it, or while the exchange is closed by cancelling and placing it anew. A stop that is missing is placed again at its last level. If a stop still ends within 7 days, the data check reports it. All this needs the app to run and no kill switch: with `KILL_LIVE` set, no stop is renewed.
* **Not possible:** buying more of a share you already hold, buying on credit, other exchanges than those in the US.

### Interactive Brokers' paper account

`backend/broker_adapters/ibkr.py` connects to a paper account at Interactive Brokers (IBKR): play money, US shares and those of most exchanges in Western Europe. It was written from IBKR's [public documentation](https://www.interactivebrokers.com/docs/web-api/v1/introduction) and has **never run against IBKR**, so it is marked `fake` and cannot be released. You can change that with an account of your own:

1. **Account:** IBKR opens a paper account only [after the real account has been funded](https://www.interactivebrokers.ie/support/faq/content/open-paper-trading-account-37128282). It has [its own user name](https://www.interactivebrokers.com/docs/web-api/authentication/paper): in the Client Portal under Settings, "Paper Trading Account". It needs cash in the currency of the share.
2. **Gateway:** IBKR's [Client Portal Gateway](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/installation-authentication), a Java program, must run on this computer. Start it as described there and sign in at `https://localhost:5000` **with the user name of the paper account**. The browser warns because the gateway signs its own certificate. If port 5000 is taken, [change it](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/how-to-modify-the-client-portal-gateway-port) and set `export FOLIOWARDEN_IBKR_PORT=<port>`, also for the app.
3. **Certificate,** once:

   ```bash
   .venv/bin/python tools/ibkr_check.py --save-certificate
   ```

   It shows the fingerprint of the gateway's certificate. Compare it with the one in your browser. After your yes it is saved as `ibkr_gateway.pem` in the data folder, and from then on the app speaks to this certificate only.
4. **Check,** while the exchange of the share is open:

   ```bash
   .venv/bin/python tools/ibkr_check.py --symbol KO
   ```

   It says what it will do and asks for your yes. It buys one share, moves the stop, sells, buys once more, waits for a stop to sell, and cleans up. At the end it says "ok" or what is missing for each of the four functions. Without a subscription IBKR may name no price: look it up and add `--price 70`.
5. **If all four are ok:** set `TESTED = "simulation"` in `backend/broker_adapters/ibkr.py` and restart. If not, leave it and report the output in an issue, without account data.

After that the whole way can be tried with play money: `broker.py setup --adapter ibkr`, then `go-live`. The app still says "real money" for this account.

* **Paper accounts only:** the adapter asks IBKR before every order. It goes on only if `isPaper` is [true](https://www.interactivebrokers.com/docs/web-api/v1/endpoints/accounts/receive-brokerage-accounts) and the login type is [2, for paper](https://www.interactivebrokers.com/docs/web-api/v1/endpoints/session/validate-sso), and if there is exactly one account. The app knows no password. While you are signed in, any program on this computer can use the gateway, so close it when you do not need it.
* **Signing in:** IBKR wants a sign-in in the browser [every day](https://www.interactivebrokers.com/docs/web-api/authentication/cpgw/client-portal-gateway-faq). Without it nothing is ordered, sold or booked; stops already placed stay at IBKR. One user name can [trade in one place at a time](https://www.interactivebrokers.com/docs/web-api/authentication/multiple-sessions): while you use it in TWS or the IBKR app, the adapter orders nothing and does not push you out.
* **Questions:** IBKR can [answer an order with a question](https://www.interactivebrokers.com/docs/web-api/trading/orders/order-reply-messages). The adapter says yes only to general notices, for example on the risks of a stop or on missing market data. With any other, such as a limit you set yourself, it gives the order up, and the question is in the order log (`broker.py orders`).
* **Purchases:** the stop goes along with the order. If only a part is bought, the rest is cancelled after about five seconds and the stop is fitted to that part, or placed anew. Prices, cash and costs are converted at the app's current rate. An order takes up to a minute, because IBKR allows some requests only every five seconds.
* **Stops end:** IBKR cancels a stop [at the end of the quarter after the one it was placed in](https://www.interactivebrokers.com/support/faq/content/long-will-gtc-order-continue-35786058). From 30 days before, the app places it anew while the exchange is closed. IBKR also cancels stops after a split or a large dividend. Then the old level may be wrong, so the data check only reports that the stop is missing. All this needs the app to run, a valid sign-in and no kill switch.
* **Not possible:** buying more of a share you already hold, buying on credit or in a currency you have no cash in, London (prices in pence) and Oslo. Sales older than a week are no longer named by IBKR: sign in at least once a week.
