// Tax & cost evaluations on the phone (same numbers as the PC server): computed from the stored transactions.
import * as db from './db';
import { closedTrades, parseDate } from './portfolio';
import { t } from '../i18n';

const RATE = 0.26375; // 25 % KapESt + 5.5 % Soli
const r2 = (v) => Math.round(v * 100) / 100;

async function allowance() {
  const v = parseFloat(await db.getSetting('sparerpauschbetrag', '1000'));
  return Number.isFinite(v) ? v : 1000;
}

export async function taxSummary() {
  const total = await allowance();
  const year = new Date().getFullYear();
  const ytd = (await closedTrades()).closed_trades.filter((c) => parseDate(c.sell_date).getUTCFullYear() === year);
  const gains = ytd.reduce((s, c) => s + (c.realized_profit > 0 ? c.realized_profit : 0), 0);
  const losses = ytd.reduce((s, c) => s + (c.realized_profit < 0 ? c.realized_profit : 0), 0);
  const net = r2(gains + losses);
  const taxable = Math.max(0, net);
  const used = Math.min(total, taxable);
  return {
    year, allowance_total: total, allowance_used: used, allowance_remaining: r2(Math.max(0, total - used)),
    allowance_percent: total > 0 ? Math.round((used / total) * 10000) / 100 : 0,
    realized_gains_ytd: r2(gains), realized_losses_ytd: r2(Math.abs(losses)), net_realized_ytd: net,
    tax_rate_percent: RATE * 100, estimated_tax_paid: r2(Math.max(0, taxable - total) * RATE),
    loss_carryforward: net < 0 ? r2(Math.abs(net)) : 0, trades_count_ytd: ytd.length, closed_trades_ytd: ytd,
  };
}

export async function taxYearly() {
  const al = await allowance();
  const years = {};
  for (const c of (await closedTrades()).closed_trades) {
    if (c.realized_profit == null) continue;
    const y = String(parseDate(c.sell_date).getUTCFullYear());
    const b = ((years[y] ??= {})[c.broker || '?'] ??= { gains: 0, losses: 0, trades: 0 });
    if (c.realized_profit > 0) b.gains += c.realized_profit; else b.losses += c.realized_profit;
    b.trades += 1;
  }
  const paid = {};
  for (const t of await db.getTransactions(null, null)) if (t.taxes) { const y = String(parseDate(t.date).getUTCFullYear()); paid[y] = (paid[y] || 0) + Number(t.taxes); }
  const out = [];
  let carry = 0;
  for (const y of Object.keys(years).sort()) {
    const brokers = Object.fromEntries(Object.entries(years[y]).map(([k, v]) => [k, { gains: r2(v.gains), losses: r2(v.losses), net: r2(v.gains + v.losses), trades: v.trades }]));
    const gains = Object.values(brokers).reduce((s, v) => s + v.gains, 0), losses = Object.values(brokers).reduce((s, v) => s + v.losses, 0);
    const net = gains + losses;
    const usedCarry = net > 0 ? Math.min(carry, net) : 0;
    const taxable = Math.max(0, net - usedCarry - al);
    const newCarry = carry - usedCarry + (net < 0 ? -net : 0);
    out.push({ year: y, brokers, gains: r2(gains), losses: r2(losses), net: r2(net), offset: r2(Math.min(gains, -losses)), carry_in: r2(carry), carry_used: r2(usedCarry),
      carry_out: r2(newCarry), allowance: al, taxable: r2(taxable), tax_due: r2(taxable * RATE), tax_paid: r2(paid[y] || 0) });
    carry = newCarry;
  }
  return { years: out, rate_percent: RATE * 100 };
}

// Same as open_lots in backend/trade_history.py.
export async function openLots() {
  const txs = (await db.getTransactions(null, null)).sort((a, b) => parseDate(a.date) - parseDate(b.date) || isSale(a) - isSale(b) || a.id - b.id);
  const positions = (await db.getPositions()).map((p) => {
    const lots = [];
    for (const x of txs) {
      if (x.broker !== p.broker || x.isin !== p.isin) continue;
      const type = String(x.type).toUpperCase();
      if (type.includes('BUY') || type === 'KAUF') lots.push({ date: x.date, shares: Number(x.shares) || 0 });
      else if (isSale(x)) dropOldest(lots, Number(x.shares) || 0);
    }
    const held = Number(p.shares) || 0, booked = () => lots.reduce((s, l) => s + l.shares, 0);
    dropOldest(lots, booked() - held); // sold, but the sale was never booked
    const r4 = (v) => Math.round(v * 1e4) / 1e4;
    return { broker: p.broker, isin: p.isin, name: p.name, shares: held, unknown: r4(Math.max(0, held - booked())), lots: lots.map((l) => ({ date: l.date, shares: r4(l.shares) })) };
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
  const proceeds = r2(sell * cur), cost = r2(sell * buy), gain = r2(proceeds - cost);
  // losses of this year and carried over from earlier ones are offset first, then the allowance
  const { years } = await taxYearly();
  const thisYear = years.find((y) => y.year === String(new Date().getFullYear()));
  const rem = r2(Math.max(0, (await allowance()) - (thisYear ? Math.max(0, thisYear.net - thisYear.carry_used) : 0)));
  const lossApplied = r2(Math.min(Math.max(gain, 0), years.at(-1)?.carry_out || 0));
  const applied = gain > 0 ? r2(Math.min(gain - lossApplied, rem)) : 0;
  const taxableGain = gain > 0 ? r2(gain - lossApplied - applied) : 0;
  const tax = r2(taxableGain * RATE);
  return {
    isin, name: pos.name, shares_to_sell: sell, shares_remaining: Math.round(Math.max(0, held - sell) * 1e4) / 1e4, sell_price: cur, buy_price: buy,
    proceeds, cost_basis: cost, capital_gain: gain, allowance_remaining_before: rem, loss_applied: lossApplied, allowance_applied: applied, taxable_gain: taxableGain,
    estimated_tax: tax, net_proceeds: gain > 0 ? r2(proceeds - tax) : proceeds, effective_tax_percent: gain > 0 ? r2((tax / gain) * 100) : 0,
    allowance_remaining_after: gain > 0 ? r2(Math.max(0, rem - applied)) : rem,
  };
}

export async function setAllowance(v) {
  const val = Math.max(0, Number(v) || 0);
  await db.setSetting('sparerpauschbetrag', String(val));
  return { sparerpauschbetrag: val };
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
