import { useState } from 'react';
import { put, useData } from './cache';
import { flushStorage } from './storage';
import { Placeholder } from './Placeholder';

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
    if (!res.ok) return setProblem(next.detail || 'Speichern ging nicht.');
    // the old name is no longer accepted: move to the new one at once
    if (body.host && location.hostname !== 'localhost' && location.hostname !== next.active && location.port === String(next.port)) return location.replace(next.url);
    put('/api/app', next);
    setHost(null);
  };

  return (
    <Card title="Adresse und Fenster">
      {!data ? (error ? <p className="text-sm text-slate-500">Nicht erreichbar.</p> : <Placeholder h={160} />) : (
        <div className="space-y-3 text-sm">
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); save({ host: host ?? data.host }); }}>
            <span className="text-slate-500">http://</span>
            <input aria-label="Name in der Adresse" className="flex-1 min-w-40 rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5" value={host ?? data.host} onChange={(e) => setHost(e.target.value)} />
            <span className="text-slate-500">:{data.port}</span>
            <button className={choice(false)}>Speichern</button>
          </form>
          {problem && <p className="text-rose-300">{problem}</p>}
          {data.active !== data.host && <p className="text-amber-300">„{data.host}“ zeigt nicht auf diesen Rechner, darum gilt gerade localhost.</p>}
          <p className="text-xs text-slate-500">
            Namen auf <code>.localhost</code> gehen ohne Einrichtung. Andere brauchen vorher die Zeile <code>127.0.0.1 name</code> in <code>/etc/hosts</code>.
            Der Port :{data.port} bleibt in der Adresse, ohne Administratorrechte lässt er sich nicht weglassen. <code>localhost:{data.port}</code> geht immer.
          </p>
          <div className="flex flex-wrap gap-2">
            {[['app', 'Eigenes Fenster'], ['browser', 'Standardbrowser']].map(([k, l]) => (
              <button key={k} type="button" aria-pressed={data.window === k} onClick={() => save({ window: k })} className={choice(data.window === k)}>{l}</button>
            ))}
          </div>
          <p className="text-xs text-slate-500">
            {data.browser ? `Das eigene Fenster ohne Adressleiste nutzt ${data.browser}.` : 'Für ein eigenes Fenster ist ein Chromium-artiger Browser nötig, keiner gefunden.'} Gilt beim nächsten Start aus dem Menü.
          </p>
        </div>
      )}
    </Card>
  );
}
