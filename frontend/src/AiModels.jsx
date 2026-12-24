import { useState } from 'react';
import { put, useData } from './cache';
import { Card, inputCls } from './Views';
import { confirmDialog } from './dialog';
import { Placeholder } from './Placeholder';
import { t } from './i18n';

const KEY = '/api/ai-models';
const TASKS = ['dashboard', 'chat'];
const taskName = (task) => (task === 'chat' ? t('models.chat') : t('models.dashboard'));
const chip = (on) => `px-3 py-1.5 rounded-lg text-sm border ${on ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`;
const primary = 'px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40';
const ghost = 'px-3 py-1.5 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40';

async function send(url, method, body) {
  const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) }).catch(() => null);
  const data = await res?.json().catch(() => null);
  if (!res?.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : t('common.failed'));
  return data;
}

function ClaudeModels({ data, act }) {
  return (
    <>
      <div className="space-y-2">
        {TASKS.map((task) => (
          <label key={task} className="flex items-center justify-between gap-3 text-sm text-slate-200">
            {taskName(task)}
            <select value={data.tasks[task]} onChange={(e) => act(() => send(KEY, 'POST', { task, model: e.target.value }))} className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5">
              {data.choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
        ))}
      </div>
      <p className="text-[11px] text-slate-500">{t('models.note')}</p>
    </>
  );
}

function OwnProvider({ provider, act, busy }) {
  const [url, setUrl] = useState(provider.url);
  const [models, setModels] = useState(provider.models);
  const [key, setKey] = useState('');
  const [result, setResult] = useState(null);
  const changed = !provider.active || !!key || url !== provider.url || TASKS.some((task) => models[task] !== provider.models[task]);

  const save = (e) => {
    e.preventDefault();
    setResult(null);
    act(async () => {
      const view = await send(`${KEY}/provider`, 'POST', { active: true, url, models, key: key || null });
      setKey('');
      setUrl(view.provider.url);
      setModels(view.provider.models);
      return view;
    });
  };
  const test = () => {
    setResult(null);
    act(async () => { setResult(await send(`${KEY}/provider/test`, 'POST')); });
  };
  const forget = async () => {
    if (!await confirmDialog(t('provider.forget_ask'), { confirmLabel: t('common.delete'), danger: true })) return;
    setResult(null);
    act(() => send(`${KEY}/provider/key`, 'DELETE'));
  };

  return (
    <form onSubmit={save} className="space-y-3" autoComplete="off">
      <label className="block text-xs text-slate-400">{t('provider.url')}
        <input className={`${inputCls} w-full mt-1`} value={url} maxLength={300} spellCheck={false} onChange={(e) => setUrl(e.target.value)} />
      </label>
      <div>
        <label className="block text-xs text-slate-400">{t('provider.key')}
          <input type="password" autoComplete="new-password" className={`${inputCls} w-full mt-1`} value={key} maxLength={500}
            placeholder={provider.has_key ? t('provider.key_stored') : ''} onChange={(e) => setKey(e.target.value)} />
        </label>
        <p className="text-xs text-amber-300 mt-1.5 leading-relaxed">{t('provider.values_note')}</p>
        <p className="text-[11px] text-slate-500 mt-1 leading-relaxed">{t('provider.key_note')}</p>
      </div>
      {TASKS.map((task) => (
        <label key={task} className="block text-xs text-slate-400">{t('provider.model_for', { task: taskName(task) })}
          <input className={`${inputCls} w-full mt-1`} value={models[task]} maxLength={160} spellCheck={false} placeholder={t('provider.model_eg')}
            onChange={(e) => setModels({ ...models, [task]: e.target.value })} />
        </label>
      ))}
      <div className="flex flex-wrap gap-2">
        <button disabled={busy || !changed || !url.trim() || TASKS.some((task) => !models[task].trim())} className={primary}>{t('common.save')}</button>
        <button type="button" disabled={busy || changed} onClick={test} className={ghost}>{busy && !changed ? t('provider.testing') : t('provider.test')}</button>
        {provider.has_key && <button type="button" disabled={busy} onClick={forget} className={`${ghost} text-rose-300`}>{t('provider.forget')}</button>}
      </div>
      {result && (
        <ul role="status" className="text-sm space-y-1">
          {TASKS.map((task) => <li key={task} className={result[task] ? 'text-rose-300' : 'text-emerald-300'}>{taskName(task)}: {result[task] || t('provider.works')}</li>)}
        </ul>
      )}
      <p className="text-[11px] text-slate-500 leading-relaxed">{t('provider.test_note')}</p>
    </form>
  );
}

/** Who answers which task in the app: Claude Code or an own provider. The simulation's agent is fixed and not offered here. */
export default function AiModels() {
  const { data, error } = useData(KEY);
  const [form, setForm] = useState(false);   // the form is open, but nothing is stored yet
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  if (!data && error) return null;
  const provider = data?.provider;
  const own = !!provider?.active || form;
  const act = async (fn) => {
    setProblem('');
    setBusy(true);
    try {
      const view = await fn();
      if (view) put(KEY, view);
    } catch (e) { setProblem(e.message); }
    setBusy(false);
  };
  const useClaude = () => {
    setForm(false);
    if (provider.active) act(() => send(`${KEY}/provider`, 'POST', { active: false }));
  };

  return (
    <Card title={t('models.title')}>
      {!data ? <Placeholder h={150} /> : (
        <div className="space-y-4">
          {provider && (
            <div role="group" aria-label={t('provider.title')} className="flex flex-wrap gap-1.5">
              <button type="button" disabled={busy} aria-pressed={!own} onClick={useClaude} className={chip(!own)}>Claude Code</button>
              <button type="button" disabled={busy} aria-pressed={own} onClick={() => setForm(true)} className={chip(own)}>{t('provider.own')}</button>
            </div>
          )}
          {own ? <OwnProvider provider={provider} act={act} busy={busy} /> : <ClaudeModels data={data} act={act} />}
          <p className="text-[11px] text-slate-500">{t('provider.sim_note')}</p>
        </div>
      )}
      {problem && <div role="alert" className="text-sm text-rose-300 mt-3">{problem}</div>}
    </Card>
  );
}
