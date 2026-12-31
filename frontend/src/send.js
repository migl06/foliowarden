// Every change goes through here: the status is checked and a refusal comes with the server's own words.
import { t } from './i18n.js';

export class SendError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;   // 0: nothing answered
  }
}

/** The answer of the server, or a SendError. `body` is sent as JSON; a string is taken as it is. */
export async function send(url, body, { method = 'POST', ...init } = {}) {
  let res;
  try {
    res = await fetch(url, { method, ...init,
      ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: typeof body === 'string' ? body : JSON.stringify(body) }) });
  } catch { throw new SendError(t('common.save_error'), 0); }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new SendError(typeof data?.detail === 'string' && data.detail ? data.detail : t('common.error_status', { status: res.status }), res.status);
  return data ?? {};
}

const listeners = new Set();
export const onSendError = (f) => { listeners.add(f); return () => listeners.delete(f); };

/** For actions without a place for an error of their own: shows it (SaveNotice) and says whether it worked. */
export async function attempt(change) {
  try {
    await change();
    return true;
  } catch (e) {
    listeners.forEach((f) => f(e.message));
    return false;
  }
}
