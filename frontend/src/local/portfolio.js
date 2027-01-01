import { msg } from '../i18n';
// Portfolio maths (port of main.calculate_portfolio_summary, trade_history.py, history.py, analytics.py).
import * as Y from './yahoo';
import { raw } from './yahoo';
import { round, isFund } from './quant';
import { getPositions, getTransactions, getSetting, setSetting, kvGet, kvSet, kvUpdate } from './db';
import { positionSymbol } from './market';
import S from './staticData.json' with { type: 'json' };
import { positionMarketClosed, exchangeTrades } from './tradingCalendar.js';
import { chronological, comparable, dayKey, effectivePrice, parseDate, sharesBoughtToday, withheldTax } from './trades';
import * as CV from './converted';

export { chronological, effectivePrice, parseDate };

const r2 = (v) => round(v, 2);

/* ---------------------------------------------------------------- FIFO */

export async function openLotCostBasis(isin, broker = null) {
  const txs = (await getTransactions(broker, null)).filter((t) => t.isin === isin).sort(chronological);
  const lots = [];
  for (const t of txs) {
    const sh = Number(t.shares) || 0;
    if (String(t.type).toUpperCase() === 'BUY') lots.push([sh, effectivePrice(t)]);
    else if (String(t.type).toUpperCase() === 'SELL') {
      let rem = sh;
      while (rem > 1e-9 && lots.length) {
        const q = Math.min(lots[0][0], rem);
        lots[0][0] -= q; rem -= q;
        if (lots[0][0] <= 1e-9) lots.shift();
      }
    }
  }
  const open = lots.reduce((s, l) => s + l[0], 0);
  return open > 0 ? [open, lots.reduce((s, l) => s + l[0] * l[1], 0) / open] : [0, 0];
}

/** `booked`: the bookings in the currency of the tax rules (tax.js); an amount without a rate is NaN there. */
export async function closedTrades(broker = null, fx = null, booked = null) {
  const txs = [...(booked || CV.bookings(await getTransactions(broker, null), fx))].sort(chronological);
  const byInst = new Map();
  for (const t of txs) {
    const k = `${t.broker}|${t.isin || t.name}`; // FIFO applies per depot
    if (!byInst.has(k)) byInst.set(k, []);
    byInst.get(k).push(t);
  }
  const closed = [];
  let total = 0;
  for (const [key, list] of byInst) {
    const lots = [], instrument = key.slice(key.indexOf('|') + 1);
    for (const t of list) {
      const type = String(t.type).toUpperCase(), sh = Number(t.shares) || 0, price = effectivePrice(t);
      const base = { name: t.name || instrument, isin: t.isin || '', broker: t.broker || '?' };
      if (type.includes('BUY') || type.includes('KAUF')) lots.push({ ...base, date: t.date, dt: parseDate(t.date), shares: sh, price });
      else if (type.includes('SELL') || type.includes('VERKAUF')) {
        let rem = sh;
        while (rem > 0 && lots.length) {
          const b = lots[0], q = Math.min(b.shares, rem);
          const cost = q * b.price, rev = q * price, pnl = rev - cost;
          closed.push({ ...base, buy_date: b.date, sell_date: t.date, shares: round(q, 4), buy_price: r2(b.price), sell_price: r2(price),
            cost_basis: r2(cost), proceeds: r2(rev), realized_profit: r2(pnl), realized_profit_percent: cost > 0 ? r2((pnl / cost) * 100) : 0,
            taxes: r2((withheldTax(t) * q) / sh),
            holding_days: Math.max(0, Math.round((parseDate(t.date) - b.dt) / 864e5)), ...(Number.isNaN(pnl) ? { no_rate: true } : {}) });
          total += pnl;
          b.shares -= q; rem -= q;
          if (b.shares <= 0.0001) lots.shift();
        }
        if (rem > 0) {
          closed.push({ ...base, buy_date: 'Vor Sync-Beginn', sell_date: t.date, shares: round(rem, 4), buy_price: null, sell_price: r2(price),
            cost_basis: null, proceeds: r2(rem * price), realized_profit: null, realized_profit_percent: null, holding_days: null });
        }
      }
    }
  }
  closed.sort((a, b) => parseDate(b.sell_date) - parseDate(a.sell_date));
  const win = closed.filter((t) => t.realized_profit > 0).length, loss = closed.filter((t) => t.realized_profit != null && t.realized_profit < 0).length;
  return {
    summary: { total_realized_profit: r2(total), closed_trades_count: closed.length, winning_trades_count: win, losing_trades_count: loss,
      win_rate: win + loss > 0 ? round((win / (win + loss)) * 100, 1) : 0 },
    closed_trades: closed,
  };
}

/* ---------------------------------------------------------------- dividends & metadata */

function knownStock(isin, symbol, name) {
  const K = S.KNOWN_STOCK_DATA;
  if (isin && K[isin.toUpperCase()]) return K[isin.toUpperCase()];
  for (const d of Object.values(K)) if (symbol && (d.symbols || []).map((x) => x.toUpperCase()).includes(symbol.toUpperCase())) return d;
  if (name) {
    const n = name.toLowerCase();
    for (const d of Object.values(K)) {
      // where other companies start with the same word (Deutsche Bank, Siemens Energy) the whole name has to match
      const full = d.name.toLowerCase(), word = full.split(' ')[0];
      if (n.includes(['deutsche', 'siemens', 'johnson'].includes(word) ? full : word)) return d;
    }
  }
  return null;
}

async function liveMeta(p, view = null) {
  const meta = { sector: 'Sonstige', country: S.ISIN_COUNTRY_MAP[(p.isin || '').slice(0, 2).toUpperCase()] || 'Sonstige', live_country: null, dividend_rate: null, dividend_yield: null, currency: 'EUR', next_ex_date: null, earnings_date: null };
  try {
    const sym = await positionSymbol(p, view);
    const sm = await Y.summary(sym, view);
    const ap = sm.assetProfile || {}, sd = sm.summaryDetail || {};
    if (ap.sector) meta.sector = S.SECTOR_MAP[ap.sector] || ap.sector;
    if (ap.country) meta.country = meta.live_country = S.COUNTRY_MAP[ap.country] || ap.country;
    meta.currency = sm.price?.currency || meta.currency;
    meta.dividend_rate = raw(sd.dividendRate);
    const y = raw(sd.dividendYield) ?? raw(sd.yield);
    if (y != null) meta.dividend_yield = r2(y * 100);
    const ex = raw(sd.exDividendDate);
    if (ex) meta.next_ex_date = new Date(ex * 1000).toISOString().slice(0, 10);
    const ed = raw(sm?.calendarEvents?.earnings?.earningsDate?.[0]);
    if (ed) meta.earnings_date = typeof ed === 'number' ? new Date(ed * 1000).toISOString().slice(0, 10) : String(ed).slice(0, 10);
  } catch { /* offline: defaults */ }
  return meta;
}

/** Sector and country: Yahoo first, then the app's own table (Yahoo knows no sector for some listings). */
function profile(p, known, meta) {
  const live = meta.sector && meta.sector !== 'Sonstige' ? meta.sector : null;
  return {
    sector: live || known?.sector || (isFund(p.symbol, p.name) ? 'ETF / Sonstige' : 'Sonstige'),
    country: meta.live_country || known?.country || meta.country || 'Sonstige',
  };
}

