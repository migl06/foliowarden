import { useState } from 'react';
import { put, useData } from './cache';
import { flushStorage } from './storage';
import { Placeholder } from './Placeholder';
import { t } from './i18n';
import { Rich } from './lang';

const choice = (on) => `px-3 py-1.5 rounded-lg text-sm border ${on ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`;

/** Address and window of the app on the PC. */
export default function AppCard({ Card }) {
  const { data, error } = useData('/api/app');
  const [host, setHost] = useState(null);
  const [problem, setProblem] = useState('');

  const save = async (body) => {
    setProblem('');
    await flushStorage(); // while this address is still accepted
    const res = await fetch('/api/app', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    const next = await res.json().catch(() => ({}));
    if (!res.ok) return setProblem(next.detail || t('common.save_failed'));
    // the old name is no longer accepted: move to the new one at once
    if (body.host && location.hostname !== 'localhost' && location.hostname !== next.active && location.port === String(next.port)) return location.replace(next.url);
    put('/api/app', next);
    setHost(null);
  };

  return (
    <Card title={t('appcard.title')}>
      {!data ? (error ? <p className="text-sm text-slate-500">{t('appcard.unreachable')}</p> : <Placeholder h={160} />) : (
        <div className="space-y-3 text-sm">
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); save({ host: host ?? data.host }); }}>
            <span className="text-slate-500">http://</span>
            <input aria-label={t('appcard.name')} className="flex-1 min-w-40 rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5" value={host ?? data.host} onChange={(e) => setHost(e.target.value)} />
            <span className="text-slate-500">:{data.port}</span>
            <button className={choice(false)}>{t('common.save')}</button>
          </form>
          {problem && <p className="text-rose-300">{problem}</p>}
          {data.active !== data.host && <p className="text-amber-300">{t('appcard.not_here', { host: data.host })}</p>}
          <p className="text-xs text-slate-500"><Rich k="appcard.names" vars={{ port: data.port }} /></p>
          <div className="flex flex-wrap gap-2">
            {[['app', t('appcard.own_window')], ['browser', t('appcard.browser')]].map(([k, l]) => (
              <button key={k} type="button" aria-pressed={data.window === k} onClick={() => save({ window: k })} className={choice(data.window === k)}>{l}</button>
            ))}
          </div>
          <p className="text-xs text-slate-500">{data.browser ? t('appcard.window_uses', { browser: data.browser }) : t('appcard.no_browser')}</p>
        </div>
      )}
    </Card>
  );
}
