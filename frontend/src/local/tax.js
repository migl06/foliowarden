// Tax & cost evaluations on the phone (same numbers as the PC server): computed from the stored transactions.
import * as db from './db';
import { bookings } from './converted';
import { chronological, closedTrades, parseDate } from './portfolio';
import { effectivePrice, localDay, withheldTax } from './trades';
import * as R from './taxRules';
import * as TS from './taxSettings';
import * as TL from './taxLoad';
import { t } from '../i18n';

const { r2 } = R;

/** Every dividend as it was before tax and fees; same as dividends() in backend/trade_history.py. */
async function dividends() {
  return (await db.getTransactions(null, null)).filter((x) => String(x.type).toUpperCase().includes('DIVIDEND')).map((x) => {
    const paid = Number(x.total_amount) || 0;
    return { date: x.date, isin: x.isin, name: x.name, broker: x.broker,
      amount: r2(paid ? paid + withheldTax(x) + (Number(x.fees) || 0) : (Number(x.shares) || 0) * (Number(x.price) || 0)) };
  });
}

const thisYear = () => new Date().getFullYear();

/** [sales, dividends, answers of the user, holdings] for taxRules.js. Holdings only where the average price counts, else null. */
async function basis() {
  const cfg = { ...await TS.load(), names: await TS.names() }, p = R.profile(cfg.country, thisYear()), how = R.basis(p);
  if (how.order !== 'average') return [(await closedTrades()).closed_trades, await dividends(), cfg, null];
  const { closed, held } = await averageTrades((x) => R.oldUntil(p, cfg, x), how.fees);
  return [closed, await dividends(), cfg, held];
}

async function rulesNow(cfg) {
  const p = R.profile(cfg.country, thisYear());
  return { rate_percent: R.ratePercent(p, cfg), missing: p.missing, basis: R.basis(p), country: cfg.country, checked: TS.origin(p).checked,
    unknown_country: await TS.unknownCountry() };
}

/** Same as average_trades() in backend/trade_history.py: the moving average of a depot, purchases before `oldUntil` apart and sold first. */
async function averageTrades(oldUntil, fees) {
  const closed = [], held = new Map();
  for (const x of (await db.getTransactions(null, null)).sort(chronological)) {
    const kind = String(x.type).toUpperCase(), shares = Number(x.shares) || 0, sold = isSale(x) === 1;
    if (shares <= 0 || !(sold || kind.includes('BUY') || kind === 'KAUF')) continue;
    const pure = fees ? 0 : Number(x.price) || 0, price = pure || effectivePrice(x), key = `${x.broker}|${x.isin || x.name}`;
    if (!held.has(key)) held.set(key, { old: [], since: '', shares: 0, price: 0 });
    const h = held.get(key);
    if (!sold) {
      const before = oldUntil(x), day = parseDate(x.date);
      if (before && day.getTime() !== 0 && day < before) h.old.push({ date: x.date, shares, cost: price });
      else {
        h.price = (h.shares * h.price + shares * price) / (h.shares + shares);
        h.shares += shares;
        h.since ||= x.date;
      }
      continue;
    }
    const parts = [];
    let rest = shares;
    while (rest > 1e-4 && h.old.length) {
      const { date, cost } = h.old[0], n = Math.min(h.old[0].shares, rest);
      parts.push([date, n, cost]);
      dropOldest(h.old, n);
      rest -= n;
    }
    const n = Math.min(h.shares, rest);
    if (n > 1e-4) {
      parts.push([h.since, n, h.price]);
      rest -= n;
      h.shares -= n;
      if (h.shares <= 1e-4) Object.assign(h, { since: '', shares: 0, price: 0 });
    }
    if (rest > 1e-4) parts.push(['', rest, null]);
    for (const [bought, q, cost] of parts) {
      closed.push({ name: x.name, isin: x.isin || '', broker: x.broker || '?', buy_date: bought, sell_date: x.date, shares: Math.round(q * 1e4) / 1e4,
        cost_basis: cost == null ? null : r2(q * cost), proceeds: r2(q * price), realized_profit: cost == null ? null : r2(q * price - q * cost),
        taxes: pure ? 0 : r2((withheldTax(x) * q) / shares) });
    }
  }
  closed.sort((a, b) => parseDate(b.sell_date) - parseDate(a.sell_date));
  return { closed, held };
}

