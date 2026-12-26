// Encryption of the values in IndexedDB on the phone (AES-256-GCM). The key comes once per start from the native side, where the
// Android Keystore protects it (DataKey.java). In a browser on the PC there is no such key and values stay as they are.
import { Native, isNative } from './net';
import { t } from '../i18n';

const bridge = () => (typeof window === 'undefined' ? null : window.DepotBg);
export const onPhone = () => isNative || !!bridge();

/** problem: 'lost' = the key is gone for good, 'unavailable' = the phone's key store does not answer. */
export class DataKeyError extends Error {
  constructor(problem) { super(t(problem === 'lost' ? 'phone_key.lost_title' : 'phone_key.unavailable_title')); this.problem = problem; }
}

let opened = null;

/** { id, key } of this phone. A failure is not remembered, the next call asks again. */
export function dataKey() {
  opened ??= (async () => {
    const r = bridge() ? JSON.parse(bridge().dataKey()) : await Native.dataKey();
    if (!r.key) throw new DataKeyError(r.problem || 'unavailable');
    const raw = Uint8Array.from(atob(r.key), (c) => c.charCodeAt(0));
    return { id: r.id, key: await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']) };
  })().catch((e) => {
    opened = null;
    throw e instanceof DataKeyError ? e : new DataKeyError('unavailable');
  });
  return opened;
}

export async function newDataKey() {
  await Native.resetDataKey();
  opened = null;
}

export const isSealed = (v) => v?.fw_sealed === 1 && v.data instanceof ArrayBuffer;
const cipher = (name, iv) => ({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(`kv:${name}`) });   // a value does not open under another name

/** The value is read before the first await: later changes by the caller do not matter, as with IndexedDB itself. */
export async function seal(name, value) {
  const text = JSON.stringify({ v: value });
  const { id, key } = await dataKey();
  const iv = crypto.getRandomValues(new Uint8Array(12));
  return { fw_sealed: 1, id, iv, data: await crypto.subtle.encrypt(cipher(name, iv), key, new TextEncoder().encode(text)) };
}

export async function unseal(name, box) {
  const { id, key } = await dataKey();
  if (box.id !== id) throw new DataKeyError('lost');
  return JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt(cipher(name, box.iv), key, box.data))).v;
}
