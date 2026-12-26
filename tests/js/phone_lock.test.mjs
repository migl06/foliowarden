// The password on the phone (frontend/src/local/lock.js) with a stand-in for AppLock.java. Run by tests/test_phone_lock.py, which also
// passes texts and what the PC makes of them: PHONE_LOCK_CASES = [[language, text, wanted], ...].
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';

const calls = [];
globalThis.phone = { native: true, lock: null, calls };
const net = `export let isNative = globalThis.phone.native; export const realFetch = async (url, init) => { globalThis.phone.calls.push(['ntfy', JSON.parse(init.body)]); return { ok: true }; };
  const call = (name) => async (args) => { globalThis.phone.calls.push([name, args]); return globalThis.phone[name]?.(args) ?? {}; };
  export const Native = { appLock: (args) => globalThis.phone.lock(args), appLockBiometric: call('biometric'), appLockForget: call('forget'), notify: call('notify') };`;
const db = `export const getSettings = async () => ({ ntfy_topic: 'test' }); export const kvGet = async () => null, kvUpdate = async () => {}, setSetting = async () => {};`;
registerHooks({
  resolve(spec, context, next) {
    if (spec === './net' || spec === './db') return { url: `stub:${spec.slice(2)}${new URL(context.parentURL).search}`, shortCircuit: true };
    if (!spec.startsWith('.') || /\.\w+(\?|$)/.test(spec)) return next(spec, context);
    return next(`${spec}.js${new URL(context.parentURL).search}`, context);
  },
  load(url, context, next) {
    if (url.startsWith('stub:')) return { format: 'module', source: url.includes('net') ? net : db, shortCircuit: true };
    return next(url, /\/frontend\/.*\.js(\?|$)/.test(url) ? { ...context, format: 'module' } : context);
  },
});
const L = await import('../../frontend/src/local/lock.js?phone');
const N = await import('../../frontend/src/local/notify.js?phone');
phone.native = false;
const browser = await import('../../frontend/src/local/lock.js?browser');
const view = (on, locked = false) => ({ view: { on, locked, minutes: 5, remaining: 300 } });

test('the same numbers disappear as on the PC', () => {
  for (const [lang, text, wanted] of JSON.parse(process.env.PHONE_LOCK_CASES || '[]')) assert.equal(L.hideAmounts(text, lang), wanted, `${lang}: ${text}`);
  assert.equal(L.hideAmounts('Kurs 1.234,56 €, +2,1 %', 'de'), 'Kurs ••• €, +2,1 %');
});

test('notifications and ntfy name amounts only without a password', async () => {
  for (const [lock, wanted] of [[async () => view(false), 'Wert 1.240,00 €'], [async () => view(true), 'Wert ••• €'], [async () => { throw new Error('no answer'); }, 'Wert ••• €']]) {
    phone.lock = lock;
    calls.length = 0;
    await N.showNotification(1, 'Alarm 5,00', 'Wert 1.240,00 €', true);
    await N.sendNtfy('Alarm 5,00', 'Wert 1.240,00 €');
    assert.equal(calls[0][1].body, wanted);
    assert.equal(calls[1][1].message, wanted);
    assert.equal(calls[0][1].title === 'Alarm 5,00', wanted.includes('1.240'));
  }
});

test('the background run asks its own bridge', async () => {
  const shown = [];
  globalThis.window = { DepotBg: { lockOn: () => true, notify: (...a) => shown.push(a) } };
  await N.showNotification(1, 'Alarm', 'Wert 1.240,00 €', true);
  delete globalThis.window;
  assert.equal(shown[0][2], 'Wert ••• €');
});

test('refusals become the texts of the PC version', async () => {
  phone.lock = async () => ({ error: 'wrong', seconds: 0 });
  await assert.rejects(L.run('login', { password: 'x' }), { status: 403 });
  phone.lock = async () => ({ error: 'wait', seconds: 20 });
  await assert.rejects(L.run('login', { password: 'x' }), (e) => e.status === 429 && e.message.includes('20'));
  phone.lock = async () => ({ error: 'length', seconds: 6 });
  await assert.rejects(L.run('on', { password: 'x' }), (e) => e.status === 400 && e.message.includes('6'));
  await assert.rejects(L.run('constructor', {}), { status: 404 });
});

test('biometric: opening sends no "use", the answer comes along', async () => {
  calls.length = 0;
  phone.biometric = () => ({ answer: 'no', ...view(true, true) });
  const r = await L.run('biometric', {});
  assert.equal(r.answer, 'no');
  assert.equal(r.locked, true);
  assert.equal('use' in calls[0][1], false);
  await L.run('biometric', { use: true });
  assert.equal(calls[1][1].use, true);
});

test('no lock for this engine in a browser', async () => {
  assert.deepEqual(await browser.state(), { on: false, locked: false });
  await assert.rejects(browser.run('on', { password: 'geheim1' }), { status: 404 });
  assert.equal(browser.fetching(true), undefined);
});
