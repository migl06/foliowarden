// Quotes, symbol resolution, stock analysis, swing setup and radars (port of backend/market_data.py).
import * as Y from './yahoo';
import { raw } from './yahoo';
import { features, barrierModel, touchProbability, SWING_HORIZON_DAYS, round } from './quant';
import { getStats } from './stats';
import { getPositions, getTransactions, updatePositionPrices, kvGet, kvUpdate } from './db';
import { httpGet } from './net';
import { positionMarketClosed, tradegateUsable } from './tradingCalendar.js';
import S from './staticData.json' with { type: 'json' };

const r2 = (v) => round(v, 2);
const isIsin = (q) => /^[A-Z]{2}[A-Z0-9]{9}\d$/.test((q || '').toUpperCase());
// a previous close that is off by more than a factor of 2 is bad data (stale or from another listing), not a real day move
const plausiblePrev = (price, prev) => prev > 0 && price / prev > 0.5 && price / prev < 2;

/* ---------------------------------------------------------------- symbols & quotes */

export async function resolveSymbol(query, view = null) {
  const q = String(query || '').trim();
  if (!q) return '';
  const map = await kvGet('symmap', {});
  const cached = map[q.toUpperCase()];
  // Stuttgart listings stored for an ISIN by earlier versions often have no price history: look those up again
  if (cached && !cached.startsWith('^') && !(isIsin(q) && (cached.endsWith('.SG') || cached === q.toUpperCase()))) return cached;
  const known = `symbol:${q.toUpperCase()}`;
  if (view && await Y.missed(known)) {
    Y.renew(known, view, async () => {
      await resolveSymbol(q);
      if (!(await kvGet('symmap', {}))[q.toUpperCase()]) throw new Error(q);
    });
    return q;
  }
  let sym = null;
  try {
    if (isIsin(q)) {
      const quotes = await Y.search(q, 6);
      // German listings first, but only one with a price history (Stuttgart often has a single quote)
      for (const x of [...quotes].sort((a, b) => /\.(DE|F|SG)$/.test(b.symbol) - /\.(DE|F|SG)$/.test(a.symbol))) {
        const c = await Y.chart(x.symbol, '1mo', '1d').catch(() => null);
        if (c?.rows?.length >= 5) { sym = x.symbol; break; }
      }
    }
    // Yahoo's search does not know every ISIN (some share classes); the app's own table lists the German symbol last
    if (!sym) sym = S.KNOWN_STOCK_DATA[q.toUpperCase()]?.symbols?.at(-1) || null;
    if (!sym && /^[A-Z0-9.\-=^]+$/i.test(q) && !q.includes(' ') && (q.includes('.') || q.includes('-') || q === q.toUpperCase())) {
      const qt = await Y.quote(q).catch(() => null);
      if (qt?.price != null) sym = q;
    }
    if (!sym) {
      const quotes = await Y.search(q, 6);
      sym = (quotes.find((x) => ['EQUITY', 'ETF'].includes(x.quoteType) && /\.(DE|F)$/.test(x.symbol))
        || quotes.find((x) => ['EQUITY', 'ETF', 'MUTUALFUND'].includes(x.quoteType)) || quotes.find((x) => x.quoteType === 'INDEX' && q.startsWith('^')) || quotes.find((x) => !x.symbol.startsWith('^')))?.symbol || null;
    }
  } catch { /* offline */ }
  if (sym) await kvUpdate('symmap', {}, (m) => ({ ...m, [q.toUpperCase()]: sym }));
  else if (view) await Y.miss(known);
  return sym || q;
}

/** Symbol to use for a depot position (ETFs are stored with their ISIN). */
export async function positionSymbol(p, view = null) {
  const s = (p.symbol || '').trim();
  if (s && !isIsin(s) && !s.startsWith('^')) return s;
  // placeholder ISINs ("…_NAME", plugins.js) from the broker portal cannot be searched, so resolve by name instead
  return resolveSymbol(p.isin && !p.isin.includes('_') ? p.isin : p.name || s, view);
}

export async function liveQuote(symbolOrIsin) {
  const symbol = isIsin(symbolOrIsin) ? await resolveSymbol(symbolOrIsin) : symbolOrIsin;
  const q = await Y.quote(symbol);
  if (q.price == null) return null;
  const rate = await Y.eurRate(q.currency);
  const prev = plausiblePrev(q.price, q.previousClose) ? q.previousClose : 0;
  return {
    symbol: q.symbol, price: r2(q.price * rate), currency: 'EUR',
    day_change_percent: prev ? r2(((q.price - prev) / prev) * 100) : 0,
    day_change_amount: prev ? r2((q.price - prev) * rate) : 0,
    raw_price: r2(q.price), raw_currency: q.currency, name: q.name, time: Date.now(),
  };
}

