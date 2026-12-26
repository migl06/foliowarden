// The phone app instead of its normal pages while the key of its data cannot be opened (local/vault.js).
import { useState } from 'react';
import { startOver } from './local/db';
import { t } from './i18n';

export default function DataLocked({ problem }) {
  const [asked, setAsked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const lost = problem === 'lost';
  const begin = async () => {
    setBusy(true);
    try {
      await startOver();
      location.reload();
    } catch {
      setError(t('phone_key.failed'));
      setBusy(false);
    }
  };
  const button = 'w-full rounded-xl px-4 py-3 text-sm font-semibold disabled:opacity-50';
  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <div className="max-w-md w-full space-y-4">
        <h1 className="text-xl font-bold">{t(lost ? 'phone_key.lost_title' : 'phone_key.unavailable_title')}</h1>
        <p className="text-sm text-slate-300">{t(lost ? 'phone_key.lost' : 'phone_key.unavailable')}</p>
        <button className={`${button} bg-emerald-600 text-white`} disabled={busy} onClick={() => location.reload()}>{t('phone_key.retry')}</button>
        {lost && !asked && <button className={`${button} bg-slate-800 text-slate-200`} onClick={() => setAsked(true)}>{t('phone_key.start_over')}</button>}
        {lost && asked && (
          <div className="rounded-xl border border-rose-500/40 p-4 space-y-3">
            <p className="text-sm text-slate-300">{t('phone_key.confirm')}</p>
            <button className={`${button} bg-rose-600 text-white`} disabled={busy} onClick={begin}>{t('phone_key.confirm_button')}</button>
            <button className={`${button} bg-slate-800 text-slate-200`} disabled={busy} onClick={() => setAsked(false)}>{t('common.cancel')}</button>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-rose-400">{error}</p>}
      </div>
    </main>
  );
}
