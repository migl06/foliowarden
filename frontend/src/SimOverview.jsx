import { Bot, Calculator, ChevronRight, Play, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useData } from './cache';
import { Card } from './Views';
import ProfileForm from './ProfileForm';
import { eur } from './utils';
import { frozen } from './frozen';
import { t, date } from './i18n';
import { isLive, isOldRun, onPhone, phoneNote, simModelName, startRun, useSimAction } from './simRun';

/* What the dashboard shows of a Sim or real-money run; all other views of it are in Simulation.jsx */

/** The rules come from the user's own profile; without it nothing is traded. */
export function ProfileMissing({ sim }) {
  if (!sim?.profile || sim.profile.ok) return null;
  return <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-200">{sim.profile.message}</div>;
}

/** Shown in the Sim account while no simulation has been started yet. */
export function SimStart({ sim, reload }) {
  const { busy, msg, act } = useSimAction(reload);
  const live = isLive(sim);
  const missing = sim?.profile && !sim.profile.ok;
  const form = useData(missing && !onPhone() ? '/api/sim/profile' : null).data;   // only while there is no profile: may the app create one?
  const create = missing && !onPhone() && form?.allowed;
  return (
    <div className="space-y-4">
    <Card title={live ? t('sim.title_live') : sim?.view ? t('sim.title_amount', { amount: eur(sim.view.start_capital_eur, 0) }) : t('sim.title')}>
      <p className="text-sm text-slate-400 mb-3">{live
        ? t('sim.about_live')
        : t('sim.about')}</p>
      <ul className="text-sm text-slate-300 space-y-1.5 list-disc pl-5 mb-4">{(sim?.default_rules || []).map((r) => <li key={r}>{r}</li>)}</ul>
      {onPhone() ? <div className="text-sm text-sky-300">{phoneNote()}</div>
        : create ? <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-200">{t('sim.no_rules')}</div>
        : missing ? <><ProfileMissing sim={sim} />{form?.reason && <p className="text-sm text-slate-400 mt-2">{form.reason}</p>}</> : <button disabled={busy} onClick={() => startRun(live, act)} className={`px-4 py-2 rounded-xl text-sm font-medium text-slate-950 disabled:opacity-40 ${live ? 'bg-rose-400 hover:bg-rose-300' : 'bg-sky-500 hover:bg-sky-400'}`}><Play size={14} className="inline mr-1.5" />{live ? t('sim.start_live') : t('sim.start')}</button>}
      {msg && <div className="text-sm text-slate-300 mt-3">{msg}</div>}
    </Card>
    {create && <ProfileForm form={form} onSaved={reload} />}
    </div>
  );
}

export function ModelBadge({ sim }) {
  const name = simModelName(sim);
  return name ? <span title={t('sim.model_tip')} className="text-xs px-2 py-0.5 rounded-md bg-violet-500/15 text-violet-200 border border-violet-500/30 whitespace-nowrap">{t('sim.model', { name })}</span> : null;
}

/** Earlier runs stay in the ledger for good; here they can be opened (read-only). */
function SimRuns({ sim, onSelect }) {
  const runs = sim.runs || [];
  if (runs.length < 2 || !onSelect) return null;
  // the phone only carries the current run, a button would show that one under the wrong name
  if (onPhone()) return <p className="mt-3 text-xs text-slate-500">{t('sim.old_runs_pc')}</p>;
  const latest = Math.max(...runs.map((r) => r.run_id));
  return (
    <div className="flex flex-wrap items-center gap-1.5 mt-3 text-xs">
      <span className="text-slate-500 mr-1">{t('sim.runs')}</span>
      {[...runs].reverse().map((r) => {
        const on = r.run_id === sim.run.run_id;
        return (
          <button key={r.run_id} onClick={() => !on && onSelect(r.run_id === latest ? null : r.run_id)}
            className={`px-2 py-1 rounded-lg border ${on ? 'border-sky-500/60 bg-sky-500/15 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>
            {t(r.ended_at ? 'sim.run_ended' : 'sim.run_active', { id: r.run_id, day: date(String(r.started_at).slice(0, 10)) })}
          </button>
        );
      })}
    </div>
  );
}
/** Top of the dashboard in a Sim account: what is special about this depot at a glance. */
export function SimOverview({ sim, onOpenAgent, onSelectRun }) {
  const s = sim.summary, run = sim.run;
  const integrity = sim.integrity || {};
  const regel = sim.book === 'regel';
  const live = isLive(sim);
  return (
    <section className={`rounded-2xl border px-4 py-3 ${regel ? 'border-teal-500/30 bg-teal-500/[0.04]' : live ? 'border-rose-500/40 bg-rose-500/[0.05]' : 'border-amber-500/30 bg-amber-500/[0.04]'}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {regel ? <Calculator size={18} className="text-teal-300" /> : <Bot size={18} className={live ? 'text-rose-300' : 'text-amber-300'} />}
        <h3 className="font-semibold text-slate-100">{regel ? t('sim.head_rules') : live ? t('sim.head_live') : t('sim.head')}</h3>
        {!regel && <ModelBadge sim={sim} />}
        <span className="text-xs text-slate-400">{t('sim.started', { amount: eur(s.start_capital, 0), day: date(run.start_date) })}{run.active ? '' : ` · ${t('sim.ended')}`}</span>
        <span className={`text-xs flex items-center gap-1 ${integrity.ok ? 'text-emerald-400' : 'text-rose-400'}`}>{integrity.ok ? <ShieldCheck size={13} /> : <ShieldAlert size={13} />}{integrity.ok ? t('sim.log_ok') : frozen(integrity.message)}</span>
        <button onClick={onOpenAgent} className="ml-auto text-xs text-sky-300 hover:text-sky-200 flex items-center">{regel ? t('sim.rules_log') : t('sim.agent_rules_log')}<ChevronRight size={14} /></button>
      </div>
      <SimRuns sim={sim} onSelect={onSelectRun} />
      {isOldRun(sim) && <div className="text-xs text-amber-300 mt-2">{t('sim.old_run')}</div>}
    </section>
  );
}

