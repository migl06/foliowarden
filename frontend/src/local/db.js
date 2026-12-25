// On-device storage (IndexedDB key/value) plus the data-access functions the old SQLite layer offered.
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
    let out;
    Promise.resolve(fn(s)).then((v) => { out = v; });
    t.oncomplete = () => resolve(out);
    t.onerror = () => reject(t.error);
    t.onabort = () => reject(t.error);
  }));
}
const reqP = (r) => new Promise((resolve, reject) => { r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });

export const kvGet = async (key, def = null) => {
  const v = await run('readonly', (s) => reqP(s.get(key)));
  return v === undefined ? def : v;
};
export const kvSet = (key, value) => run('readwrite', (s) => reqP(s.put(value, key)));
export const kvDel = (key) => run('readwrite', (s) => reqP(s.delete(key)));
export const kvKeys = async (prefix = '') => {
  const keys = await run('readonly', (s) => reqP(s.getAllKeys()));
  return keys.filter((k) => String(k).startsWith(prefix));
};

// Serialise read-modify-write updates per key inside this JS context
const locks = new Map();
export async function kvUpdate(key, def, fn) {
  const prev = locks.get(key) || Promise.resolve();
  const next = prev.then(async () => {
    const cur = await kvGet(key, def);
    const val = await fn(cur);
    await kvSet(key, val);
    return val;
  });
  locks.set(key, next.catch(() => {}));
  return next;
}

/* ---------------------------------------------------------------- settings */

export const getSettings = () => kvGet('settings', {});
export async function getSetting(key, def = null) {
  const s = await getSettings();
  return s[key] ?? def;
}
export const setSetting = (key, value) => kvUpdate('settings', {}, (s) => ({ ...s, [key]: value == null ? value : String(value) }));
export const setSettings = (obj) => kvUpdate('settings', {}, (s) => ({ ...s, ...Object.fromEntries(Object.entries(obj).map(([k, v]) => [k, v == null ? v : String(v)])) }));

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
  const id = pos.id ?? (await nextId('positions'));
  return kvUpdate('positions', [], (list) => {
    const i = list.findIndex((p) => (p.isin === pos.isin && p.broker === pos.broker) || (pos.id != null && p.id === pos.id));
    if (i >= 0) {
      const old = list[i];
      list[i] = {
        ...old, ...pos, id: old.id,
        current_price: pos.current_price ?? old.current_price,
        day_change_percent: pos.day_change_percent ?? old.day_change_percent,
        day_change_amount: pos.day_change_amount ?? old.day_change_amount,
        updated_at: now,
      };
    } else {
      list.push({ currency: 'EUR', wkn: '', ...pos, id, updated_at: now });
    }
    return list;
  });
}

export const updatePositionPrices = (isin, current_price, day_change_percent, day_change_amount) =>
  kvUpdate('positions', [], (list) => list.map((p) => (p.isin === isin
    ? { ...p, current_price, day_change_percent, day_change_amount, updated_at: new Date().toISOString(), priced_at: Date.now() } : p)));

export const deletePosition = (id) => kvUpdate('positions', [], (list) => list.filter((p) => p.id !== Number(id)));

export async function clearAllPositions() {
  await kvSet('positions', []);
  await kvSet('transactions', []);
}

/* ---------------------------------------------------------------- transactions */

export const txDateKey = (d) => {
  if (d && d.includes('.')) {
    const [dd, mm, yy] = d.trim().split('.');
    return `${yy}-${mm}-${dd}`;
  }
  return (d || '').slice(0, 10);
};

export async function getTransactions(broker = null, limit = 500) {
  const all = await kvGet('transactions', []);
  return all
    .filter((t) => !broker || t.broker === broker)
    .sort((a, b) => (txDateKey(b.date).localeCompare(txDateKey(a.date))) || b.id - a.id)
    .slice(0, limit);
}

export async function addTransaction(tx) {
  tx = { taxes: 0, order_no: null, fees: 0, source_file: null, ...tx };
  const newId = await nextId('transactions');
  return kvUpdate('transactions', [], (list) => {
    let ex = tx.order_no ? list.find((t) => t.broker === tx.broker && t.order_no === tx.order_no && t.isin === tx.isin) : null;
    if (!ex) {
      ex = list.find((t) => t.broker === tx.broker && t.isin === tx.isin && t.type === tx.type && t.shares === tx.shares && t.date === tx.date && !t.order_no);
      if (ex && !(tx.price > 0)) return list;
    }
    if (ex) {
      Object.assign(ex, { name: tx.name, shares: tx.shares, price: tx.price, total_amount: tx.total_amount, fees: tx.fees, taxes: tx.taxes,
        order_no: tx.order_no ?? ex.order_no, date: tx.date, source_file: tx.source_file });
      return list;
    }
    list.push({ ...tx, id: newId, created_at: new Date().toISOString() });
    return list;
  });
}

/* ---------------------------------------------------------------- sync logs */

export async function logSync(broker, status, message = '') {
  const id = await nextId('logs');
  return kvUpdate('sync_logs', [], (l) => [...l, { id, broker, status, message, timestamp: new Date().toISOString() }].slice(-200));
}
export const getLatestSyncLogs = async (limit = 20) => (await kvGet('sync_logs', [])).slice(-limit).reverse();
