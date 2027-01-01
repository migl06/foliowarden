// What the views of the real depot calculate with in the chosen currency (port of backend/converted.py - keep both in sync, both run
// tests/converted_cases.json).
//
// The amounts are converted first, each at the rate of its day, then the same formulas run as in euro: a gain is never converted
// itself. `fx` is what rates() of fx.js gives; null means euro and changes nothing, that is also the default of every function that
// takes one. Only api.js, the banner, the messages and the widget pass one on.
//
// All views of the depot use depot(): if one booking has no rate, they all stay in euro, so no sum ever mixes two currencies.
// Positions without a known purchase day count from the day the app first saw them and carry `cost_day_missing`.
import { getSetting, getTransactions, kvGet } from './db';
import { round } from './quant';
import { chronological, comparable, effectivePrice } from './trades';
import { current } from './currency';
import { iso, rates } from './fx';
import { EURO, known } from '../currency.js';
import { t as text } from '../i18n';

export const BOOKED = ['price', 'total_amount', 'fees', 'taxes'];
// what the research pages show in euro, all of today
const QUOTED = new Set(['price', 'market_cap', 'fifty_two_week_high', 'fifty_two_week_low', 'target_price', 'mean_target', 'median_target', 'high_target',
  'low_target', 'prior_target_price', 'current_price', 'support', 'resistance', 'major_support', 'major_resistance', 'buy_range_min', 'buy_range_max',
  'entry_range_min', 'entry_range_max', 'stop_loss', 'max_risk_price', 'target_1', 'target_2', 'target_3', 'atr', 'sma20', 'sma50', 'sma200']);
const CANDLE = ['close', 'open', 'high', 'low'];
export const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 10); };

/** { isin: { date, shares, price } }: when the app first saw what no booking explains (baselineTransactions in portfolio.js). */
async function baseline() {
  try {
    const data = JSON.parse((await getSetting('hist_baseline', '')) || '{}');
    return data && typeof data === 'object' ? data : {};
  } catch { return {}; }
}

/** The rates for what is of today, null for euro or without any. */
export async function newest(view = null) {
  const ccy = await current();
  if (ccy === EURO) return null;
  const fx = await rates(ccy, view);
  return fx.latest() ? fx : null;
}

/** The rates of a currency a request names, null for euro. */
export const asked = async (ccy, view = null) => (known(ccy) ? rates(ccy, view) : null);

/** Why the depot is shown in euro although another currency is chosen: { currency, day }, day null if there is no rate at all. */
export async function missing(view = null) {
  const currency = await current();
  if (currency === EURO) return null;
  const fx = await rates(currency, view);
  if (!fx.latest()) return { currency, day: null };
  const days = [...(await getTransactions(null, null)).map((t) => t.date), ...Object.values(await baseline()).map((b) => b?.date)];
  const read = days.map(iso);
  if (read.includes(null)) return { currency, day: String(days[read.indexOf(null)] || '') };
  const first = read.reduce((a, b) => (a && a <= b ? a : b), '');
  return !first || fx.covers(first) ? null : { currency, day: first };
}

/** The rates for the views of the depot, null for euro. */
export const depot = async (view = null) => ((await current()) === EURO || (await missing(view)) ? null : newest(view));

/** An answer names its currency. In euro it is exactly what it was before there was a choice. */
export const marked = (answer, fx) => (fx ? { ...answer, currency: fx.ccy } : answer);

const told = (row, fx) => row.orig_currency === fx.ccy && row.orig_rate > 0;

/** Each amount at the rate of its booking day; `fx` is that rate. `without` stands for the rate of a day that has none.
 * What the broker wrote in this very currency is shown as it was written, not converted there and back. */
export function bookings(txs, fx, without = null) {
  if (!fx) return txs;
  return txs.map((t) => {
    if (told(t, fx)) return { ...t, price: t.orig_price || 0, total_amount: t.orig_amount || 0, fees: t.orig_fees || 0, taxes: t.orig_taxes || 0, currency: fx.ccy, fx: t.orig_rate };
    const { rate } = fx.on(t.date) || (without === null ? null : { rate: without });
    return { ...t, ...Object.fromEntries(BOOKED.filter((k) => t[k]).map((k) => [k, Number(t[k]) * rate])), currency: fx.ccy, fx: rate };
  });
}

export const rounded = (value, digits) => Math.floor(value * 10 ** digits + 0.5) / 10 ** digits;

/** A booking in another currency as it is stored: in euro at `rate` (units per euro), with the amounts of the broker beside it.
 * source: 'bank' if the rate is from the statement, 'ecb' for the one of the European Central Bank. */
