// What could not be saved, quietly above the page.
import { useEffect, useState } from 'react';
import { onSendError } from './send.js';
import { t } from './i18n';

const SHOWN_MS = 8000;

export function SaveNotice({ boards }) {
  const [error, setError] = useState(null);
  useEffect(() => onSendError((text) => setError({ text })), []);
  useEffect(() => {
    if (!error) return undefined;
    const timer = setTimeout(() => setError(null), SHOWN_MS);
    return () => clearTimeout(timer);
  }, [error]);
  const lines = [error && t('save.failed', { x: error.text }), boards.refused && t('save.refused', { x: boards.refused }), boards.failing && t('save.retrying')].filter(Boolean);
  return (
    <div role="status" className="pointer-events-none fixed inset-x-3 top-[calc(4.5rem+env(safe-area-inset-top))] z-[45] flex flex-col items-center gap-1.5">
      {lines.map((line) => <p key={line} data-save-notice className="max-w-md break-words rounded-xl border border-amber-500/40 bg-slate-900/95 px-3 py-2 text-xs text-amber-100 shadow-lg">{line}</p>)}
    </div>
  );
}
