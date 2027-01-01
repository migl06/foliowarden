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
const select = 'max-w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5';
const OTHER = 'other';
const ghost = 'px-3 py-1.5 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40';

async function send(url, method, body) {
  const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) }).catch(() => null);
  const data = await res?.json().catch(() => null);
  if (!res?.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : t('common.failed'));
  return data;
}

function ClaudeTask({ task, data, act, busy }) {
  const model = data.tasks[task];
  const listed = data.choices.some((c) => c.id === model);
  const [typing, setTyping] = useState(false);   // "other" is picked, but nothing is stored yet
  const [id, setId] = useState(listed ? '' : model);
  const own = typing || !listed;

  const pick = (value) => {
    setTyping(value === OTHER);
    if (value !== OTHER) act(() => send(KEY, 'POST', { task, model: value }));
  };
  const save = (e) => {
    e.preventDefault();
    act(async () => {
      const view = await send(KEY, 'POST', { task, model: id.trim() });
      setTyping(false);
      return view;
    });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-200">
        <span className="mr-auto">{taskName(task)}</span>
        <select aria-label={t('provider.model_for', { task: taskName(task) })} disabled={busy} value={own ? OTHER : model} onChange={(e) => pick(e.target.value)} className={select}>
          {data.choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          <option value={OTHER}>{t('models.other')}</option>
        </select>
        <label className="flex items-center gap-2 text-xs text-slate-400">{t('models.effort')}
          <select aria-label={t('models.effort_for', { task: taskName(task) })} disabled={busy} value={data.efforts[task]}
            onChange={(e) => act(() => send(KEY, 'POST', { task, effort: e.target.value }))} className={`${select} text-sm text-slate-200`}>
            {data.effort_choices.map((level) => <option key={level} value={level}>{level}</option>)}
          </select>
        </label>
      </div>
      {own && (
        <form onSubmit={save} className="flex gap-2" autoComplete="off">
          <input aria-label={t('models.id_for', { task: taskName(task) })} className={`${inputCls} flex-1 min-w-0`} value={id} maxLength={160} spellCheck={false}
            placeholder={data.choices[0].id} onChange={(e) => setId(e.target.value)} />
          <button disabled={busy || !id.trim() || id.trim() === model} className={primary}>{t('common.save')}</button>
        </form>
      )}
    </div>
  );
}

function ClaudeModels({ data, act, busy }) {
  return (
    <>
      <div className="space-y-3">
        {TASKS.map((task) => <ClaudeTask key={task} task={task} data={data} act={act} busy={busy} />)}
      </div>
      <p className="text-[11px] text-slate-500">{t('models.note')} {t('models.effort_note')}</p>
    </>
  );
}

function TestResult({ result }) {
  return result && (
    <ul role="status" className="text-sm space-y-1">
      {TASKS.map((task) => <li key={task} className={result[task] ? 'text-rose-300' : 'text-emerald-300'}>{taskName(task)}: {result[task] || t('provider.works')}</li>)}
    </ul>
  );
}

function OwnProvider({ provider, act, busy }) {
  const [url, setUrl] = useState(provider.url);
  const [models, setModels] = useState(provider.models);
  const [efforts, setEfforts] = useState(provider.efforts);
  const [key, setKey] = useState('');
  const [result, setResult] = useState(null);
  const changed = !provider.active || !!key || url !== provider.url
    || TASKS.some((task) => models[task] !== provider.models[task] || efforts[task] !== provider.efforts[task]);

  const save = (e) => {
    e.preventDefault();
    setResult(null);
    act(async () => {
      const view = await send(`${KEY}/provider`, 'POST', { active: true, url, models, efforts, key: key || null });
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
        <div key={task} className="flex flex-wrap items-end gap-2 text-xs text-slate-400">
          <label className="flex-1 min-w-48">{t('provider.model_for', { task: taskName(task) })}
            <input className={`${inputCls} w-full mt-1`} value={models[task]} maxLength={160} spellCheck={false} placeholder={t('provider.model_eg')}
              onChange={(e) => setModels({ ...models, [task]: e.target.value })} />
          </label>
          <label>{t('models.effort')}
            <select aria-label={t('models.effort_for', { task: taskName(task) })} className={`${inputCls} block mt-1`} value={efforts[task]}
              onChange={(e) => setEfforts({ ...efforts, [task]: e.target.value })}>
              <option value="">{t('provider.effort_unset')}</option>
              {provider.effort_choices.map((level) => <option key={level} value={level}>{level}</option>)}
            </select>
          </label>
        </div>
      ))}
      <p className="text-[11px] text-slate-500 leading-relaxed">{t('provider.effort_note')} {t('models.effort_note')}</p>
      <div className="flex flex-wrap gap-2">
        <button disabled={busy || !changed || !url.trim() || TASKS.some((task) => !models[task].trim())} className={primary}>{t('common.save')}</button>
        <button type="button" disabled={busy || changed} onClick={test} className={ghost}>{busy && !changed ? t('provider.testing') : t('provider.test')}</button>
        {provider.has_key && <button type="button" disabled={busy} onClick={forget} className={`${ghost} text-rose-300`}>{t('provider.forget')}</button>}
      </div>
      <TestResult result={result} />
      <p className="text-[11px] text-slate-500 leading-relaxed">{t('provider.test_note')}</p>
    </form>
  );
}

