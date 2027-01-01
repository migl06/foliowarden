import { useCallback, useEffect, useState } from 'react';
import { date, fmtNumber, has, t, typedNumber } from './i18n';
import { NumberInput, numberOf } from './NumberInput';
import { EURO, asTyped } from './currency';
import { TypedIn, useTypedCurrency } from './CurrencyNotes';
import { money } from './utils';
import { attempt, send } from './send';
import { Rich } from './lang';
import { load as fetchNow, useData } from './cache';
import { Placeholder } from './Placeholder';
import { Bell, BellOff, Bot, Plus, Trash2, Loader2, Play } from 'lucide-react';

const api = (url, method = 'GET', body) => send(url, body, { method });

const metricName = (k, m) => (has(`metric.${k}`) ? t(`metric.${k}`) : m?.label || k);

export function describeRule(r, metrics) {
  const unit = metrics?.[r.metric]?.unit || '', [value, ccy] = r.metric === 'price' ? asTyped(r.value, r.typed) : [r.value, EURO];
  const what = metricName(r.metric, metrics?.[r.metric]);
  return t(r.op === 'above' ? 'alarm.rule_above' : 'alarm.rule_below', {
    who: r.symbol?.toUpperCase() === 'DEPOT' ? t('rule.depot') : (r.name || r.symbol),
    what: r.metric === 'change_pct' ? t('alarm.with_days', { what, days: r.days }) : what,
    limit: ccy !== EURO ? money(value, ccy) : `${fmtNumber(Number(r.value), { maximumFractionDigits: 4 })}${unit ? ` ${unit}` : ''}`,
  });
}

