// Backup: export all on-device data as JSON, import it again (or import the PC server's export).
import { kvGet, kvSet } from './db';
import { getText, Native, isNative } from './net';

const KEYS = ['positions', 'transactions', 'settings', 'alerts', 'sync_logs', 'seq', 'symmap', 'advisor_last'];

export async function exportData() {
  const out = { app: 'DepotLive', version: 1, exported_at: new Date().toISOString() };
  for (const k of KEYS) out[k] = await kvGet(k, null);
  return out;
}

export async function importData(data) {
  if (!data || (data.app !== 'DepotLive' && !Array.isArray(data.positions))) throw new Error('Keine DepotLive-Sicherung');
  const seq = { ...(data.seq || {}) };
  for (const k of KEYS) {
    if (data[k] == null) continue;
    await kvSet(k, data[k]);
  }
  // make sure new ids never collide with imported ones
  for (const [name, list] of [['positions', data.positions], ['transactions', data.transactions], ['logs', data.sync_logs]]) {
    if (Array.isArray(list)) seq[name] = Math.max(seq[name] || 0, ...list.map((x) => Number(x.id) || 0));
  }
  await kvSet('seq', seq);
  return { success: true, positions: (data.positions || []).length, transactions: (data.transactions || []).length,
    message: `Importiert: ${(data.positions || []).length} Positionen, ${(data.transactions || []).length} Umsätze` };
}

export async function importFromUrl(url) {
  const base = String(url || '').trim().replace(/\/$/, '');
  if (!base) throw new Error('Keine Adresse angegeben');
  const target = base.includes('/api/') ? base : `${base.startsWith('http') ? '' : 'http://'}${base}/api/backup/export`;
  const r = await getText(target, { timeoutMs: 20000 });
  if (r.status >= 400) throw new Error(`PC antwortet mit Fehler ${r.status}`);
  let data;
  try { data = JSON.parse(r.body); } catch { throw new Error('PC nicht erreichbar oder keine gültigen Daten'); }
  return importData(data);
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
