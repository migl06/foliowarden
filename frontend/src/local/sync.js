// PDF import on the phone and background scheduling. Fetching from a broker: plugins.js.
import { Native, isNative } from './net';
import * as db from './db';
import { earlierReading, extractText, readStatement, storedRow } from './pdf';
import { ORIG } from '../currency.js';
import * as FX from './fx';
import { t } from '../i18n';

/* ---------------------------------------------------------------- PDF import */

/** Corrects the booking an earlier reading of this statement stored, or adds a new one. */
async function store(booking, earlier) {
  let corrected = false;
  await db.kvUpdate('transactions', [], async (list) => {
    const row = storedRow(list, booking, earlier);      // throws if the statement is refused
    corrected = !!row;
    await db.kvUpdate('local_depot_at', 0, () => Date.now());   // the automatic sync must not overwrite this with older data of the PC
    if (row) {
      for (const k of ORIG) delete row[k];
      Object.assign(row, booking);
    }
    else if (list.some((r) => r.broker === booking.broker && r.isin === booking.isin && r.order_no === booking.order_no)) booking.order_no += `-${booking.type}`;
    return list;
  });
  if (!corrected) await db.addTransaction(booking);
}

export async function importPdfFiles(form) {
  const files = form?.getAll ? form.getAll('files') : [];
  const plugins = Object.values(await db.kvGet('plugins', {})).map((p) => p.manifest), chosen = form?.get?.('broker') || null;
  const results = [];
  let imported = 0;
  for (const f of files) {
    if (!f.name.toLowerCase().endsWith('.pdf')) { results.push({ filename: f.name, success: false, message: t('pdf.only') }); continue; }
    try {
      const text = await extractText(await f.arrayBuffer()), txs = await readStatement(FX.rates, text, f.name, chosen, plugins);
      for (const booking of txs) {
        await store(booking, earlierReading(text));
        // a real statement replaces the start lot
        await db.kvUpdate('transactions', [], (l) => l.filter((x) => !(x.broker === booking.broker && x.order_no === `${booking.broker}-${booking.isin}` && x.isin === booking.isin)));
      }
      imported += txs.length;
      results.push({ filename: f.name, success: true, count: txs.length, message: t('pdf.imported_from', { n: txs.length, name: f.name }), transactions: txs });
    } catch (e) {
      results.push({ filename: f.name, success: false, message: e?.key ? t(e.key, { name: f.name, ...e.values }) : t('pdf.failed', { error: e?.message || String(e) }) });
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
