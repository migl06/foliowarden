// On-device storage (IndexedDB key/value) plus the data-access functions the old SQLite layer offered.
import { onPhone, dataKey, newDataKey, isSealed, seal, unseal, DataKeyError } from './vault';

const DB_NAME = 'depotlive';
const STORE = 'kv';
let dbPromise = null;

function openDb() {
  dbPromise ??= new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbPromise;
}

function run(mode, fn) {
  return openDb().then((db) => new Promise((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const s = t.objectStore(STORE);
    let out, failed;
    Promise.resolve(fn(s)).then((v) => { out = v; }, (e) => { failed = e; try { t.abort(); } catch { reject(e); } });
    t.oncomplete = () => (failed ? reject(failed) : resolve(out));
    t.onerror = () => reject(failed || t.error);
    t.onabort = () => reject(failed || t.error);
  }));
}
const reqP = (r) => new Promise((resolve, reject) => { r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });

// On the phone every value is written encrypted (vault.js); values of earlier versions are read as they are. MARK names the key in use:
// with another one nothing is written, so that data of a lost key is not mixed with new data unnoticed.
const MARK = 'data_key';
async function ownKey(s, id) {
  const mark = await reqP(s.get(MARK));
  if (mark && mark.id !== id) throw new DataKeyError('lost');
  if (!mark) await reqP(s.put({ id }, MARK));
}

// Encrypting takes a moment: writes of one key stay in their order, and a read waits for the writes before it
const writes = new Map();
function inOrder(keys, job) {
  const before = keys.map((key) => writes.get(key));
  const next = (async () => { await Promise.allSettled(before); return job(); })();
  for (const key of keys) writes.set(key, next);
  const over = () => { for (const key of keys) if (writes.get(key) === next) writes.delete(key); };
  next.then(over, over);
  return next;
}

export const kvGet = async (key, def = null) => {
  await writes.get(key)?.catch(() => {});
  let v = await run('readonly', (s) => reqP(s.get(key)));
  if (isSealed(v)) v = await unseal(key, v);
  return v === undefined ? def : v;
};
export async function kvSet(key, value) {
  if (!onPhone()) return run('readwrite', (s) => reqP(s.put(value, key)));
  const box = seal(key, value);
  box.catch(() => {});      // reported by the write below
  return inOrder([key], async () => {
    const b = await box;
    return run('readwrite', async (s) => { await ownKey(s, b.id); return reqP(s.put(b, key)); });
  });
}
const del = (key) => run('readwrite', (s) => reqP(s.delete(key)));
export const kvDel = (key) => (onPhone() ? inOrder([key], () => del(key)) : del(key));
/** Several keys in one transaction, all or none; undefined removes a key. Encrypted before, as a transaction ends once it waits for anything else. */
async function putAll(values) {
  const rows = Object.entries(values);
  const sealed = onPhone();
  const boxes = Promise.all(rows.map(([key, v]) => (sealed && v !== undefined ? seal(key, v) : v)));
  boxes.catch(() => {});      // reported by the write below
  return inOrder(rows.map(([key]) => key), async () => {
    const ready = await boxes;
    return run('readwrite', async (s) => {
      for (const [i, [key]] of rows.entries()) {
        if (ready[i] === undefined) { await reqP(s.delete(key)); continue; }
        if (sealed) await ownKey(s, ready[i].id);
        await reqP(s.put(ready[i], key));
      }
    });
  });
}
export const kvKeys = async (prefix = '') => {
  const keys = await run('readonly', (s) => reqP(s.getAllKeys()));
  return keys.filter((k) => k !== MARK && String(k).startsWith(prefix));
};

/** Before anything else on the phone: null, or why the data cannot be read ('lost' or 'unavailable', see vault.js). */
export async function dataProblem() {
  if (!onPhone()) return null;
  try {
    const { id } = await dataKey();
    const mark = await run('readonly', (s) => reqP(s.get(MARK)));
    return mark && mark.id !== id ? 'lost' : null;
  } catch (e) {
    return e.problem || null;      // a storage that does not open is not a matter of the key
  }
}