// Tradegate mixes floats and German number strings ("1.234,50")
const tgNum = (v) => {
  if (v == null || v === '') return null;
  const str = String(v);
  const n = typeof v === 'number' ? v : Number(str.includes(',') ? str.replace(/\./g, '').replace(',', '.') : str);
  return Number.isFinite(n) ? n : null;
};

/** Real-time EUR quote from Tradegate (8-22 h, also during US hours); Yahoo's German quotes are 15 min delayed. */
export async function tradegateQuote(isin) {
  if (!isIsin(isin)) return null;
  try {
    const r = await httpGet(`https://www.tradegatebsx.com/refresh.php?isin=${isin}`, { timeoutMs: 8000 });
    if (r.status !== 200 || !r.body?.trim()) return null;
    const j = JSON.parse(r.body);
    const bid = tgNum(j.bid), ask = tgNum(j.ask);
    const last = tgNum(j.last) || (bid && ask ? round((bid + ask) / 2, 4) : null);
    if (!last) return null;
    const prev = plausiblePrev(last, tgNum(j.close)) ? tgNum(j.close) : 0;
    return { symbol: isin, price: r2(last), currency: 'EUR',
      day_change_percent: prev ? r2(((last - prev) / prev) * 100) : 0, day_change_amount: prev ? r2(last - prev) : 0,
      raw_price: r2(last), raw_currency: 'EUR', time: Date.now(), source: 'tradegate' };
  } catch { return null; }
}

// The broker portal sometimes lists a position without ISIN ("…_NAME"); the booked transactions carry the real one.
const normName = (n) => (n || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
function isinFromTransactions(p, txs) {
  if (!p.isin?.includes('_')) return p.isin;
  const n = normName(p.name);
  const t = n && txs.find((x) => isIsin(x.isin) && (normName(x.name).includes(n) || n.includes(normName(x.name))));
  return t ? t.isin : p.isin;
}

export async function updateAllQuotes() {
  const positions = await getPositions();
  const txs = await getTransactions(null, null);
  const out = [];
  await Promise.all(positions.map(async (p) => {
    try {
      const isin = isinFromTransactions(p, txs);
      let q = (tradegateUsable(isin) && (await tradegateQuote(isin))) || (await liveQuote(await positionSymbol(p)));
      if (!q) return;
      if (positionMarketClosed(isin)) q = { ...q, day_change_percent: 0, day_change_amount: 0 }; // nothing trades today: no day change
      await updatePositionPrices(p.isin, q.price, q.day_change_percent, q.day_change_amount);
      out.push({ isin: p.isin, symbol: q.symbol, price: q.price, change: q.day_change_percent });
    } catch { /* keep last price */ }
  }));
  return out;
}

export async function searchStocks(query, limit = 10) {
  const q = (query || '').trim();
  if (!q) return [];
  const results = [];
  const seen = new Set();
  for (const p of await getPositions()) {
    if (`${p.name} ${p.symbol} ${p.isin}`.toLowerCase().includes(q.toLowerCase())) {
      const sym = p.symbol || p.isin;
      if (seen.has(sym)) continue;
      seen.add(sym);
      results.push({ symbol: sym, name: p.name, exchange: 'Im Depot', type: 'Im Depot', isin: p.isin, price: p.current_price, day_change_percent: p.day_change_percent, currency: 'EUR' });
    }
  }
  try {
    for (const x of await Y.search(q, 15)) {
      if (!x.symbol || seen.has(x.symbol) || x.quoteType === 'FUTURE') continue;
      seen.add(x.symbol);
      results.push({
        symbol: x.symbol, name: (x.shortname || x.longname || x.symbol).replace(/\s+/g, ' ').trim(),
        exchange: S.EXCHANGE_MAP[x.exchange] || x.exchange || '',
        type: S.TYPE_MAP[x.quoteType || 'EQUITY'] || x.quoteType[0] + x.quoteType.slice(1).toLowerCase(),
        isin: '', price: null, day_change_percent: null, currency: 'EUR',
      });
      if (results.length >= limit) break;
    }
  } catch { /* offline: local results only */ }
  return results;
}

/* ---------------------------------------------------------------- analysts */

function analystIntel(sm, pxEur, rate) {
  const out = { has_analysts: false, consensus: null, ratings_summary: null, top_analysts: [] };
  const fd = sm?.financialData || {};
  const mean = raw(fd.targetMeanPrice);
  if (mean > 0 && rate) {
    const meanE = r2(mean * rate), highE = r2((raw(fd.targetHighPrice) || mean) * rate), lowE = r2((raw(fd.targetLowPrice) || mean) * rate);
    out.has_analysts = true;
    out.consensus = {
      mean_target: meanE, high_target: highE, low_target: lowE,
      upside_percent: pxEur > 0 ? round(((meanE - pxEur) / pxEur) * 100, 1) : 0,
      high_upside_percent: pxEur > 0 ? round(((highE - pxEur) / pxEur) * 100, 1) : 0, current_price: pxEur,
    };
  }
  const t = sm?.recommendationTrend?.trend?.[0];
  if (t) {
    const [sb, b, h, s, ss] = [t.strongBuy, t.buy, t.hold, t.sell, t.strongSell].map((x) => Number(x) || 0);
    const tot = sb + b + h + s + ss;
    if (tot > 0) {
      const score = round((sb * 5 + b * 4 + h * 3 + s * 2 + ss) / tot, 2);
      out.has_analysts = true;
      out.ratings_summary = { strong_buy: sb, buy: b, hold: h, sell: s, strong_sell: ss, total: tot, score,
        label: score >= 4.3 ? 'Starker Kauf' : score >= 3.6 ? 'Kauf' : score >= 2.5 ? 'Halten' : 'Verkauf' };
    }
  }
  const seen = new Set();
  for (const r of (sm?.upgradeDowngradeHistory?.history || []).slice(0, 40)) {
    const firm = (r.firm || '').trim();
    if (!firm || seen.has(firm)) continue;
    seen.add(firm);
    const g = String(r.toGrade || '').toLowerCase();
    const [grade, grade_type] = /strong buy|buy|outperform|overweight|positive|kauf/.test(g) && !/underperform|underweight/.test(g) ? ['Kauf', 'BUY']
      : /underperform|underweight|sell|reduce|negative|verkauf/.test(g) ? ['Verkauf', 'SELL'] : ['Halten', 'HOLD'];
    const a = String(r.priceTargetAction || r.action || '').toLowerCase();
    const action = { raises: 'Kursziel erhöht', up: 'Kursziel erhöht', lowers: 'Kursziel gesenkt', down: 'Kursziel gesenkt', maintains: 'Bestätigt', reit: 'Bestätigt', main: 'Bestätigt', announces: 'Neu aufgenommen', init: 'Neu aufgenommen' }[a] || r.action || 'Aktualisiert';
    const target = Number(r.currentPriceTarget) > 0 ? r2(r.currentPriceTarget * rate) : null;
    const prior = Number(r.priorPriceTarget) > 0 ? r2(r.priorPriceTarget * rate) : null;
    out.top_analysts.push({
      firm, date: new Date(r.epochGradeDate * 1000).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }),
      grade, grade_type, grade_raw: r.toGrade || '', action, target_price: target, prior_target_price: prior,
      upside_percent: target && pxEur > 0 ? round(((target - pxEur) / pxEur) * 100, 1) : null,
    });
  }
  if (out.top_analysts.length) out.has_analysts = true;
  return out;
}

