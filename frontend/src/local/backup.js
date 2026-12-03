// Backup: export all on-device data as JSON, import it again (or import the PC server's export).
import { kvGet, kvSet } from './db';
import { getText, Native, isNative, realFetch } from './net';
import { merge as mergeWatchlists } from './watchlists';
import { merge as mergeRules } from './alertRules';

const KEYS = ['positions', 'transactions', 'settings', 'alerts', 'sync_logs', 'seq', 'symmap', 'advisor_last', 'watchlists', 'alert_rules', 'sim_snapshot'];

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

export async function importFromUrl(targetOrOpts) {
  let url = '';
  let pin = '';
  let token = '';

  if (typeof targetOrOpts === 'string') {
    url = targetOrOpts.trim();
  } else if (targetOrOpts && typeof targetOrOpts === 'object') {
    url = String(targetOrOpts.url || targetOrOpts.host || '').trim();
    pin = String(targetOrOpts.pin || '').replace(/\s+/g, '').trim();
    token = String(targetOrOpts.token || '').trim();
  }

  // If input is a JSON string (e.g. from QR code scan)
  if (url.startsWith('{') && url.endsWith('}')) {
    try {
      const parsed = JSON.parse(url);
      if (parsed.url) url = parsed.url;
      if (parsed.pin) pin = String(parsed.pin);
      if (parsed.token) token = String(parsed.token);
    } catch {}
  }

  if (!url) throw new Error('Keine PC-Adresse angegeben');

  // If url has query params (e.g. from URL scan)
  if (url.includes('?')) {
    try {
      const u = new URL(url.startsWith('http') ? url : `http://${url}`);
      if (!pin) pin = u.searchParams.get('pin') || '';
      if (!token) token = u.searchParams.get('token') || '';
      url = `${u.protocol}//${u.host}${u.pathname}`;
    } catch {}
  }

  let base = url.replace(/\/$/, '');
  if (!base.startsWith('http://') && !base.startsWith('https://')) {
    base = `http://${base}`;
  }

  let target = base.includes('/api/backup/export') ? base : `${base}/api/backup/export`;
  const params = [];
  if (pin) params.push(`pin=${encodeURIComponent(pin)}`);
  if (token) params.push(`token=${encodeURIComponent(token)}`);
  if (params.length) {
    target += (target.includes('?') ? '&' : '?') + params.join('&');
  }

  const r = await getText(target, { timeoutMs: 20000 });
  if (r.status === 401) {
    let msg = 'Ungültiger oder abgelaufener PIN. Bitte auf dem PC neu starten.';
    try {
      const d = JSON.parse(r.body);
      if (d.detail) msg = d.detail;
    } catch {}
    throw new Error(msg);
  }
  if (r.status >= 400) throw new Error(`PC antwortet mit Fehler ${r.status}`);
  let data;
  try {
    data = JSON.parse(r.body);
  } catch {
    throw new Error('PC nicht erreichbar oder keine gültigen Daten');
  }
  const res = await importData(data);
  // second half of the two-way sync: send the phone's watchlists + alarms, store the PC's merged result
  try {
    const mergeUrl = `${base.replace(/\/api\/backup\/export.*$/, '')}/api/sync/merge${params.length ? `?${params.join('&')}` : ''}`;
    const payload = JSON.stringify({ watchlists: await kvGet('watchlists', null), alert_rules: await kvGet('alert_rules', null) });
    let status, body;
    if (isNative) ({ status, body } = await Native.httpPost({ url: mergeUrl, body: payload, timeoutMs: 15000 }));
    else { const r = await realFetch(mergeUrl, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: payload }); status = r.status; body = await r.text(); }
    if (status < 400) {
      const merged = JSON.parse(body);
      if (merged.watchlists) await kvSet('watchlists', merged.watchlists);
      if (merged.alert_rules) await kvSet('alert_rules', merged.alert_rules);
      res.message += ' · Watchlisten & Alarme abgeglichen';
    }
  } catch (e) {
    res.message += ` · Watchlisten nur vom PC übernommen (${e?.message || e})`;
  }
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
