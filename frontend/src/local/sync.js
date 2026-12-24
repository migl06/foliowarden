// Broker sync on the phone (musterbroker / Beispielbank via in-app login window), PDF import, background scheduling.
import { Native, isNative } from './net';
import { nextRun } from './advisor';
import * as db from './db';
import { resolveSymbol, updateAllQuotes, searchStocks } from './market';
import { openLotCostBasis } from './portfolio';
import { syncmusterbroker, cleanName, knownByName } from './brokers/musterbroker';
import { syncIng } from './brokers/bank';
import { extractText, parseBrokerDocument } from './pdf';
import { t, msg, tx } from '../i18n';

// messages are msg(): api.js shows them in the current language
export const STATE = {
  bank: { status: 'idle', message: msg('sync_state.ready') },
  musterbroker: { status: 'idle', message: msg('sync_state.ready') },
};

// how the time is stored, on the PC too; shown with date()
const nowDe = () => new Date().toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).replace(',', ''); // i18n-ok
const setState = (broker, status, message) => { STATE[broker] = { ...STATE[broker], status, message }; };

/* ---------------------------------------------------------------- musterbroker */

/** The phone's depot now holds something the PC may not have: the automatic sync must not overwrite it with older data. */
const markLocalDepot = () => db.kvSet('local_depot_at', Date.now());

async function savemusterbroker({ positions, transactions, depots, skipped }) {
  await markLocalDepot();
  for (const t of transactions) if (t.shares > 0) await db.addTransaction(t);
  const allTx = await db.getTransactions('musterbroker', 5000);
  const isinByName = {};
  for (const t of allTx) isinByName[cleanName(t.name).toUpperCase()] = t.isin;
  const existing = await db.getPositions();

  // merge the same instrument across sub-depots
  const merged = {};
  for (const p of positions) {
    const known = knownByName(p.name);
    const isin = isinByName[p.name.toUpperCase()] || known?.isin || null;
    const key = isin || p.name.toUpperCase();
    const m = merged[key];
    if (!m) merged[key] = { ...p, isin, known };
    else {
      const tot = m.shares + p.shares;
      m.buy_price = tot > 0 ? (m.buy_price * m.shares + p.buy_price * p.shares) / tot : m.buy_price;
      m.shares = Math.round(tot * 1e4) / 1e4;
      if (p.price > 0) m.price = p.price;
    }
  }

  const fresh = [];
  for (const m of Object.values(merged)) {
    let { isin } = m;
    const prev = existing.find((e) => e.isin === isin);
    let symbol = prev?.symbol || m.known?.symbol || null;
    let name = prev?.name || m.known?.name || m.name;
    if (!isin) {
      const txs = await db.getTransactions(null, 5000);
      const cleanUpper = (m.name || '').toUpperCase().trim();
      const txMatch = txs.find((t) => t.isin && !t.isin.startsWith('MB_') && (cleanUpper.includes((t.name || '').toUpperCase().trim()) || (t.name || '').toUpperCase().trim().includes(cleanUpper)));
      if (txMatch) {
        isin = txMatch.isin;
        if (!name) name = txMatch.name;
      } else {
        const hit = (await searchStocks(m.name, 3).catch(() => []))[0];
        symbol = hit?.symbol || m.name;
        name = hit?.name || m.name;
        isin = `MB_${m.name.toUpperCase().replace(/\s+/g, '_')}`;
      }
    }
    if (!symbol) symbol = await resolveSymbol(isin);
    let buy = m.buy_price;
    const [lotShares, lotAvg] = await openLotCostBasis(isin, 'musterbroker');
    if (lotAvg > 0 && Math.abs(lotShares - m.shares) < 0.001) buy = Math.round(lotAvg * 1e4) / 1e4;
    fresh.push({ broker: 'musterbroker', isin, symbol, wkn: '', name, shares: m.shares, buy_price: buy, current_price: m.price || null, day_change_percent: null, day_change_amount: null, currency: 'EUR' });
  }
  // replace musterbroker positions with the fresh list
  await db.kvUpdate('positions', [], (list) => list.filter((p) => p.broker !== 'musterbroker'));
  for (const p of fresh) await db.savePosition(p);
  await updateAllQuotes().catch(() => {});
  const vars = { n: fresh.length, depots: msg('sync_state.depots', { n: depots }), transactions: msg('sync_state.transactions', { n: transactions.length }) };
  return skipped?.length ? msg('sync_state.mb_done_skipped', { ...vars, skipped: skipped.join(', ') }) : msg('sync_state.mb_done', vars);
}

const failure = (e) => (e?.message === 'closed' ? msg('sync_state.window_closed') : e?.message === 'timeout' ? msg('sync_state.timeout')
  : msg('sync_state.error', { error: e?.message || String(e) }));

export async function startmusterbroker() {
  if (!isNative) return { success: false, message: t('sync_state.app_only') };
  if (['connecting', 'waiting_for_2fa', 'fetching'].includes(STATE.musterbroker.status)) return { success: false, message: t('sync_state.running') };
  setState('musterbroker', 'connecting', msg('sync_state.mb_opening'));
  (async () => {
    try {
      const phone = await db.getSetting('mb_user', '');
      const test = typeof localStorage !== 'undefined' && localStorage.getItem('depot.tpTestUrl'); // dev: mock portal
      const data = await syncmusterbroker({ phone, onStatus: (s, m) => setState('musterbroker', s, m), ...(test ? { loginUrl: `${test}/login.html`, homeUrl: `${test}/depot1.html` } : {}) });
      setState('musterbroker', 'fetching', msg('sync_state.saving'));
      const done = await savemusterbroker(data);
      await db.setSetting('mb_last_sync', nowDe());
      await db.logSync('musterbroker', 'success', tx(done));
      setState('musterbroker', 'success', done);
    } catch (e) {
      const why = failure(e);
      await db.logSync('musterbroker', 'error', tx(why));
      setState('musterbroker', e?.message === 'closed' ? 'idle' : 'error', why);
    }
  })();
  return { success: true, message: t('sync_state.window_open') };
}

