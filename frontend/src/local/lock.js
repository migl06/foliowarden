// The optional password on the phone (port of the routes in backend/applock.py). AppLock.java keeps it and decides; here are the
// routes /api/lock and what stays out of notifications. In a browser on the PC there is no lock for this engine.
import { Native, isNative } from './net';
import { getLang, t } from '../i18n';

export class LockError extends Error {
  constructor(status, text) { super(text); this.status = status; }
}

const STATUS = { wrong: 403, wait: 429, is_on: 409, is_off: 409, locked: 401 };
const texts = {
  wrong: () => t('lock.wrong'), wait: (n) => t('lock.wait', { n }), length: (n) => t('lock.length', { n }), is_on: () => t('lock.is_on'), is_off: () => t('lock.is_off'),
  locked: () => t('lock.locked'), key_lost: () => t('lock.phone_key_lost'), key_unavailable: () => t('phone_key.unavailable_title'),
};

function view(r) {
  if (r.error) throw new LockError(STATUS[r.error] || 400, (texts[r.error] || (() => t('common.failed')))(r.seconds));
  return { ...r.view, phone: true, code: false };
}
const ask = async (action, args = {}) => view(await Native.appLock({ action, ...args }));

export const state = async () => (isNative ? ask('state') : { on: false, locked: false });

const ROUTES = {
  login: (b) => ask('login', { password: b.password }),
  on: (b) => ask('on', { password: b.password }),
  off: (b) => ask('off', { password: b.password }),
  password: (b) => ask('password', { old: b.old, password: b.password }),
  minutes: (b) => ask('minutes', { minutes: b.minutes }),
  activity: () => ask('activity'),
  now: () => ask('now'),
  /** Opens the app; with use the setting is changed, and Android asks once before it is on. */
  async biometric(b) {
    const r = await Native.appLockBiometric({ title: b.use ? t('lock.biometric') : t('lock.title'), cancel: b.use ? t('common.cancel') : t('lock.use_password'),
      ...(b.use == null ? {} : { use: b.use }) });
    return { ...view(r), answer: r.answer };
  },
  async forget() {
    await Native.appLockForget();
    return { on: false };
  },
};

export const run = async (name, b) => {
  if (!isNative || !Object.hasOwn(ROUTES, name)) throw new LockError(404, t('common.failed'));
  return ROUTES[name](b);
};

/** A fetch from a broker begins, stores its result or ends: it is not cut off in the middle. */
export const fetching = (busy) => (isNative ? Native.appLock({ action: busy ? 'fetch' : 'fetched' }).catch(() => {}) : undefined);

/* ---------------------------------------------------------------- notifications (port of hide_amounts) */

const PLAIN = String.raw`\d+(?:[.,'’]\d+)*`;
const NUMBER = new RegExp(String.raw`\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|` + PLAIN, 'g');
const KEPT = new RegExp(String.raw`\d{4}-\d\d-\d\d(?!\d)|\d\d[./]\d\d[./]\d{4}(?!\d)|\d\d/\d\d(?![\d/])|\d\d?:\d\d(?!\d)|${PLAIN}(?=[ \u00a0\u202f]*%)`, 'y');
const KEPT_DE = /[0-3]\d\.[01]\d\.(?!\d)/y;      // 05.11. in German only, elsewhere it could be an amount
const at = (re, text, i) => { re.lastIndex = i; return re.exec(text)?.[0]; };

/** Every number but percentages, dates and times becomes dots. */
export function hideAmounts(value, lang = getLang()) {
  const text = String(value ?? '');
  let out = '', i = 0;
  for (;;) {
    NUMBER.lastIndex = i;
    const found = NUMBER.exec(text);
    if (!found) return out + text.slice(i);
    const kept = at(KEPT, text, found.index) || (lang === 'de' && at(KEPT_DE, text, found.index));
    out += text.slice(i, found.index) + (kept || '•••');
    i = found.index + (kept || found[0]).length;
  }
}

/** Text as it may appear outside the app. */
export async function outside(...parts) {
  let on = isNative;
  try {
    if (typeof window !== 'undefined' && window.DepotBg) on = window.DepotBg.lockOn();
    else if (isNative) on = (await state()).on;
  } catch { on = true; }      // not known: rather without
  return on ? parts.map((p) => hideAmounts(p)) : parts;
}
