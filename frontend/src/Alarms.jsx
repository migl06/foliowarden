import { useCallback, useEffect, useState } from 'react';
import { load as fetchNow, useData } from './cache';
import { Placeholder } from './Placeholder';
import { Bell, BellOff, Bot, Plus, Trash2, Loader2, Play } from 'lucide-react';

const api = (url, method = 'GET', body) => fetch(url, {
  method, headers: body ? { 'Content-Type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined,
}).then(async (r) => {
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || `Fehler ${r.status}`);
  return d;
});

const OPS = { above: 'über', below: 'unter' };
const HINTS = {
  price: 'z. B. 200 → Alarm, wenn der Kurs über/unter 200 € liegt',
  day_change_pct: 'z. B. -5 mit „unter“ → Alarm bei mehr als 5 % Minus heute',
  change_pct: 'z. B. 10 mit „über“ und 5 Tagen → +10 % in einer Woche',
  volatility_pct: 'z. B. 40 → die Aktie schwankt ungewöhnlich stark',
  day_sigma: 'z. B. 2,5 → heutige Bewegung ist ungewöhnlich groß für diese Aktie',
  rsi: '30 „unter“ = überverkauft, 70 „über“ = überkauft',
  dist_sma200_pct: '0 „unter“ → Kurs fällt unter die 200-Tage-Linie',
  dist_sma50_pct: '0 „über“ → Kurs steigt über die 50-Tage-Linie',
  drawdown_pct: 'z. B. -20 „unter“ → 20 % unter dem Jahreshoch',
  volume_ratio: 'z. B. 2 → doppelt so viel Handel wie üblich',
};

export function describeRule(r, metrics) {
  const m = metrics?.[r.metric] || { label: r.metric, unit: '' };
  const who = r.symbol?.toUpperCase() === 'DEPOT' ? 'Depot' : (r.name || r.symbol);
  return `${who}: ${m.label}${r.metric === 'change_pct' ? ` (${r.days} Tage)` : ''} ${OPS[r.op]} ${r.value}${m.unit ? ` ${m.unit}` : ''}`;
}

export function RuleForm({ initial, metrics, onSaved, onCancel }) {
  const [r, setR] = useState({ symbol: '', metric: 'price', op: 'above', value: '', days: 5, message: '', repeat: 'once', ...initial });
  const [err, setErr] = useState(null);
  const set = (k) => (e) => setR((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    try {
      const body = { ...r, value: String(r.value).replace(',', '.'), days: r.metric === 'change_pct' ? r.days : null, enabled: true };
      await api('/api/alert-rules', 'POST', body);
      onSaved();
    } catch (x) { setErr(x.message); }
  };
  const input = 'px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 outline-none';
  return (
    <form onSubmit={save} className="rounded-xl border border-sky-500/30 bg-slate-900/80 p-3 space-y-2">
      <div className="grid grid-cols-2 gap-2">
        <input className={input} value={r.symbol} onChange={set('symbol')} placeholder="Ticker (z. B. SAP.DE) oder DEPOT" />
        <select className={input} value={r.metric} onChange={set('metric')}>
          {Object.entries(metrics || {}).map(([k, m]) => <option key={k} value={k}>{m.label}</option>)}
        </select>
        <select className={input} value={r.op} onChange={set('op')}>
          <option value="above">steigt über</option><option value="below">fällt unter</option>
        </select>
        <input className={input} value={r.value} onChange={set('value')} inputMode="decimal" placeholder={`Wert${metrics?.[r.metric]?.unit ? ` in ${metrics[r.metric].unit}` : ''}`} />
        {r.metric === 'change_pct' && <input className={input} value={r.days} onChange={set('days')} inputMode="numeric" placeholder="Tage" />}
        <select className={input} value={r.repeat} onChange={set('repeat')}>
          <option value="once">einmal melden</option><option value="daily">höchstens 1× täglich</option>
        </select>
      </div>
      <div className="text-[11px] text-slate-500">{HINTS[r.metric]}</div>
      <input className={`${input} w-full`} value={r.message} onChange={set('message')} placeholder="Eigene Nachricht (optional), z. B. „Nachkauf prüfen“" />
      {err && <div className="text-xs text-rose-300">{err}</div>}
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} className="px-3 py-1.5 rounded-lg text-xs text-slate-400">Abbrechen</button>
        <button className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-950 text-xs font-semibold">Alarm speichern</button>
      </div>
    </form>
  );
}