/* ---------------------------------------------------------------- swing setup */

/** Synchronous so the backtest can call it in a loop; `stats` = backtest stats object (may be null). */
export function swingSetup(rows, px, eurRate, { marketCapEur = null, pe = null, consensusUpside = null } = {}, stats = null, mcPaths) {
  if (!rows || rows.length < 60 || !(px > 0)) return null;
  const f = features(rows);
  const closes = rows.map((r) => r.close), lows = rows.map((r) => r.low), highs = rows.map((r) => r.high);
  const atr = r2(Math.max(f.atr * eurRate, px * 0.005));
  const last20 = closes.slice(-20);
  const sma20raw = last20.reduce((s, x) => s + x, 0) / 20;
  const std20 = Math.sqrt(last20.reduce((s, x) => s + (x - sma20raw) ** 2, 0) / 19);
  const sma20 = r2(sma20raw * eurRate), sma50 = r2(f.sma50 * eurRate), sma200 = f.sma200 ? r2(f.sma200 * eurRate) : null;
  const bbU = r2((sma20raw + 2 * std20) * eurRate), bbL = r2((sma20raw - 2 * std20) * eurRate);
  const rsi = round(f.rsi, 1);
  const low20 = r2(Math.min(...lows.slice(-20)) * eurRate), high20 = r2(Math.max(...highs.slice(-20)) * eurRate);
  const low60 = r2(Math.min(...lows.slice(-60)) * eurRate), high60 = r2(Math.max(...highs.slice(-60)) * eurRate);

  const sups = [bbL, sma50, low20, sma200].filter((s) => s && s < px * 0.995);
  const support = sups.length ? Math.max(...sups) : r2(px - 2 * atr);
  const majorSupport = Math.min(low20, low60, support);
  const ress = [bbU, high20, high60].filter((r) => r && r > px * 1.005);
  const resistance = ress.length ? Math.min(...ress) : r2(px + 2 * atr);
  const majorResistance = Math.max(high20, high60, resistance);

  const buyMin = r2(support * 0.995), buyMax = r2(Math.min(support + 0.5 * atr, support * 1.03));
  const stop = r2(Math.max(Math.min(support - atr, px - 1.5 * atr), px * 0.85));
  const stopPct = round(((px - stop) / px) * 100, 1);
  const t1 = r2(Math.max(resistance, px + atr)), t1Pct = round(((t1 - px) / px) * 100, 1);
  const t2 = r2(Math.max(majorResistance, t1 + atr)), t2Pct = round(((t2 - px) / px) * 100, 1);
  const crv = r2((t1 - px) / Math.max(px - stop, 0.01));
  const span = Math.max(resistance - support, 0.01);
  const channelPos = round(Math.max(0, Math.min(100, ((px - support) / span) * 100)), 1);

  const setupType = rsi < 30 ? 'Überverkauft (RSI < 30)' : f.uptrend ? 'Aufwärtstrend-Rücksetzer'
    : sma200 && px < sma200 ? 'Unter 200-Tage-Linie (Abwärtstrend)' : 'Seitwärts / ohne klaren Trend';
  let status, statusLabel, statusColor;
  if (buyMin <= px && px <= buyMax) [status, statusLabel, statusColor] = ['IN_BUY_ZONE', 'An der Unterstützung', 'emerald'];
  else if (px > buyMax && (px - buyMax) / px <= 0.035) [status, statusLabel, statusColor] = ['NEAR_BUY_ZONE', 'Knapp über Unterstützung', 'sky'];
  else if (px >= resistance * 0.98) [status, statusLabel, statusColor] = ['RESISTANCE_ZONE', 'Am Widerstand', 'purple'];
  else [status, statusLabel, statusColor] = ['WAIT_FOR_DIP', 'Kanalmitte', 'amber'];

  const model = barrierModel(t1Pct, stopPct, f.vol_daily, mcPaths ? { paths: mcPaths } : undefined);
  const modelT2 = mcPaths ? null : barrierModel(t2Pct, stopPct, f.vol_daily);
  const bt = stats?.swing_status?.[status] || null;
  const hasEdge = model.edge_vs_hold_pct > 0 && (!bt || bt.edge_vs_hold_pct > 0);
  const n2 = (v) => (v >= 0 ? '+' : '') + v.toFixed(2).replace('.', ',');
  let edgeTxt = `Im Schnitt bringt ein 4-Wochen-Trade hier voraussichtlich ${n2(model.expected_return_pct)} % (nach Kosten), einfaches Halten ${n2(model.hold_return_pct)} %.`;
  if (bt) edgeTxt += ` Früher brachten solche Trades im Schnitt ${n2(bt.avg_return_pct)} %, Halten ${n2(bt.hold_return_pct)} %.`;
  const actionHint = hasEdge
    ? `Kaufsignal: Ein kurzfristiger Trade schneidet hier besser ab als Halten. Stop ${stop} € (-${stopPct} %), Ziel ${t1} € (+${t1Pct} %). ${edgeTxt}`
    : `Kein Kaufsignal: Ein kurzfristiger Trade lohnt sich hier nicht mehr als einfach zu halten. Die Kursmarken taugen nur als Orientierung für Limit- und Stop-Orders. ${edgeTxt}`;

  const profitable = pe && pe > 0 && pe < 95;
  const quality = (marketCapEur || 0) > 80e9 && profitable ? 'Mega-Cap, profitabel' : (marketCapEur || 0) > 15e9 && profitable ? 'Large-Cap, profitabel'
    : profitable ? 'Profitabel' : 'Ohne stabile Gewinne / unbekannt';
  const lt3 = consensusUpside ? r2(px * (1 + consensusUpside / 100)) : null;
  const targets = [
    { key: 't1', label: '1. Kursziel', source: 'Widerstand', price: t1, percent: t1Pct, horizon: `bis ${SWING_HORIZON_DAYS} Handelstage`, probability: model.p_target, p_stop: model.p_stop, p_neither: model.p_timeout, probability_note: 'erreicht, bevor der Stop greift' },
    { key: 't2', label: '2. Kursziel', source: 'Ausbruch / nächster Widerstand', price: t2, percent: t2Pct, horizon: `bis ${SWING_HORIZON_DAYS} Handelstage`, probability: modelT2?.p_target ?? null, p_stop: modelT2?.p_stop ?? null, p_neither: modelT2?.p_timeout ?? null, probability_note: 'erreicht, bevor der Stop greift' },
  ];
  if (lt3 && consensusUpside > 0) {
    targets.push({ key: 't3', label: 'Analysten-Kursziel', source: 'Ø Analysten-Konsens', price: lt3, percent: round(consensusUpside, 1), horizon: '12 Monate',
      probability: touchProbability(consensusUpside, f.vol_daily, 252), probability_note: 'mindestens einmal erreicht (ohne Stop)' });
  }
  const stopInfo = { price: stop, percent: stopPct, probability: model.p_stop, probability_note: 'Stop greift vor dem 1. Kursziel' };

  const shortStop = r2(Math.max(majorResistance, resistance + atr, px + 1.5 * atr));
  const shortStopPct = round(((shortStop - px) / px) * 100, 1);
  const st1 = r2(Math.min((resistance + support) / 2, px - atr)), st1Pct = round(((px - st1) / px) * 100, 1);
  const st2 = r2(Math.min(support, st1 - atr)), st2Pct = round(((px - st2) / px) * 100, 1);
  const shortModel = barrierModel(st1Pct, shortStopPct, f.vol_daily, { driftPa: -0.07, ...(mcPaths ? { paths: mcPaths } : {}) });
  const shortEdge = shortModel.expected_return_pct > 0;

  return {
    current_price: px, support, resistance, major_support: majorSupport, major_resistance: majorResistance,
    buy_range_min: buyMin, buy_range_max: buyMax, stop_loss: stop, stop_loss_percent: stopPct,
    target_1: t1, target_1_percent: t1Pct, target_2: t2, target_2_percent: t2Pct, target_3: lt3, target_3_percent: consensusUpside ? round(consensusUpside, 1) : null,
    crv, channel_position_percent: channelPos, channel_width_percent: round((span / px) * 100, 1),
    rsi, sma20, sma50, sma200, atr, volatility_annual_percent: round(f.vol_annual_pct, 1),
    momentum_12_1_percent: f.mom_12_1 != null ? round(f.mom_12_1 * 100, 1) : null, uptrend: f.uptrend,
    setup_type: setupType, status, status_label: statusLabel, status_color: statusColor, action_hint: actionHint,
    win_probability_percent: Math.round(model.p_target), model, backtest: bt, has_edge: hasEdge,
    targets, stop_info: stopInfo,
    plan_a: {
      title: 'Plan A: Swing-Trade (Long)', time_horizon: `bis ${SWING_HORIZON_DAYS} Handelstage`,
      win_probability_percent: Math.round(model.p_target), stop_probability_percent: Math.round(model.p_stop), timeout_probability_percent: Math.round(model.p_timeout),
      target_price: t1, profit_potential_percent: t1Pct, max_risk_price: stop, max_risk_percent: stopPct, crv,
      expected_return_percent: model.expected_return_pct, hold_return_percent: model.hold_return_pct, edge_vs_hold_percent: model.edge_vs_hold_pct, has_edge: hasEdge,
      summary: `Modell: ${model.p_target} % Ziel zuerst, ${model.p_stop} % Stop zuerst, ${model.p_timeout} % weder noch. ${edgeTxt}`,
      target_1: t1, target_1_pct: t1Pct, time_horizon_1: '1 bis 2 Wochen', target_2: t2, target_2_pct: t2Pct, time_horizon_2: '2 bis 4 Wochen',
      target_3: lt3, target_3_pct: consensusUpside ? round(consensusUpside, 1) : null, time_horizon_3: 'Analysten-Kursziel (12 Monate)',
    },
    plan_b: {
      strategy: 'STRICT_STOP_LOSS', title: 'Plan B: Stop-Loss einhalten',
      action: `Fällt der Kurs unter ${stop} € (-${stopPct} %), ist das Trade-Szenario widerlegt: verkaufen statt verbilligen. Wer die Aktie stattdessen langfristig halten will, sollte das vor dem Kauf entscheiden – nicht erst nach dem Verlust.`,
      time_horizon: 'Sofort bei Stop', rebound_horizon: 'Sofort bei Stop', safety_rating: quality, safety_percent: null,
      fundamental_thesis: `Qualitäts-Einstufung: ${quality} (KGV ${pe || '–'}). Das ist eine Beschreibung, keine Erholungsgarantie.`,
    },
    short_setup: {
      title: 'Short-Setup (Korrektur & Put)',
      verdict: shortEdge && status === 'RESISTANCE_ZONE' ? 'ATTRACTIVE' : !shortEdge ? 'AVOID' : 'NEUTRAL',
      verdict_label: shortEdge ? 'Modell sieht leicht positiven Erwartungswert' : 'Negativer Erwartungswert (Aktien steigen langfristig, Short kostet)',
      action: `Modell: ${shortModel.p_target} % Ziel zuerst, ${shortModel.p_stop} % Stop zuerst. Erwarteter Ertrag ${n2(shortModel.expected_return_pct)} % nach Kosten (ohne Optionsschein-Aufgeld/Finanzierung).`,
      win_probability_percent: Math.round(shortModel.p_target), crv: r2((px - st1) / Math.max(shortStop - px, 0.01)),
      entry_range_min: r2(resistance * 0.985), entry_range_max: r2(resistance * 1.015), stop_loss: shortStop, stop_loss_percent: shortStopPct,
      target_1: st1, profit_1_percent: st1Pct, time_horizon_1: '1 bis 2 Wochen', target_2: st2, profit_2_percent: st2Pct, time_horizon_2: '2 bis 4 Wochen',
      summary: `Ziel 1 +${st1Pct} %, Ziel 2 +${st2Pct} %, Stop -${shortStopPct} %.`,
    },
  };
}

