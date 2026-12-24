import { useState } from 'react';
import { useData } from './cache';
import { Placeholder } from './Placeholder';
import { Send, RefreshCw, Loader2 } from 'lucide-react';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });

const GROUPS = [
  ['Dein Depot', [
    ['buy', 'Kaufsignale', 'Kaufkandidaten und überverkaufte Positionen im Aufwärtstrend.'],
    ['sell', 'Verkaufssignale', 'Gibt es zurzeit nicht: Der Backtest findet keinen verlässlichen Verkaufsgrund. Für eigene Verkaufsmarken gibt es Alarme.'],
    ['weight', 'Gewichtung zu hoch', 'Eine Position macht einen zu großen Teil des Depots aus.'],
    ['earnings', 'Quartalszahlen', 'Eine Aktie aus dem Depot legt bald Zahlen vor.', 'Tage vorher'],
    ['move', 'Starke Tagesbewegung', 'Eine Position bewegt sich viel stärker als üblich.', 'ab %'],
    ['market', 'Marktumfeld', 'Der Weltmarkt fällt unter seine 200-Tage-Linie.'],
    ['broker', 'Broker-Abruf nötig', 'Der letzte Abruf ist zu lange her.', 'nach Tagen'],
  ]],
  ['Alarme und KI', [
    ['alarms', 'Eigene Alarme', 'Deine Alarme aus der Watchlist.'],
    ['ki_done', 'Runde der KI fertig', 'Eine Runde der Simulation ist abgeschlossen.'],
    ['ki_failed', 'Runde der KI fehlgeschlagen', 'Eine Runde ist ausgefallen.'],
    ['safety', 'Datensicherheit', 'Die Warnung in der App ist immer an. Hier kommt sie zusätzlich auf diesen Wegen.'],
  ]],
];
const WAYS = [['app', 'In der App'], ['system', 'System'], ['ntfy', 'Handy (ntfy)']];
const ANALYSIS = ['buy', 'weight', 'earnings', 'move', 'market', 'broker'];
const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-sm text-slate-100';
const lbl = 'text-xs text-slate-400 flex flex-col gap-1';
const box = 'rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5';
const heading = 'text-[13px] font-semibold uppercase tracking-wider text-slate-400';
const button = 'px-3 py-2 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40 flex items-center gap-1.5';