export default function AlarmsPanel({ prefill, onPrefillUsed }) {
  const { data, error } = useData('/api/alert-rules');
  const [form, setForm] = useState(null);
  const [checking, setChecking] = useState(false);
  const [msg, setMsg] = useState(null);

  const kinds = useData('/api/notifications').data?.kinds;
  const off = kinds && !kinds.alarms.on;

  const load = useCallback(() => {
    window.dispatchEvent(new Event('depot:notify'));
    return fetchNow('/api/alert-rules').catch(() => {});
  }, []);
  useEffect(() => { if (prefill) { setForm(prefill); onPrefillUsed?.(); } }, [prefill, onPrefillUsed]);

  const toggle = async (r) => { await api('/api/alert-rules', 'POST', { id: r.id, enabled: off || !r.enabled }); load(); };
  const del = async (r) => { await api(`/api/alert-rules/${r.id}`, 'DELETE'); load(); };
  const checkNow = async () => {
    setChecking(true); setMsg(null);
    try {
      const d = await api('/api/alert-rules/check', 'POST');
      setMsg(off ? 'Alarme sind ausgeschaltet' : d.fired?.length ? `${d.fired.length} Alarm(e) ausgelöst` : 'Keine Bedingung erfüllt');
      load();
    } catch (e) { setMsg(e.message); } finally { setChecking(false); }
  };

  if (!data) return <Placeholder h={240} pending={!error}>{error ? 'Die Alarme konnten nicht geladen werden.' : 'Lade Alarme …'}</Placeholder>;
  const rules = data.rules || [];
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400 leading-relaxed">
        Eigene Alarme prüft die App alle ~15 Minuten im Hintergrund (am PC alle 5 Minuten) und meldet sich mit deiner Nachricht.
        Die KI kann über den MCP-Server ebenfalls Alarme anlegen – die sind mit <Bot size={11} className="inline" /> markiert.
      </p>
      <div className="flex gap-2">
        {!form && <button onClick={() => setForm({})} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-semibold bg-sky-500 text-slate-950"><Plus size={14} />Neuer Alarm</button>}
        <button onClick={checkNow} disabled={checking} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs border border-slate-700 text-slate-300">
          {checking ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}Jetzt prüfen
        </button>
        {msg && <span className="self-center text-xs text-slate-400">{msg}</span>}
      </div>
      {form && <RuleForm initial={form} metrics={data.metrics} onSaved={() => { setForm(null); load(); }} onCancel={() => setForm(null)} />}
      {rules.length === 0 && !form && <div className="rounded-xl border border-slate-800 p-6 text-center text-sm text-slate-500">Noch keine Alarme.</div>}
      {off && rules.length > 0 && (
        <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          Alle Alarme sind ausgeschaltet. Ein Tipp auf die durchgestrichene Glocke schaltet einen wieder an.
        </p>
      )}
      {rules.map((r) => ({ ...r, enabled: r.enabled && !off })).map((r) => (
        <div key={r.id} className={`rounded-xl border p-3 ${r.enabled ? 'border-slate-800 bg-slate-950/60' : 'border-slate-800/50 bg-slate-950/30 opacity-60'}`}>
          <div className="flex items-start gap-2">
            <div className="min-w-0">
              <div className="text-sm text-slate-100 flex items-center gap-1.5">
                {describeRule(r, data.metrics)}
                {r.created_by === 'ki' && <span className="inline-flex items-center gap-0.5 text-[10px] px-1.5 rounded bg-violet-500/15 text-violet-300"><Bot size={10} />KI</span>}
              </div>
              {r.message && <div className="text-xs text-slate-400 mt-0.5">„{r.message}“</div>}
              <div className="text-[11px] text-slate-500 mt-1">
                {r.repeat === 'daily' ? 'höchstens 1× täglich' : 'einmalig'}
                {r.fired_at ? ` · zuletzt ausgelöst ${new Date(r.fired_at).toLocaleString('de-DE', { dateStyle: 'short', timeStyle: 'short' })}${r.last_value != null ? ` (Wert ${r.last_value})` : ''}` : ''}
              </div>
            </div>
            <div className="ml-auto flex gap-1 shrink-0">
              <button title={r.enabled ? 'Pausieren' : 'Wieder scharf schalten'} onClick={() => toggle(r)} className="p-1.5 rounded hover:bg-slate-800 text-slate-400">{r.enabled ? <Bell size={14} /> : <BellOff size={14} />}</button>
              <button title="Löschen" onClick={() => del(r)} className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-300"><Trash2 size={14} /></button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