/* ---------------------------------------------------------------- stock analysis */

async function primaryListing(symbol, name) {
  if (!symbol.includes('.') || !name) return null;
  const map = await kvGet('primary', {});
  if (symbol in map) return map[symbol];
  let found = null;
  try {
    const query = name.replace(/,/g, ' ').split(/\s+/).slice(0, 2).join(' ');
    found = (await Y.search(query, 8)).find((x) => x.quoteType === 'EQUITY' && !x.symbol.includes('.') && x.symbol !== symbol)?.symbol || null;
  } catch { return null; }
  await kvUpdate('primary', {}, (m) => ({ ...m, [symbol]: found }));
  return found;
}

const INTRADAY = { '1d': '5m', '5d': '30m' };

/** The chart of the stock view as the PC sends it: in euros and in the stock's own currency, labelled in the exchange's time. */
export function chartPoints(rows, period, rate, offset = 0) {
  return rows.map((r) => {
    const iso = INTRADAY[period] ? new Date((r.t + offset) * 1000).toISOString() : `${r.date}T00:00`;
    const [y, mo, d, time] = [iso.slice(0, 4), iso.slice(5, 7), iso.slice(8, 10), iso.slice(11, 16)];
    const label = period === '1d' ? time : period === '5d' ? `${d}.${mo} ${time.slice(0, 2)} h` : period === '1mo' ? `${d}.${mo}` : `${mo}.${y.slice(2)}`;
    const point = { date: label, full_date: `${d}.${mo}.${y} ${time}` };
    for (const k of ['close', 'open', 'high', 'low']) {
      point[k] = r2(r[k] * rate);
      point[`${k}_orig`] = r2(r[k]);
    }
    return point;
  });
}

