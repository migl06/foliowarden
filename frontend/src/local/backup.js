// Backup: export all on-device data as JSON, import it again (or import the PC server's export).
import { kvGet, kvSet } from './db';
import { Native, isNative } from './net';
import { merge as mergeWatchlists } from './watchlists';
import { merge as mergeRules } from './alertRules';

const KEYS = ['positions', 'transactions', 'settings', 'alerts', 'sync_logs', 'seq', 'symmap', 'advisor_last', 'watchlists', 'alert_rules', 'sim_snapshot', 'device_rules'];

export async function exportData() {
  const out = { app: 'DepotLive', version: 1, exported_at: new Date().toISOString() };
  for (const k of KEYS) out[k] = await kvGet(k, null);
  return out;
}

/** What an import replaces, kept for one generation so a bad import can be taken back (restorePrevious). */
const PREV_KEY = 'import_prev';

export async function restorePrevious() {
  const prev = await kvGet(PREV_KEY, null);
  if (!prev) throw new Error('Keine frühere Fassung vorhanden');
  for (const k of ['positions', 'transactions', 'settings', 'sync_logs', 'seq']) if (prev.data[k] != null) await kvSet(k, prev.data[k]);
  return { success: true, message: `Stand vom ${prev.saved_at.slice(0, 16).replace('T', ' ')} wiederhergestellt` };
}

export async function importData(data) {
  if (!data || (data.app !== 'DepotLive' && !Array.isArray(data.positions))) throw new Error('Keine DepotLive-Sicherung');
  // Never replace the phone's depot with an empty or clearly smaller one (a broken export from the PC would wipe it).
  const have = { positions: (await kvGet('positions', [])) || [], transactions: (await kvGet('transactions', [])) || [] };
  const emptied = Array.isArray(data.positions) && !data.positions.length && have.positions.length;
  const shrunk = Array.isArray(data.transactions) && have.transactions.length >= 5 && data.transactions.length < have.transactions.length * 0.8;
  if (emptied || shrunk) {
    throw new Error(`Import abgebrochen: Die Daten vom PC enthalten deutlich weniger (${(data.positions || []).length} Positionen, ${(data.transactions || []).length} Umsätze) als auf dem Handy (${have.positions.length} / ${have.transactions.length}). Am PC prüfen: ./depotlive.sh check`);
  }
  const prev = {};
  for (const k of ['positions', 'transactions', 'settings', 'sync_logs', 'seq']) prev[k] = await kvGet(k, null);
  await kvSet(PREV_KEY, { saved_at: new Date().toISOString(), data: prev });
  const seq = { ...(data.seq || {}) };
  for (const k of KEYS) {
    if (data[k] == null) continue;
    // watchlists + alert rules are edited on both devices: merge instead of overwrite
    const merger = { watchlists: mergeWatchlists, alert_rules: mergeRules }[k];
    await kvSet(k, merger ? merger(await kvGet(k, null), data[k]) : data[k]);
  }
  // make sure new ids never collide with imported ones
  for (const [name, list] of [['positions', data.positions], ['transactions', data.transactions], ['logs', data.sync_logs]]) {
    if (Array.isArray(list)) seq[name] = Math.max(seq[name] || 0, ...list.map((x) => Number(x.id) || 0));
  }
  await kvSet('seq', seq);
  return { success: true, positions: (data.positions || []).length, transactions: (data.transactions || []).length,
    message: `Importiert: ${(data.positions || []).length} Positionen, ${(data.transactions || []).length} Umsätze` };
}

const PC_LINK = 'pc_link';   // how to reach the paired PC (public key + address hints, no secrets); not part of backups

export const pairedPc = async () => !!(await kvGet(PC_LINK, null));

/** Two-way sync with the PC over iroh (end-to-end encrypted, see backend/device_sync.py). `qr` only when pairing. */
export async function syncWithPc({ qr } = {}) {
  if (!isNative) throw new Error('Der Abgleich mit dem PC geht nur in der App');
  let link = await kvGet(PC_LINK, null);
  let pair = '';
  if (qr) {
    let code;
    try { code = JSON.parse(qr); } catch { code = null; }
    if (code?.app !== 'DepotLive' || code.v !== 2) throw new Error('Das ist kein Kopplungs-Code. Am PC „Handy koppeln“ wählen.');
    link = { id: code.id, relay: code.relay || '', addrs: code.addrs || [] };
    pair = code.pair;
  }
  if (!link) throw new Error('Noch nicht gekoppelt: am PC „Handy koppeln“ wählen und den QR-Code scannen');
  // the phone's watchlists + alarms go along, the PC merges them and answers with the result
  const request = JSON.stringify({ pair, watchlists: await kvGet('watchlists', null), alert_rules: await kvGet('alert_rules', null) });
  const reply = JSON.parse((await Native.pcSync({ ...link, request })).body);
  if (!reply.ok) throw new Error(reply.error || 'Der PC hat den Abgleich abgelehnt');
  await kvSet(PC_LINK, link);
  const res = await importData(reply.data);
  res.message += ' · Watchlisten & Alarme abgeglichen';
  return res;
}

export async function saveBackupFile() {
  const data = await exportData();
  const name = `DepotLive-Sicherung-${new Date().toISOString().slice(0, 10)}.json`;
  const content = JSON.stringify(data);
  if (isNative) {
    const r = await Native.saveFile({ name, content, mime: 'application/json' });
    return { success: true, message: `Gespeichert in Downloads: ${name}`, path: r.path };
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([content], { type: 'application/json' }));
  a.download = name;
  a.click();
  return { success: true, message: `Heruntergeladen: ${name}` };
}
