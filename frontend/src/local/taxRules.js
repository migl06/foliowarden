// Tax on realized trades and dividends (port of backend/tax.py - keep both in sync, both are checked against tests/tax_cases.json).
// `cfg` holds the user's answers (load() in taxSettings.js) and the names of the papers.
import { PAPERS, PROFILES } from './taxProfiles';
import { parseDate } from './trades';

const OTHER = 'other'; // the pot whose losses count against everything, and the kind of a paper nothing is known about

/** Cents, half a cent upwards, exactly as on the PC. */
export const r2 = (v) => Math.floor(v * 100 + 0.5 + 1e-7) / 100;
const sum = (list) => list.reduce((s, v) => s + v, 0);
const yearOf = (s) => parseDate(s).getUTCFullYear();

/* ---------------------------------------------------------------- profiles */

/** The rules of a year. Before the first profile the first one counts. */
export const profile = (country, year) => PROFILES[country].filter((p) => p.from_year <= year).at(-1) || PROFILES[country][0];

/** The whole rate as a share, or null while the user has not named a personal one. */
export function rate(p, cfg) {
  const rules = p.rate;
  let income = rules.income.ask ? cfg.rate : rules.income.value;
  if (income == null) return null;
  const state = rules.church?.[cfg.church];
  const church = state ? state.value / 100 : 0;
  income /= 100;
  if (church && rules.church_lowers_income_tax.value) income /= 1 + income * church;
  return income * (1 + rules.surcharge.value / 100 + church);
}
export const percentOf = (share) => (share == null ? null : Math.floor(share * 1e6 + 0.5) / 1e4);

/** What the user set, but in years with a lower legal amount not more than that. Without a setting the amount for one person. */
export function allowance(p, cfg) {
  const legal = p.allowance, own = cfg.allowance, newest = PROFILES[p.country].at(-1).allowance;
  if (!legal) return 0;
  if (own == null) return legal.single.value;
  const who = !newest || own <= newest.single.value ? 'single' : 'joint';
  return newest && legal[who].value < newest[who].value ? Math.min(own, legal[who].value) : own;
}

/* ---------------------------------------------------------------- kinds of papers */

/** [kind, who says so]: 'user', 'name' for a suggestion, or 'unclear', which is calculated without any exemption. */
export function kindOf(isin, name, chosen = {}) {
  if (chosen[isin]) return [chosen[isin], 'user'];
  const text = ` ${String(name || '').toUpperCase().replace(/[^A-Z0-9&]+/g, ' ').trim()} `;
  const has = (group) => PAPERS.words[group].some((w) => text.includes(w));
  if (PAPERS.private_sale.includes(isin)) return ['private_sale', 'name'];
  for (const kind of [OTHER, 'real_estate_fund', 'mixed_fund']) if (has(kind)) return [kind, 'name'];
  if (has('unclear')) return [OTHER, 'unclear'];
  if (has('fund')) return has('other_fund') ? [OTHER, 'name'] : has('equity_fund') ? ['equity_fund', 'name'] : [OTHER, 'unclear'];
  if (/^(IE|LU)/i.test(isin || '') && !has('company')) return [OTHER, 'unclear']; // most funds come from there, but also a few companies
  return ['stock', 'name'];
}
const kindIn = (cfg, item) => kindOf(item.isin, cfg.names?.[item.isin] || item.name, cfg.kinds);

/* ---------------------------------------------------------------- calculation */

function heldLonger(bought, sold, years) {
  const y = bought.getUTCFullYear() + years, m = bought.getUTCMonth();
  const last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return sold > new Date(Date.UTC(y, m, Math.min(bought.getUTCDate(), last)));
}
const known = (bought) => bought.getTime() !== 0; // parseDate gives 1970 for a day it cannot read

/** { pot, taxed: the part of the amount that counts for tax, kind, by }. pot null: a private sale, not in this calculation. */
function taxed(cfg, item, amount, dividend = false) {
  const p = profile(cfg.country, yearOf(dividend ? item.date : item.sell_date));
  let [kind, by] = kindIn(cfg, item);
  if (!p.kinds[kind]) [kind, by] = [OTHER, 'unclear'];
  const rules = p.kinds[kind];
  if (dividend) return { pot: p.dividends.pot.value, taxed: r2((amount * (100 - rules.dividends_free.value)) / 100), kind, by };
  if (rules.pot.value === null) return { pot: null, taxed: 0, kind, by };
  const before = rules.free_if_bought_before, bought = parseDate(item.buy_date);
  const free = before && known(bought) && bought < parseDate(before.value) ? 100 : rules.gains_free.value;
  return { pot: rules.pot.value, taxed: r2((amount * (100 - free)) / 100), kind, by };
}