function earningsDay(sm) {
  const at = raw(sm?.calendarEvents?.earnings?.earningsDate?.[0]);
  if (!at) return null;
  return typeof at === 'number' ? new Date(at * 1000).toISOString().slice(0, 10) : String(at).slice(0, 10);
}

export async function stockAnalysis(symbolOrIsin, period = '1mo') {
  const symbol = await resolveSymbol(symbolOrIsin);
  const [q, sm, hist, stats] = await Promise.all([
    Y.quote(symbol), Y.summary(symbol).catch(() => null), Y.history(symbol).catch(() => null), getStats(),
  ]);
  const currency = q.currency || 'EUR';
  const rate = await Y.eurRate(currency);
  const pxEur = r2(q.price * rate);
  const dayPct = q.previousClose ? r2(((q.price - q.previousClose) / q.previousClose) * 100) : 0;
  const sd = sm?.summaryDetail || {}, ap = sm?.assetProfile || {}, pr = sm?.price || {}, fd = sm?.financialData || {};
  let pe = raw(sd.trailingPE) || raw(sd.forwardPE);
  pe = pe ? round(pe, 1) : null;
  const mcap = raw(pr.marketCap) || raw(sd.marketCap);
  const mcapEur = mcap ? Math.round(mcap * rate) : null;
  const h52 = raw(sd.fiftyTwoWeekHigh) || q.high52, l52 = raw(sd.fiftyTwoWeekLow) || q.low52;
  const h52e = h52 ? r2(h52 * rate) : null, l52e = l52 ? r2(l52 * rate) : null;
  const range52 = h52e && l52e && h52e > l52e ? Math.max(0, Math.min(100, round(((pxEur - l52e) / (h52e - l52e)) * 100, 1))) : 50;
  const dy = raw(sd.dividendYield) ?? raw(sd.yield);
  const target = raw(fd.targetMeanPrice);
  const targetEur = target ? r2(target * rate) : null;

  let points = [];
  try {
    const c = await Y.chart(symbol, period, INTRADAY[period] || '1d');
    points = chartPoints(c.rows, period, rate, c.meta.gmtoffset || 0);
  } catch { /* chart optional */ }

  const payoutMonths = [...new Set((hist?.dividends || []).slice(-4).map((d) => Number(d.date.slice(5, 7))))].sort((a, b) => a - b);
  let analysts = analystIntel(sm, pxEur, rate);
  let recommendation = fd.recommendationKey || 'none';
  let tgtEur = targetEur;
  if (!analysts.consensus || (analysts.ratings_summary?.total || 0) < 3) {
    // analysts cover the home listing (AMZN), not secondary listings (AMZ.DE)
    const prim = await primaryListing(symbol, pr.shortName || pr.longName || q.name);
    if (prim) {
      try {
        const [psm, pq] = await Promise.all([Y.summary(prim), Y.quote(prim)]);
        const pRate = await Y.eurRate(pq.currency);
        const alt = analystIntel(psm, pxEur, pRate);
        if (alt.consensus) {
          analysts = { ...alt, source_symbol: prim };
          recommendation = psm.financialData?.recommendationKey || recommendation;
          const pt = raw(psm.financialData?.targetMeanPrice);
          if (pt) tgtEur = r2(pt * pRate);
        }
      } catch { /* keep own data */ }
    }
  }
  const consensusUpside = analysts.consensus?.upside_percent ?? (tgtEur && pxEur ? round(((tgtEur - pxEur) / pxEur) * 100, 1) : null);
  const swing = hist?.rows ? swingSetup(hist.rows.slice(-520), pxEur, rate, { marketCapEur: mcapEur, pe, consensusUpside }, stats) : null;
  const rawSector = ap.sector || (sm?.fundProfile ? 'ETF / Sonstige' : 'ETF / Sonstige');
  const summaryTxt = ap.longBusinessSummary || '';

  let earningsDate = earningsDay(sm);

  if (!earningsDate) {   // a second listing often has no dates, the home listing does
    const prim = await primaryListing(symbol, pr.shortName || pr.longName || q.name);
    if (prim && prim.toUpperCase() !== symbol.toUpperCase()) earningsDate = earningsDay(await Y.summary(prim).catch(() => null));
  }

  return {
    symbol, isin: isIsin(symbolOrIsin) ? symbolOrIsin : '', name: pr.shortName || pr.longName || q.name || symbol, price: pxEur,
    price_orig: q.price ? r2(q.price) : null, original_currency: currency, eur_rate: round(rate, 4),
    fifty_two_week_high_orig: h52 ? r2(h52) : null, fifty_two_week_low_orig: l52 ? r2(l52) : null,
    target_price_orig: target ? r2(target) : null, website: ap.website || '', day_change_percent: dayPct, currency: 'EUR',
    pe_ratio: pe, market_cap: mcapEur, fifty_two_week_high: h52e, fifty_two_week_low: l52e, range_52_pct: range52,
    dividend_yield: dy ? r2(dy * 100) : 0, recommendation, target_price: tgtEur,
    target_upside: tgtEur && pxEur ? round(((tgtEur - pxEur) / pxEur) * 100, 1) : null,
    sector: S.SECTOR_MAP[rawSector] || rawSector, industry: ap.industry || '', country: ap.country || '',
    payout_months: payoutMonths, description: summaryTxt ? `${summaryTxt.slice(0, 350)}...` : '',
    chart_points: points, analysts, swing_setup: swing,
    earnings_date: earningsDate,
  };
}