/** `fx`: the position is converted already (converted.js), what is expected follows at the newest rate. */
async function positionDividendInfo(p, view = null, fx = null) {
  const shares = Number(p.shares) || 0, cp = Number(p.current_price || p.buy_price) || 0;
  const known = knownStock(p.isin, p.symbol, p.name);
  const meta = await liveMeta(p, view);
  const own = (euros) => (fx ? fx.now(euros) : euros);
  const rate = own(await Y.eurRate(meta.currency, view));
  let perShare = 0, yieldPct = 0, freq = 'Keine', months = [], ex = null;
  if (known) {
    freq = known.frequency || 'Quartalsweise'; months = [...(known.payment_months || [])]; yieldPct = Number(known.yield_percent) || 0; ex = known.next_ex_date;
    perShare = r2((Number(known.annual_dividend) || 0) * own(await Y.eurRate(known.currency || 'EUR', view)));
  }
  if (meta.next_ex_date) ex = meta.next_ex_date;
  if (meta.dividend_rate > 0) perShare = r2(meta.dividend_rate * rate);
  else if (!perShare && meta.dividend_yield > 0 && cp > 0) perShare = r2(cp * (meta.dividend_yield / 100));
  if (meta.dividend_yield > 0) yieldPct = meta.dividend_yield;
  else if (cp > 0 && perShare > 0) yieldPct = r2((perShare / cp) * 100);
  if (!months.length && perShare > 0) [freq, months] = (p.isin || '').startsWith('DE') ? ['Jährlich', [5]] : ['Quartalsweise', [3, 6, 9, 12]];
  return {
    name: p.name, symbol: p.symbol || known?.symbols?.[0] || p.isin, isin: p.isin, shares, current_price: cp,
    annual_dividend_per_share: perShare, dividend_yield: yieldPct, annual_dividend_total: r2(shares * perShare),
    payout_frequency: freq, payment_months: months, next_ex_date: ex, ...profile(p, known, meta),
  };
}

export async function portfolioDividends(positions, view = null, fx = null) {
  const monthly = S.MONTH_NAMES_A.map(([m, name, short]) => ({ month: m, month_name: name, short_month: short, amount: 0, stocks: [] }));
  const infos = await Promise.all(positions.map((p) => positionDividendInfo(p, view, fx)));
  let income = 0, total = 0;
  positions.forEach((p, i) => {
    total += p.shares * (p.current_price || p.buy_price);
    const d = infos[i];
    income += d.annual_dividend_total;
    if (d.payment_months.length && d.annual_dividend_total > 0) {
      const per = r2(d.annual_dividend_total / d.payment_months.length);
      d.payment_months.forEach((m) => { if (m >= 1 && m <= 12) { monthly[m - 1].amount = r2(monthly[m - 1].amount + per); monthly[m - 1].stocks.push({ name: d.name, symbol: d.symbol, amount: per }); } });
    }
  });
  return { annual_dividend_income: r2(income), portfolio_dividend_yield: total > 0 ? r2((income / total) * 100) : 0, monthly_distribution: monthly, position_dividends: infos };
}

/* ---------------------------------------------------------------- summary */

export async function allTimeProfit(positions, broker = null, fx = null) {
  let oc = 0, ov = 0;
  for (const p of positions) { oc += p.shares * p.buy_price; ov += p.shares * (p.current_price || p.buy_price); }
  oc = r2(oc); ov = r2(ov);
  const ct = await closedTrades(broker, fx);
  const realized = r2(ct.summary.total_realized_profit);
  const closedCost = r2(ct.closed_trades.reduce((s, t) => s + (t.cost_basis || 0), 0));
  const allTime = r2(ov - oc + realized);
  const invested = oc + closedCost > 0 ? r2(oc + closedCost) : oc;
  return {
    total_value: ov, total_cost: oc, unrealized_profit: r2(ov - oc), unrealized_profit_percent: oc > 0 ? r2(((ov - oc) / oc) * 100) : 0,
    realized_profit: realized, closed_cost: closedCost, total_invested_cost: invested, all_time_profit: allTime,
    all_time_return_percent: invested > 0 ? r2((allTime / invested) * 100) : 0, closed_trades_count: ct.summary.closed_trades_count,
    winning_trades_count: ct.summary.winning_trades_count, losing_trades_count: ct.summary.losing_trades_count, win_rate: ct.summary.win_rate,
  };
}

const DIVIDENDS = 'dividends_last'; // broker ('' = all) -> { of: what is held, income: yearly income last worked out }

/** The depot as the pages show it. fx: see converted.js. */
export async function portfolioSummary(broker = null, view = null, fx = null) {
  const positions = await CV.holdings(await getPositions(broker), fx, view);
  const boughtToday = sharesBoughtToday(CV.bookings(await getTransactions(broker, null), fx));
  let tv = 0, tc = 0, tday = 0;
  const closedFlags = []; // per position: its home market is closed today
  const byBroker = {};
  const enriched = positions.map((p) => {
    const sh = Number(p.shares) || 0, bp = Number(p.buy_price) || 0, cp = Number(p.current_price || bp);
    const closed = positionMarketClosed(p.isin); // nothing trades today: no day change
    closedFlags.push(closed);
    const cost = r2(sh * bp), value = r2(sh * cp), pl = r2(value - cost), amt = closed ? 0 : Number(p.day_change_amount) || 0;
    const bt = boughtToday(p), nNew = bt && !closed ? Math.min(bt.shares, sh) : 0;
    // bought entirely today: same number as profit/loss; partly today: old shares vs. yesterday, new ones vs. purchase price
    const newPrice = nNew >= sh ? bp : bt && bt.shares > 0 ? bt.amount / bt.shares : cp;
    const dayTot = nNew > 0 ? r2((sh - nNew) * amt + nNew * (cp - newPrice)) : r2(sh * amt);
    tv += value; tc += cost; tday += dayTot;
    const b = (byBroker[p.broker || '?'] ??= { value: 0, cost: 0, profit_loss: 0, count: 0 });
    b.value += value; b.cost += cost; b.profit_loss += pl; b.count++;
    return { ...p, earnings_date: p.next_earnings_date || p.earnings_date || null, total_cost: cost, total_value: value, profit_loss_amount: pl, profit_loss_percent: bp > 0 ? r2(((cp - bp) / bp) * 100) : 0, day_change_total: dayTot,
      ...(nNew > 0 && value - dayTot > 0 ? { day_change_percent: r2((dayTot / (value - dayTot)) * 100) } : {}) };
  });
  enriched.forEach((p) => { p.weight = tv > 0 ? round((p.total_value / tv) * 100, 1) : 0; });
  for (const b of Object.values(byBroker)) {
    b.value = r2(b.value); b.cost = r2(b.cost); b.profit_loss = r2(b.profit_loss);
    b.profit_loss_percent = b.cost > 0 ? r2((b.profit_loss / b.cost) * 100) : 0;
  }
  const at = await allTimeProfit(positions, broker, fx);
  // dividends need one Yahoo lookup per position: never let them hold up the depot view (cold start after a sync)
  const name = broker || '', of = [...positions.map((p) => `${p.isin}|${p.shares}`).sort(), ...(fx ? [fx.ccy] : [])].join();
  const last = async () => { const d = (await kvGet(DIVIDENDS, {}))[name]; return d?.of === of ? d.income : null; }; // never those of other holdings
  const div = await Promise.race([portfolioDividends(positions, view, fx).then(async (d) => {
    if ((await last()) !== d.annual_dividend_income) await kvUpdate(DIVIDENDS, {}, (all) => ({ ...all, [name]: { of, income: d.annual_dividend_income } }));
    return d;
  }), new Promise((res) => { setTimeout(res, view ? 300 : 1500); }).then(async () => {
    if (view) view.refreshing = true;
    return { annual_dividend_income: await last() };
  })]);
  const pl = r2(tv - tc);
  // weekend/holiday on which neither Tradegate nor the home market trades: no day change from the previous day
  // (Tradegate keeps quoting US stocks on US holidays, so those keep theirs); the total is only empty when nothing trades
  enriched.forEach((p, i) => { if (closedFlags[i]) { p.day_change_percent = null; p.day_change_total = null; } });
  const closed = closedFlags.length ? closedFlags.every(Boolean) : !exchangeTrades('TG');
  return {
    summary: CV.marked({
      total_value: r2(tv), total_cost: r2(tc), total_profit_loss: pl, total_profit_loss_percent: tc > 0 ? r2((pl / tc) * 100) : 0,
      unrealized_profit: pl, realized_profit: at.realized_profit, total_realized_profit: at.realized_profit,
      all_time_profit: at.all_time_profit, all_time_profit_percent: at.all_time_return_percent, all_time_return_percent: at.all_time_return_percent,
      annual_dividends: div.annual_dividend_income, day_change_amount: closed ? null : r2(tday),
      day_change_percent: closed ? null : tv - tday > 0 ? r2((tday / (tv - tday)) * 100) : 0, by_broker: byBroker,
      ...(positions.some((p) => p.cost_day_missing) ? { cost_day_missing: true } : {}),
    }, fx),
    positions: enriched,
  };
}