/** Only on the user's word, after a lost key: removes what can no longer be read and the pairing. Unencrypted older values stay. */
export async function startOver() {
  await newDataKey();
  await run('readwrite', async (s) => {
    const left = {};
    for (const key of await reqP(s.getAllKeys())) {
      const v = await reqP(s.get(key));
      if (isSealed(v) || [MARK, 'pc_link', 'pc_sync_state'].includes(key)) await reqP(s.delete(key));
      else left[key] = v;
    }
    // the counter may be gone while its lists are still there: new ids must not collide with them
    const seq = { ...left.seq };
    for (const [name, list] of [['positions', left.positions], ['transactions', left.transactions], ['logs', left.sync_logs]]) {
      if (Array.isArray(list)) seq[name] = Math.max(seq[name] || 0, ...list.map((x) => Number(x.id) || 0));
    }
    if (Object.keys(seq).length) await reqP(s.put(seq, 'seq'));
  });
}

// Read-modify-write runs under a lock per key. The app and the background worker are two JS contexts on one database: Web Locks hold
// for both. Without them (an old WebView) the order is kept inside this context only.
const held = new Map();
function lock(key, opts, job) {
  if (globalThis.navigator?.locks) return navigator.locks.request(`kv:${key}`, opts, job);
  const before = held.get(key);
  if (before && opts.ifAvailable) return Promise.resolve(null).then(job);
  const next = (async () => { await before; return job({}); })();
  const over = next.catch(() => {}).then(() => { if (held.get(key) === over) held.delete(key); });
  held.set(key, over);
  return next;
}

export const kvUpdate = (key, def, fn) => lock(key, {}, async () => {
  const val = await fn(await kvGet(key, def));
  await kvSet(key, val);
  return val;
});

/** Replaces several keys at once: `make` reads what it needs with kvGet and returns { key: value }, undefined removes a key. All of it is
 * written in one transaction or nothing; a kvUpdate of one of `keys` runs completely before or after, in either JS context. */
export async function kvReplace(keys, make) {
  const job = async () => {
    const values = await make();
    const other = Object.keys(values).find((k) => !keys.includes(k));
    if (other) throw new Error(`kvReplace: ${other} is not locked`);      // i18n-ok
    await putAll(values);
  };
  // Waits for one lock only while it holds none: an update that needs a second key (a new id) can always finish
  for (let order = [...keys]; ;) {
    let busy = null;
    const take = (i) => (i === order.length ? job() : lock(order[i], i ? { ifAvailable: true } : {}, (got) => {
      if (got) return take(i + 1);
      busy = order[i];
      return null;
    }));
    await take(0);
    if (!busy) return;
    order = [busy, ...order.filter((k) => k !== busy)];
  }
}

/* ---------------------------------------------------------------- settings */

export const getSettings = () => kvGet('settings', {});
export async function getSetting(key, def = null) {
  const s = await getSettings();
  return s[key] ?? def;
}
export const setSetting = (key, value) => kvUpdate('settings', {}, (s) => ({ ...s, [key]: value == null ? value : String(value) }));
export const setSettings = (obj) => kvUpdate('settings', {}, (s) => ({ ...s, ...Object.fromEntries(Object.entries(obj).map(([k, v]) => [k, v == null ? v : String(v)])) }));

/** Only inside the update of its list: an import in between would bring the same id. */
async function nextId(name) {
  let id;
  await kvUpdate('seq', {}, (s) => { id = (s[name] || 0) + 1; return { ...s, [name]: id }; });
  return id;
}

/* ---------------------------------------------------------------- positions */

// A day change that implies a previous close off by more than a factor of 2 comes from bad quote data
// (e.g. a stale listing), never from a real market move: show it as unchanged instead of a huge loss.
const sane = (p) => {
  const cp = Number(p.current_price) || 0, amt = Number(p.day_change_amount) || 0, prev = cp - amt;
  return !amt || (prev > 0 && cp / prev > 0.5 && cp / prev < 2) ? p : { ...p, day_change_amount: 0, day_change_percent: 0 };
};