function Switch({ on, disabled, label, onClick }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onClick}
      className={`relative shrink-0 w-11 h-6 rounded-full transition disabled:opacity-30 ${on ? 'bg-sky-500' : 'bg-slate-700'}`}>
      <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white transition-transform ${on ? 'translate-x-5' : ''}`} />
    </button>
  );
}

/** Saves on leaving the field; follows the stored value while nothing is typed. */
function Field({ value, onSave, className = '', ...props }) {
  const [edited, setEdited] = useState(null);
  return (
    <input {...props} className={`${inp} ${className}`} value={edited ?? value ?? ''} onChange={(e) => setEdited(e.target.value)}
      onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
      onBlur={async () => { if (edited != null && edited !== String(value ?? '')) await onSave(edited); setEdited(null); }} />
  );
}

export default function Notifications({ phone }) {
  const notify = useData('/api/notifications');
  const settings = useData('/api/alerts/settings');
  const [msg, setMsg] = useState(null);
  const [running, setRunning] = useState(false);
  const kinds = notify.data?.kinds, s = settings.data;

  if (!kinds || !s) {
    const error = notify.error || settings.error;
    return <Placeholder h={520} pending={!error} className={box}>{error ? 'Die Einstellungen konnten nicht geladen werden.' : 'Lade Einstellungen …'}</Placeholder>;
  }

  const say = (text) => { setMsg(text); setTimeout(() => setMsg(null), 4000); };
  const send = async (url, body) => {
    const r = await post(url, body);
    if (!r.ok) say('Fehler beim Speichern');
    window.dispatchEvent(new Event('depot:notify'));
  };
  const change = (kind, patch) => send('/api/notifications', { kinds: { [kind]: patch } });
  const store = (key, value) => send('/api/alerts/settings', { [key]: value });
  const on = Object.values(kinds).some((k) => k.on);
  const ntfy = Object.values(kinds).some((k) => k.on && k.ntfy);
  const analysis = ANALYSIS.some((k) => kinds[k].on);
  const test = async () => say((await post('/api/alerts/test').then((r) => r.json())).message);
  const analyse = async () => {
    setRunning(true);
    await post('/api/advisor/run');
    window.dispatchEvent(new Event('depot:notify'));
    setTimeout(() => setRunning(false), 1500);
  };

  const row = ([id, title, text, unit]) => {
    const k = kinds[id];
    return (
      <div key={id} className="py-3">
        <div className="flex items-start gap-3">
          <div className="min-w-0 mr-auto">
            <div className={`text-sm ${k ? 'text-slate-200' : 'text-slate-500'}`}>{title}</div>
            <div className="text-[11px] text-slate-500 leading-relaxed">{text}{phone && ['ki_done', 'ki_failed', 'safety'].includes(id) ? ' Wird vom PC gemeldet.' : ''}</div>
          </div>
          <Switch on={!!k?.on} disabled={!k} label={title} onClick={() => change(id, { on: !k.on })} />
        </div>
        {k?.on && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mt-2">
            {WAYS.filter(([way]) => id !== 'safety' || way !== 'app').map(([way, label]) => (
              <label key={way} className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer">
                <input type="checkbox" className="accent-sky-500" checked={k[way]} onChange={(e) => change(id, { [way]: e.target.checked })} />{label}
              </label>
            ))}
            {unit && (
              <label className="flex items-center gap-1.5 text-xs text-slate-400">{unit}
                <Field type="number" min="1" className="w-20" value={k.value} onSave={(v) => change(id, { value: Number(v) })} />
              </label>
            )}
            {id === 'weight' && (
              <label className="flex items-center gap-1.5 text-xs text-slate-400">ab %
                <Field type="number" min="5" max="100" className="w-20" value={s.alerts_max_weight} onSave={(v) => store('alerts_max_weight', v)} />
              </label>
            )}
          </div>
        )}
        {k?.on && id === 'weight' && !s.alerts_max_weight && <div className="text-[11px] text-amber-300 mt-1">Ohne Grenze wird nichts gemeldet.</div>}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-400 leading-relaxed">
        Von Haus aus ist alles aus. Schalte ein, was du erfahren willst, und wähle den Weg. Ist alles aus, gibt es keine Glocke, keine
        Einblendungen und keine Analyse im Hintergrund. Warnungen zur Datensicherheit zeigt die App immer.
      </p>
      {GROUPS.map(([title, rows]) => (
        <section key={title} className={box}>
          <h3 className={heading}>{title}</h3>
          <div className="divide-y divide-slate-800">{rows.map(row)}</div>
        </section>
      ))}

      {analysis && (
        <section className={`${box} space-y-3`}>
          <h3 className={heading}>Wann das Depot geprüft wird</h3>
          <div className="grid sm:grid-cols-2 gap-3">
            <label className={lbl}>Morgens um<Field type="time" value={s.alerts_morning_time} onSave={(v) => store('alerts_morning_time', v)} /></label>
            <label className={lbl}>Danach alle
              <select className={inp} value={s.alerts_interval_hours} onChange={(e) => store('alerts_interval_hours', e.target.value)}>
                {['1', '2', '3', '4', '6'].map((h) => <option key={h} value={h}>{h} Stunde{h === '1' ? '' : 'n'}</option>)}
              </select>
            </label>
            <label className={lbl}>Von<Field type="time" value={s.alerts_window_start} onSave={(v) => store('alerts_window_start', v)} /></label>
            <label className={lbl}>Bis<Field type="time" value={s.alerts_window_end} onSave={(v) => store('alerts_window_end', v)} /></label>
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input type="checkbox" className="accent-sky-500" checked={s.alerts_weekends === 'true'} onChange={(e) => store('alerts_weekends', e.target.checked)} />Auch am Wochenende
            </label>
            {kinds.buy.on && <label className={lbl}>Zusätzliche Kandidaten (Yahoo-Ticker, Komma)<Field placeholder="z. B. ADS.DE, CRM" value={s.watchlist_extra} onSave={(v) => store('watchlist_extra', v)} /></label>}
          </div>
          <button type="button" onClick={analyse} disabled={running} className={button}>
            {running ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}Jetzt analysieren
          </button>
        </section>
      )}

      {ntfy && (
        <section className={`${box} space-y-3`}>
          <h3 className={heading}>Handy über ntfy</h3>
          <p className="text-[11px] text-slate-500 leading-relaxed">
            Installiere die App <b className="text-slate-300">ntfy</b>, tippe auf „+“ und abonniere genau das Thema unten. Auf ntfy.sh kann jeder
            mitlesen, der das Thema kennt – nimm einen zufälligen Namen oder deinen eigenen Server.
          </p>
          <div className="grid sm:grid-cols-3 gap-3">
            <label className={lbl}>ntfy-Server<Field value={s.ntfy_server} onSave={(v) => store('ntfy_server', v)} /></label>
            <label className={lbl}>Thema
              <div className="flex gap-1.5">
                <Field className="w-full min-w-0" placeholder="leer = aus" value={s.ntfy_topic} onSave={(v) => store('ntfy_topic', v)} />
                <button type="button" onClick={() => store('ntfy_topic', `depotlive-${crypto.getRandomValues(new Uint32Array(2)).join('-')}`)}
                  className="px-2 rounded-lg border border-slate-700 text-[11px] text-slate-300 hover:bg-slate-800 shrink-0">Zufällig</button>
              </div>
            </label>
            <label className={lbl}>Link beim Antippen (optional)<Field placeholder="http://mein-pc:8642" value={s.app_url} onSave={(v) => store('app_url', v)} /></label>
          </div>
        </section>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {on && <button type="button" onClick={test} className={button}><Send size={14} />Test senden</button>}
        {msg && <span className="text-xs text-slate-300" role="status">{msg}</span>}
      </div>
    </div>
  );
}