/* ---------------------------------------------------------------- analytics (structure) */

export async function portfolioStructuring(positions, view = null) {
  const total = positions.reduce((s, p) => s + p.shares * (p.current_price || p.buy_price), 0);
  const sector = {}, country = {}, weights = [];
  const metas = await Promise.all(positions.map(async (p) => ({ known: knownStock(p.isin, p.symbol, p.name), meta: await liveMeta(p, view) })));
  positions.forEach((p, i) => {
    const pv = r2(p.shares * (p.current_price || p.buy_price));
    const { known, meta } = metas[i];
    const { sector: sec, country: cty } = profile(p, known, meta);
    const disp = p.symbol || known?.symbols?.[0] || p.isin;
    const s = (sector[sec] ??= { value: 0, percentage: 0, count: 0, symbols: [] });
    s.value = r2(s.value + pv); s.count++; if (!s.symbols.includes(disp)) s.symbols.push(disp);
    const c = (country[cty] ??= { value: 0, percentage: 0, count: 0 });
    c.value = r2(c.value + pv); c.count++;
    weights.push({ name: p.name, symbol: disp, value: pv, weight: total > 0 ? r2((pv / total) * 100) : 0 });
  });
  for (const d of [...Object.values(sector), ...Object.values(country)]) d.percentage = total > 0 ? round((d.value / total) * 100, 1) : 0;
  weights.sort((a, b) => b.weight - a.weight);
  const top1 = round(weights[0]?.weight || 0, 1), top3 = round(weights.slice(0, 3).reduce((s, w) => s + w.weight, 0), 1);
  const status = !positions.length ? 'Ausgewogen' : top1 > 35 || top3 > 70 ? 'Klumpenrisiko' : top1 > 20 || top3 > 45 ? 'Mäßig konzentriert' : 'Ausgewogen';
  const list = (o) => Object.entries(o).sort((a, b) => b[1].value - a[1].value).map(([name, v]) => ({ name, ...v }));
  return { sector_allocation: sector, country_allocation: country, diversification: { top_1_weight: top1, top_3_weight: top3, status }, sectors_list: list(sector), countries_list: list(country) };
}

export async function portfolioAnalytics(broker = null, view = null, fx = null) {
  const positions = await CV.holdings(await getPositions(broker), fx, view);
  const [at, structuring, dividends] = await Promise.all([allTimeProfit(positions, broker, fx), portfolioStructuring(positions, view), portfolioDividends(positions, view, fx)]);
  return { summary: { ...at, annual_dividends: dividends.annual_dividend_income, dividend_yield: dividends.portfolio_dividend_yield }, structuring, dividends };
}