export function RuleForm({ initial, metrics, onSaved, onCancel }) {
  const [r, setR] = useState({ symbol: '', metric: 'price', op: 'above', days: 5, message: '', repeat: 'once', ...initial, value: typedNumber(initial?.value) });
  const [err, setErr] = useState(null);
  const chosen = useTypedCurrency(), [picked, setPicked] = useState(initial?.currency || null), ccy = picked || chosen;
  const unit = r.metric === 'price' ? ccy : metrics?.[r.metric]?.unit;
  const set = (k) => (e) => setR((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    try {
      const body = { ...r, value: numberOf(r.value) ?? '', days: r.metric === 'change_pct' ? r.days : null, currency: r.metric === 'price' ? ccy : null, enabled: true };
      await api('/api/alert-rules', 'POST', body);
      onSaved();
    } catch (x) { setErr(x.message); }
  };
  const input = 'px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 outline-none';
  return (
    <form onSubmit={save} className="rounded-xl border border-sky-500/30 bg-slate-900/80 p-3 space-y-2">
      <div className="grid grid-cols-2 max-md:grid-cols-1 gap-2">
        <input className={input} value={r.symbol} onChange={set('symbol')} placeholder={t('alarm.ticker')} />
        <select className={input} value={r.metric} onChange={set('metric')}>
          {Object.entries(metrics || {}).map(([k, m]) => <option key={k} value={k}>{metricName(k, m)}</option>)}
        </select>
        <select className={input} value={r.op} onChange={set('op')}>
          <option value="above">{t('alarm.above')}</option><option value="below">{t('alarm.below')}</option>
        </select>
        <div className="flex gap-1 min-w-0">
          <NumberInput box="flex-1 min-w-0" className={input} value={r.value} onChange={(value) => setR((x) => ({ ...x, value }))} placeholder={unit ? t('alarm.value_in', { unit }) : t('alarm.value')} />
          {r.metric === 'price' && <TypedIn value={ccy} was={initial?.currency} onChange={setPicked} />}
        </div>
        {r.metric === 'change_pct' && <input className={input} value={r.days} onChange={set('days')} inputMode="numeric" placeholder={t('common.days')} />}
        <select className={input} value={r.repeat} onChange={set('repeat')}>
          <option value="once">{t('alarm.once')}</option><option value="daily">{t('alarm.daily')}</option>
        </select>
      </div>
      <div className="text-[11px] text-slate-500">{has(`alarm.hint_${r.metric}`) ? t(`alarm.hint_${r.metric}`, { amount: money(200, ccy, 0) }) : ''}</div>
      <input className={`${input} w-full`} value={r.message} onChange={set('message')} placeholder={t('alarm.own_message')} />
      {err && <div className="text-xs text-rose-300">{err}</div>}
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} className="px-3 py-1.5 rounded-lg text-xs text-slate-400">{t('common.cancel')}</button>
        <button className="px-3 py-1.5 rounded-lg bg-sky-500 text-slate-950 text-xs font-semibold">{t('alarm.save')}</button>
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

  const toggle = async (r) => { await attempt(() => api('/api/alert-rules', 'POST', { id: r.id, enabled: off || !r.enabled })); load(); };
  const del = async (r) => { await attempt(() => api(`/api/alert-rules/${r.id}`, 'DELETE')); load(); };
  const checkNow = async () => {
    setChecking(true); setMsg(null);
    try {
      const d = await api('/api/alert-rules/check', 'POST');
      setMsg(off ? t('alarm.are_off') : d.fired?.length ? t('alarm.fired_count', { length: d.fired.length }) : t('alarm.none_met'));
      load();
    } catch (e) { setMsg(e.message); } finally { setChecking(false); }
  };

  if (!data) return <Placeholder h={240} pending={!error}>{error ? t('alarm.load_failed') : t('alarm.loading')}</Placeholder>;
  const rules = data.rules || [];
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-400 leading-relaxed">
        {t('alarm.intro')}
        <Rich k="alarm.intro_ai" bot={() => <Bot size={11} className="inline" />} />
      </p>
      <div className="flex gap-2">
        {!form && <button onClick={() => setForm({})} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-semibold bg-sky-500 text-slate-950"><Plus size={14} />{t('alarm.new')}</button>}
        <button onClick={checkNow} disabled={checking} className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs border border-slate-700 text-slate-300">
          {checking ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}{t('alarm.check_now')}
        </button>
        {msg && <span className="self-center text-xs text-slate-400">{msg}</span>}
      </div>
      {form && <RuleForm initial={form} metrics={data.metrics} onSaved={() => { setForm(null); load(); }} onCancel={() => setForm(null)} />}
      {rules.length === 0 && !form && <div className="rounded-xl border border-slate-800 p-6 text-center text-sm text-slate-500">{t('alarm.none')}</div>}
      {off && rules.length > 0 && (
        <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          {t('alarm.all_off')}
        </p>
      )}
      {rules.map((r) => ({ ...r, enabled: r.enabled && !off })).map((r) => (
        <div key={r.id} className={`rounded-xl border p-3 ${r.enabled ? 'border-slate-800 bg-slate-950/60' : 'border-slate-800/50 bg-slate-950/30 opacity-60'}`}>
          <div className="flex items-start gap-2">
            <div className="min-w-0">
              <div className="text-sm text-slate-100 flex items-center gap-1.5">
                {describeRule(r, data.metrics)}
                {r.created_by === 'ki' && <span className="inline-flex items-center gap-0.5 text-[10px] px-1.5 rounded bg-violet-500/15 text-violet-300"><Bot size={10} />{t('watchlist.ai')}</span>}
              </div>
              {r.message && <div className="text-xs text-slate-400 mt-0.5">„{r.message}“</div>}
              <div className="text-[11px] text-slate-500 mt-1">
                {r.repeat === 'daily' ? t('alarm.daily') : t('alarm.single')}
                {r.fired_at ? ` · ${t(r.last_value != null ? 'alarm.fired_value' : 'alarm.fired', { time: date(r.fired_at, 'full'), value: r.typed && r.metric === 'price' ? money(r.last_value, asTyped(r.value, r.typed)[1]) : { n: r.last_value, d: 2 } })}` : ''}
              </div>
            </div>
            <div className="ml-auto flex gap-1 shrink-0">
              <button title={r.enabled ? t('alarm.pause') : t('alarm.rearm')} onClick={() => toggle(r)} className="p-1.5 rounded hover:bg-slate-800 text-slate-400">{r.enabled ? <Bell size={14} /> : <BellOff size={14} />}</button>
              <button title={t('common.delete')} onClick={() => del(r)} className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-300"><Trash2 size={14} /></button>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
