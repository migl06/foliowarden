# Tax profiles

The tax rules of a country as data: `<country>/<year>.json`. No code and no formulas. The PC (`backend/tax.py`) and the phone
(`frontend/src/local/taxRules.js`) read the same files and calculate the same. `papers.json` has the words by which the app suggests
what kind of paper something is.

A file counts from its year (`from_year`) until the next file of the country. `checked_until` is the last year somebody compared with
the law: for later years the rules still count, and the app says which year they are from. If a value changes, add a file for that year;
if nothing changed, only raise `checked_until`.

| Field | Meaning |
|---|---|
| `questions` | what the user is asked: `allowance`, `church`, `rate` |
| `rate` | `income` in percent, or `{"ask": true}` for a personal rate; `surcharge` in percent of the tax; `church` per state in percent of the tax (optional), `church_lowers_income_tax` as in § 32d EStG |
| `allowance` | per year for one person (`single`) and a couple (`joint`), used after the losses; leave it out if there is none |
| `pots` | `other` counts against everything (`all`), every further pot only against its own gains (`same`) |
| `dividends` | the pot dividends go to |
| `kinds` | per kind of paper: its pot, and how many percent of gains and dividends are free (`gains_free`, `dividends_free`; losses count to the same part). 100 stands for gains without tax |
| | `free_if_bought_before`: a day; purchases before it do not count |
| | pot `null` with `free_after_years`: not part of capital income, tax-free after that time |
| `sale_order` | `fifo`: what was bought first is sold first |
| `missing` | what the calculation leaves out, shown under every result (`tax.missing_…` in the language files) |
| `sources` | law or tax office, with the day it was read |

Every value names its source: `{"value": 25, "source": "estg-32d-1"}`. Take it from the law or the tax office, never from memory.

A new file also goes into `frontend/src/local/taxProfiles.js`, a new country gets the text `tax.country_<country>` in all languages, and
every rule a case worked out by hand in `tests/tax_rule_cases.json`. `python -m unittest tests.test_tax_rules` checks the files.