/** Structure tab: sectors, countries, dividends and rating, from the same data as portfolioAnalytics(). */
export async function portfolioAnalysis(view = null, fx = null) {
  const positions = await CV.holdings(await getPositions(), fx, view);
  const MN = S.MONTH_NAMES, MF = S.MONTH_FULL;
  const emptyCal = () => Array.from({ length: 12 }, (_, i) => ({ month: i + 1, name: MN[i], fullName: MF[i], amount: 0, stocks: [] }));
  if (!positions.length) {
    return { sectors: [], countries: [], regions: [], dividends: { total_annual: 0, yield_portfolio: 0, yield_cost: 0, monthly_average: 0, monthly_calendar: emptyCal(), stocks: [] },
      diversification: { rating: 'Keine Daten', score: 0, risk_level: 'Unbekannt', position_count: 0, sector_count: 0, country_count: 0, top_1_name: '-', top_1_weight: 0, top_3_weight: 0, recommendations: ['Fügen Sie Positionen hinzu, um die Analyse zu aktivieren.'], advice: [msg('structure.advice_empty')] }, // i18n-ok: shown via advice
      estimated_annual_dividends: 0, top_performers: [], bottom_performers: [] };
  }
  const val = (p) => p.shares * (p.current_price || p.buy_price);
  const total = positions.reduce((s, p) => s + val(p), 0);
  const totalCost = positions.reduce((s, p) => s + p.shares * p.buy_price, 0);
  const sectors = {}, countries = {}, regions = {};
  const cal = emptyCal();
  let annual = 0;
  const movers = [], divStocks = [];
  const infos = await Promise.all(positions.map((p) => positionDividendInfo(p, view, fx)));
  positions.forEach((p, i) => {
    const a = infos[i];
    const pv = r2(val(p));
    const sym = p.symbol || p.isin;
    const { sector } = a;
    (sectors[sector] ??= { value: 0, stocks: [] }).value += pv;
    sectors[sector].stocks.push({ name: p.name, symbol: sym, value: pv });
    const ce = S.COUNTRY_LOOKUP[a.country] || [a.country, '', 'Global / Sonstige'];
    const [cn, flag, region] = ce;
    (countries[cn] ??= { name: cn, flag, region, value: 0, stocks: [] }).value += pv;
    countries[cn].stocks.push({ name: p.name, value: pv });
    (regions[region] ??= { name: region, value: 0 }).value += pv;
    const dy = a.dividend_yield || 0;
    const payout = a.annual_dividend_total;
    annual += payout;
    const months = a.payment_months;
    if (dy > 0 && payout > 0) {
      const per = r2(payout / months.length);
      divStocks.push({ name: p.name, symbol: sym, isin: p.isin, shares: p.shares, current_price: p.current_price, position_value: pv, dividend_yield: dy,
        annual_payout: payout, monthly_payout: r2(payout / 12), payout_months: months, payout_months_names: months.map((m) => MN[m - 1]).join(', ') });
      months.forEach((m) => { cal[m - 1].amount += per; cal[m - 1].stocks.push({ name: p.name, amount: per }); });
    }
    const cp = p.current_price || p.buy_price;
    movers.push({ name: p.name, symbol: sym, broker: p.broker, value: pv, profit_pct: p.buy_price > 0 ? r2(((cp - p.buy_price) / p.buy_price) * 100) : 0, day_change_pct: p.day_change_percent || 0 });
  });
  const pct = (v) => (total > 0 ? round((v / total) * 100, 1) : 0);
  const sectorsList = Object.entries(sectors).map(([name, d]) => ({ name, value: r2(d.value), percent: pct(d.value), count: d.stocks.length, stocks: d.stocks.sort((a, b) => b.value - a.value) })).sort((a, b) => b.value - a.value);
  const countriesList = Object.values(countries).map((d) => ({ name: d.name, flag: d.flag, region: d.region, value: r2(d.value), percent: pct(d.value), count: d.stocks.length })).sort((a, b) => b.value - a.value);
  const regionsList = Object.values(regions).map((d) => ({ name: d.name, value: r2(d.value), percent: pct(d.value) })).sort((a, b) => b.value - a.value);
  cal.forEach((c) => { c.amount = r2(c.amount); });
  divStocks.sort((a, b) => b.annual_payout - a.annual_payout);

  const sorted = [...movers].sort((a, b) => b.value - a.value);
  const top1 = pct(sorted[0]?.value || 0), top3 = pct(sorted.slice(0, 3).reduce((s, x) => s + x.value, 0));
  const recs = [], advice = []; // advice: the same sentences as keys, for the app's language
  let rating, score, risk;
  if (top1 > 40) { [rating, score, risk] = ['Erhöhtes Klumpenrisiko', 55, 'Erhöht']; recs.push(`Position '${sorted[0].name}' dominiert mit ${top1}% das Gesamtdepot.`); advice.push(msg('structure.advice_top1', { name: sorted[0].name, share: { pct: top1, d: 1 } })); } // i18n-ok
  else if (top3 > 75 && positions.length >= 5) { [rating, score, risk] = ['Konzentriert', 68, 'Moderat']; recs.push(`Die Top-3 Positionen machen ${top3}% aus. Erwäge breitere Zukäufe.`); advice.push(msg('structure.advice_top3', { share: { pct: top3, d: 1 } })); } // i18n-ok
  else if (positions.length >= 8 && top1 <= 20) { [rating, score, risk] = ['Optimal diversifiziert', 95, 'Niedrig']; recs.push('Hervorragende Balance über Einzelwerte und Branchen.'); advice.push(msg('structure.advice_great')); } // i18n-ok
  else { [rating, score, risk] = ['Gute Basis-Streuung', 82, 'Solide']; recs.push('Gesunde Verteilung. Weitere Titel können das Klumpenrisiko noch weiter senken.'); advice.push(msg('structure.advice_ok')); } // i18n-ok
  recs.push(sectorsList.length <= 2 ? `Nur ${sectorsList.length} Branchen abgedeckt. Zukäufe in defensive Sektoren wie Gesundheit oder Konsum prüfen.` : `Solide Branchenverteilung über ${sectorsList.length} verschiedene Sektoren.`); // i18n-ok
  advice.push(msg(sectorsList.length <= 2 ? 'structure.advice_few' : 'structure.advice_sectors', { n: sectorsList.length }));
  const byProfit = [...movers].sort((a, b) => b.profit_pct - a.profit_pct);
  return {
    sectors: sectorsList, countries: countriesList, regions: regionsList,
    dividends: { total_annual: r2(annual), yield_portfolio: total > 0 ? r2((annual / total) * 100) : 0, yield_cost: totalCost > 0 ? r2((annual / totalCost) * 100) : 0,
      monthly_average: r2(annual / 12), monthly_calendar: cal, stocks: divStocks },
    diversification: { rating, score, risk_level: risk, position_count: positions.length, sector_count: sectorsList.length, country_count: countriesList.length,
      top_1_name: sorted[0]?.name || '-', top_1_weight: top1, top_3_weight: top3, recommendations: recs, advice },
    estimated_annual_dividends: r2(annual), top_performers: byProfit.slice(0, 3), bottom_performers: [...byProfit].reverse().slice(0, 3),
  };
}

/* ---------------------------------------------------------------- history */

async function baselineTransactions(txs, positions) {
  const booked = new Set(txs.map((t) => t.broker));
  const lots = new Set(txs.filter((t) => t.order_no === `${t.broker}-${t.isin}`).map((t) => t.broker));   // start lots (plugins.js)
  const onlyHoldings = (b) => lots.has(b) || !booked.has(b);      // a broker that tells no purchases
  const own = txs.filter((t) => onlyHoldings(t.broker)); // the same stock bought at another broker says nothing about these shares
  const held = new Set(positions.filter((p) => onlyHoldings(p.broker)).map((p) => p.isin));
  const txIsins = new Set(own.map((t) => t.isin).filter(Boolean));
  const txNames = new Set(own.map((t) => (t.name || '').toUpperCase().trim()).filter(Boolean));
  let base = {};
  try { base = JSON.parse((await getSetting('hist_baseline', '')) || '{}'); } catch { base = {}; }
  const today = new Date().toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
  let changed = false;

  for (const k of Object.keys(base)) {
    if (txIsins.has(k) || (k.includes('_') && !held.has(k)) || [...txNames].some((n) => n.includes(k))) {
      delete base[k];
      changed = true;
    }
  }

  const out = [];
  for (const p of positions) {
    if (!onlyHoldings(p.broker)) continue;
    if (txIsins.has(p.isin)) continue;
    if (p.name && txNames.has(p.name.toUpperCase().trim())) continue;
    const price = Number(p.current_price || p.buy_price) || 0;
    if (!base[p.isin]) { base[p.isin] = { date: today, shares: Number(p.shares), price }; changed = true; }
    const b = base[p.isin];
    out.push({ id: -1, isin: p.isin, type: 'BUY', shares: b.shares, price: b.price, total_amount: b.shares * b.price, date: b.date, name: p.name, broker: p.broker });
  }
  if (changed) await setSetting('hist_baseline', JSON.stringify(base));
  return out;
}

/** Converter (day, price) -> EUR at the rate of that day (the last one before it if the day has none). `from`: no earlier day is asked for. */
async function toEur(currency = 'EUR', view = null, from = '', tally = null) {
  const cur = (currency || 'EUR').trim();
  const [major, divisor] = { GBp: ['GBP', 100], GBX: ['GBP', 100], ILA: ['ILS', 100] }[cur] || [cur.toUpperCase(), 1];
  if (major === 'EUR') return (day, price) => price / divisor;
  const rows = (await Y.history(`EUR${major}=X`, 12, view, tally).catch(() => null))?.rows || [];
  const before = rows[0]?.date <= from ? null : await Y.eurRate(major, view); // for days before the first known rate
  return (day, price) => {
    let lo = 0, hi = rows.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (rows[mid].date <= day) lo = mid + 1; else hi = mid; }
    return (price / divisor) * (lo && rows[lo - 1].rawClose > 0 ? 1 / rows[lo - 1].rawClose : before ?? 1 / rows[0].rawClose);
  };
}