const CAUTION = { codex: 'cli.caution_codex', gemini: 'cli.caution_gemini', own: 'cli.caution_own' };
const programName = (program) => program.name || t('cli.own');

function ProgramForm({ program, file, active, act, busy }) {
  const [models, setModels] = useState(program.models);
  const [efforts, setEfforts] = useState(program.efforts);
  const [result, setResult] = useState(null);
  const changed = !active || TASKS.some((task) => models[task] !== program.models[task] || efforts[task] !== program.efforts[task]);
  const incomplete = program.needs_values && TASKS.some((task) => (program.takes_model && !models[task].trim())
    || (program.effort_choices.length > 0 && !efforts[task]));

  const save = async (e) => {
    e.preventDefault();
    if (!active && !await confirmDialog(`${t('cli.switch_on_ask', { program: programName(program) })}\n\n${t(CAUTION[program.id])}`, { confirmLabel: t('cli.switch_on'), danger: true })) return;
    setResult(null);
    act(() => send(`${KEY}/program`, 'POST', { program: program.id, models, efforts }));
  };
  const test = () => {
    setResult(null);
    act(async () => { setResult(await send(`${KEY}/program/test`, 'POST')); });
  };

  return (
    <form onSubmit={save} className="space-y-3" autoComplete="off">
      <p className="text-xs text-amber-300 leading-relaxed">{t(CAUTION[program.id])}</p>
      <p className="text-xs text-amber-300 leading-relaxed">{t('cli.values_note')}</p>
      {program.id === 'own' && <p className="text-xs text-slate-400 leading-relaxed break-words">{t('cli.own_note', { file })}</p>}
      {program.problem && <p className="text-sm text-rose-300 break-words">{program.problem}</p>}
      {!program.problem && !program.reads_depot && <p className="text-xs text-amber-300">{t('cli.no_mcp')}</p>}
      {(program.takes_model || program.effort_choices.length > 0) && TASKS.map((task) => (
        <div key={task} className="flex flex-wrap items-end gap-2 text-xs text-slate-400">
          {program.takes_model ? (
            <label className="flex-1 min-w-48">{t('provider.model_for', { task: taskName(task) })}
              <input className={`${inputCls} w-full mt-1`} value={models[task]} maxLength={160} spellCheck={false}
                placeholder={program.needs_values ? '' : t('cli.model_for_empty')} onChange={(e) => setModels({ ...models, [task]: e.target.value })} />
            </label>
          ) : <span className="flex-1 min-w-48">{taskName(task)}</span>}
          {program.effort_choices.length > 0 && (
            <label>{t('models.effort')}
              <select aria-label={t('models.effort_for', { task: taskName(task) })} className={`${inputCls} block mt-1`} value={efforts[task]}
                onChange={(e) => setEfforts({ ...efforts, [task]: e.target.value })}>
                <option value="">{program.needs_values ? '–' : t('cli.effort_unset')}</option>
                {program.effort_choices.map((level) => <option key={level} value={level}>{level}</option>)}
              </select>
            </label>
          )}
        </div>
      ))}
      {!program.problem && <p className="text-[11px] text-slate-500 leading-relaxed">{program.effort_choices.length ? t('models.effort_note') : t('cli.no_effort')}</p>}
      <div className="flex flex-wrap gap-2">
        <button disabled={busy || !changed || incomplete || !!program.problem} className={primary}>{active ? t('common.save') : t('cli.switch_on')}</button>
        <button type="button" disabled={busy || changed} onClick={test} className={ghost}>{busy && !changed ? t('provider.testing') : t('provider.test')}</button>
      </div>
      <TestResult result={result} />
      <p className="text-[11px] text-slate-500 leading-relaxed">{t('cli.test_note')}</p>
    </form>
  );
}