export async function getPositions(broker = null) {
  const all = await kvGet('positions', []);
  return all.filter((p) => !broker || p.broker === broker).map(sane).sort((a, b) => a.name.localeCompare(b.name));
}

export async function savePosition(pos) {
  const now = new Date().toISOString();
  return kvUpdate('positions', [], async (list) => {
    const i = list.findIndex((p) => (p.isin === pos.isin && p.broker === pos.broker) || (pos.id != null && p.id === pos.id));
    if (i >= 0) {
      const old = list[i];
      list[i] = {
        ...Object.fromEntries(Object.entries(old).filter(([k]) => !k.startsWith('orig_'))), ...pos, id: old.id,
        current_price: pos.current_price ?? old.current_price,
        day_change_percent: pos.day_change_percent ?? old.day_change_percent,
        day_change_amount: pos.day_change_amount ?? old.day_change_amount,
        updated_at: now,
      };
    } else {
      list.push({ currency: 'EUR', wkn: '', ...pos, id: pos.id ?? (await nextId('positions')), updated_at: now });
    }
    return list;
  });
}

export const updatePositionPrices = (isin, current_price, day_change_percent, day_change_amount) =>
  kvUpdate('positions', [], (list) => list.map((p) => (p.isin === isin
    ? { ...p, current_price, day_change_percent, day_change_amount, updated_at: new Date().toISOString(), priced_at: Date.now() } : p)));

export const deletePosition = (id) => kvUpdate('positions', [], (list) => list.filter((p) => p.id !== Number(id)));

export const clearAllPositions = () => kvReplace(['positions', 'transactions'], () => ({ positions: [], transactions: [] }));

/* ---------------------------------------------------------------- transactions */

export const txDateKey = (d) => {
  if (d && d.includes('.')) {
    const [dd, mm, yy] = d.trim().split('.');
    return `${yy}-${mm}-${dd}`;
  }
  return (d || '').slice(0, 10);
};

// Newest first. `limit = null` gives every booking, which anything that calculates needs.
export async function getTransactions(broker = null, limit = 500) {
  const all = await kvGet('transactions', []);
  return all
    .filter((t) => !broker || t.broker === broker)
    .sort((a, b) => (txDateKey(b.date).localeCompare(txDateKey(a.date))) || b.id - a.id)
    .slice(0, limit ?? undefined);
}

export async function addTransaction(tx) {
  tx = { taxes: 0, order_no: null, fees: 0, source_file: null, ...tx };
  return kvUpdate('transactions', [], async (list) => {
    let ex = tx.order_no ? list.find((t) => t.broker === tx.broker && t.order_no === tx.order_no && t.isin === tx.isin) : null;
    if (!ex) {
      ex = list.find((t) => t.broker === tx.broker && t.isin === tx.isin && t.type === tx.type && t.shares === tx.shares && t.date === tx.date && !t.order_no);
      if (ex && !(tx.price > 0)) return list;
    }
    if (ex) {
      for (const k of Object.keys(ex)) if (k.startsWith('orig_')) delete ex[k]; // amounts in another currency, see ORIG in converted.js
      Object.assign(ex, Object.fromEntries(Object.entries(tx).filter(([k]) => k.startsWith('orig_'))), { name: tx.name, shares: tx.shares, price: tx.price, total_amount: tx.total_amount, fees: tx.fees, taxes: tx.taxes,
        order_no: tx.order_no ?? ex.order_no, date: tx.date, source_file: tx.source_file });
      return list;
    }
    list.push({ ...tx, id: await nextId('transactions'), created_at: new Date().toISOString() });
    return list;
  });
}

/* ---------------------------------------------------------------- sync logs */

export async function logSync(broker, status, message = '') {
  return kvUpdate('sync_logs', [], async (l) => [...l, { id: await nextId('logs'), broker, status, message, timestamp: new Date().toISOString() }].slice(-200));
}
export const getLatestSyncLogs = async (limit = 20) => (await kvGet('sync_logs', [])).slice(-limit).reverse();