/** Yahoo's daily rows for EU listings sometimes lag a day or more. A missing day would be carried forward from the older
 *  close, so the curve lags the real depot and the live point then jumps by the whole missing move.
 *  Missing recent days are therefore taken from the last 15-minute bar of that day (same source as the intraday view).
 *  They are kept on the device: a day that is over does not change, so once it is there it is not asked for again. */
async function fillRecentCloses(sym, closes, eur, view = null, tally = null) {
  const d = new Date();
  do d.setDate(d.getDate() - 1); while (d.getDay() === 0 || d.getDay() === 6);
  const day = localStamp(d.getTime() / 1000).slice(0, 10), key = `recent:${sym}`;
  if (day in closes) return;
  let stored = await kvGet(key, null);
  if (stored && stored.time <= await Y.splitSeen(sym)) stored = null; // from before a split
  let bars = stored?.bars || {};
  const over = stored && localStamp(stored.time / 1000).slice(0, 10) > day;
  if (!(over && (day in bars || Date.now() - stored.time < 3600e3))) {
    const fetch = async () => {
      const { rows } = await Y.chart(sym, '5d', '15m');
      const found = stored?.time > await Y.splitSeen(sym) ? Object.entries(bars).slice(-10) : []; // this answer may have brought the split
      for (const r of rows) found.push([localStamp(r.t).slice(0, 10), r.rawClose]); // sorted by time: the last bar of a day wins
      bars = Object.fromEntries(found.sort(([a], [b]) => a.localeCompare(b)));
      await kvSet(key, { time: Date.now(), bars });
    };
    if (view) Y.renew(key, view, fetch);
    else await fetch().then(() => { if (tally) tally.got++; }, () => { if (tally) tally.failed++; }); // daily rows only
  }
  for (const [k, px] of Object.entries(bars)) closes[k] ??= eur(k, px);
}

/** Daily closes in EUR and the splits of a Yahoo symbol (the banner of the Sim-Depots). */
export async function symbolCloses(sym) {
  const h = await Y.history(sym);
  const eur = await toEur(h.currency);
  const closes = Object.fromEntries(h.rows.map((r) => [r.date, eur(r.date, r.rawClose)]));
  await fillRecentCloses(sym, closes, eur);
  return { closes, splits: (h.splits || []).map((s) => [s.date, s.ratio]) };
}

/** Hourly prices of the last month in EUR, as [local time, price]. */
export async function symbolBars(sym) {
  const c = await Y.chart(sym, '1mo', '60m');
  const eur = await toEur(c.meta.currency);
  return c.rows.map((r) => { const t = localStamp(r.t); return [t, eur(t.slice(0, 10), r.rawClose)]; });
}

/* The finished course is kept on the device (kv 'course', per broker 'course:<name>'), so that it is there right after a start. A display
 * gets the last known one at once, while a new one is made in the background; everything else (banner) waits for current prices. */
const courses = new Map(); // key -> the newest course; old: it rests on outdated prices
let histCache = {};        // the last course of the whole depot from current prices
const FRESH = 600e3;
const KEEP_DAYS = 100;     // days with holdings and prices, for the intraday view and the banner

export const portfolioHistory = async (broker = null, view = null, fx = null) => (await inCurrency(await course(broker, view), fx, broker)).data;

const BOOKED = ['id', 'isin', 'type', 'shares', 'price', 'total_amount', 'date'];
/** The history with what it was made of: data, days, symbols (see build). */
async function course(broker = null, view = null) {
  let txs = await getTransactions(null, null);
  let positions = await getPositions();
  if (!txs.length) return { data: { points: [] } };
  txs = [...txs, ...(await baselineTransactions(txs, positions))].sort(chronological);
  if (broker !== null) { // filtered only now: the baselines must see every broker
    txs = txs.filter((t) => t.broker === broker);
    positions = positions.filter((p) => p.broker === broker);
    if (!txs.length) return { data: { points: [] } };
  }
  const key = broker === null ? 'course' : `course:${broker}`;
  const today = new Date().toISOString().slice(0, 10);
  const books = JSON.stringify([txs.map((t) => BOOKED.map((k) => t[k])), positions.map((p) => [p.isin, p.shares])]);
  const live = (c) => ({ ...c, txs, data: withLive(c.data, c.tail, positions) });
  if (!courses.has(key)) {
    const stored = await kvGet(key, null);
    if (stored && !courses.has(key)) courses.set(key, stored);
  }
  const known = courses.get(key);
  // other bookings, or one that was dated ahead: the kept course does not have it
  const same = known?.books === books && known.day <= today && !txs.some((t) => dayKey(t.date) > known.day && dayKey(t.date) <= today)
    && !await splitSince(known);
  if (same && !known.old && known.day === today && Math.abs(Date.now() - known.time) < FRESH) {
    if (broker === null) histCache = known;
    return live(known);
  }
  const make = (v) => build({ key, books, today, broker, txs, positions }, v);
  if (!view) return live((await make(null)).entry);
  if (!same) return live((await make(view)).entry);
  Y.renew(key, view, async () => { if ((await make(null)).offline) throw new Error('offline'); });
  return live(carried(known, today));
}

/** The last known course up to today: until new prices are there, each day since then has the last known value. */
function carried(c, today) {
  const points = [...c.data.points], days = { ...c.days };
  let { tail } = c;
  for (let at = Date.parse(c.day) + 864e5; at <= Date.parse(today); at += 864e5) {
    const day = new Date(at), k = day.toISOString().slice(0, 10), last = points.at(-1);
    days[k] = { ...c.days[c.day], cf: 0 };
    if (!last || day.getUTCDay() === 0 || day.getUTCDay() === 6) continue;
    tail = { ...tail, twr: 1 + last.twr / 100, prevValue: last.value, cf: 0 };
    points.push({ ...last, date: k });
  }
  return { ...c, data: { points }, days, tail };
}

/** Adds a purchase to the open lots [[shares, price], …] of its share or takes a sale from the oldest ones. */
function book(lots, t) {
  const sh = Number(t.shares) || 0;
  if (t.type === 'BUY') lots.push([sh, effectivePrice(t)]);
  else if (t.type === 'SELL') {
    let rem = sh;
    while (rem > 1e-9 && lots.length) { const q = Math.min(lots[0][0], rem); lots[0][0] -= q; rem -= q; if (lots[0][0] <= 1e-9) lots.shift(); }
  }
}

/** What a booking puts into the depot, negative for what it takes out. */
const cash = (t) => (Number(t.total_amount) || Number(t.shares) * Number(t.price)) * (t.type === 'BUY' ? 1 : -1);

function byDay(txs) {
  const out = {};
  for (const t of txs) (out[dayKey(t.date)] ??= []).push(t);
  return out;
}