/** One year's pots in the order of the tax office: this year's losses first, then those of earlier years, each time a pot of its own
 * before the general one. `now` {pot: [gains, losses]}, losses positive. Gives what is left to tax and the pots afterwards. */
function settle(p, now, carry) {
  const pots = Object.keys(p.pots);
  const left = {}, lost = {}, old = {};
  for (const k of pots) {
    const [gains, losses] = now[k] || [0, 0];
    left[k] = r2(Math.max(0, gains - losses));
    lost[k] = r2(Math.max(0, losses - gains));
  }
  for (const k of new Set([...pots, ...Object.keys(carry)])) old[k] = carry[k] || 0;
  const everywhere = [OTHER, ...pots.filter((k) => k !== OTHER)];
  for (const losses of [lost, old]) {
    for (const own of [...everywhere].reverse()) {
      for (const pot of p.pots[own].losses_against.value === 'all' ? everywhere : [own]) {
        const used = Math.min(losses[own], left[pot]);
        losses[own] = r2(losses[own] - used);
        left[pot] = r2(left[pot] - used);
      }
    }
  }
  return { left: r2(sum(Object.values(left))), lost, carry: Object.fromEntries(Object.keys(old).map((k) => [k, r2(old[k] + (lost[k] || 0))])),
    carryUsed: r2(sum(Object.values(carry)) - sum(Object.values(old))) };
}

function add(pots, pot, amount) {
  const p = (pots[pot] ??= [0, 0]);
  if (amount > 0) p[0] += amount; else p[1] -= amount;
}

/** Per year, oldest first; see yearly() in backend/tax.py. */
export function yearly(closed, cfg, paid = {}, dividends = [], include = null) {
  const years = {};
  const year = (y) => (years[y] ??= { brokers: {}, banks: {}, pots: {}, taxed: 0, dividends: 0, private: 0, early: 0, unclear: new Set(), no_cost: 0 });
  const broker = (y, c) => (y.brokers[c.broker || '?'] ??= { gains: 0, losses: 0, trades: 0, dividends: 0 });
  const book = (y, c, amount, dividend) => {
    const part = taxed(cfg, c, amount, dividend);
    if (part.by === 'unclear') y.unclear.add(c.isin || c.name);
    if (part.pot !== null) {
      y.taxed += part.taxed;
      add(y.pots, part.pot, part.taxed);
      add((y.banks[c.broker || '?'] ??= {}), part.pot, part.taxed);
    }
    return part;
  };
  if (include) year(include);
  for (const c of closed) {
    const sold = parseDate(c.sell_date), y = year(sold.getUTCFullYear());
    if (c.realized_profit == null) { y.no_cost += 1; continue; }
    const b = broker(y, c);
    b.trades += 1;
    const profit = r2(c.realized_profit + (c.taxes || 0)); // a sale pays out less by the tax, but that is no loss
    const { pot, kind } = book(y, c, profit, false);
    if (pot === null) {
      y.private += profit;
      const bought = parseDate(c.buy_date), after = profile(cfg.country, sold.getUTCFullYear()).kinds[kind].free_after_years.value;
      if (!known(bought) || !heldLonger(bought, sold, after)) y.early += 1;
    } else if (profit > 0) b.gains += profit; else b.losses += profit;
  }
  for (const d of dividends) {
    const y = year(yearOf(d.date));
    broker(y, d).dividends += d.amount;
    y.dividends += d.amount;
    book(y, d, d.amount, true);
  }

  const out = [], banks = {};
  let carry = {};
  for (const n of Object.keys(years).map(Number).sort((a, b) => a - b)) {
    const y = years[n], p = profile(cfg.country, n);
    const brokers = Object.fromEntries(Object.entries(y.brokers).map(([k, v]) => [k,
      { gains: r2(v.gains), losses: r2(v.losses), net: r2(v.gains + v.losses), trades: v.trades, dividends: r2(v.dividends) }]));
    const gains = sum(Object.values(brokers).map((v) => v.gains)), losses = sum(Object.values(brokers).map((v) => v.losses));
    const before = r2(sum(Object.values(carry)));
    const done = settle(p, y.pots, carry);
    for (const bank of new Set([...Object.keys(banks), ...Object.keys(y.banks)])) banks[bank] = settle(p, y.banks[bank] || {}, banks[bank] || {}).carry;
    carry = done.carry;
    const full = allowance(p, cfg), share = rate(p, cfg);
    const used = r2(Math.min(full, done.left)), taxable = r2(done.left - used);
    out.push({ year: String(n), brokers, gains: r2(gains), losses: r2(losses), net: r2(gains + losses), dividends: r2(y.dividends),
      exempt: r2(gains + losses + y.dividends - y.taxed), offset: r2(sum(Object.values(y.pots).map((v) => v[1])) - sum(Object.values(done.lost))),
      carry_in: before, carry_used: done.carryUsed, carry_out: r2(sum(Object.values(carry))), pots: { ...carry },
      bank_pots: Object.fromEntries(Object.entries(banks).filter(([, v]) => Object.values(v).some(Boolean)).map(([k, v]) => [k, { ...v }])),
      allowance: full, allowance_used: used, taxable, tax_due: share == null ? null : r2(taxable * share), tax_paid: r2(paid[n] || 0),
      rate_percent: percentOf(share), rules_year: Math.min(Math.max(n, p.from_year), p.checked_until),
      private_sales: r2(y.private), private_early: y.early, unclear: y.unclear.size, no_cost: y.no_cost });
  }
  return out;
}