export const fromBroker = (tx, ccy, rate, source) => ({ ...tx, price: rounded(tx.price / rate, 6), total_amount: rounded(tx.total_amount / rate, 2),
  fees: rounded(tx.fees / rate, 2), taxes: rounded(tx.taxes / rate, 2), orig_currency: ccy, orig_amount: tx.total_amount, orig_price: tx.price,
  orig_fees: tx.fees, orig_taxes: tx.taxes, orig_rate: rate, orig_source: source });

/** What the user typed as it is stored: [euros, null], or for another currency [euros of today, [amount, currency, these euros]].
 * The euros are what older apps read, asTyped() of currency.js gives the amount back. */
export async function typed(amount, ccy = null) {
  const value = amount === '' || amount == null ? NaN : Number(amount);
  if (!Number.isFinite(value)) throw new Error(text('rule.value_ui'));
  if (!ccy || ccy === EURO) return [value, null];
  if (!known(ccy)) throw new Error(text('err.currency'));
  const now = (await rates(ccy)).latest();
  if (!now) throw new Error(text('currency.no_rate_of', { currency: ccy }));
  const euros = rounded(value / now.rate, 6);
  return [euros, [value, ccy, euros]];
}

/** A price of now in the currency of a limit: the one the stock is quoted at if it is the same currency. null without a rate. */
export async function priceIn(ccy, euros, raw = null, rawCurrency = null) {
  if (euros == null || ccy === EURO) return euros ?? null;
  return raw && rawCurrency === ccy ? raw : (await rates(ccy)).now(euros);
}

function dropOldest(lots, shares) {
  while (shares > 1e-4 && lots.length) {
    const taken = Math.min(lots[0].shares, shares);
    lots[0].shares -= taken;
    shares -= taken;
    if (lots[0].shares <= 1e-4) lots.shift();
  }
}

/** { rate, daysKnown }: the rates of what is still held, weighted with the money paid, and is the day of every purchase known? */
function costRate(p, txs, splits, seen, fx) {
  const held = Number(p.shares) || 0, lots = [];
  let daysKnown = true;
  for (const raw of [...txs].sort(chronological)) {
    const t = comparable(raw, splits);
    if (t.type === 'BUY') {
      lots.push({ day: t.date, shares: Number(t.shares) || 0, price: effectivePrice(t), rate: told(t, fx) ? t.orig_rate : null });
      if (t.order_no === `${t.broker}-${t.isin}`) daysKnown = false; // a start lot (plugins.js)
    } else if (t.type === 'SELL') dropOldest(lots, Number(t.shares) || 0);
  }
  const booked = lots.reduce((s, l) => s + l.shares, 0);
  dropOldest(lots, booked - held); // sold, but the sale was never booked
  if (held - booked > 0.001 * held) {
    const first = txs.map((t) => iso(t.date)).sort()[0] || seen || today();
    lots.push({ day: first, shares: held - booked, price: Number(p.buy_price) || 0 });
    daysKnown = false;
  }
  for (const weight of [(l) => l.shares * l.price, (l) => l.shares]) { // the money; for what cost nothing the shares
    const total = lots.reduce((s, l) => s + weight(l), 0);
    if (total > 0) return { rate: lots.reduce((s, l) => s + weight(l) * (l.rate || fx.on(l.day).rate), 0) / total, daysKnown };
  }
  return { rate: fx.latest().rate, daysKnown };
}

/** The purchase price at the rates of the purchases, the price at the newest one, yesterday's price at yesterday's. A purchase price the
 * broker told in this very currency stays what it is, whatever the day. */
export async function holdings(positions, fx, view = null) {
  if (!fx) return positions;
  const own = new Map(), key = (x) => `${x.broker}|${x.isin}`;
  for (const t of await getTransactions(null, null)) own.set(key(t), [...(own.get(key(t)) || []), t]);
  const { splits } = (await kvGet('course', null)) || {}, first = await baseline();
  if (!splits && view && own.size) view.refreshing = true; // a split may be missing until the course is there
  const now = fx.latest().rate, was = before(fx).rate;
  return positions.map((p) => {
    const { rate, daysKnown } = costRate(p, own.get(key(p)) || [], splits?.[p.isin] || [], first[p.isin]?.date, fx);
    const price = Number(p.current_price) || 0, change = p.day_change_amount, paid = told(p, fx) ? p.orig_buy_price : null;
    return { ...p, buy_price: paid || (Number(p.buy_price) || 0) * rate, currency: fx.ccy, ...(daysKnown || paid ? {} : { cost_day_missing: true }),
      ...(price ? { current_price: price * now } : {}),
      ...(price && change != null ? { day_change_amount: price * now - (price - Number(change)) * was, day_change_percent: dayPercent(p.day_change_percent, fx) } : {}) };
  });
}