async function realizedByDay(broker, fx = null) {
  const out = {};
  for (const c of (await closedTrades(broker, fx)).closed_trades) if (c.realized_profit != null) out[dayKey(c.sell_date)] = (out[dayKey(c.sell_date)] || 0) + c.realized_profit;
  return out;
}

/** Profit = value - net cash invested; TWR chains daily returns, so deposits do not count. `single`: the course of one broker. */
function performance(points, single) {
  let net = 0, twr = 1, prev = 0, tail = null;
  for (const [i, pt] of points.entries()) {
    net += pt.cf;
    if (i === points.length - 1) tail = { twr, prevValue: prev, cf: pt.cf, net }; // what the live last point is chained onto
    if (prev > 1e-6) twr *= (pt.value - pt.cf) / prev;
    else if (single && pt.cf > 1e-6) twr *= pt.value / pt.cf; // per broker the first day counts too, or euros and percent can disagree
    pt.profit = r2(pt.value - net); pt.twr = round((twr - 1) * 100, 3); pt.net_invested = r2(net);
    prev = pt.value; pt.value = r2(pt.value); delete pt.cf;
  }
  return tail;
}

/** The course in the chosen currency (converted.js): each day's value at the rate of the day, deposits, purchases and sales at the rate
 *  of their booking. The course in euro is what is fetched and kept; `days` keeps its prices in euro. */
export async function inCurrency(made, fx, broker = null) {
  const { points } = made.data;
  if (!fx || !points.length) return made;
  const txBy = byDay(CV.bookings(made.txs.map((t) => comparable(t, made.splits?.[t.isin])), fx)), realizedBy = await realizedByDay(broker, fx);
  const lots = {}, out = [], booked = {};
  let done = 0;
  for (const p of points) { // every day with a booking has a point
    for (const t of txBy[p.date] || []) book((lots[t.isin] ??= []), t);
    done += realizedBy[p.date] || 0;
    const cf = (txBy[p.date] || []).reduce((s, t) => s + cash(t), 0);
    const cost = r2(Object.values(lots).flat().reduce((s, [sh, price]) => s + sh * price, 0));
    const { rate } = p === points.at(-1) ? fx.latest() : fx.on(p.date); // the last one is the value of now
    out.push({ date: p.date, value: p.value * rate, cost, realized: r2(done), cf });
    booked[p.date] = { cost, realized: r2(done), cf };
  }
  performance(out, broker !== null);
  const days = {};
  for (const [k, kept] of Object.entries(made.days || {})) { // a weekend has no point: nothing was booked
    days[k] = { ...kept, ...(booked[k] || { ...(booked[points.findLast((p) => p.date <= k)?.date] || { cost: 0, realized: 0 }), cf: 0 }) };
  }
  return { ...made, data: { points: out }, days };
}

/** Whether a split has changed daily prices since this course was begun. */
const splitSince = async (c) => (c.began ?? c.time) <= await Y.splitSeen();

const building = new Map(); // two that wait for current prices share one course
function build(from, view) {
  const id = `${from.key} ${from.today} ${from.books}`;
  if (view) return compute(from, view);
  if (!building.has(id)) building.set(id, compute(from, null).finally(() => building.delete(id)));
  return building.get(id);
}

/** { entry, offline }: a new course, kept for the next start unless no request was answered (then the last one stays). */
async function compute({ key, books, today, broker, txs, positions }, view) {
  const own = view && Y.newView(), tally = { got: 0, failed: 0 }, began = Date.now();
  const byIsin = Object.fromEntries(positions.map((p) => [p.isin, p]));
  const start = dayKey(txs[0].date), recently = new Date(Date.now() - 8 * 864e5).toISOString().slice(0, 10);
  const bookings = {};
  for (const t of txs) (bookings[t.isin] ??= []).push(t);
  const closes = {};
  const symbols = {}, splits = {};
  /** Sold more than a week ago: prices up to the sale are enough, and those do not change any more. */
  const longSold = (isin, h) => {
    const last = dayKey(bookings[isin].at(-1).date);
    if (byIsin[isin] || last >= recently || !(h.rows.at(-1)?.date >= last)) return false;
    let shares = 0;
    for (const t of bookings[isin].map((x) => comparable(x, h.splits))) shares = Math.max(0, shares + (t.type === 'BUY' ? t.shares : t.type === 'SELL' ? -t.shares : 0));
    return shares <= 1e-9;
  };
  const load = async (isin) => {
    try {
      const sym = await positionSymbol(byIsin[isin] || { isin, symbol: '' }, own);
      symbols[isin] = sym;
      const kept = byIsin[isin] ? null : await kvGet(`hist:${sym}`);
      let h = kept?.stale ? null : kept?.data;
      const sold = !!h && longSold(isin, h);
      if (!sold) h = await Y.history(sym, 12, own, tally);
      splits[isin] = h.splits;
      const eur = await toEur(h.currency, own, start, tally);
      closes[isin] = Object.fromEntries(h.rows.filter((r) => r.date >= start).map((r) => [r.date, eur(r.date, r.rawClose)]));
      if (!sold && !longSold(isin, h)) await fillRecentCloses(sym, closes[isin], eur, own, tally);
    } catch { closes[isin] ??= {}; }
  };
  // what is held is on the screen: it comes first
  await Promise.all(Object.keys(bookings).filter((i) => byIsin[i]).map(load));
  await Promise.all(Object.keys(bookings).filter((i) => !byIsin[i]).map(load));
  txs = txs.map((t) => comparable(t, splits[t.isin]));
  const txPrice = {};
  for (const t of txs) (txPrice[t.isin] ??= {})[dayKey(t.date)] = effectivePrice(t);
  const realizedBy = await realizedByDay(broker), txBy = byDay(txs);

  const lots = {}, last = {};
  let realizedCum = 0;
  const points = [];
  const days = {}; // date -> holdings + cash flow, for the intraday view
  const end = new Date(today + 'T00:00:00Z'), kept = new Date(end - KEEP_DAYS * 864e5);
  for (let day = parseDate(txs[0].date); day <= end; day = new Date(day.getTime() + 864e5)) {
    const k = day.toISOString().slice(0, 10);
    for (const t of txBy[k] || []) {
      book((lots[t.isin] ??= []), t);
    }
    realizedCum += realizedBy[k] || 0;
    const cf = (txBy[k] || []).reduce((s, t) => s + cash(t), 0);
    let value = 0, cost = 0;
    for (const [isin, L] of Object.entries(lots)) {
      const sh = L.reduce((s, l) => s + l[0], 0);
      if (sh <= 1e-9) continue;
      const px = closes[isin]?.[k] ?? txPrice[isin]?.[k] ?? last[isin] ?? L[0][1];
      last[isin] = px;
      value += sh * px;
      cost += L.reduce((s, l) => s + l[0] * l[1], 0);
    }
    if (day >= kept) {
      const holdings = Object.fromEntries(Object.entries(lots).map(([i, L]) => [i, L.reduce((s, l) => s + l[0], 0)]).filter(([, sh]) => sh > 1e-9));
      days[k] = { holdings, prices: Object.fromEntries(Object.keys(holdings).map((i) => [i, last[i]])), cf, cost: r2(cost), realized: r2(realizedCum) };
    }
    const wd = day.getUTCDay();
    if ((wd >= 1 && wd <= 5) || txBy[k]) points.push({ date: k, value, cost: r2(cost), realized: r2(realizedCum), cf });
  }
  const tail = performance(points, broker !== null);
  const data = { points };
  const since = new Date(kept - 7 * 864e5).toISOString().slice(0, 10);
  const closeDays = Object.fromEntries(Object.entries(closes).map(([i, c]) => [i, Object.keys(c).filter((d) => d >= since)]));
  // a stock Yahoo never knew says nothing about the network
  const offline = !tally.got && (tally.failed > 0 || Object.values(closes).every((c) => !Object.keys(c).length));
  const entry = { key, books, day: today, began, time: Date.now(), old: offline || !!own?.old, data, days, symbols, splits, tail, closeDays };
  if (own) { view.old ||= own.old; view.refreshing ||= own.refreshing; }
  // the banner reads this too, so never what rests on old values
  if (broker === null && !own?.old) histCache = entry;
  // a slower one for bookings that have changed meanwhile must not replace the newer one
  if (!(offline && courses.get(key)?.books === books) && !(courses.get(key)?.time > began && courses.get(key).time <= entry.time)) {
    courses.set(key, entry);
    await kvSet(key, entry).catch(() => {}); // only for the next start
  }
  return { entry, offline };
}

