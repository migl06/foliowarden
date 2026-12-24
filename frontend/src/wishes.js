// The one store of dashboard wishes (PC only).
import { useSyncExternalStore } from 'react';
import { post } from './KiCards';
import { proposalStore } from './proposal.js';
import { t } from './i18n';

const send = async (body, signal) => {
  const r = await fetch('/api/ki/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : t('kidash.no_answer'));
  return d;
};

export const wishes = proposalStore(send, (request) => post('/api/ki/cancel', { request }).catch(() => {}));
export const useWishes = () => { useSyncExternalStore(wishes.subscribe, wishes.version); return wishes; };

// closing the page would lose a proposal without a word
window.addEventListener('beforeunload', (e) => { if (wishes.pending().length) { e.preventDefault(); e.returnValue = ''; } });