/** May the AI dashboard read values? The consent names the recipient the user was shown; the server ends it when that changes. */
function ValuesSwitch({ values, act, busy }) {
  const change = async (on) => {
    if (on && !await confirmDialog(t('values.ask', { recipient: values.name }), { confirmLabel: t('values.allow') })) return;
    act(() => send(`${KEY}/values`, 'POST', { on, recipient: values.recipient }));
  };
  return (
    <Card title={t('values.title')}>
      <label className="flex items-start gap-2.5 cursor-pointer">
        <input type="checkbox" data-ai-values className="w-4 h-4 mt-0.5 accent-sky-500" checked={values.on} disabled={busy || (!values.on && !!values.problem)} onChange={(e) => change(e.target.checked)} />
        <span>
          <span className="block text-sm text-slate-200">{t('values.switch')}</span>
          <span className={`block text-xs mt-0.5 ${values.on ? 'text-amber-300' : 'text-slate-400'}`}>{t(values.on ? 'values.on' : 'values.off', { recipient: values.name })}</span>
          <span className="block text-[11px] text-slate-500 mt-1 leading-relaxed">{t('values.note')}</span>
          {values.problem && <span className="block text-xs text-rose-300 mt-1 break-words">{values.problem}</span>}
        </span>
      </label>
    </Card>
  );
}

/** Who answers which task in the app: Claude Code, an own provider or another program on the PC. The simulation's agent is fixed and not offered here. */
export default function AiModels() {
  const { data, error } = useData(KEY);
  const [open, setOpen] = useState(null);   // the way whose form is open, stored or not
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  if (!data && error) return null;
  const provider = data?.provider;
  const programs = data?.programs;
  const stored = programs?.active || (provider?.active ? 'api' : 'claude');
  const shown = open || stored;
  const program = programs?.choices.find((p) => p.id === shown);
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
    setOpen('claude');
    if (stored !== 'claude') act(() => send(`${KEY}/provider`, 'POST', { active: false }));
  };

  return (
    <>
    <Card title={t('models.title')}>
      {!data ? <Placeholder h={150} /> : (
        <div className="space-y-4">
          {provider && (
            <div role="group" aria-label={t('provider.title')} className="flex flex-wrap gap-1.5">
              <button type="button" disabled={busy} aria-pressed={shown === 'claude'} onClick={useClaude} className={chip(shown === 'claude')}>Claude Code</button>
              <button type="button" disabled={busy} aria-pressed={shown === 'api'} onClick={() => setOpen('api')} className={chip(shown === 'api')}>{t('provider.own')}</button>
              {programs?.choices.map((p) => (
                <button key={p.id} type="button" disabled={busy} aria-pressed={shown === p.id} onClick={() => setOpen(p.id)} className={chip(shown === p.id)}>{programName(p)}</button>
              ))}
            </div>
          )}
          {program ? <ProgramForm key={program.id} program={program} file={programs.file} active={programs.active === program.id} act={act} busy={busy} />
            : shown === 'api' ? <OwnProvider provider={{ ...provider, active: stored === 'api' }} act={act} busy={busy} />
              : <ClaudeModels data={data} act={act} busy={busy} />}
          <p className="text-[11px] text-slate-500">{t('provider.sim_note')}</p>
        </div>
      )}
      {problem && <div role="alert" className="text-sm text-rose-300 mt-3">{problem}</div>}
    </Card>
    {data?.values && <ValuesSwitch values={data.values} act={act} busy={busy} />}
    </>
  );
}