/** The same course once per broker, each from its own first booking on. */
export async function brokerHistories(view = null, fx = null) {
  const rows = [...(await getTransactions(null, null)), ...(await getPositions())];
  const names = [...new Set(rows.map((r) => r.broker).filter(Boolean))].sort();
  const found = [];
  for (const broker of names) found.push({ broker, points: (await portfolioHistory(broker, view, fx)).points }); // in turn: they share the price requests
  return { brokers: found.filter((b) => b.points.length) };
}

/** Does the next portfolioHistory() answer from what is there, without fetching? */
export const courseFresh = () => !!histCache.time && !histCache.old && histCache.day === new Date().toISOString().slice(0, 10) && Math.abs(Date.now() - histCache.time) < FRESH;

/** Share of the depot's value on `day` (cached history) that rests on a close of the week up to then. */
export function pricedShare(day) {
  const held = histCache.days?.[day];
  if (!held) return 0;
  const week = Array.from({ length: 7 }, (_, n) => new Date(Date.parse(day) - n * 864e5).toISOString().slice(0, 10));
  let total = 0, priced = 0;
  for (const [i, sh] of Object.entries(held.holdings)) {
    const v = sh * (held.prices[i] || 0);
    total += v;
    if (week.some((d) => histCache.closeDays[i]?.includes(d))) priced += v;
  }
  return total ? priced / total : 1; // nothing held: nothing to be missing
}

/** Last point = live depot value. Runs on every call (new object, so React re-renders), the cached history follows the quotes. */
function withLive(data, tail, positions) {
  const { points } = data;
  if (!points.length || !tail || !positions.length) return data;
  const live = positions.reduce((s, p) => s + p.shares * (p.current_price || p.buy_price), 0);
  const twr = tail.twr * (tail.prevValue > 1e-6 ? (live - tail.cf) / tail.prevValue : 1);
  points[points.length - 1] = { ...points[points.length - 1], value: r2(live), profit: r2(live - tail.net), twr: round((twr - 1) * 100, 3) };
  return { points: [...points] };
}

/* ---------------------------------------------------------------- intraday depot history (port of history.get_portfolio_intraday) */

const INTRADAY = { '1D': ['1d', '5m', 6], '1W': ['5d', '15m', 10], '1M': ['1mo', '60m', 35] }; // Yahoo's range and interval, calendar days it can cover
const localStamp = (sec) => { const d = new Date(sec * 1000); return new Date(d.getTime() - d.getTimezoneOffset() * 60e3).toISOString().slice(0, 16); };

const sameSplits = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || []);

/** { bars: { isin: [[local time, price in EUR]] }, stored }: kept on the device like the course, a display gets the last known ones at
 *  once. `newer` makes the course the new ones belong to, if the one at hand is outdated. */
async function intradayBars(rng, isins, { symbols = {}, splits }, view, newer) {
  const [range, interval] = INTRADAY[rng], key = `bars:${rng}`;
  const stored = view && await kvGet(key, null), age = stored ? Date.now() - stored.time : Infinity;
  const fetch = async () => {
    const known = (await newer?.())?.splits || splits;
    const found = {};
    let failed = 0;
    await Promise.all(isins.map(async (i) => {
      if (!symbols[i]) { found[i] = []; return; }
      try {
        const c = await Y.chart(symbols[i], range, interval);
        const eur = await toEur(c.meta.currency, null, c.rows.length ? localStamp(c.rows[0].t).slice(0, 10) : '');
        found[i] = c.rows.map((r) => { const t = localStamp(r.t); return [t, eur(t.slice(0, 10), r.rawClose)]; });
      } catch { failed++; }
    }));
    if (failed && failed === isins.filter((i) => symbols[i]).length) throw new Error('offline');
    // one without an answer keeps the bars of the last day; older ones would hide its newer daily close
    const kept = (i) => { const b = stored?.bars?.[i]; return b?.at(-1)?.[0] >= localStamp(Date.now() / 1000 - 86400) && sameSplits(stored.splits?.[i], known?.[i]) ? b : []; };
    await kvSet(key, { time: Date.now(), splits: known, bars: Object.fromEntries(isins.map((i) => [i, found[i] || kept(i)])) }).catch(() => {});
    return found;
  };
  // prices from before a split do not go with the shares after it
  if (stored?.bars && age < 45 * 864e5 && isins.every((i) => i in stored.bars && sameSplits(stored.splits?.[i], splits?.[i]))) {
    if (!(age >= 0 && age < 120e3)) Y.renew(key, view, fetch);
    return { bars: stored.bars, stored: true };
  }
  return { bars: await fetch().catch(() => ({})) }; // fall back to daily closes
}