const yesterday = () => new Date(Date.parse(today()) - 864e5).toISOString().slice(0, 10);
/** The rate for the prices of yesterday. */
export const before = (fx) => fx.on(yesterday()) || fx.latest();

/** A change since yesterday in percent of the euro price: yesterday's price counts at yesterday's rate. */
export function dayPercent(percent, fx) {
  const was = fx?.on(yesterday()), now = fx?.latest();
  return percent == null || !was || !now ? percent : round((((1 + percent / 100) * now.rate) / was.rate - 1) * 100, 2);
}

/** A copy of research data with every amount at the newest rate (or at `rate`). */
export function quoted(data, fx, rate = fx?.latest().rate) {
  if (!fx || !data || typeof data !== 'object') return data;
  if (Array.isArray(data)) return data.map((x) => quoted(x, fx, rate));
  return Object.fromEntries(Object.entries(data).map(([k, v]) => [k, QUOTED.has(k) && typeof v === 'number' ? v * rate : quoted(v, fx, rate)]));
}

/** Rows of the lists of the research pages. `rate` is for the amounts in their finished sentences. */
export const listed = (rows, fx) => (!fx ? rows : rows.map((r) => ({ ...quoted(r, fx), day_change_percent: dayPercent(r.day_change_percent, fx),
  currency: fx.ccy, rate: fx.latest().rate })));

/** The most traded stocks: rows in euro follow the choice, those quoted in dollars stay as they are. */
export const traded = (data, fx) => (!fx ? data : Object.fromEntries(Object.entries(data).map(([region, rows]) => [region, rows.map((r) => {
  if (r.currency !== EURO) return r;
  const { turnover_fmt: _, ...row } = r;
  return { ...row, price: fx.now(r.price), turnover: fx.now(r.turnover), day_change_percent: dayPercent(r.day_change_percent, fx), currency: fx.ccy };
})])));

/** The page of one stock. Where it is traded in the chosen currency, its own prices count, not the way over the euro. */
export function stock(data, fx) {
  if (!fx || !data) return data;
  const own = data.original_currency === fx.ccy && data.eur_rate > 0;
  const rate = own ? 1 / data.eur_rate : fx.latest().rate;
  const { chart_points: all, ...rest } = data;
  const out = { ...quoted(rest, fx, rate), currency: fx.ccy, rate };
  if (own) for (const k of ['price', 'fifty_two_week_high', 'fifty_two_week_low', 'target_price']) { if (data[`${k}_orig`]) out[k] = data[`${k}_orig`]; }
  else out.day_change_percent = dayPercent(data.day_change_percent, fx);
  const candle = (p, r) => Object.fromEntries(CANDLE.map((k) => [k, own ? p[`${k}_orig`] : p[k] == null ? null : p[k] * r]));
  const points = (all || []).map((p, i) => {
    const found = own || i === all.length - 1 ? { rate } : fx.on(p.full_date); // the last one is the price of now
    return found && { ...p, ...candle(p, found.rate) };
  }).filter(Boolean);
  return { ...out, chart_points: points };
}

/** The line of a comparison, each point at the rate of its day. An index has no currency and stays as it is. */
export function line(data, fx) {
  if (!fx || String(data.symbol || '').startsWith('^')) return data;
  const points = data.points.map((p) => ({ ...p, close: fx.convert(p.close, p.date) })).filter((p) => p.close != null);
  return marked({ ...data, points }, fx);
}

/** The advisor's rows, with the values of its last run. A finished gain is never converted: it is left out. */
export function advised(answer, rows, fx) {
  if (!fx) return answer;
  const out = (answer[rows] || []).map(({ unrealized_gain: _, ...r }) => ({ ...r,
    ...Object.fromEntries(['value', 'total_value', 'tax_if_sold'].filter((k) => r[k] != null).map((k) => [k, fx.now(r[k])])) }));
  return marked({ ...answer, ...(answer.total_value != null ? { total_value: fx.now(answer.total_value) } : {}), [rows]: out }, fx);
}

/** An amount of now as a value of a msg(): what is stored keeps its currency. */
export const amount = (euros, fx, d = 2) => (!fx || euros == null ? { eur: euros, d } : { n: fx.now(euros), c: fx.ccy, d });