/** The holding of a position as taxRules.js wants it, or [] where purchases are missing; same as average_lots() on the PC. */
function averageLots(held, p) {
  const h = held.get(`${p.broker}|${p.isin}`), shares = Number(p.shares) || 0;
  const known = h ? h.old.reduce((s, l) => s + l.shares, 0) + h.shares : 0;
  if (known <= 0 || known < shares - 1e-4) return [];
  dropOldest(h.old, known - shares); // sold, but the sale was never booked
  const rest = shares - h.old.reduce((s, l) => s + l.shares, 0);
  return [...h.old.map((l) => [l.date, l.shares, l.cost]), ...(h.shares > 0 && rest > 0 ? [[h.since, rest, h.price]] : [])];
}

/** What the tax views get while no country is chosen: nothing is calculated. */
async function off() {
  if ((await TS.load()).country) return null;
  return { off: true, chosen: (await TS.view()).chosen, unknown_country: await TS.unknownCountry() };
}

export async function taxSummary() {
  const none = await off();
  if (none) return none;
  const [closed, paidOut, cfg] = await basis();
  return { ...await rulesNow(cfg), ...R.summary(closed, cfg, thisYear(), paidOut) };
}

export async function taxYearly() {
  const none = await off();
  if (none) return { ...none, years: [] };
  const paid = {};
  for (const t of await db.getTransactions(null, null)) if (t.taxes) { const y = String(parseDate(t.date).getUTCFullYear()); paid[y] = (paid[y] || 0) + Number(t.taxes); }
  const [closed, paidOut, cfg] = await basis();
  return { years: R.yearly(closed, cfg, paid, paidOut), ...await rulesNow(cfg) };
}

// Same as open_lots in backend/trade_history.py.
export async function openLots(only = null, withCost = false) {
  const txs = (await db.getTransactions(null, null)).sort((a, b) => parseDate(a.date) - parseDate(b.date) || isSale(a) - isSale(b) || a.id - b.id);
  const positions = (only || await db.getPositions()).map((p) => {
    const lots = [];
    for (const x of txs) {
      if (x.broker !== p.broker || x.isin !== p.isin) continue;
      const type = String(x.type).toUpperCase();
      if (type.includes('BUY') || type === 'KAUF') lots.push({ date: x.date, shares: Number(x.shares) || 0, cost: effectivePrice(x) });
      else if (isSale(x)) dropOldest(lots, Number(x.shares) || 0);
    }
    const held = Number(p.shares) || 0, booked = () => lots.reduce((s, l) => s + l.shares, 0);
    dropOldest(lots, booked() - held); // sold, but the sale was never booked
    const r4 = (v) => Math.round(v * 1e4) / 1e4;
    return { broker: p.broker, isin: p.isin, name: p.name, shares: held, unknown: r4(Math.max(0, held - booked())), lots: lots.map((l) => ({ date: l.date, shares: r4(l.shares), ...(withCost ? { cost: l.cost } : {}) })) };
  });
  return { positions };
}

const isSale = (x) => (/SELL|VERKAUF/.test(String(x.type).toUpperCase()) ? 1 : 0);

function dropOldest(lots, shares) {
  while (shares > 1e-4 && lots.length) {
    const taken = Math.min(lots[0].shares, shares);
    lots[0].shares -= taken; shares -= taken;
    if (lots[0].shares <= 1e-4) lots.shift();
  }
}