export async function portfolioIntraday(rng, view = null, fx = null) {
  let made = await course(null, view);
  if (!made.data.points.length || !INTRADAY[rng]) return { points: [] };
  const [, interval, span] = INTRADAY[rng], from = new Date(Date.now() - span * 864e5).toISOString().slice(0, 10);
  const isins = [...new Set(Object.entries(made.days).filter(([d]) => d >= from).flatMap(([, d]) => Object.keys(d.holdings)))]; // sold before: not in this view
  // today's bars on closes of an earlier day would be off by a split or by what came after the last visit: the course is renewed first
  const behind = view && (made.old || made.day !== new Date().toISOString().slice(0, 10));
  const { bars: found, stored } = await intradayBars(rng, isins, made, view, behind ? () => course().catch(() => null) : null);
  // new bars may have shown a split: the holdings and closes have to be in the same shares
  if (!stored && (behind || await splitSince(made))) made = await course(null, view);
  const { data: { points: pts }, days } = await inCurrency(made, fx);
  const bars = Object.fromEntries(isins.map((i) => [i, found[i] || []]));
  let stamps = [...new Set(Object.values(bars).flatMap((b) => b.map(([t]) => t)))].sort();
  if (!stamps.length) return { points: [] };
  if (rng === '1D') { const lastDay = stamps[stamps.length - 1].slice(0, 10); stamps = stamps.filter((t) => t.startsWith(lastDay)); }
  const byDay = Object.fromEntries(pts.map((p) => [p.date, p]));
  const dayKeys = Object.keys(days).sort();
  const firstDay = stamps[0].slice(0, 10);
  const prev = pts.filter((p) => p.date < firstDay);
  let twr = 1 + (prev.length ? prev[prev.length - 1].twr / 100 : 0);
  let prevValue = prev.length ? prev[prev.length - 1].value : 0;
  const idx = Object.fromEntries(isins.map((i) => [i, 0]));
  const lastPx = {};
  const out = [];
  let curDay = null;
  for (const ts of stamps) {
    const key = ts.slice(0, 10);
    const dk = days[key] ? key : dayKeys.filter((d) => d <= key).pop();
    if (!dk) continue;
    const d = days[dk];
    for (const i of isins) {
      const b = bars[i];
      while (idx[i] < b.length && b[idx[i]][0] <= ts) { lastPx[i] = b[idx[i]][1]; idx[i]++; }
    }
    let value = Object.entries(d.holdings).reduce((s, [i, sh]) => s + sh * (lastPx[i] || d.prices[i] || 0), 0);
    if (fx) value = fx.convert(value, key);
    const cf = key !== curDay && days[key] ? d.cf : 0;
    curDay = key;
    if (prevValue > 1e-6) twr *= (value - cf) / prevValue;
    prevValue = value;
    const net = (byDay[key] || byDay[dk] || {}).net_invested || 0;
    out.push({ date: ts, value: r2(value), cost: d.cost, realized: d.realized, net_invested: net, profit: r2(value - net), twr: round((twr - 1) * 100, 3) });
  }
  const positions = await getPositions();
  if (out.length && positions.length) {
    let live = positions.reduce((s, p) => s + p.shares * (p.current_price || p.buy_price), 0);
    if (fx) live = fx.now(live);
    const nowS = localStamp(Date.now() / 1000);
    const lastPt = out[out.length - 1];
    if (nowS > lastPt.date && nowS.slice(0, 10) === lastPt.date.slice(0, 10)) {
      if (prevValue > 1e-6) twr *= live / prevValue;
      out.push({ ...lastPt, date: nowS, value: r2(live), profit: r2(live - lastPt.net_invested), twr: round((twr - 1) * 100, 3) });
    }
  }
  if (rng === '1D' && prev.length && out.length) out.unshift({ ...prev[prev.length - 1], date: `${prev[prev.length - 1].date}T22:00` }); // start at yesterday's close
  return { points: out, interval };
}

export async function portfolioStats(view = null, fx = null) {
  const txs = CV.bookings(await getTransactions(null, null), fx);
  const closed = (await closedTrades(null, fx)).closed_trades.filter((c) => c.realized_profit != null);
  const fees = r2(txs.reduce((s, t) => s + (Number(t.fees) || 0), 0)), taxes = r2(txs.reduce((s, t) => s + (Number(t.taxes) || 0), 0));
  const monthly = {};
  const M = (m) => (monthly[m] ??= { realized: 0, bought: 0, sold: 0, fees: 0, taxes: 0 });
  for (const c of closed) M(dayKey(c.sell_date).slice(0, 7)).realized += c.realized_profit;
  for (const t of txs) {
    const m = M(dayKey(t.date).slice(0, 7));
    m[t.type === 'BUY' ? 'bought' : 'sold'] += Number(t.total_amount) || 0;
    m.fees += Number(t.fees) || 0; m.taxes += Number(t.taxes) || 0;
  }
  const months = Object.keys(monthly).sort().map((k) => ({ month: k, ...Object.fromEntries(Object.entries(monthly[k]).map(([a, b]) => [a, r2(b)])) }));
  try {
    const hist = await portfolioHistory(null, view, fx);
    const pts = hist?.points || [];
    const byM = {};
    for (const p of pts) {
      const mk = (p.date || '').slice(0, 7);
      if (mk.length === 7) (byM[mk] ??= []).push(p);
    }
    let prev = null;
    const mData = {};
    for (const mk of Object.keys(byM).sort()) {
      const mPts = byM[mk];
      const last = mPts[mPts.length - 1];
      const bTwr = prev ? prev.twr : 0;
      const bProfit = prev ? prev.profit : 0;
      const bVal = prev ? prev.value : mPts[0].value;
      const mTwr = ((1 + (last.twr || 0) / 100) / (1 + bTwr / 100) - 1) * 100;
      const mGain = (last.profit || 0) - bProfit;
      mData[mk] = {
        twr: r2(mTwr),
        gain: r2(mGain),
        start_value: r2(bVal),
        end_value: r2(last.value || 0),
        days: mPts.length,
      };
      prev = last;
    }
    for (const item of months) {
      if (mData[item.month]) Object.assign(item, mData[item.month]);
    }
    const existM = new Set(months.map((x) => x.month));
    for (const [mk, d] of Object.entries(mData)) {
      if (!existM.has(mk)) {
        months.push({ month: mk, realized: 0, bought: 0, sold: 0, fees: 0, taxes: 0, ...d });
      }
    }
    months.sort((a, b) => a.month.localeCompare(b.month));
  } catch { /* offline */ }
  const by = {};
  for (const c of closed) { const e = (by[c.name] ??= { profit: 0, trades: 0, cost: 0 }); e.profit += c.realized_profit; e.trades++; e.cost += c.cost_basis || 0; }
  const stocks = Object.entries(by).map(([name, v]) => ({ name, profit: r2(v.profit), trades: v.trades, return_percent: v.cost > 0 ? r2((v.profit / v.cost) * 100) : 0 })).sort((a, b) => b.profit - a.profit);
  const wins = closed.filter((c) => c.realized_profit > 0).map((c) => c.realized_profit), losses = closed.filter((c) => c.realized_profit < 0).map((c) => c.realized_profit);
  const hold = closed.filter((c) => c.holding_days != null).map((c) => c.holding_days);
  const sum = (a) => a.reduce((s, x) => s + x, 0);
  const best = closed.reduce((b, c) => (!b || c.realized_profit > b.realized_profit ? c : b), null);
  const worst = closed.reduce((b, c) => (!b || c.realized_profit < b.realized_profit ? c : b), null);
  return {
    fees_total: fees, taxes_total: taxes, costs_total: r2(fees + taxes),
    buy_count: txs.filter((t) => t.type === 'BUY').length, sell_count: txs.filter((t) => t.type === 'SELL').length,
    turnover: r2(sum(txs.map((t) => Number(t.total_amount) || 0))), avg_holding_days: hold.length ? round(sum(hold) / hold.length, 1) : null,
    avg_win: wins.length ? r2(sum(wins) / wins.length) : 0, avg_loss: losses.length ? r2(sum(losses) / losses.length) : 0,
    profit_factor: losses.length ? r2(sum(wins) / Math.abs(sum(losses))) : null,
    best_trade: best && { name: best.name, profit: best.realized_profit, date: best.sell_date },
    worst_trade: worst && { name: worst.name, profit: worst.realized_profit, date: worst.sell_date }, months, stocks,
  };
}
