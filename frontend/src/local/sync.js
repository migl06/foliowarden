// Broker sync on the phone (musterbroker / Beispielbank via in-app login window), PDF import, background scheduling.
import { Native, isNative } from './net';
import { nextRun } from './advisor';
import * as db from './db';
import { resolveSymbol, updateAllQuotes, searchStocks } from './market';
import { openLotCostBasis } from './portfolio';
import { syncmusterbroker, cleanName, knownByName } from './brokers/musterbroker';
import { syncIng } from './brokers/bank';
import { extractText, parseBrokerDocument } from './pdf';

export const STATE = {
  bank: { status: 'idle', message: 'Bereit' },
  musterbroker: { status: 'idle', message: 'Bereit' },
};

const nowDe = () => new Date().toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }).replace(',', '');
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
  const warn = skipped?.length ? ` Achtung: ${skipped.join(', ')} konnte nicht gelesen werden.` : '';
  return `${fresh.length} Positionen aus ${depots} Depot${depots === 1 ? '' : 's'} von musterbroker geladen (${transactions.length} Umsätze gelesen).${warn}`;
}

export async function startmusterbroker() {
  if (!isNative) return { success: false, message: 'Der Abgleich auf dem Handy funktioniert nur in der Android-App.' };
  if (['connecting', 'waiting_for_2fa', 'fetching'].includes(STATE.musterbroker.status)) return { success: false, message: 'Läuft bereits' };
  setState('musterbroker', 'connecting', 'Öffne musterbroker …');
  (async () => {
    try {
      const phone = await db.getSetting('mb_user', '');
      const test = typeof localStorage !== 'undefined' && localStorage.getItem('depot.tpTestUrl'); // dev: mock portal
      const data = await syncmusterbroker({ phone, onStatus: (s, m) => setState('musterbroker', s, m), ...(test ? { loginUrl: `${test}/login.html`, homeUrl: `${test}/depot1.html` } : {}) });
      setState('musterbroker', 'fetching', 'Speichere Daten …');
      const msg = await savemusterbroker(data);
      await db.setSetting('mb_last_sync', nowDe());
      await db.logSync('musterbroker', 'success', msg);
      setState('musterbroker', 'success', msg);
    } catch (e) {
      const msg = e?.message === 'closed' ? 'Abgebrochen (Fenster geschlossen)' : e?.message === 'timeout' ? 'Zeitüberschreitung – bitte erneut versuchen' : `Fehler: ${e?.message || e}`;
      await db.logSync('musterbroker', 'error', msg);
      setState('musterbroker', e?.message === 'closed' ? 'idle' : 'error', msg);
    }
  })();
  return { success: true, message: 'Login-Fenster geöffnet' };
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
  return `${fresh.length} Positionen von Beispielbank übernommen.`;
}

export async function startBank() {
  if (!isNative) return { success: false, message: 'Der Abgleich auf dem Handy funktioniert nur in der Android-App.' };
  if (['connecting', 'waiting_for_2fa', 'fetching'].includes(STATE.bank.status)) return { success: false, message: 'Läuft bereits' };
  setState('bank', 'connecting', 'Öffne Beispielbank …');
  (async () => {
    try {
      const rows = await syncBank({ onStatus: (s, m) => setState('bank', s, m) });
      setState('bank', 'fetching', 'Speichere Daten …');
      const msg = await saveBank(rows);
      await db.setSetting('bank_last_sync', nowDe());
      await db.logSync('Beispielbank', 'success', msg);
      setState('bank', 'success', msg);
    } catch (e) {
      const msg = e?.message === 'closed' ? 'Abgebrochen (Fenster geschlossen)' : e?.message === 'timeout' ? 'Zeitüberschreitung – bitte erneut versuchen' : `Fehler: ${e?.message || e}`;
      await db.logSync('Beispielbank', 'error', msg);
      setState('bank', e?.message === 'closed' ? 'idle' : 'error', msg);
    }
  })();
  return { success: true, message: 'Login-Fenster geöffnet' };
}

export function cancel(broker) {
  Native.brokerClose?.().catch(() => {});
  STATE[broker] = { status: 'idle', message: 'Abgebrochen' };
  return { success: true };
}

/* ---------------------------------------------------------------- PDF import */

export async function importPdfFiles(form) {
  const files = form?.getAll ? form.getAll('files') : [];
  const results = [];
  let imported = 0;
  for (const f of files) {
    if (!f.name.toLowerCase().endsWith('.pdf')) { results.push({ filename: f.name, success: false, message: 'Nur PDF-Dateien werden unterstützt.' }); continue; }
    try {
      const txs = parseBrokerDocument(await extractText(await f.arrayBuffer()), f.name);
      if (!txs.length) { results.push({ filename: f.name, success: false, message: `Keine Wertpapierabrechnung in '${f.name}' erkannt.` }); continue; }
      await markLocalDepot();
      for (const tx of txs) {
        await db.addTransaction(tx);
        // a real statement replaces the synthetic Beispielbank start lot
        await db.kvUpdate('transactions', [], (l) => l.filter((t) => !(t.broker === tx.broker && t.order_no === `Beispielbank-${tx.isin}` && t.isin === tx.isin)));
      }
      imported += txs.length;
      results.push({ filename: f.name, success: true, count: txs.length, message: `${txs.length} Buchung(en) aus '${f.name}' importiert.`, transactions: txs });
    } catch (e) {
      results.push({ filename: f.name, success: false, message: `Fehler beim Verarbeiten: ${e?.message || e}` });
    }
  }
  return { success: imported > 0, total_files: files.length, imported_count: imported, results, message: `${imported} Buchung(en) importiert` };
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