/** One year as the overview shows it, with the losses of earlier years taken into account. */
export function summary(closed, cfg, year, dividends = []) {
  const row = yearly(closed, cfg, {}, dividends, year).find((y) => y.year === String(year));
  const total = row.allowance, used = row.allowance_used;
  const sales = closed.filter((c) => yearOf(c.sell_date) === year);
  return {
    year, allowance_total: total, allowance_used: used, allowance_remaining: r2(total - used), allowance_percent: total > 0 ? r2((used / total) * 100) : 0,
    realized_gains_ytd: row.gains, realized_losses_ytd: Math.abs(row.losses), net_realized_ytd: row.net, dividends_ytd: row.dividends,
    exempt_ytd: row.exempt, taxable_ytd: row.taxable, tax_rate_percent: row.rate_percent, estimated_tax_paid: row.tax_due,
    loss_carry_in: row.carry_in, loss_carry_used: row.carry_used, loss_carryforward: row.carry_out, loss_pots: row.pots,
    rules_year: row.rules_year, unclear: row.unclear, no_cost: row.no_cost, private_early: row.private_early,
    missing: profile(cfg.country, year).missing, trades_count_ytd: sales.length, closed_trades_ytd: sales,
  };
}

/** What selling `shares` of a paper on `day` changes in that year's tax. `lots` [[bought, shares, cost per share]], oldest first. */
export function sale(closed, cfg, day, paper, lots, shares, price, dividends = []) {
  let rest = shares;
  const added = [];
  for (const [bought, held, cost] of lots) {
    const n = Math.min(held, rest);
    if (n > 0) {
      added.push({ ...paper, buy_date: bought, sell_date: day, realized_profit: r2(r2(n * price) - r2(n * cost)) });
      rest -= n;
    }
  }
  const year = yearOf(day);
  const [was, now] = [closed, [...closed, ...added]].map((c) => yearly(c, cfg, {}, dividends, year).find((y) => y.year === String(year)));
  const gain = r2(sum(added.map((c) => c.realized_profit)));
  const parts = added.map((c) => taxed(cfg, c, c.realized_profit));
  const counts = r2(sum(parts.map((x) => x.taxed)));
  const [kind, by] = kindIn(cfg, paper);
  const p = profile(cfg.country, year), share = rate(p, cfg);
  const taxable = r2(Math.max(0, now.taxable - was.taxable)), allowed = r2(Math.max(0, now.allowance_used - was.allowance_used));
  const tax = share == null ? null : r2(taxable * share), proceeds = r2(shares * price);
  return {
    proceeds, cost_basis: r2(proceeds - gain), capital_gain: gain, exempt: r2(gain - counts),
    allowance_remaining_before: r2(was.allowance - was.allowance_used), loss_applied: counts > 0 ? r2(Math.max(0, counts - allowed - taxable)) : 0,
    allowance_applied: allowed, taxable_gain: taxable, estimated_tax: tax, net_proceeds: tax == null ? null : r2(proceeds - tax),
    effective_tax_percent: tax == null ? null : gain > 0 ? r2((tax / gain) * 100) : 0,
    allowance_remaining_after: r2(now.allowance - now.allowance_used), tax_rate_percent: now.rate_percent, kind, kind_by: by,
    private_sale: parts.length > 0 && parts[0].pot === null, private_early: now.private_early - was.private_early, missing: p.missing,
  };
}