/* ---------------------------------------------------------------- radars */

const RADAR_PICKS = [
  ['NVDA', 'Künstliche Intelligenz'], ['MSFT', 'Cloud & Software'], ['AAPL', 'Consumer Tech'], ['AMZN', 'E-Commerce & Cloud'],
  ['GOOGL', 'Online-Suche & KI'], ['SAP.DE', 'Unternehmenssoftware (DAX)'], ['RHM.DE', 'Verteidigung (DAX)'], ['ALV.DE', 'Versicherung (DAX)'], ['TSLA', 'E-Mobilität & Robotik'],
];

export async function analystRadar() {
  const out = await Promise.all(RADAR_PICKS.map(async ([symbol, sector]) => {
    try {
      const a = await stockAnalysis(symbol, '1mo');
      const best = a.analysts?.top_analysts?.[0];
      return {
        symbol: a.symbol, name: a.name, sector, price: a.price, day_change_percent: a.day_change_percent,
        upside_percent: a.analysts?.consensus?.upside_percent ?? a.target_upside, mean_target: a.analysts?.consensus?.mean_target ?? a.target_price,
        high_target: a.analysts?.consensus?.high_target, recommendation: a.recommendation, total_ratings: a.analysts?.ratings_summary?.total,
        earnings_date: a.earnings_date,
        top_analyst: best ? { firm: best.firm, date: best.date, target_price: best.target_price, upside_percent: best.upside_percent } : null,
      };
    } catch { return null; }
  }));
  return out.filter(Boolean);
}

