// Tax on realized trades and dividends (port of backend/tax.py - keep both in sync, both are checked against tests/tax_cases.json).
// Every amount comes in the currency of the profile, converted by tax.js; a sale or dividend marked `no_rate` could not be, it is named
// and counts for nothing.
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

/** The whole rate as a share, or null while the user has not named a personal one. Not for a scale. */
export function rate(p, cfg) {
  const rules = p.rate;
  let income = rules.income.ask ? cfg.rate : rules.income.value;
  if (income == null) return null;
  const state = rules.church?.[cfg.church];
  const church = state ? state.value / 100 : 0;
  income /= 100;
  if (church && rules.church_lowers_income_tax.value) income /= 1 + income * church;
  return income * (1 + (rules.surcharge?.value ?? 0) / 100 + church);
}
export const percentOf = (share) => (share == null ? null : Math.floor(share * 1e6 + 0.5) / 1e4);

/** [[from this amount, percent]] of a country whose rate rises with the amount, else null. */
export const scale = (p) => (p.rate.scale ? Object.entries(p.rate.scale).map(([k, v]) => [Number(k), v.value]).sort((a, b) => a[0] - b[0]) : null);

/** The tax on a year's taxable amount, or null without a rate. */
export function taxOn(p, cfg, amount) {
  const steps = scale(p);
  if (!steps) {
    const share = rate(p, cfg);
    return share == null ? null : r2(amount * share);
  }
  let total = 0;
  steps.forEach(([start, pct], i) => { total += (Math.max(0, Math.min(amount, steps[i + 1]?.[0] ?? Infinity) - start) * pct) / 100; });
  return r2(total);
}

/** The rate in percent. Of a scale the share really paid on the amount, for nothing its first step. */
export function ratePercent(p, cfg, amount = 0, tax = 0) {
  const steps = scale(p);
  if (!steps) return percentOf(rate(p, cfg));
  return amount > 0 ? percentOf(tax / amount) : steps[0][1];
}

/** How the country calculates, in a form the interface can put into words. */
export const basis = (p) => ({ order: p.sale_order.value, fees: p.fees_count?.value ?? true, loss_years: p.loss_years?.value ?? null,
  bank_pots: p.bank_pots?.value ?? false, allowance: 'allowance' in p, rate_to: scale(p)?.at(-1)[1] ?? null,
  gains_free: Object.values(p.kinds).every((k) => k.gains_free?.value === 100) });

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

/** Whether the kind of a paper makes no difference in this country: then an unclear one is no problem. */
function alike(p) {
  const fields = ['pot', 'gains_free', 'dividends_free', 'free_if_bought_before', 'free_after_years'];
  const kinds = Object.values(p.kinds).map((kind) => JSON.stringify(fields.map((f) => kind[f]?.value ?? null)));
  return kinds.every((k) => k === kinds[0]);
}

/** [kind, who says so] by the rules of the profile. */
export function kindIn(p, cfg, isin, name) {
  const [kind, by] = kindOf(isin, cfg.names?.[isin] || name, cfg.kinds);
  if (!p.kinds[kind]) return [OTHER, 'unclear'];
  return [kind, by === 'unclear' && alike(p) ? 'name' : by];
}

/** The day before which a purchase of this paper is tax-free, or null. */
export function oldUntil(p, cfg, item) {
  const before = p.kinds[kindIn(p, cfg, item.isin, item.name)[0]].free_if_bought_before;
  return before ? parseDate(before.value) : null;
}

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
  const [kind, by] = kindIn(p, cfg, item.isin, item.name);
  const rules = p.kinds[kind];
  if (dividend) return { pot: p.dividends.pot.value, taxed: r2((amount * (100 - rules.dividends_free.value)) / 100), kind, by };
  if (rules.pot.value === null) return { pot: null, taxed: 0, kind, by };
  const before = rules.free_if_bought_before, bought = parseDate(item.buy_date);
  const free = before && known(bought) && bought < parseDate(before.value) ? 100 : rules.gains_free.value;
  return { pot: rules.pot.value, taxed: r2((amount * (100 - free)) / 100), kind, by };
}