/* ---------------------------------------------------------------- Beispielbank */

async function saveBank(rows) {
  await markLocalDepot();
  const existing = await db.getPositions();
  const ingPrev = existing.filter((p) => p.broker === 'Beispielbank');
  const fresh = [];
  for (const r of rows) {
    let isin = r.isin;
    const prev = ingPrev.find((p) => (isin && p.isin === isin) || (!isin && p.name && r.name && p.name.toUpperCase().startsWith(r.name.toUpperCase().slice(0, 8))));
    if (!isin) isin = prev?.isin || `BANK_${r.wkn || r.name.toUpperCase().replace(/\s+/g, '_')}`;
    const symbol = prev?.symbol || (await resolveSymbol(isin.startsWith('BANK_') ? r.name : isin));
    const buy = r.buy_price || prev?.buy_price || r.price;
    fresh.push({ broker: 'Beispielbank', isin, symbol, wkn: r.wkn || '', name: prev?.name || r.name, shares: r.shares, buy_price: buy, current_price: r.price || null, day_change_percent: null, day_change_amount: null, currency: 'EUR' });
    await db.addTransaction({ broker: 'Beispielbank', isin, name: prev?.name || r.name, type: 'BUY', shares: r.shares, price: buy, total_amount: Math.round(r.shares * buy * 100) / 100,
      order_no: `Beispielbank-${isin}`, date: new Date().toISOString().slice(0, 10), source_file: 'Beispielbank Direkt-Depot' });
  }
  await db.kvUpdate('positions', [], (list) => list.filter((p) => p.broker !== 'Beispielbank'));
  for (const p of fresh) await db.savePosition(p);
  await updateAllQuotes().catch(() => {});
  return msg('sync_state.bank_done', { n: fresh.length });
}

export async function startBank() {
  if (!isNative) return { success: false, message: t('sync_state.app_only') };
  if (['connecting', 'waiting_for_2fa', 'fetching'].includes(STATE.bank.status)) return { success: false, message: t('sync_state.running') };
  setState('bank', 'connecting', msg('sync_state.bank_opening'));
  (async () => {
    try {
      const rows = await syncBank({ onStatus: (s, m) => setState('bank', s, m) });
      setState('bank', 'fetching', msg('sync_state.saving'));
      const done = await saveBank(rows);
      await db.setSetting('bank_last_sync', nowDe());
      await db.logSync('Beispielbank', 'success', tx(done));
      setState('bank', 'success', done);
    } catch (e) {
      const why = failure(e);
      await db.logSync('Beispielbank', 'error', tx(why));
      setState('bank', e?.message === 'closed' ? 'idle' : 'error', why);
    }
  })();
  return { success: true, message: t('sync_state.window_open') };
}

export function cancel(broker) {
  Native.brokerClose?.().catch(() => {});
  STATE[broker] = { status: 'idle', message: msg('sync_state.cancelled') };
  return { success: true };
}

/* ---------------------------------------------------------------- PDF import */

export async function importPdfFiles(form) {
  const files = form?.getAll ? form.getAll('files') : [];
  const results = [];
  let imported = 0;
  for (const f of files) {
    if (!f.name.toLowerCase().endsWith('.pdf')) { results.push({ filename: f.name, success: false, message: t('pdf.only') }); continue; }
    try {
      const txs = parseBrokerDocument(await extractText(await f.arrayBuffer()), f.name);
      if (!txs.length) { results.push({ filename: f.name, success: false, message: t('pdf.unknown', { name: f.name }) }); continue; }
      await markLocalDepot();
      for (const booking of txs) {
        await db.addTransaction(booking);
        // a real statement replaces the synthetic Beispielbank start lot
        await db.kvUpdate('transactions', [], (l) => l.filter((x) => !(x.broker === booking.broker && x.order_no === `Beispielbank-${booking.isin}` && x.isin === booking.isin)));
      }
      imported += txs.length;
      results.push({ filename: f.name, success: true, count: txs.length, message: t('pdf.imported_from', { n: txs.length, name: f.name }), transactions: txs });
    } catch (e) {
      results.push({ filename: f.name, success: false, message: t('pdf.failed', { error: e?.message || String(e) }) });
    }
  }
  return { success: imported > 0, total_files: files.length, imported_count: imported, results, message: t('pdf.imported', { n: imported }) };
}

/* ---------------------------------------------------------------- background */

/** Tell Android when the next background analysis is due (WorkManager checks every 15 min). */
export async function scheduleBackground() {
  if (!isNative) return;
  try {
    // runs every ~15 min (quotes, own alarms, widget); the full analysis only when nextRun() says so
    const { nextBackgroundRun } = await import('./background');
    await Native.scheduleBackground({ enabled: true, nextRunAt: await nextBackgroundRun() });
  } catch { /* plugin method not available */ }
}