const SWING_WATCH = [
  ['NVDA', 'KI & Halbleiter'], ['TSLA', 'E-Mobilität & Robotik'], ['AMZN', 'E-Commerce & Cloud'], ['GOOGL', 'Online-Suche & KI'], ['MSFT', 'Cloud & Software'],
  ['AAPL', 'Consumer Tech'], ['META', 'Social Media & KI'], ['SAP.DE', 'Software (DAX)'], ['RHM.DE', 'Rüstung (DAX)'], ['ALV.DE', 'Finanzen (DAX)'],
  ['SIE.DE', 'Industrie (DAX)'], ['MBG.DE', 'Automobil (DAX)'], ['AIR.DE', 'Luft- & Raumfahrt'], ['AMD', 'Halbleiter'], ['NFLX', 'Streaming'], ['V', 'Zahlungstechnologie'],
];

export async function swingRadar() {
  const list = SWING_WATCH.map(([symbol, sector]) => ({ symbol, sector }));
  const have = new Set(list.map((w) => w.symbol));
  for (const p of await getPositions()) {
    const s = (p.symbol || '').trim();
    if (s && !have.has(s.toUpperCase()) && !s.startsWith('IE') && !s.startsWith('LU')) { list.push({ symbol: s, sector: 'Aus deinem Depot' }); have.add(s.toUpperCase()); }
  }
  const items = (await Promise.all(list.map(async (w) => {
    try {
      const a = await stockAnalysis(w.symbol, '6mo');
      if (!a.swing_setup) return null;
      return { symbol: a.symbol, name: a.name, sector: w.sector, price: a.price, day_change_percent: a.day_change_percent, swing: a.swing_setup,
        earnings_date: a.earnings_date,
        is_dual_engine: Boolean(a.swing_setup.has_edge && a.swing_setup.uptrend), longterm_safety_percent: null, longterm_horizon: null };
    } catch { return null; }
  }))).filter(Boolean);
  for (const it of items) {
    const s = it.swing;
    const score = (s.model?.edge_vs_hold_pct ?? -99) + 0.5 * (s.backtest?.edge_vs_hold_pct || 0);
    const diff = round((s.target_1_percent || 0) - (s.stop_loss_percent || 0), 1);
    Object.assign(it, { risk_reward_diff: diff, recommendation_score: round(score, 2) });
    Object.assign(s, { risk_reward_diff: diff, recommendation_score: round(score, 2) });
  }
  items.sort((a, b) => b.recommendation_score - a.recommendation_score);
  items.forEach((it, i) => { it.rank = i + 1; it.swing.rank = i + 1; });
  return items;
}