/** The losses {pot: [[year, amount]]} that still count in `year`. */
const usable = (p, year, carry) => Object.fromEntries(Object.entries(carry).map(([k, losses]) => (
  [k, losses.filter(([y, v]) => v > 0 && (p.loss_years == null || year - y <= p.loss_years.value))])));
const sums = (carry) => Object.fromEntries(Object.entries(carry).map(([k, losses]) => [k, r2(sum(losses.map(([, v]) => v)))]));

/** One year's pots in the order of the tax office: this year's losses first, then those of earlier years, each time every pot against
 * itself before it goes against the others. `now` {pot: [gains, losses]}, losses positive; `carry` {pot: [[year, loss]]}, oldest first.
 * Gives what is left to tax and the pots as they go into the next year. */
function settle(p, year, now, carry) {
  const pots = Object.keys(p.pots), against = (own) => p.pots[own];
  const left = {}, lost = {}, limit = {};
  for (const k of pots) {
    const [gains, losses] = now[k] || [0, 0];
    left[k] = r2(Math.max(0, gains - losses));
    lost[k] = k in now ? [[year, r2(Math.max(0, losses - gains))]] : [];
  }
  for (const k of pots) limit[k] = Object.fromEntries(pots.map((own) => [own, against(own).others_percent ? r2((left[k] * against(own).others_percent.value) / 100) : left[k]]));
  const old = usable(p, year, { ...Object.fromEntries(pots.map((k) => [k, []])), ...carry });
  const before = r2(sum(Object.values(sums(old))));
  const spend = (losses, own, pot) => {
    for (const loss of losses[own]) {
      const used = own === pot ? Math.min(loss[1], left[pot]) : Math.min(loss[1], left[pot], limit[pot][own]);
      loss[1] = r2(loss[1] - used);
      left[pot] = r2(left[pot] - used);
      if (own !== pot) limit[pot][own] = r2(limit[pot][own] - used);
    }
  };
  for (const k of Object.keys(old)) old[k] = old[k].map((x) => [...x]);
  const everywhere = [OTHER, ...pots.filter((k) => k !== OTHER)];
  for (const losses of [lost, old]) {
    for (const pot of everywhere) spend(losses, pot, pot);
    for (const own of everywhere) for (const pot of everywhere) if (own !== pot && against(own).losses_against.value === 'all') spend(losses, own, pot);
  }
  return { left: r2(sum(Object.values(left))), lost: sums(lost), before, used: r2(before - sum(Object.values(sums(old)))),
    carry: usable(p, year + 1, Object.fromEntries(Object.keys(old).map((k) => [k, [...old[k], ...(lost[k] || [])]]))) };
}

function add(pots, pot, amount) {
  const p = (pots[pot] ??= [0, 0]);
  if (amount > 0) p[0] += amount; else p[1] -= amount;
}

