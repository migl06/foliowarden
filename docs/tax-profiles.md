# Tax profiles

The tax rules of a country are data: `tax-profiles/<country>/<year>.json`. No code and no formulas. The PC (`backend/tax.py`) and the
phone (`frontend/src/local/taxRules.js`) read the same files and calculate the same. The result is an estimate, not tax advice.

| Country | From | Sources |
|---|---|---|
| Austria (`at`) | 2016 | EStG 1988 (RIS), Ministry of Finance |
| France (`fr`) | 2026 | BOFiP, Service Public |
| Germany (`de`) | 2009 | EStG, InvStG, Ministry of Finance |
| Spain (`es`) | 2025 | LIRPF (BOE) |
| Switzerland (`ch`) | 2025 | DBG (Fedlex) |

All are for private investors, and **no person has checked them yet**. The app says so below every result.

## How newer profiles get into the app

The app brings the profiles of its version along. "Trades → Taxes & allowance → Tax details → Search for new profiles" loads
`tax-profiles/index.json` from the `main` branch of this repository and every file with a higher version than the one in use. Nothing is
loaded without that press of the button, and nothing about the user is sent.

A file is refused, and the profile in use stays, if

- its SHA-256 is not the one in the index, or it is larger than 100 kB;
- it has a field, a kind of security or a note the app does not know, or a value outside its range (a rate is 0 to 100%);
- it is older than the one in use, or has the same version with other content;
- a link in it is not `https`.

What is left is shown value by value, old and new, and counts only after "Use these profiles". Texts from a file are shown as plain text.
The checks are in `backend/tax_profiles.py` and `frontend/src/local/taxLoad.js`; `tests/tax_bad_profiles.json` has the files both refuse.

## Own rules

On the PC, under "Tax details", the rules can also be written down or loaded as a text, Markdown or PDF file. The AI you chose turns them
into a profile of the format below, the app checks it like every other one, and it counts only after you have seen each value and confirmed it.
The app can also have Claude Code look the rules of a country up on the web (only the country name is sent), or gives you the prompt for
another AI. It is marked as not checked, stays in your data (not in this repository) and reaches the phone with the next sync.

The AI has to name the currency of the amounts, and you confirm it with the other values. Without one, or with one the European Central Bank has
no rates for, there is no draft. Rules saved before the app asked for it count as euro; unless their name is that of a country in the euro area, the
app asks you to check that and lets you choose the currency. If the text says that the tax year does not begin in January, the draft lists it as not included.

The bundled countries are no longer offered for choosing; one chosen before keeps counting. Without rules no tax is calculated.

## The format

A file counts from its year (`from_year`) until the next file of the country. `checked_until` is the last year it was compared with the
law: for later years the rules still count, and the app says which year they are from.

Every value names its source: `{"value": 25, "source": "estg-32d-1"}`. Fields marked * may be left out.

| Field | Meaning |
|---|---|
| `format` | `1` for amounts in euros, `2` with a `currency` |
| `currency`* | only with format 2: the ISO code of all amounts of the file, and the currency its tax is calculated in. Without it: euro |
| `questions` | what the user is asked: `allowance`, `church`, `rate`. Exactly what the other fields need |
| `rate` | `income` in percent, or `{"ask": true, "source": …}` for a personal rate; `surcharge`* in percent of the tax; `church`* per state in percent of the tax, with `church_lowers_income_tax` as in § 32d EStG |
| | or only `scale`: from which amount of a year which percentage counts, `{"0": …, "6000": …}` |
| `allowance`* | per year for one person (`single`) and a couple (`joint`), used after the losses |
| `pots` | `other` always, `stock` and `gains` if needed. `losses_against`: `same` (only gains of the same pot) or `all`; with `others_percent`* only up to this share of the gains of another pot |
| `loss_years`* | in how many later years a loss still counts, `0` for none. Without it: without end |
| `bank_pots`* | `true` if each bank carries its own losses |
| `dividends` | the pot dividends go to |
| `kinds` | per kind of security its pot, and how many percent of gains and dividends are free (`gains_free`, `dividends_free`; losses count to the same part). `other` always; it also stands for whatever is unclear |
| | `free_if_bought_before`*: a day; purchases before it do not count |
| | pot `null` with `free_after_years`: not part of capital income, tax-free after that time |
| `sale_order` | `fifo` (what was bought first is sold first) or `average` (moving average of the purchase prices at each broker) |
| `fees_count`* | `false` if fees do not count; only with `average` |
| `missing` | what the calculation leaves out, shown under every result (`tax.missing_…` in the language files) |
| `sources` | law or tax office: `title`, `url` and the day it was `read` |

Kinds of securities: `stock`, `equity_fund`, `mixed_fund`, `real_estate_fund`, `foreign_real_estate_fund`, `other`, `private_sale` (gold and the
like). By which words the app suggests a kind is in `tax-profiles/papers.json`.

### The currency

Tax is calculated in the currency of the profile, whatever currency the app shows. Bookings are stored in euro. With another `currency` each
amount is converted at the reference rate of the European Central Bank for its day: the purchase at the day it was bought, the sale, its costs
and the tax kept at the day of the sale, a dividend at the day it was paid. Only the result is rounded. The app says so below every result,
and that a tax office may ask for another rate.

- **A rate is missing** (before 1999, a currency not quoted then), or the purchase day is not known: the sale or dividend is named and counts
  for nothing. Nothing is estimated.
- Possible are the euro and the currencies in `frontend/src/currencies.json`. All files of a country have the same one, because losses go
  from one year to the next; `tools/tax_index.py` checks that.
- Older versions of the app would take pounds for euros. Format 2 makes them refuse the file. A file in euros keeps format 1 and every app reads it.
- The allowance the user set is kept per currency: 801 euros never become 801 pounds.
- What goes into other views (the tax beside a position) is converted from there at the newest rate. Connected AI apps get the yearly tax with
  its currency; the AI cards and the question chat, which are all in euro, get none for a profile in another currency.

**Years that do not begin in January** (the tax year of the United Kingdom begins on 6 April) cannot be calculated: every year is a calendar
year. Such a profile names `tax_year` in `missing`.

## Adding or changing a country

1. Read the law or the pages of the tax office. **Never write a value from memory**, from a blog or from the answer of an AI. If something
   cannot be proven or does not fit the format, leave it out and name it in `missing`.
2. Write the file. If a value changes, add a file for that year; if nothing changed, only raise `checked_until`.
3. List a new file in `frontend/src/local/taxProfiles.js` and the official addresses of a new country in `tests/test_tax_rules.py`.
4. Work out some cases by hand and add them to `tests/tax_rule_cases.json`, with invented amounts: a gain, a loss and what is left of it in
   the next year, a dividend, every limit from both sides.
5. `python3 tools/tax_index.py` writes the index: a changed file gets the next version and counts as not checked again.
6. `python -m unittest tests.test_tax_rules tests.test_tax_profiles tests.test_tax`

`"checked": true` in the index is set by hand, and only after a person compared every value with its source. Say in the pull request who
did that and when. A new field needs a change in both programs and a higher `format`; older versions of the app then refuse the file and
keep theirs.

You found a wrong value? Open an issue with the link to the official page. Please no real amounts from your own depot.