export async function taxSimulate({ isin, broker, shares, price }) {
  const pos = (await db.getPositions()).find((p) => p.isin === isin && (!broker || p.broker === broker));
  if (!pos) throw new Error(t('err.position'));
  const none = await off();
  if (none) return none;
  const held = Number(pos.shares) || 0;
  const sell = shares > 0 ? Math.min(held, Number(shares)) : held;
  const buy = Number(pos.buy_price) || 0;
  const cur = price > 0 ? Number(price) : Number(pos.current_price) || buy;
  const [closed, paidOut, cfg, holdings] = await basis();
  let lots;
  if (holdings) lots = averageLots(holdings, pos);
  else {
    const booked = (await openLots([pos], true)).positions[0];
    lots = booked.unknown < 1e-4 ? booked.lots.map((l) => [l.date, l.shares, l.cost]) : [];
  }
  const byLots = lots.length > 0;
  if (byLots) lots.at(-1)[1] = held; // the rounded shares may miss a trace of the holding
  else lots = [['', held, buy]];
  const res = R.sale(closed, cfg, localDay(), { isin, name: pos.name, broker: pos.broker }, lots, sell, cur, paidOut);
  return { isin, name: pos.name, shares_to_sell: sell, shares_remaining: Math.round(Math.max(0, held - sell) * 1e4) / 1e4, sell_price: cur,
    buy_price: byLots && sell ? Math.round((res.cost_basis / sell) * 1e4) / 1e4 : buy, by_lots: byLots, ...await rulesNow(cfg), ...res };
}

export async function setTax(body) {
  const changes = { ...body };
  if ('sparerpauschbetrag' in changes) { changes.allowance = changes.sparerpauschbetrag; delete changes.sparerpauschbetrag; } // its name before there were profiles
  await TS.save(changes);
  return { sparerpauschbetrag: (await TS.load()).allowance, ...await TS.view() };
}

/** Looks for newer tax profiles, only when the user asks. Nothing is taken over yet. */
export async function checkProfiles() {
  try { return await TL.check(); } catch (e) {
    throw new Error(e instanceof TL.Refused ? t(`tax.refused_${e.reason}`) : t('tax.profiles_unreachable'));
  }
}

/** Takes over the profiles the last check showed, named by their checksum. */
export async function applyProfiles(files) {
  try { await TL.apply(files); } catch (e) { throw e instanceof TL.Refused ? new Error(t('tax.profiles_again')) : e; }
  return TS.view();
}

export async function costsYearly(fx = null) {
  const txs = bookings(await db.getTransactions(null, null), fx);
  const years = {};
  for (const t of txs) {
    const fees = Number(t.fees) || 0, taxes = Number(t.taxes) || 0;
    if (!fees && !taxes) continue;
    const key = String(parseDate(t.date).getUTCFullYear());
    const y = (years[key] ??= { year: key, fees: 0, taxes: 0, count: 0, by_type: {}, by_broker: {} });
    const ty = String(t.type || '?').toUpperCase();
    y.fees += fees; y.taxes += taxes; y.count += 1;
    const bt = (y.by_type[ty] ??= { fees: 0, taxes: 0, count: 0 }); bt.fees += fees; bt.taxes += taxes; bt.count += 1;
    const bb = (y.by_broker[t.broker || '?'] ??= { fees: 0, taxes: 0 }); bb.fees += fees; bb.taxes += taxes;
  }
  const round = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, r2(v)]));
  const out = Object.values(years).sort((a, b) => a.year.localeCompare(b.year)).map((y) => ({
    year: y.year, fees: r2(y.fees), taxes: r2(y.taxes), total: r2(y.fees + y.taxes), count: y.count,
    by_type: Object.fromEntries(Object.entries(y.by_type).map(([k, v]) => [k, round(v)])),
    by_broker: Object.fromEntries(Object.entries(y.by_broker).map(([k, v]) => [k, round(v)])),
  }));
  const top = txs.filter((t) => (t.fees || 0) + (t.taxes || 0) > 0).sort((a, b) => (b.fees || 0) + (b.taxes || 0) - ((a.fees || 0) + (a.taxes || 0))).slice(0, 10)
    .map((t) => ({ date: t.date, name: t.name, type: t.type, broker: t.broker, fees: t.fees || 0, taxes: t.taxes || 0 }));
  return { years: out, fees_total: r2(out.reduce((s, y) => s + y.fees, 0)), taxes_total: r2(out.reduce((s, y) => s + y.taxes, 0)), top };
}