/* ---------------------------------------------------------------- most traded (get_hot_stocks) */

const HOT_DAX = ['MBG.DE', 'IFX.DE', 'SAP.DE', 'BMW.DE', 'DTE.DE', 'DBK.DE', 'RHM.DE', 'SIE.DE', 'ALV.DE', 'VOW3.DE'];

// German like the PC sends them; the app translates what it shows (market_texts.js)
const fmtShares = (v) => (!v ? '0 Stk.' // i18n-ok
  : v >= 1e9 ? `${(v / 1e9).toFixed(2)} Mrd. Stk.` // i18n-ok
    : v >= 1e6 ? `${(v / 1e6).toFixed(1)} Mio. Stk.` // i18n-ok
      : v >= 1e3 ? `${(v / 1e3).toFixed(0)} Tsd. Stk.` : `${v} Stk.`); // i18n-ok
function fmtTurnover(v, currency) {
  const sign = currency === 'EUR' ? '€' : '$';
  if (!v) return `0 ${sign}`;
  return v >= 1e9 ? `${(v / 1e9).toFixed(2)} Mrd. ${sign}` // i18n-ok
    : v >= 1e6 ? `${(v / 1e6).toFixed(1)} Mio. ${sign}` : `${v.toFixed(0)} ${sign}`; // i18n-ok
}
const hotRow = (region, symbol, name, price, currency, change, volume) => {
  const turnover = volume * price;
  return { symbol, name, price: r2(price), currency, day_change_percent: r2(change), volume: Math.trunc(volume), volume_fmt: fmtShares(volume),
    turnover: Math.round(turnover), turnover_fmt: fmtTurnover(turnover, currency), region };
};

export async function hotStocks() {
  const global = Y.screener('most_actives').then((quotes) => quotes.slice(0, 12).map((x) => hotRow('GLOBAL', x.symbol,
    x.shortName || x.longName || x.symbol, Number(raw(x.regularMarketPrice)) || 0, x.currency || 'USD',
    Number(raw(x.regularMarketChangePercent)) || 0, Number(raw(x.regularMarketVolume)) || 0))).catch(() => []);
  const dax = Promise.all(HOT_DAX.map(async (symbol) => {
    try {
      const c = await Y.chart(symbol, '5d', '1d');
      const last = c.rows.at(-1);
      const price = Number(c.meta.regularMarketPrice) || last?.rawClose;
      if (!price) return null;
      // the close before today: the last bar is today's once there was a trade today
      const day = new Date(((c.meta.regularMarketTime || last?.t || 0) + (c.meta.gmtoffset || 0)) * 1000).toISOString().slice(0, 10);
      const prev = c.rows.filter((r) => r.date < day).at(-1)?.rawClose || price;
      const volume = c.meta.regularMarketVolume || last?.volume || 0;
      return hotRow('DAX', symbol, symbol.replace('.DE', ''), price, 'EUR', ((price - prev) / prev) * 100, volume);
    } catch { return null; }
  })).then((rows) => rows.filter(Boolean).sort((a, b) => b.volume - a.volume));
  return { global: await global, dax: await dax };
}
