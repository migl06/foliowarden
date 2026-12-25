// The fetches of the installed plugins: one at a time, going on while other tabs are open. Brokers.jsx shows them.
import { useSyncExternalStore } from 'react';
import { invalidate, load } from '../cache';
import { getLang, msg, t, tx } from '../i18n';
import { runPlugin } from './sandbox';

let state = { id: null, status: 'idle' };   // id, name, status (idle | busy | done | error), message, progress, form
const listeners = new Set();
const set = (changes) => { state = { ...state, ...changes }; listeners.forEach((f) => f()); };
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };
export const useFetchState = () => useSyncExternalStore(subscribe, () => state);

const post = async (path, body = {}) => {
  const r = await fetch(`/api/plugins/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || t('common.error_status', { status: r.status }));
  return d;
};
export const installPlugin = (id) => post(`${id}/install`).finally(() => load('/api/plugins').catch(() => {}));
export const removePlugin = (id) => post(`${id}/remove`).finally(() => load('/api/plugins').catch(() => {}));

const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const words = (v) => (v && typeof v === 'object' ? v[getLang()] || v.en || '' : String(v ?? ''));
const remembered = (id, name) => `depot.plugin.${id}.${name}`;

/** A form as the plugin asked for it, cut down to what the app shows. Secrets are never remembered. */
function formOf(id, form) {
  const fields = (form?.fields || []).slice(0, 6).map((f) => {
    const type = ['text', 'tel', 'password', 'code', 'date'].includes(f.type) ? f.type : 'text';
    const keep = !!f.remember && !['password', 'code'].includes(type);
    return { name: String(f.name), label: words(f.label), hint: words(f.hint), type, keep, value: (keep && localStorage.getItem(remembered(id, f.name))) || String(f.value ?? '') };
  });
  return { title: words(form?.title), note: words(form?.note), fields };
}

let abort = null;

export async function fetchDepot(plugin) {
  if (state.status === 'busy') return;
  const { id, name } = plugin;
  const control = new AbortController();
  abort = control;
  set({ id, name, status: 'busy', message: msg('plug.starting'), progress: 5, form: null });
  let token = null;
  try {
    const { code } = await fetch(`/api/plugins/${id}/code`).then(async (r) => { const d = await r.json(); if (!r.ok) throw new Error(d.detail); return d; });
    const start = await post(`${id}/start`);
    token = start.token;
    const step = async (what, args = {}) => (await post(`run/${token}/step/${what}`, args)).result;
    const ask = (form) => new Promise((resolve, reject) => {
      const shown = formOf(id, form);
      const cancelled = () => reject(new Error('cancelled'));
      control.signal.addEventListener('abort', cancelled, { once: true });
      set({ form: { ...shown, answer: (values) => {
        control.signal.removeEventListener('abort', cancelled);
        shown.fields.filter((f) => f.keep).forEach((f) => localStorage.setItem(remembered(id, f.name), values[f.name]));
        set({ form: null });
        resolve(values);
      } } });
    });
    const steps = {
      status: (message, progress) => set({ message: String(message).slice(0, 300), ...(Number.isFinite(progress) ? { progress: Math.max(0, Math.min(100, progress)) } : {}) }),
      ask,
      open: (url, o = {}) => step('open', { url, visible: !!o?.visible, title: words(o?.title), button: !!o?.button }),
      load: (url) => step('load', { url }),
      eval: (script) => step('eval', { script }),
      fill: (selector, value) => step('fill', { selector, value }),
      click: (selector) => step('click', { selector }),
      find: (selector) => step('find', { selector }),
      document: (url, title) => step('document', { url, name: title }),
      pressed: () => step('pressed'),
      // the bank's own interface: the app waits for the approval or asks for the TAN
      fints: async ({ url, blz, bic, user, pin }) => {
        await step('fints_start', { url, blz, bic, user, pin });
        for (;;) {
          await pause(1000);
          const s = await step('fints_state');
          if (s.status === 'done') return { holdings: s.holdings };
          if (s.status === 'error') return { error: s.error, accounts: s.accounts };
          if (s.status === 'approve') set({ message: msg('plug.approve', { name }), progress: 45 });
          if (s.status === 'tan') {
            const { code: tan } = await ask({ title: name, note: s.prompt, fields: [{ name: 'code', type: 'code', label: t('sync.tan_code') }] });
            await step('fints_state', { code: tan });
          }
        }
      },
    };
    const result = await runPlugin(code, { lang: getLang(), platform: start.platform }, steps, control.signal);
    set({ message: msg('sync_state.saving'), progress: 92 });
    const { message } = await post(`run/${token}/finish`, { positions: result.positions || [], transactions: result.transactions || [] });
    token = null;
    set({ status: 'done', message, progress: 100 });
    invalidate();
    load('/api/plugins').catch(() => {});
  } catch (e) {
    const cancelled = control.signal.aborted || e.message === 'cancelled';
    set({ status: cancelled ? 'idle' : 'error', message: cancelled ? null : e.message, form: null });
  } finally {
    if (token) post(`run/${token}/end`).catch(() => {});
    if (abort === control) abort = null;
  }
}

export const cancelFetch = () => abort?.abort();
export const statusText = (m) => (typeof m === 'string' ? m : tx(m));
