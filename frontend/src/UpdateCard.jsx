import { useState } from 'react';
import { put, useData } from './cache';
import { Placeholder } from './Placeholder';
import { t } from './i18n';
import { send } from './send';

/** The installed version and, on request, whether there is a newer one. */
export default function UpdateCard({ Card }) {
  const { data, error } = useData('/api/update');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  const change = async (url, body) => {
    setBusy(true);
    setProblem('');
    try { put('/api/update', await send(url, body)); } catch (e) { setProblem(e.message); }
    setBusy(false);
  };

  return (
    <Card title={t('update.title')}>
      {!data ? (error ? <p className="text-sm text-slate-500">{t('appcard.unreachable')}</p> : <Placeholder h={120} />) : (
        <div className="space-y-3 text-sm">
          <p className="text-slate-300">{t('update.installed', { version: data.installed || '?' })}</p>
          {data.newer ? (
            <p data-update-newer className="text-sky-300">{t('update.newer', { version: data.latest })}{' '}
              <a href={data.url} target="_blank" rel="noreferrer" className="underline">{t('update.open')}</a></p>
          ) : data.status !== 'none' && <p className="text-slate-400">{t(data.status === 'current' ? 'update.current' : 'update.unknown')}</p>}
          <button type="button" disabled={busy} onClick={() => change('/api/update/check')}
            className="px-4 py-2.5 rounded-xl text-sm font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/25 disabled:opacity-50">{t(busy ? 'update.checking' : 'update.check')}</button>
          <label className="flex items-center gap-3 py-3 cursor-pointer">
            <input type="checkbox" role="switch" checked={data.weekly} disabled={busy} onChange={(e) => change('/api/update', { weekly: e.target.checked })} className="w-5 h-5 accent-sky-500 shrink-0" />
            <span>{t('update.weekly')}</span>
          </label>
          <p className="text-xs text-slate-500">{t('update.weekly_note')}</p>
          {problem && <p className="text-rose-300">{problem}</p>}
        </div>
      )}
    </Card>
  );
}
