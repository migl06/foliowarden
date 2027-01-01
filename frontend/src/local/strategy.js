// Rule-based analysis of the user's trading behaviour from transactions and closed trades.
// Pure function: no network, no AI – every statement is derived from the numbers below.
import { parseDate } from '../utils';
import { t as text, date, money, number, percent } from '../i18n';

const DAY = 864e5;
const PHASE_GAP_DAYS = 30;
const PHASE_MAX_DAYS = 120;

const median = (a) => {
  if (!a.length) return 0;
  const s = [...a].sort((x, y) => x - y);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0);
const sum = (a) => a.reduce((x, y) => x + y, 0);
const fmtDay = (d) => date(d);
const days = (n) => text('chart.days', { n: Math.round(n) });

export const holdingStyle = (days) => {
  if (days < 3) return text('style.day');
  if (days < 30) return text('style.swing');
  if (days < 180) return text('style.mid');
  return text('style.long');
};

const phaseLabel = (p) => {
  const bought = p.bought, sold = p.sold;
  if (p.closedCount && p.medianHold < 14 && p.sells >= 2) return text('phase.short');
  if (sold < bought * 0.2) return text('phase.build');
  if (bought < sold * 0.2) return text('phase.reduce');
  return text('phase.shift');
};

export function analyzeStrategy(transactions = [], closedTrades = [], maxWeightPct = 0) {
  const txs = transactions
    .map((t) => ({ ...t, _d: parseDate(t.date), _type: String(t.type || '').toUpperCase() }))
    .filter((t) => t._d && !Number.isNaN(+t._d) && (t._type.includes('BUY') || t._type.includes('SELL')))
    .sort((a, b) => a._d - b._d);
  if (txs.length < 2) return null;

  const amount = (t) => Number(t.total_amount) || (Number(t.shares) || 0) * (Number(t.price) || 0);
  const isBuy = (t) => t._type.includes('BUY');
  const buys = txs.filter(isBuy);
  const sells = txs.filter((t) => !isBuy(t));
  const first = txs[0]._d, last = txs[txs.length - 1]._d;
  const spanDays = Math.max(1, Math.round((last - first) / DAY));

  // --- Phases: new phase after a quiet gap or when it would exceed PHASE_MAX_DAYS ---
  const groups = [];
  txs.forEach((t) => {
    const g = groups[groups.length - 1];
    if (g && (t._d - g.txs[g.txs.length - 1]._d) / DAY <= PHASE_GAP_DAYS && (t._d - g.txs[0]._d) / DAY <= PHASE_MAX_DAYS) g.txs.push(t);
    else groups.push({ txs: [t] });
  });
  const phases = groups.map(({ txs: pt }) => {
    const from = pt[0]._d, to = pt[pt.length - 1]._d;
    const pb = pt.filter(isBuy), ps = pt.filter((t) => !isBuy(t));
    const closed = closedTrades.filter((c) => {
      const d = parseDate(c.sell_date);
      return d && d >= from && d <= to;
    });
    const p = {
      from, to,
      range: from.getTime() === to.getTime() ? fmtDay(from) : `${fmtDay(from)} – ${fmtDay(to)}`,
      buys: pb.length, sells: ps.length,
      bought: sum(pb.map(amount)), sold: sum(ps.map(amount)),
      titles: new Set(pt.map((t) => t.isin || t.name)).size,
      closedCount: closed.length,
      medianHold: median(closed.map((c) => c.holding_days || 0)),
      realized: sum(closed.map((c) => c.realized_profit || 0)),
    };
    p.label = phaseLabel(p);
    return p;
  });

  // --- Behaviour metrics ---
  const wins = closedTrades.filter((c) => (c.realized_profit || 0) > 0);
  const losses = closedTrades.filter((c) => (c.realized_profit || 0) < 0);
  const holdAll = closedTrades.map((c) => c.holding_days || 0);
  const winRate = closedTrades.length ? (wins.length / closedTrades.length) * 100 : null;
  const avgWin = mean(wins.map((c) => c.realized_profit_percent || 0));
  const avgLoss = mean(losses.map((c) => c.realized_profit_percent || 0));
  const holdWin = median(wins.map((c) => c.holding_days || 0));
  const holdLoss = median(losses.map((c) => c.holding_days || 0));
  const payoff = avgLoss < 0 ? avgWin / Math.abs(avgLoss) : null;
  const expectancy = closedTrades.length ? mean(closedTrades.map((c) => c.realized_profit_percent || 0)) : null;

  // Nachkaufen: Käufe in Titel, den man zu dem Zeitpunkt schon hält
  const held = new Map();
  let addOns = 0;
  buys.forEach((t) => {
    const k = t.isin || t.name;
    if ((held.get(k) || 0) > 1e-9) addOns += 1;
    held.set(k, (held.get(k) || 0) + (Number(t.shares) || 0));
  });
  sells.forEach((t) => { const k = t.isin || t.name; held.set(k, (held.get(k) || 0) - (Number(t.shares) || 0)); });

  // Teilverkäufe: Verkauf deckt nicht die ganze Position ab
  const bal = new Map();
  let partial = 0;
  txs.forEach((t) => {
    const k = t.isin || t.name, sh = Number(t.shares) || 0;
    if (isBuy(t)) bal.set(k, (bal.get(k) || 0) + sh);
    else {
      const left = (bal.get(k) || 0) - sh;
      if (left > 1e-6) partial += 1;
      bal.set(k, Math.max(0, left));
    }
  });

  const avgBuy = mean(buys.map(amount));
  const byTitle = new Map();
  buys.forEach((t) => byTitle.set(t.isin || t.name, (byTitle.get(t.isin || t.name) || 0) + amount(t)));
  const topShare = sum([...byTitle.values()]) > 0 ? (Math.max(...byTitle.values()) / sum([...byTitle.values()])) * 100 : 0;
  const tradesPerMonth = (txs.length / spanDays) * 30.4;
  const medHold = median(holdAll);

  const style = closedTrades.length >= 3 ? holdingStyle(medHold)
    : sells.length <= buys.length * 0.2 ? text('style.hold') : text('style.too_few');

  // --- Findings (only when the numbers support them) ---
  const findings = [];
  if (closedTrades.length >= 3) {
    if (holdLoss > holdWin * 1.5 && holdLoss - holdWin >= 5) findings.push({ tone: 'warn', text: text('finding.losers_longer', { loss: days(holdLoss), win: days(holdWin) }) });
    if (holdWin > holdLoss * 1.5 && holdWin - holdLoss >= 5) findings.push({ tone: 'good', text: text('finding.winners_longer', { loss: days(holdLoss), win: days(holdWin) }) });
    if (payoff != null && winRate != null) {
      if (winRate >= 50 && payoff < 1) findings.push({ tone: 'warn', text: text('finding.big_losses', { rate: percent(winRate), ratio: number(payoff) }) });
      else if (winRate < 50 && payoff >= 1.5) findings.push({ tone: 'good', text: text('finding.big_wins', { rate: percent(winRate), ratio: number(payoff, 1) }) });
    }
    if (expectancy != null) findings.push({ tone: expectancy >= 0 ? 'good' : 'warn', text: text('finding.expectancy', { value: { pct: expectancy, s: true } }) });
  } else {
    findings.push({ tone: 'info', text: text('finding.few_closed', { n: closedTrades.length }) });
  }
  if (buys.length >= 4 && addOns / buys.length >= 0.3) findings.push({ tone: 'info', text: text('finding.add_ons', { some: addOns, all: buys.length }) });
  if (partial >= 2) findings.push({ tone: 'info', text: text('finding.partial', { count: partial }) });
  if (maxWeightPct && topShare >= maxWeightPct) findings.push({ tone: 'warn', text: text('finding.one_title', { share: percent(topShare) }) });
  if (spanDays < 120) findings.push({ tone: 'info', text: text('finding.short_span', { n: spanDays }) });

  const summary = [
    text('strategy.summary', { from: fmtDay(first), to: fmtDay(last), days: days(spanDays), buys: text('strategy.buys', { n: buys.length }), sells: text('kpi.sales', { n: sells.length }), rate: number(tradesPerMonth, 1) }),
    closedTrades.length ? text('strategy.summary_hold', { days: days(medHold), style: holdingStyle(medHold) }) : text('strategy.summary_no_hold'),
    text('strategy.summary_size', { eur: money(avgBuy, transactions[0]?.currency || 'EUR', 0) }),
  ].join(' ');

  return {
    summary, style, phases, findings,
    metrics: {
      span: `${fmtDay(first)} – ${fmtDay(last)}`, spanDays, buys: buys.length, sells: sells.length,
      closed: closedTrades.length, winRate, avgWin, avgLoss, payoff, medHold, holdWin, holdLoss, avgBuy, tradesPerMonth, titles: byTitle.size,
    },
  };
}