/** Per year, oldest first; see yearly() in backend/tax.py. */
export function yearly(closed, cfg, paid = {}, dividends = [], include = null) {
  const years = {};
  const year = (y) => (years[y] ??= { brokers: {}, banks: {}, pots: {}, taxed: 0, dividends: 0, private: 0, early: 0, unclear: new Set(), no_cost: 0, no_rate: [] });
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
    if (c.no_rate) { y.no_rate.push({ name: c.name ?? null, date: c.sell_date }); continue; }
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
    if (d.no_rate) { y.no_rate.push({ name: d.name ?? null, date: d.date }); continue; }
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
    const done = settle(p, n, y.pots, carry);
    if (p.bank_pots?.value) for (const bank of new Set([...Object.keys(banks), ...Object.keys(y.banks)])) banks[bank] = settle(p, n, y.banks[bank] || {}, banks[bank] || {}).carry;
    carry = done.carry;
    const pots = sums(carry), bankPots = Object.entries(banks).map(([k, v]) => [k, sums(v)]);
    const full = allowance(p, cfg);
    const used = r2(Math.min(full, done.left)), taxable = r2(done.left - used), due = taxOn(p, cfg, taxable);
    out.push({ year: String(n), brokers, gains: r2(gains), losses: r2(losses), net: r2(gains + losses), dividends: r2(y.dividends),
      exempt: r2(gains + losses + y.dividends - y.taxed), offset: r2(sum(Object.values(y.pots).map((v) => v[1])) - sum(Object.values(done.lost))),
      carry_in: done.before, carry_used: done.used, carry_out: r2(sum(Object.values(pots))), pots,
      bank_pots: Object.fromEntries(bankPots.filter(([, v]) => Object.values(v).some(Boolean))),
      allowance: full, allowance_used: used, taxable, tax_due: due, tax_paid: paid[n] === null ? null : r2(paid[n] || 0),
      rate_percent: ratePercent(p, cfg, taxable, due), rules_year: Math.min(Math.max(n, p.from_year), p.checked_until),
      private_sales: r2(y.private), private_early: y.early, unclear: y.unclear.size, no_cost: y.no_cost,
      ...(y.no_rate.length ? { no_rate: y.no_rate } : {}) });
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
    rules_year: row.rules_year, unclear: row.unclear, no_cost: row.no_cost, private_early: row.private_early, ...(row.no_rate ? { no_rate: row.no_rate } : {}),
    missing: profile(cfg.country, year).missing, trades_count_ytd: sales.length, closed_trades_ytd: sales,
  };
}

/** What selling `shares` of a paper on `day` changes in that year's tax. `lots` [[bought, shares, cost per share]], oldest first.
 * A cost or price of null has no rate of its day: then there is no gain and no tax to name, only `no_rate`. */
export function sale(closed, cfg, day, paper, lots, shares, price, dividends = []) {
  let rest = shares;
  const used = lots.filter(([, held]) => { const now = rest > 1e-9 && held > 0; if (now) rest -= held; return now; });
  if (price == null || used.some(([, , cost]) => cost == null)) {
    const p = profile(cfg.country, yearOf(day)), [kind, by] = kindIn(p, cfg, paper.isin, paper.name);
    const lost = used.filter(([, , cost]) => cost == null).map(([bought]) => ({ name: paper.name ?? null, date: bought }));
    return { proceeds: price == null ? null : r2(shares * price), kind, kind_by: by, missing: p.missing,
      no_rate: lost.length ? lost : [{ name: paper.name ?? null, date: day }] };
  }
  rest = shares;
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
  const p = profile(cfg.country, year), [kind, by] = kindIn(p, cfg, paper.isin, paper.name);
  const taxable = r2(Math.max(0, now.taxable - was.taxable)), allowed = r2(Math.max(0, now.allowance_used - was.allowance_used));
  // with a scale the next euros are taxed at its end, not from its beginning
  const tax = scale(p) ? r2(Math.max(0, now.tax_due - was.tax_due)) : taxOn(p, cfg, taxable), proceeds = r2(shares * price);
  return {
    proceeds, cost_basis: r2(proceeds - gain), capital_gain: gain, exempt: r2(gain - counts),
    allowance_remaining_before: r2(was.allowance - was.allowance_used), loss_applied: counts > 0 ? r2(Math.max(0, counts - allowed - taxable)) : 0,
    allowance_applied: allowed, taxable_gain: taxable, estimated_tax: tax, net_proceeds: tax == null ? null : r2(proceeds - tax),
    effective_tax_percent: tax == null ? null : gain > 0 ? r2((tax / gain) * 100) : 0,
    allowance_remaining_after: r2(now.allowance - now.allowance_used), tax_rate_percent: ratePercent(p, cfg, taxable, tax), kind, kind_by: by,
    private_sale: parts.length > 0 && parts[0].pot === null, private_early: now.private_early - was.private_early, missing: p.missing,
  };
}
