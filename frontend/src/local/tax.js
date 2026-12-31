// Tax & cost evaluations on the phone (same numbers as the PC server): computed from the stored transactions.
import * as db from './db';
import { closedTrades, parseDate } from './portfolio';
import { effectivePrice, localDay, withheldTax } from './trades';
import * as R from './taxRules';
import * as TS from './taxSettings';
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

const basis = async () => [(await closedTrades()).closed_trades, await dividends(), { ...await TS.load(), names: await TS.names() }];

export async function taxSummary() {
  const [closed, paidOut, cfg] = await basis();
  return R.summary(closed, cfg, new Date().getFullYear(), paidOut);
}

export async function taxYearly() {
  const paid = {};
  for (const t of await db.getTransactions(null, null)) if (t.taxes) { const y = String(parseDate(t.date).getUTCFullYear()); paid[y] = (paid[y] || 0) + Number(t.taxes); }
  const [closed, paidOut, cfg] = await basis();
  const p = R.profile(cfg.country, new Date().getFullYear());
  return { years: R.yearly(closed, cfg, paid, paidOut), rate_percent: R.percentOf(R.rate(p, cfg)), missing: p.missing };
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
  const held = Number(pos.shares) || 0;
  const sell = shares > 0 ? Math.min(held, Number(shares)) : held;
  const buy = Number(pos.buy_price) || 0;
  const cur = price > 0 ? Number(price) : Number(pos.current_price) || buy;
  const booked = (await openLots([pos], true)).positions[0];
  const byLots = booked.lots.length > 0 && booked.unknown < 1e-4;
  const lots = byLots ? booked.lots.map((l) => [l.date, l.shares, l.cost]) : [['', held, buy]];
  if (byLots) lots.at(-1)[1] = held; // the rounded shares may miss a trace of the holding
  const [closed, paidOut, cfg] = await basis();
  const res = R.sale(closed, cfg, localDay(), { isin, name: pos.name, broker: pos.broker }, lots, sell, cur, paidOut);
  return { isin, name: pos.name, shares_to_sell: sell, shares_remaining: Math.round(Math.max(0, held - sell) * 1e4) / 1e4, sell_price: cur,
    buy_price: byLots && sell ? Math.round((res.cost_basis / sell) * 1e4) / 1e4 : buy, by_lots: byLots, ...res };
}

export async function setTax(body) {
  const changes = { ...body };
  if ('sparerpauschbetrag' in changes) { changes.allowance = changes.sparerpauschbetrag; delete changes.sparerpauschbetrag; } // its name before there were profiles
  await TS.save(changes);
  return { sparerpauschbetrag: (await TS.load()).allowance, ...await TS.view() };
}

export async function costsYearly() {
  const txs = await db.getTransactions(null, null);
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
